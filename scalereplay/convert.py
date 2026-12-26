"""Capture trusted CUDA-oriented PyTorch entry points and replay their I/O in causal order."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import uuid
from contextlib import closing, nullcontext
from pathlib import Path

from .plan import compile_trace, dump
from .runtime import launch


def build(
    traces,
    root,
    out,
    copies=1,
    factor=1.0,
    endpoint=None,
    bucket="replay-data",
    threads=20,
):
    caps = [json.loads(Path(t).read_bytes()) for t in traces]
    if len(set(c["rank"] for c in caps)) != len(caps):
        raise ValueError("Duplicate rank")
    cfg = dict(
        root=str(Path(root).resolve()),
        payloads=str((Path(traces[0]).parent / "payloads").resolve()),
        lanes={str(c["rank"]): c["io"] for c in caps},
        threads=threads,
        bucket=bucket,
    )
    if endpoint:
        cfg["endpoint"] = endpoint
        cfg["prepare"] = True
        cfg["share_client"] = True
    if not any(cfg["lanes"].values()):
        cfg = {}
    dump(out / "events.json", [e for c in caps for e in c["traceEvents"]])
    plan = compile_trace(out / "events.json", copies, scale=factor, storage=cfg)
    dump(out / "coupled.plan", plan)
    return plan


def capture(script, args, work, root, out, world):
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    script = Path(script).resolve()
    store = str(Path(tempfile.gettempdir()) / ("sr-" + uuid.uuid4().hex))
    jobs = []
    traces = []
    try:
        for i in range(world):
            trace = out / f"rank{i}.json"
            traces.append(trace)
            env = dict(
                os.environ,
                PYTHONPATH=os.pathsep.join(
                    [
                        str(Path(__file__).resolve().parents[1]),
                        os.environ.get("PYTHONPATH", ""),
                    ]
                ),
                PYTHONUTF8="1",
                CUDA_VISIBLE_DEVICES="",
                USE_LIBUV="0",
            )
            if world > 1:
                env.update(
                    RANK=str(i),
                    LOCAL_RANK=str(i),
                    WORLD_SIZE=str(world),
                    SR_STORE=store,
                )
            cmd = [
                sys.executable,
                "-m",
                "scalereplay.bridge",
                "--root",
                str(Path(root).resolve()),
                str(trace),
                str(script),
                *args,
            ]
            with (out / f"rank{i}.log").open("w") as log:
                jobs.append(
                    subprocess.Popen(
                        cmd, env=env, cwd=work, stdout=log, stderr=subprocess.STDOUT
                    )
                )
        for i, p in enumerate(jobs):
            if p.wait(timeout=int(os.getenv("SR_CAPTURE_TIMEOUT", "600"))):
                raise RuntimeError(f"Capture failed, inspect {out}/rank{i}.log")
    finally:
        for p in jobs:
            if p.poll() is None:
                p.kill()
                p.wait()
    return traces


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--world", type=int, default=1)
    p.add_argument("--copies", type=int, default=1)
    p.add_argument("--fold", type=int, default=20)
    p.add_argument("--threads", type=int, default=20)
    p.add_argument("--work", type=Path, default=Path.cwd())
    p.add_argument("--root", type=Path)
    p.add_argument(
        "--out", type=Path, default=Path("results/converted") / uuid.uuid4().hex[:10]
    )
    where = p.add_mutually_exclusive_group()
    where.add_argument("--endpoint")
    where.add_argument(
        "--local-s3",
        action="store_true",
        help="Run a temporary loopback S3 service and retain its objects and wire log.",
    )
    p.add_argument("--bucket", default="replay-data")
    p.add_argument("--profile", type=Path)
    p.add_argument("--model")
    p.add_argument("--compile-only", action="store_true")
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if min(a.world, a.copies, a.fold, a.threads) < 1:
        p.error("Counts must be positive")
    if a.profile and not a.model:
        p.error("--model is required with --profile")
    if a.local_s3 and (a.compile_only or a.bucket != "replay-data"):
        p.error("--local-s3 runs immediately and uses the local replay-data bucket")
    if (a.out / "coupled.plan").exists() or (a.out / "rank0.json").exists():
        p.error("Choose a new --out directory to preserve the previous capture")
    factor = json.loads(a.profile.read_bytes())[a.model]["factor"] if a.profile else 1.0
    root = a.root or a.work
    ts = capture(a.script, a.args, a.work, root, a.out, a.world)
    from .storage import Store, recipe, server

    local_dir = a.out / "local-s3"
    with server(local_dir) if a.local_s3 else nullcontext(a.endpoint) as endpoint:
        plan = build(ts, root, a.out, a.copies, factor, endpoint, a.bucket, a.threads)
        print(a.out / "coupled.plan", len(plan["ranks"]) * a.copies, "logical ranks")
        if a.compile_only:
            return
        if a.local_s3 and plan["storage"]:
            for trace in ts:
                with closing(
                    Store(dict(recipe(trace, root), endpoint=endpoint))
                ) as store:
                    store.seed()
        res = launch(a.out / "coupled.plan", a.out / "replay", fold=a.fold)
        job = a.out / "replay" / res["id"]
        print(job / "run.json", res["wall_ms"], "ms")
    if a.local_s3:
        wire = [
            json.loads(line)
            for line in (local_dir / "wire.jsonl")
            .read_text(encoding="utf8")
            .splitlines()
        ]
        requests = [r for r in wire if r["id"].startswith(res["id"] + "-")]
        events = [e for f in job.glob("io-*.json") for e in json.loads(f.read_bytes())]
        by_id = {r["id"]: r for r in requests if r["status"] in (200, 206)}
        expected = (
            sum(len(recs) for recs in plan["storage"].get("lanes", {}).values())
            * a.copies
        )
        if len(by_id) != expected or len(events) != expected:
            raise ValueError("Incomplete server log")
        for e in events:
            r = by_id[e["rid"]]
            read = e["op"] == "read"
            rg = f"bytes={e['offset']}-{e['offset'] + e['size'] - 1}" if read else ""
            if (r["bytes"], r["method"], r["path"], r["range"], r["status"]) != (
                e["size"],
                "GET" if read else "PUT",
                "/replay-data/" + e["target"],
                rg,
                e["status"],
            ) or e["observed"] != e["sha256"]:
                raise ValueError("Server request mismatch: " + e["rid"])
        dump(job / "audit.json", dict(verified=len(events), attempts=len(requests)))
        print("Verified local object requests:", len(events))


if __name__ == "__main__":
    main()
