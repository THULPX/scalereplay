"""A second, asynchronous I/O scenario. Real reads at four offsets per rank."""

import json
import statistics
from pathlib import Path

from scalereplay.plan import compile_trace, dump
from scalereplay.runtime import launch

root = Path("scratch/dlio/train")
paths = sorted(root.rglob("*.npz"))
cfg = dict(
    root=str(root),
    threads=4,
    prefetch={
        str(r): [
            dict(
                at_ns=ms * 1000000,
                path=paths[r].relative_to(root).as_posix(),
                size=65536,
                offset=i * 65536,
            )
            for i, ms in enumerate((50, 200, 350, 500))
        ]
        for r in range(80)
    },
)
plan = compile_trace("results/gptoss-bf16.json", copies=5, storage=cfg)
dump("results/prefetch.plan", plan)
r = launch("results/prefetch.plan", "results/prefetch")
logs = [
    e
    for p in (Path("results/prefetch") / r["id"]).glob("io-*.json")
    for e in json.loads(p.read_bytes())
]
assert len(logs) == 320 and sum(x["size"] for x in logs) == 20971520
summary = []
for ms in (50, 200, 350, 500):
    items = [e for e in logs if e["request_ns"] == ms * 1000000]
    delay = sorted((e["finish_ns"] - e["request_ns"]) / 1e6 for e in items)
    summary.append(
        dict(
            target_ms=ms,
            requests=len(items),
            median_ms=statistics.median(delay),
            p95_ms=delay[75],
            max_ms=max(delay),
        )
    )
dump("results/prefetch.json", dict(id=r["id"], windows=summary))
print(summary)
