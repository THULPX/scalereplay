"""Verify the stored experiment without starting new workload processes."""

import csv
import gzip
import hashlib
import json
import math
import statistics
from pathlib import Path

p = Path("results")


def load(file):
    return json.loads(file.read_bytes())


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def rows(name):
    with (p / name).open() as f:
        return list(csv.DictReader(f))


obs = rows("observations.csv")
checks = 0
for a in rows("accuracy.csv"):
    v = [float(x["ms"]) for x in obs if x["model"] == a["model"]]
    assert len(v) == 30 and statistics.median(v[:15]) == float(a["calibrated"])
    for col, k in [("raw", "raw_mape"), ("calibrated", "new_mape")]:
        assert math.isclose(
            statistics.mean(abs(float(a[col]) / x - 1) * 100 for x in v[15:]),
            float(a[k]),
        )
trials = rows("trials.csv")
assert len(trials) == len({t["id"] for t in trials})
for trial in trials:
    folder = p / "trials" / trial["id"]
    run = load(folder / "run.json")
    plan_path = p / (trial["model"] + ".plan")
    assert run["plan_hash"] == sha(plan_path)
    plan = load(plan_path)
    assert len({s["pid"] for s in run["worker_stats"]}) == 4
    assert sorted(r for s in run["worker_stats"] for r in s["ranks"]) == list(range(80))
    for worker in run["worker_stats"]:
        i = worker["index"]
        events = load(folder / f"io-{i}.json")
        with gzip.open(folder / f"clock-{i}.csv.gz", "rt") as f:
            clock = {
                int(x["target_ns"]): int(x["replay_ns"]) for x in csv.DictReader(f)
            }
        assert list(clock.values()) == sorted(clock.values())
        err = []
        for r in worker["ranks"]:
            for event in plan["lanes"][plan["ranks"][r % 16]]:
                err.extend(abs(clock[t] - t) for t in event[:2])
            files = [e for e in events if e["rank"] == r]
            assert [e["op"] for e in files] == ["read", "read", "publish", "restore"]
            for req, e in zip(plan["storage"]["requests"][str(r)], files[:2]):
                assert (
                    req["sha256"] == e["sha256"]
                    and req["path"] == e["path"]
                    and req["size"] == e["size"]
                )
            assert (
                files[2]["sha256"]
                == files[3]["sha256"]
                == sha(folder / "checkpoint" / f"rank-{r}.bin")
            )
            checks += 1
        assert math.isclose(
            worker["p95_ms"], sorted(err)[math.ceil(len(err) * 0.95) - 1] / 1e6
        )
    assert math.isclose(
        float(trial["drift_ms"]),
        abs(max(w["end_ms"] for w in run["worker_stats"]) - run["target_ms"]),
    )
for s in rows("summary.csv"):
    group = [t for t in trials if (t["model"], t["mode"]) == (s["model"], s["mode"])]
    assert len(group) == int(s["n"])
    for k in s:
        if k not in ["model", "mode", "n"]:
            assert math.isclose(
                float(s[k]), statistics.median(float(t[k]) for t in group)
            )
print(
    f"PASS: {len(trials)} trials, {2 * checks} reads, {checks} checkpoint pairs, {len(obs) // 2} holdout steps"
)
