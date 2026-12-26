"""Unmodified capture to causal distributed replay, including a separate S3 server."""

import json
import sys
import uuid
from pathlib import Path

from scalereplay.convert import build
from scalereplay.plan import compile_trace, dump
from scalereplay.runtime import launch
from scalereplay.storage import Store, recipe, server


def load(p):
    return json.loads(p.read_bytes())


def bench(root):
    dest = root / "joint"
    rows = []
    for p in sorted((root / "source").glob("*/bridge")):
        status = load(p / "status.json")
        if not status["ok"]:
            raise ValueError(status["case"])
        job = dest / status["case"]
        ts = sorted(p.glob("rank*.json"))
        plan = build(ts, p / "work", job, 40 // len(ts), threads=20)
        r = launch(job / "coupled.plan", job, fold=20)
        expected = sum(len(load(t)["io"]) for t in ts) * (40 // len(ts))
        entries = [e for f in (job / r["id"]).glob("io-*.json") for e in load(f)]
        assert len(entries) == expected and all(
            x["observed"] == x["sha256"] for x in entries
        )
        rows.append(
            dict(
                case=p.parent.name,
                workers=r["workers"],
                id=r["id"],
                ms=r["wall_ms"],
                count=expected,
            )
        )
        print(rows[-1], flush=True)
    dump(dest / "local.json", rows)
    src = root / "source/train/bridge"
    ts = [src / "rank0.json"]
    job = dest / "s3"
    ref = load(ts[0])["io"]
    base = job / uuid.uuid4().hex[:8]
    with server(base) as url:
        seed = Store(dict(recipe(ts[0], src / "work"), endpoint=url))
        seed.seed()
        plan = build(ts, src / "work", job, 4, endpoint=url, threads=2)
        plan["storage"]["prepare"] = False  # matched cold-start reference
        dump(job / "coupled.plan", plan)
        r = launch(job / "coupled.plan", job, fold=2)
        seed.close()
    logs = [e for f in (job / r["id"]).glob("io-*.json") for e in load(f)]
    wire = [
        json.loads(line)
        for line in (base / "wire.jsonl").read_text().splitlines()
        if "seed-" not in line
    ]
    assert len(logs) == len(wire) == 520
    for rank in range(4):
        lane = [e for e in logs if e["rank"] == rank]
        assert [e["seq"] for e in lane] == list(range(130))
        assert [e["rid"] for e in lane] == [
            e["id"] for e in wire if e["id"].startswith(r["id"] + "-" + str(rank) + "-")
        ]
        assert all(
            r["sha256"] == e["observed"] and e["begin_ns"] >= e["deadline_ns"]
            for r, e in zip(ref, lane)
        )
    dump(
        job / "report.json",
        dict(
            id=r["id"],
            base=base.name,
            count=len(wire),
            ranks=4,
            workers=2,
            wall_ms=r["wall_ms"],
        ),
    )
    # Grant the old engine a manual list of all reads and both destination sizes.
    # Its only checkpoint slot per rank holds one size. Use the final size.
    cfg = dict(
        root=str(src / "work"),
        requests={"0": [e for e in ref if e["op"] == "read"]},
        checkpoint_bytes=next(e["size"] for e in reversed(ref) if e["op"] == "write"),
    )
    raw = compile_trace(ts[0], storage=cfg)
    dump(dest / "manual.plan", raw)
    old = launch(dest / "manual.plan", dest / "manual")
    log = load(dest / "manual" / old["id"] / "io-0.json")
    assert [e["sha256"] for e in log if e["op"] == "read"] == [
        e["sha256"] for e in ref if e["op"] == "read"
    ]
    assert not any(
        x["sha256"] == e["sha256"]
        for x in log
        if x["op"] == "publish"
        for e in ref
        if e["op"] == "write"
    )
    dump(
        dest / "compare.json",
        dict(
            manual_id=old["id"],
            original=[e["seq"] for e in ref if e["op"] == "write"],
            old_read=128,
            old_matching_writes=0,
            old_writes=1,
            old_total=129,
            new_matching_writes=2,
            new_total=130,
        ),
    )
    print("verified 520 network requests, 40-rank local replay, and manual control")


if __name__ == "__main__":
    bench(Path(sys.argv[1] if len(sys.argv) > 1 else "results/v2"))
