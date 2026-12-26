"""Meta-only front end for trusted PyTorch shape-static scripts. Run as a separate process."""

import argparse
import csv
import json
import os
import runpy
import sys
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
import torch
from torch.overrides import TorchFunctionMode
from torch.utils._python_dispatch import TorchDispatchMode

from .plan import dump


class MetaDevices(TorchFunctionMode):
    def __torch_function__(self, func, types, args=(), kwargs=None):
        kwargs = dict(kwargs or {})
        if str(kwargs.get("device")).startswith("cuda"):
            kwargs["device"] = "meta"
        if func is torch.Tensor.cuda:
            return args[0].to("meta")
        if (
            func is torch.Tensor.to
            and len(args) > 1
            and str(args[1]).startswith("cuda")
        ):
            args = (args[0], "meta", *args[2:])
        return func(*args, **kwargs)


class Record(TorchDispatchMode):
    kinds = {
        "aten.mm.default": "MM",
        "aten.bmm.default": "BMM",
        "aten.mul.Tensor": "Mul",
        "aten.add.Tensor": "Add",
    }
    views = {
        "aten.empty.memory_format",
        "aten.view.default",
        "aten.transpose.int",
        "aten.t.default",
        "aten.detach.default",
        "aten.expand.default",
        "aten.as_strided.default",
        "aten._unsafe_view.default",
    }

    def __init__(self, path):
        super().__init__()
        with open(path, encoding="utf8") as f:
            self.db = {x["key"]: int(x["nanos"]) for x in csv.DictReader(f)}
        self.events = []
        self.ns = 0

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        op = str(func)
        if op not in self.views:
            if op not in self.kinds:
                raise NotImplementedError(f"No mapping for {op}, use trace input")
            dtype = {
                torch.bfloat16: "bf16",
                torch.float32: "f32",
                torch.float16: "f16",
                torch.int64: "i64",
            }
            tensors = [
                [dtype[t.dtype], list(t.shape)]
                for t in args
                if isinstance(t, torch.Tensor)
            ]
            key = json.dumps({self.kinds[op]: tensors}, separators=(",", ":"))
            if key not in self.db:
                raise LookupError("Missing L40S timing: " + key)
            ns = self.db[key]
            self.events.append(
                dict(
                    pid=0,
                    tid=0,
                    ph="X",
                    cat="kernel",
                    name=op,
                    ts=self.ns / 1000,
                    dur=ns / 1000,
                    args={"signature": key},
                )
            )
            self.ns += ns
        return func(*args, **(kwargs or {}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if torch.version.cuda is not None:
        raise RuntimeError("CPU-only torch is required for capture")
    r = Record(
        Path(__file__).resolve().parents[1]
        / "upstream/Phantora/tests/perfdb/l40s/compute.csv"
    )
    sys.argv = [a.script, *a.args]
    sys.path.insert(0, str(Path(a.script).resolve().parent))
    with MetaDevices(), r:
        runpy.run_path(a.script, run_name="__main__")
    if not r.events:
        raise ValueError("No timed ops")
    dump(a.output, dict(traceEvents=r.events))
    print(
        "CUDA build:",
        torch.version.cuda,
        "matched ops:",
        len(r.events),
        "predicted us:",
        r.ns / 1000,
    )
