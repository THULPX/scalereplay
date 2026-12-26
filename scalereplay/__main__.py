"""One-command compile and replay, or update a per-configuration timing profile."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .plan import compile_trace, dump, learn
from .runtime import launch


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="cmd", required=True)
    fit = commands.add_parser("learn")
    fit.add_argument("model")
    fit.add_argument("nominal_ms", type=float)
    fit.add_argument("measured_ms", nargs="+", type=float)
    fit.add_argument("--profile", default="local-profile.json")
    run = commands.add_parser("run")
    run.add_argument(
        "source", help="Chrome trace (.json/.gz) or trusted PyTorch script (.py)"
    )
    run.add_argument("--copies", type=int, default=1)
    run.add_argument("--fold", type=int, default=20)
    run.add_argument("--profile", default="local-profile.json")
    run.add_argument("--model")
    run.add_argument("--storage")
    run.add_argument("--category", nargs="+")
    run.add_argument("--pid", nargs="+")
    run.add_argument("--out", default="results/local")
    a = p.parse_args()
    if a.cmd == "learn":
        print(
            "Updated timing factor",
            learn(a.profile, a.model, a.nominal_ms, a.measured_ms),
        )
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src = Path(a.source)
    if src.suffix.lower() == ".py":
        trace = out / "captured.json"
        subprocess.run(
            [sys.executable, "-m", "scalereplay.capture", str(trace), str(src)],
            check=True,
        )
        src = trace
    cfg = (
        json.loads(Path(a.storage).read_text(encoding="utf-8-sig")) if a.storage else {}
    )
    factor = (
        json.loads(Path(a.profile).read_bytes())[a.model]["factor"] if a.model else 1.0
    )
    plan = compile_trace(src, a.copies, factor, a.category, a.pid, cfg)
    path = out / "workload.plan"
    dump(path, plan)
    result = launch(path, out, fold=a.fold)
    print(
        json.dumps({k: v for k, v in result.items() if k != "worker_stats"}, indent=2)
    )
    print(out / result["id"] / "run.json")


if __name__ == "__main__":
    main()
