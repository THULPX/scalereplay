"""Independent verification of source integrity, paired experiments and server-side requests."""

import csv
import hashlib
import json
import math
import statistics as st
import sys
from collections import Counter
from pathlib import Path

from scalereplay.export import export
from scalereplay.plan import dump


def load(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_csv(file, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with file.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def verify(p):
    report = {}
    rows = load(p / "source/summary.json")
    assert len(rows) == 16 and len({r["case"] for r in rows}) == 8
    counts = Counter()
    names = set()
    for r in rows:
        assert digest(Path(r["file"])) == r["source"] and r["unchanged"]
        if not r["ok"]:
            continue
        base = p / "source" / r["case"] / r["mode"]
        run = load(base / "replay" / r["run"] / "run.json")
        assert (
            run["logical"] == 40
            and run["workers"] == 2
            and run["plan_hash"] == digest(base / "cpu.plan")
        )
        if r["mode"] == "bridge":
            for i in range(r["world"]):
                cap = load(base / f"rank{i}.json")
                assert cap["cuda"] is None and cap["rank"] == i
                counts.update(cap["counts"])
                names.update(e["name"] for e in cap["traceEvents"])
                if r["case"] == "ddp":
                    assert cap["calls"]["c10d.allreduce_.default"] == 8
    report.update(
        old=sum(r["ok"] for r in rows if r["mode"] == "capture"),
        new=sum(r["ok"] for r in rows if r["mode"] == "bridge"),
        counts=counts,
        types=len(names),
    )
    write_csv(p / "compatibility.csv", rows)
    joint = load(p / "joint/local.json")
    assert len(joint) == 8
    for r in joint:
        base = p / "joint" / r["case"]
        run = load(base / r["id"] / "run.json")
        plan = load(base / "coupled.plan")
        assert (
            run["plan_hash"] == digest(base / "coupled.plan")
            and run["logical"] == 40
            and run["workers"] == 2
        )
        all_io = [e for f in (base / r["id"]).glob("io-*.json") for e in load(f)]
        assert len(all_io) == r["count"]
        for rank in range(40):
            lane = [x for x in all_io if x["rank"] == rank]
            want = (
                plan["storage"].get("lanes", {}).get(str(rank % len(plan["ranks"])), [])
            )
            assert len(lane) == len(want)
            for a, b in zip(lane, want):
                assert (
                    all(a[k] == v for k, v in b.items())
                    and a["observed"] == b["sha256"]
                )
                assert (
                    a["begin_ns"] >= a["deadline_ns"] and a["end_ns"] >= a["begin_ns"]
                )
            assert all(a["end_ns"] <= b["begin_ns"] for a, b in zip(lane, lane[1:]))
    report["coupled_io"] = sum(r["count"] for r in joint)
    folder = p / "joint/s3"
    net = load(folder / "report.json")
    export(folder / "coupled.plan", folder / net["id"], p / "s3-trace.json")
    report["network_io"] = net["count"]
    assert net["count"] == 520
    base = p / "storage"
    storage = load(base / "report.json")
    folder = base / storage["base"]
    wire = [json.loads(x) for x in (folder / "wire.jsonl").read_text().splitlines()]
    n = 0
    for row in storage["rows"]:
        trial = load(folder / (row["tag"] + ".json"))["log"]
        assert len(trial) == 130 and all(e["observed"] == e["sha256"] for e in trial)
        assert row["restored"]
        if row["method"] == "file":
            continue
        hist = [x for x in wire if x["id"].startswith(row["tag"] + "-")]
        assert (
            sum(x["status"] == 503 for x in hist)
            == row["retries"]
            == (4 if row["method"] == "retry" else 0)
        )
        success = [x for x in hist if x["status"] < 300]
        assert len(success) == 130
        for x, e in zip(success, trial):
            assert (
                x["id"] == e["rid"]
                and x["bytes"] == e["size"]
                and x["path"] == "/replay-data/" + e["target"]
            )
            if e["op"] == "read":
                assert (
                    x["range"] == f"bytes={e['offset']}-{e['offset'] + e['size'] - 1}"
                )
            n += 1
    assert load(folder / "negative.json")["propagated"] and n == 2600
    report["server_requests"] = n
    write_csv(p / "storage.csv", storage["rows"])
    scale = load(p / "scale/trials.json")
    assert len(scale) == 15
    for r in scale:
        run = load(p / "scale" / r["id"] / "run.json")
        workers = run["worker_stats"]
        assert len(set(x["pid"] for x in workers)) == r["workers"] == 40 // r["fold"]
        assert sum(x["resources"]["uss"] for x in workers) / 2**20 == r["uss_mib"]
        assert sum(x["bytes"]["read"] for x in workers) == 42022080
        assert sorted(a for w in workers for a in w["ranks"]) == list(range(40))
    write_csv(p / "scale.csv", scale)
    ref = load(p / "reference/report.json")
    assert len(ref["rows"]) == 32 and ref["matched"] == 1040
    logs = [
        json.loads(x)
        for x in (p / "reference" / ref["base"] / "wire.jsonl").read_text().splitlines()
    ]

    def norm(x):
        return (
            x["path"].replace("/direct-", "/replay-"),
            x["method"],
            x["range"],
            x["bytes"],
            x["status"],
        )

    direct = [norm(x) for x in logs if not x["id"] and x["method"] != "HEAD"]
    replay = [norm(x) for x in logs if x["id"].startswith("replay-")]
    assert direct == replay and len(replay) == 1040
    for k, v in ref["summary"].items():
        for col, val in v.items():
            assert math.isclose(
                st.median(x[col] for x in ref["rows"] if x["mode"] == k), val
            )
    report["matched"] = len(replay)
    write_csv(p / "reference.csv", ref["rows"])
    startup = load(p / "startup/report.json")
    logs = [
        json.loads(x)
        for x in (p / "startup" / startup["base"] / "wire.jsonl")
        .read_text()
        .splitlines()
        if "seed-" not in x
    ]
    assert len(logs) == 5200 and len({x["id"] for x in logs}) == 5200
    wire_by_id = {x["id"]: x for x in logs}
    for trial in startup["rows"]:
        events = [
            e
            for path in (p / "startup" / trial["id"]).glob("io-*.json")
            for e in load(path)
        ]
        assert len(events) == 520
        for e in events:
            req = wire_by_id[e["rid"]]
            assert (
                req["bytes"] == e["size"]
                and req["status"] == e["status"]
                and e["sha256"] == e["observed"]
            )
        delay = [
            (e["begin_ns"] - e["deadline_ns"]) / 1e6 for e in events if e["seq"] == 0
        ]
        assert len(delay) == 4 and math.isclose(st.median(delay), trial["start_ms"])
    for flag, summary in enumerate(startup["summary"]):
        trials = [r for r in startup["rows"] if r["prepared"] == bool(flag)]
        assert len(trials) == 5
        for key, value in summary.items():
            assert math.isclose(st.median(r[key] for r in trials), value)
    report["startup_requests"] = len(logs)
    write_csv(p / "startup.csv", startup["rows"])
    from bench_combined import check

    combo = load(p / "combined/report.json")
    report["combined_requests"] = check(p, combo)
    assert report["combined_requests"] == 31200
    for flag, stats in enumerate(combo["summary"]):
        subset = [x for x in combo["rows"] if x["shared"] == bool(flag)]
        assert len(subset) == 3
        for k, val in stats.items():
            assert math.isclose(val, st.median(x[k] for x in subset))
    report["combined_restores"] = sum(len(r["digests"]) for r in combo["rows"])
    write_csv(
        p / "combined.csv",
        [{k: v for k, v in r.items() if k != "digests"} for r in combo["rows"]],
    )
    example = next(
        row["id"] for row in combo["rows"] if row["rep"] == 1 and row["shared"]
    )
    dst = p / "combined/example.json"
    export(p / "combined/shared.plan", p / "combined" / example, dst)
    timeline = load(dst)["traceEvents"]
    for rank in range(40):
        events = sorted(
            (e for e in timeline if e["pid"] == rank and e["ph"] == "X"),
            key=lambda e: e["ts"],
        )
        assert sum(e["cat"] == "io" for e in events) == 130
        assert all(
            a["ts"] + a["dur"] <= b["ts"] + 1e-5 for a, b in zip(events, events[1:])
        )
    report["validated_timelines"] = 40
    dump(p / "verified.json", report)
    print("PASS", report)


if __name__ == "__main__":
    verify(Path(sys.argv[1] if len(sys.argv) > 1 else "results/release"))
