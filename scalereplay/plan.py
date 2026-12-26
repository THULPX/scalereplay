"""Compile Chrome/Perfetto complete events into a portable, data-only worker plan."""

import argparse
import gzip
import json
import math
import statistics
from pathlib import Path


def dump(file, obj):
    p = Path(file)
    p.parent.mkdir(exist_ok=True, parents=True)
    temp = p.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(p)


def learn(path, model, predicted_ms, samples):
    """Update a rolling per-configuration robust scale estimate using observed step times."""
    p = Path(path)
    db = json.loads(p.read_text(encoding="utf8")) if p.exists() else {}
    if not math.isfinite(predicted_ms) or predicted_ms <= 0:
        raise ValueError("Invalid nominal step length")
    entry = db.setdefault(model, dict(ratios=[], seen=0))
    for v in samples:
        if not math.isfinite(v) or v <= 0:
            raise ValueError("Invalid reference")
        entry["ratios"] = (entry["ratios"] + [v / predicted_ms])[-31:]
        entry["seen"] += 1
    entry["factor"] = statistics.median(entry["ratios"]) if entry["seen"] >= 3 else 1.0
    dump(p, db)
    return entry["factor"]


def intervals(raw, pids=None):
    """Chrome complete and nested synchronous begin/end events, paired per thread."""
    stacks = {}
    for item in raw:
        phase = item.get("ph")
        if phase not in ("X", "B", "E"):
            continue
        lane = (str(item["pid"]), item.get("tid", 0))
        if pids and lane[0] not in pids:
            continue
        if phase == "B":
            stacks.setdefault(lane, []).append(item)
        elif phase == "E":
            if not stacks.get(lane):
                raise ValueError(f"Unmatched end in {lane}")
            start = stacks[lane].pop()
            yield dict(start, ph="X", dur=float(item["ts"]) - float(start["ts"]))
        else:
            yield item
    if any(stacks.values()):
        raise ValueError("Unclosed begin events")


def compile_trace(file, copies=1, scale=1.0, category=None, pids=None, storage=None):
    if copies < 1 or scale <= 0 or not math.isfinite(scale):
        raise ValueError("Invalid scale or replicas")
    with (gzip.open if str(file).endswith(".gz") else open)(
        file, "rt", encoding="utf-8-sig"
    ) as f:
        doc = json.load(f)
    raw = doc if isinstance(doc, list) else doc["traceEvents"]
    events = []
    for x in intervals(raw, pids):
        if category and x.get("cat") not in category:
            continue
        pid = str(x["pid"])
        if pids and pid not in pids:
            continue
        t, d = float(x["ts"]), float(x["dur"])
        if d < 0 or not math.isfinite(t + d):
            raise ValueError("Invalid event duration")
        events.append((pid, t, d, x["name"], x.get("tid", 0)))
    if not events:
        raise ValueError("No complete X events match filters")
    ranks = sorted(
        {e[0] for e in events},
        key=lambda x: (not x.isdecimal(), int(x) if x.isdecimal() else x),
    )
    start = min(x[1] for x in events)
    lanes = {r: [] for r in ranks}
    for pid, t, d, name, stream in events:
        a, b = [round((s - start) * 1000 * scale) for s in (t, t + d)]
        lanes[pid].append([a, b, name, stream])
    for lane in lanes.values():
        lane.sort(key=lambda e: e[:2])
    end = max(x[1] for lane in lanes.values() for x in lane)
    if not end:
        raise ValueError("Empty timeline")
    return dict(
        version=1,
        source=str(file),
        factor=scale,
        copies=copies,
        ranks=ranks,
        lanes=lanes,
        duration_ns=end,
        storage=storage or {},
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("trace")
    parser.add_argument("output")
    parser.add_argument("--copies", type=int, default=1)
    parser.add_argument("--profile")
    parser.add_argument("--model")
    parser.add_argument("--category", nargs="+")
    parser.add_argument("--pid", nargs="+")
    parser.add_argument("--storage")
    a = parser.parse_args()
    cfg = (
        json.loads(Path(a.storage).read_text(encoding="utf-8-sig")) if a.storage else {}
    )
    scale = (
        json.loads(Path(a.profile).read_text(encoding="utf8"))[a.model]["factor"]
        if a.profile
        else 1.0
    )
    plan = compile_trace(a.trace, a.copies, scale, a.category, a.pid, cfg)
    dump(a.output, plan)
    print(
        len(plan["ranks"]) * a.copies, "logical ranks,", plan["duration_ns"] / 1e6, "ms"
    )


if __name__ == "__main__":
    main()
