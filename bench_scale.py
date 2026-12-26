"""Same trace, same 40 ranks and byte counts. Vary workers and record exclusive memory."""

import statistics as st
import sys
import time
from pathlib import Path

from scalereplay.plan import compile_trace, dump
from scalereplay.runtime import launch


def bench(root):
    dest = root / "scale"
    files = sorted(Path("scratch/dlio/train").rglob("*.npz"))
    assert len(files) == 160
    cfg = dict(
        resources=True,
        root="scratch/dlio/train",
        threads=4,
        checkpoint_bytes=262144,
        requests={
            str(r): [
                dict(
                    path=p.relative_to("scratch/dlio/train").as_posix(),
                    size=p.stat().st_size,
                )
                for p in files[r::40]
            ]
            for r in range(40)
        },
    )
    # 40 ranks: use 40 distinct rank lanes taken from 3 aligned copies of the 16-rank dataset.
    # Use exactly 5 identical 8-rank subsets to avoid any imbalance across scale settings.
    plan = compile_trace(
        "results/gptoss-bf16.json",
        copies=5,
        pids=[str(1000 + i) for i in range(8)],
        storage=cfg,
    )
    dump(dest / "fixed.plan", plan)
    rows = []
    for rep in range(5):
        order = [1, 5, 20]
        for fold in order[rep % 3 :] + order[: rep % 3]:
            t = time.perf_counter()
            r = launch(dest / "fixed.plan", dest, fold=fold)
            total = (time.perf_counter() - t) * 1000
            stats = r["worker_stats"]
            assert sorted(x for a in stats for x in a["ranks"]) == list(range(40))
            assert sum(a["bytes"]["read"] for a in stats) == 42022080
            assert (
                sum(a["bytes"]["publish"] for a in stats)
                == sum(a["bytes"]["restore"] for a in stats)
                == 10485760
            )
            row = dict(
                rep=rep,
                fold=fold,
                workers=len(stats),
                id=r["id"],
                wall_ms=r["wall_ms"],
                total_ms=total,
                uss_mib=sum(s["resources"]["uss"] for s in stats) / 2**20,
                cpu_ms=sum(s["resources"]["cpu_ms"] for s in stats),
                p95_ms=max(s["p95_ms"] for s in stats),
                read_ms=r["phase_ms"]["input"],
                checkpoint_ms=r["phase_ms"]["checkpoint"],
                end_error_ms=abs(max(s["end_ms"] for s in stats) - r["target_ms"]),
            )
            rows.append(row)
            print(row, flush=True)
            dump(dest / "trials.json", rows)
    summary = [
        {
            k: st.median(x[k] for x in rows if x["fold"] == fold)
            for k in row
            if k not in ("rep", "id")
        }
        for fold in (1, 5, 20)
    ]
    dump(dest / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    bench(Path(sys.argv[1] if len(sys.argv) > 1 else "results/v2"))
