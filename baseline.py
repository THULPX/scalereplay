"""Re-run stock Simulon, compare to the matching upstream measurements."""

import csv
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
repo = root / "upstream/Simulon"
out = root / "results"
out.mkdir(exist_ok=True)
os.environ.update(PYTHONUTF8="1", CUDA_VISIBLE_DEVICES="", WANDB_MODE="disabled")
ref = list(csv.DictReader((repo / "experiments/validate_e2e/results.csv").open()))
rows = []
for name in (
    "gptoss-bf16",
    "qwen3-32b-tp2-pp4-mbs1-vpp1",
    "gptoss-bf16-pp4-ep4",
    "gptoss-fp8",
):
    target = out / (name + ".json")
    cmd = [
        sys.executable,
        "-c",
        "from simulon.cli import app;app()",
        "simulate",
        f"experiments/validate_e2e/configs/{name}/scenario.yaml",
        "--no-tracking",
        "--chrome",
        str(target),
    ]
    p = subprocess.run(
        cmd, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8"
    )
    (out / (name + ".log")).write_text(p.stdout, encoding="utf8")
    print(p.stdout[-1000:])
    p.check_returncode()
    vals = [
        float(x["value"])
        for x in ref
        if x["model"] == name and x["source"] == "Baseline"
    ]
    pred = float(re.search(r"Iteration wall time:\s*([\d.]+)", p.stdout)[1])
    rows.append(
        dict(
            model=name,
            reference_n=len(vals),
            reference_ms=statistics.mean(vals),
            sd_ms=statistics.stdev(vals),
            model_ms=pred,
            error_pct=100 * (pred / statistics.mean(vals) - 1),
        )
    )
with (out / "baseline.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, rows[0])
    w.writeheader()
    w.writerows(rows)
print(rows)
