"""Separate client construction from replay time without dropping it from total time."""

import json
import statistics as st
import sys
import time
import uuid
from pathlib import Path

from scalereplay.convert import build
from scalereplay.export import export
from scalereplay.plan import dump
from scalereplay.runtime import launch
from scalereplay.storage import Store, recipe, server


def bench(root):
    src = root / "source/train/bridge"
    trace = src / "rank0.json"
    job = root / "startup"
    base = job / uuid.uuid4().hex[:8]
    rows = []
    with server(base) as url:
        s = Store(dict(recipe(trace, src / "work"), endpoint=url))
        s.seed()
        s.close()
        plan = build([trace], src / "work", job, 4, endpoint=url, threads=2)
        for i in range(5):
            for warm in [False, True] if i % 2 == 0 else [True, False]:
                plan["storage"]["share_client"] = False  # isolate initialization timing
                plan["storage"]["prepare"] = warm
                f = job / ("ready.plan" if warm else "lazy.plan")
                dump(f, plan)
                start = time.perf_counter()
                r = launch(f, job, fold=2)
                total = (time.perf_counter() - start) * 1000
                logs = [
                    x
                    for p in (job / r["id"]).glob("io-*.json")
                    for x in json.loads(p.read_bytes())
                ]
                assert len(logs) == 520 and all(
                    x["observed"] == x["sha256"] for x in logs
                )
                delays = [
                    (x["begin_ns"] - x["deadline_ns"]) / 1e6
                    for x in logs
                    if x["seq"] == 0
                ]
                row = dict(
                    prepared=warm,
                    rep=i,
                    id=r["id"],
                    total_ms=total,
                    replay_ms=r["wall_ms"],
                    start_ms=st.median(delays),
                )
                print(row, flush=True)
                rows.append(row)
    hist = [
        json.loads(line)
        for line in (base / "wire.jsonl").read_text().splitlines()
        if "seed-" not in line
    ]
    assert len(hist) == 5200 and all(x["status"] in (200, 206) for x in hist)
    summary = [
        {
            k: st.median(x[k] for x in rows if x["prepared"] == flag)
            for k in ("total_ms", "replay_ms", "start_ms")
        }
        for flag in (False, True)
    ]
    rep = next(x["id"] for x in rows if x["prepared"] and x["rep"] == 2)
    export(job / "ready.plan", job / rep, job / "example.json")
    dump(
        job / "report.json",
        dict(base=base.name, rows=rows, summary=summary, example=rep),
    )
    print(summary)


if __name__ == "__main__":
    bench(Path(sys.argv[1] if len(sys.argv) > 1 else "results/release"))
