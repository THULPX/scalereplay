"""Paired launch of unchanged Python entry points under strict and eager front ends."""

import hashlib
import json
import os
import pickle
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from scalereplay.plan import compile_trace, dump
from scalereplay.runtime import launch

root = Path(__file__).resolve().parent
ddp = "upstream/pytorch-examples/distributed/ddp-tutorial-series/"
nano = "upstream/nanoGPT/"
train = "--dataset=mini --dtype=float32 --compile=False --n_layer=2 --n_head=2 --n_embd=64 --block_size=32 --batch_size=4 --gradient_accumulation_steps=1 --eval_interval=1 --eval_iters=2 --max_iters=2 --log_interval=1"
cases = {
    "projection": ("examples/projection.py", "", 1),
    "vision": ("examples/v2/vision.py", "", 1),
    "routing": ("examples/v2/routing.py", "", 1),
    "decode": ("examples/v2/decode.py", "", 1),
    "single": (ddp + "single_gpu.py", "1 1 --batch_size 128", 1),
    "ddp": (ddp + "multigpu_torchrun.py", "1 1 --batch_size 128", 2),
    "train": (nano + "train.py", train, 1),
    "sample": (
        nano + "sample.py",
        "--dtype=float32 --num_samples=1 --max_new_tokens=8 --top_k=10",
        1,
    ),
}


def setup(work):
    base = work / "data/mini"
    base.mkdir(parents=True, exist_ok=True)
    chars = "\n " + "".join(chr(i) for i in range(33, 95))
    (base / "meta.pkl").write_bytes(
        pickle.dumps(
            dict(
                vocab_size=64,
                stoi={c: i for i, c in enumerate(chars)},
                itos=dict(enumerate(chars)),
            )
        )
    )
    rng = random.Random(5)
    for name in ("train", "val"):
        (base / (name + ".bin")).write_bytes(
            struct.pack("<65536H", *(rng.randrange(64) for _ in range(65536)))
        )
    shutil.copy2(root / nano / "configurator.py", work / "configurator.py")


def run(folder, case, mode):
    script, flags, n = cases[case]
    src = root / script
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    before = sha(src)
    job = folder / case / mode
    job.mkdir(parents=True, exist_ok=True)
    work = job / "work"
    setup(work)
    if case == "sample":
        (work / "out").mkdir(exist_ok=True)
        shutil.copyfile(folder / "train/bridge/work/out/ckpt.pt", work / "out/ckpt.pt")
    rendezvous = Path(tempfile.gettempdir()) / ("sr-" + uuid.uuid4().hex)
    active = []
    start = time.perf_counter()
    for i in range(n):
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join([str(root), str(root / ".v2deps")]),
            OMP_NUM_THREADS="1",
            PYTHONUTF8="1",
            CUDA_VISIBLE_DEVICES="",
        )
        if n > 1:
            env.update(
                RANK=str(i),
                LOCAL_RANK=str(i),
                WORLD_SIZE=str(n),
                SR_STORE=str(rendezvous),
                USE_LIBUV="0",
            )
        trace = job / f"rank{i}.json"
        cmd = [
            sys.executable,
            "-m",
            "scalereplay." + mode,
            str(trace),
            str(src),
            *flags.split(),
        ]
        with (job / f"rank{i}.log").open("w") as log:
            active.append(
                subprocess.Popen(
                    cmd, env=env, cwd=work, stdout=log, stderr=subprocess.STDOUT
                )
            )
    try:
        codes = [p.wait(timeout=100) for p in active]
    finally:
        for p in active:
            if p.poll() is None:
                p.kill()
                p.wait()
    row = dict(
        case=case,
        mode=mode,
        file=script,
        flags=flags,
        world=n,
        source=before,
        unchanged=before == sha(src),
        seconds=time.perf_counter() - start,
        exit=codes,
        ok=False,
    )
    if any(codes):
        lines = (job / "rank0.log").read_text(encoding="utf8").strip().splitlines()
        row["reason"] = next((t for t in reversed(lines) if "Error:" in t), lines[-1])
    else:
        captures = [json.loads((job / f"rank{i}.json").read_bytes()) for i in range(n)]
        merged = [e for cap in captures for e in cap["traceEvents"]]
        dump(job / "merged.json", merged)
        plan = compile_trace(job / "merged.json", copies=40 // n)
        dump(job / "cpu.plan", plan)
        stats = launch(job / "cpu.plan", job / "replay")
        row.update(
            ok=stats["logical"] == 40 and stats["workers"] == 2 and row["unchanged"],
            events=len(merged),
            exact=sum(
                cap.get("counts", {}).get(
                    "table", len(cap["traceEvents"]) if mode == "capture" else 0
                )
                for cap in captures
            ),
            types=len(set(e["name"] for e in merged)),
            io=sum(len(cap.get("io", [])) for cap in captures),
            replay_ms=stats["phase_ms"]["clock"],
            target_ms=stats["target_ms"],
            run=stats["id"],
        )
    print(case, mode, row.get("reason", row.get("events")), flush=True)
    dump(job / "status.json", row)
    return row


if __name__ == "__main__":
    out = (root / (sys.argv[1] if len(sys.argv) > 1 else "results/v2/source")).resolve()
    for case in sys.argv[2:] or cases:
        for mode in ("capture", "bridge"):
            if (
                case == "sample"
                and not (out / "train/bridge/work/out/ckpt.pt").exists()
            ):
                continue
            run(out, case, mode)
    rows = [json.loads(p.read_bytes()) for p in sorted(out.glob("*/*/status.json"))]
    dump(out / "summary.json", rows)
