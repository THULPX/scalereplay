"""Rebuild a Chrome trace from measured worker clocks and the original plan."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

from .plan import dump


def export(plan_path, folder, dst):
    src = Path(plan_path).read_bytes()
    plan = json.loads(src)
    run = json.loads((folder / "run.json").read_bytes())
    if hashlib.sha256(src).hexdigest() != run["plan_hash"]:
        raise ValueError("Plan hash does not match the selected run")
    events = []
    for worker in run["worker_stats"]:
        i = worker["index"]
        linked = "lanes" in plan["storage"]
        clocks = {}
        if linked:
            with gzip.open(folder / f"lanes-{i}.csv.gz", "rt") as f:
                for r in csv.DictReader(f):
                    clocks.setdefault(int(r["rank"]), {})[int(r["model_ns"])] = int(
                        r["replay_ns"]
                    )
        else:
            with gzip.open(folder / f"clock-{i}.csv.gz", "rt") as f:
                actual = {
                    int(r["target_ns"]): int(r["replay_ns"]) for r in csv.DictReader(f)
                }
        io_log = json.loads((folder / f"io-{i}.json").read_bytes())
        # A boundary has two sides. The preceding operator ends before a blocking
        # request, while the following operator starts after the last completion.
        resumed = {}
        if linked:
            for row in io_log:
                key = (row["rank"], round(row["at_ns"] * plan["factor"]))
                resumed[key] = max(row["end_ns"], resumed.get(key, 0))
        for rank in worker["ranks"]:
            if linked:
                actual = clocks[rank]
            pid = plan["ranks"][rank % len(plan["ranks"])]
            events.append(
                dict(
                    ph="M",
                    pid=rank,
                    tid=0,
                    name="process_name",
                    args=dict(name=f"逻辑进程 {rank}，工作进程 {i}"),
                )
            )
            for a, b, name, tid in plan["lanes"][pid]:
                begin = (
                    max(actual[a], resumed.get((rank, a), 0)) if b > a else actual[a]
                )
                if begin > actual[b]:
                    raise ValueError("Inconsistent operator and I/O timestamps")
                events.append(
                    dict(
                        ph="X",
                        pid=rank,
                        tid=tid,
                        name=name,
                        cat="replay",
                        ts=begin / 1000,
                        dur=(actual[b] - begin) / 1000,
                        args=dict(
                            target_start_us=a / 1000,
                            target_end_us=b / 1000,
                            original_pid=pid,
                        ),
                    )
                )
        for item in io_log:
            if "begin_ns" in item:
                events.append(
                    dict(
                        ph="X",
                        pid=item["rank"],
                        tid=-1,
                        name=item["op"],
                        cat="io",
                        ts=item["begin_ns"] / 1000,
                        dur=(item["end_ns"] - item["begin_ns"]) / 1000,
                        args=item,
                    )
                )
            if "start_ns" in item:
                events.append(
                    dict(
                        ph="X",
                        pid=item["rank"],
                        tid=-1,
                        name="预取",
                        cat="io",
                        ts=item["start_ns"] / 1000,
                        dur=(item["finish_ns"] - item["start_ns"]) / 1000,
                        args=item,
                    )
                )
    dump(dst, dict(traceEvents=events))
    print(len(events), "records, per-worker relative times")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan")
    p.add_argument("run", type=Path)
    p.add_argument("output")
    a = p.parse_args()
    export(a.plan, a.run, a.output)
