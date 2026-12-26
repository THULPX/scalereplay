"""20 lanes per worker with an independent S3 server and full object readback."""

import json
import math
import statistics as st
import sys
import time
import uuid
from pathlib import Path

from scalereplay.convert import build
from scalereplay.plan import dump
from scalereplay.runtime import launch
from scalereplay.storage import Store, digest, recipe, server


def load(path):
    return json.loads(path.read_bytes())


def check(root, report):
    job = root / "combined"
    wire = [
        json.loads(l)
        for l in (job / report["base"] / "wire.jsonl").read_text().splitlines()
    ]
    ref = load(root / "source/train/bridge/rank0.json")["io"]
    assert len(wire) == 2 + len(report["rows"]) * (5200 + 40)
    for row in report["rows"]:
        tag = row["id"]
        run = load(job / tag / "run.json")
        assert run["logical"] == 40 and run["workers"] == 2
        reqs = [r for r in wire if r["id"].startswith(tag + "-")]
        logs = [e for f in (job / tag).glob("io-*.json") for e in load(f)]
        assert len(reqs) == len(logs) == 5200
        for rank in range(40):
            events = [e for e in logs if e["rank"] == rank]
            remote = [r for r in reqs if r["id"].startswith(f"{tag}-{rank}-")]
            assert len(events) == len(remote) == len(ref) == 130
            for x, e, w in zip(ref, events, remote):
                assert all(e[k] == v for k, v in x.items())
                assert x["sha256"] == e["observed"] and x["size"] == w["bytes"]
                assert (
                    w["id"] == e["rid"] == f"{tag}-{rank}-{x['seq']}"
                    and w["path"] == "/replay-data/" + e["target"]
                )
                if x["op"] == "read":
                    assert (
                        w["method"] == "GET"
                        and w["range"]
                        == f"bytes={x['offset']}-{x['offset'] + x['size'] - 1}"
                        and w["status"] == 206
                    )
                else:
                    assert w["method"] == "PUT" and w["status"] == 200
            assert all(a["end_ns"] <= b["begin_ns"] for a, b in zip(events, events[1:]))
        restores = [r for r in wire if r["id"].startswith("restore-" + tag + "-")]
        assert len(restores) == 40 and all(r["status"] == 206 for r in restores)
        assert len(row["digests"]) == 40 and set(row["digests"]) == {
            next(r["sha256"] for r in reversed(ref) if r["op"] == "write")
        }
    return 5200 * len(report["rows"])


def bench(root):
    job = root / "combined"
    src = root / "source/train/bridge"
    trace = src / "rank0.json"
    base = job / uuid.uuid4().hex[:8]
    rows = []
    with server(base) as url:
        s = Store(dict(recipe(trace, src / "work"), endpoint=url))
        s.seed()
        last = next(e for e in reversed(s.cfg["records"]) if e["op"] == "write")
        plan = build([trace], src / "work", job, 40, endpoint=url, threads=20)
        for i in range(3):
            for shared in [False, True] if i % 2 == 0 else [True, False]:
                plan["storage"].update(share_client=shared, resources=True)
                f = job / ("shared.plan" if shared else "private.plan")
                dump(f, plan)
                t = time.perf_counter()
                run = launch(f, job, fold=20)
                total = (time.perf_counter() - t) * 1e3
                tag = run["id"]
                io = [e for path in (job / tag).glob("io-*.json") for e in load(path)]
                reads = sorted(e["ns"] / 1e6 for e in io if e["op"] == "read")
                assert len(reads) == 5120
                hashes = []
                for rank in range(40):
                    key = f"runs/{tag}/{rank}/" + last["path"]
                    data, _ = s.send(key, None, last, f"restore-{tag}-{rank}")
                    assert digest(data) == last["sha256"]
                    hashes.append(digest(data))
                row = dict(
                    id=tag,
                    rep=i,
                    shared=shared,
                    wall_ms=run["wall_ms"],
                    total_ms=total,
                    uss_mib=sum(w["resources"]["uss"] for w in run["worker_stats"])
                    / 2**20,
                    p95=reads[math.ceil(len(reads) * 0.95) - 1],
                )
                print(row, flush=True)
                rows.append(dict(row, digests=hashes))
        s.close()
    summary = [
        {
            k: st.median(r[k] for r in rows if r["shared"] == flag)
            for k in ("wall_ms", "total_ms", "uss_mib", "p95")
        }
        for flag in (False, True)
    ]
    report = dict(base=base.name, rows=rows, summary=summary)
    dump(job / "report.json", report)
    print(check(root, report), summary)


if __name__ == "__main__":
    bench(Path(sys.argv[1] if len(sys.argv) > 1 else "results/release"))
