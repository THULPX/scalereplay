"""End-to-end experiments, ordered holdout and paired clock trials."""

import csv
import hashlib
import statistics as st
import sys
from pathlib import Path

from scalereplay.plan import compile_trace, dump, learn
from scalereplay.runtime import launch

out = Path("results")


def write(name, rows):
    with (out / name).open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def calibration():
    ref = list(
        csv.DictReader(open("upstream/Simulon/experiments/validate_e2e/results.csv"))
    )
    rows = []
    history = []
    observations = []
    dump(out / "profiles.json", {})
    for row in csv.DictReader(open(out / "baseline.csv")):
        name = row["model"]
        v = [
            float(x["value"])
            for x in ref
            if x["source"] == "Baseline" and x["model"] == name
        ]
        if len(v) == 90 and v[:30] == v[30:60] == v[60:]:
            v = v[:30]
        assert len(v) == 30
        model = float(row["model_ms"])
        for i, x in enumerate(v[:15], 1):
            factor = learn(out / "profiles.json", name, model, [x])
            history.append(
                dict(model=name, n=i, scale=factor, prediction_ms=model * factor)
            )
        test = v[15:]
        new = model * factor
        for i, y in enumerate(v, 1):
            observations.append(
                dict(model=name, index=i, split="fit" if i <= 15 else "test", ms=y)
            )

        def mape(pred):
            return st.mean(abs(pred / y - 1) * 100 for y in test)

        def medape(pred):
            return st.median(abs(pred / y - 1) * 100 for y in test)

        rows.append(
            dict(
                model=name,
                raw=model,
                calibrated=new,
                test_median=st.median(test),
                raw_mape=mape(model),
                new_mape=mape(new),
                raw_medape=medape(model),
                new_medape=medape(new),
                worst_pct=max(abs(new / y - 1) * 100 for y in test),
                factor=factor,
            )
        )
    write("accuracy.csv", rows)
    write("learning.csv", history)
    write("observations.csv", observations)
    print(rows, flush=True)
    return rows


def bench(row, repeat):
    name = row["model"]
    root = Path("scratch/dlio/train")
    files = sorted(root.rglob("*.npz"))
    assert len(files) == 160
    req = {
        str(i): [
            dict(
                path=p.relative_to(root).as_posix(),
                size=p.stat().st_size,
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            )
            for p in files[i::80]
        ]
        for i in range(80)
    }
    config = dict(
        root=root.as_posix(), requests=req, threads=4, checkpoint_bytes=262144
    )
    dump(out / "storage.json", config)
    plan = compile_trace(
        out / (name + ".json"), copies=5, scale=row["factor"], storage=config
    )
    assert len(plan["ranks"]) == 16
    file = out / (name + ".plan")
    dump(file, plan)
    rows = []
    for i in range(repeat):
        modes = ["relative", "deadline"]
        if i % 2:
            modes.reverse()
        for mode in modes:
            run = launch(file, out / "trials", mode)
            stats = run["worker_stats"]
            assert sorted(r for s in stats for r in s["ranks"]) == list(range(80))
            total = lambda k: sum(s["bytes"][k] for s in stats)
            assert total("read") == sum(p.stat().st_size for p in files)
            assert total("publish") == total("restore") == 80 * 262144
            t = run["phase_ms"]
            rr = dict(
                model=name,
                round=i + 1,
                mode=mode,
                id=run["id"],
                logical=80,
                workers=4,
                events=sum(s["events"] for s in stats),
                target_ms=run["target_ms"],
                end_ms=max(s["end_ms"] for s in stats),
                clock_ms=t["clock"],
                drift_ms=abs(max(s["end_ms"] for s in stats) - run["target_ms"]),
                worst_worker_p95_ms=max(s["p95_ms"] for s in stats),
                read_ms=t["input"],
                checkpoint_ms=t["checkpoint"],
                wall_ms=run["wall_ms"],
                read_bytes=total("read"),
                written_bytes=total("publish"),
                restored_bytes=total("restore"),
            )
            rows.append(rr)
            print(rr, flush=True)
    return rows


if __name__ == "__main__":
    scenarios = calibration()
    trials = []
    for row in (scenarios[0], scenarios[2]):
        trials += bench(row, int(sys.argv[1]) if len(sys.argv) > 1 else 5)
        write("trials.csv", trials)
    summaries = []
    for key in dict.fromkeys((r["model"], r["mode"]) for r in trials):
        batch = [r for r in trials if (r["model"], r["mode"]) == key]
        d = dict(model=key[0], mode=key[1], n=len(batch))
        for col in list(batch[0])[6:]:
            d[col] = st.median(r[col] for r in batch)
        summaries.append(d)
    write("summary.csv", summaries)
    print(summaries)
