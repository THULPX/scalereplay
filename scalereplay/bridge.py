"""Eager capture of trusted PyTorch scripts on CPU. Always run in a fresh interpreter."""

import argparse
import builtins
import functools
import hashlib
import io
import json
import os
import runpy
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".v2deps"))
os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
import numpy as np
import torch
from torch.overrides import TorchFunctionMode

from .capture import Record
from .plan import dump


def device(x):
    if type(x) == int or (
        isinstance(x, (str, torch.device)) and str(x).split(":")[0] == "cuda"
    ):
        return torch.device("cpu")
    return x


class Route(TorchFunctionMode):
    def __torch_function__(self, func, types, args=(), kwargs=None):
        kw = dict(kwargs or {})
        if "device" in kw:
            kw["device"] = device(kw["device"])
        if func is torch.Tensor.cuda:
            return args[0].cpu()
        if func is torch._C._nn._parse_to and args:
            args = (device(args[0]), *args[1:])
        if func is torch.Tensor.to and len(args) > 1:
            args = (args[0], device(args[1]), *args[2:])
        if func is torch.Tensor.pin_memory:
            return args[0]
        if kw.get("pin_memory"):
            kw["pin_memory"] = False
        return func(*args, **kw)


def tensors(xs):
    for x in xs:
        if isinstance(x, torch.Tensor):
            yield x
        elif isinstance(x, (list, tuple)):
            yield from tensors(x)


class Timeline(Record):
    def __init__(self, rank):
        super().__init__(ROOT / "upstream/Phantora/tests/perfdb/l40s/compute.csv")
        self.rank = rank
        self.counts = Counter()
        self.calls = Counter()
        self.access = []

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        op = str(func)
        result = func(*args, **(kwargs or {}))
        self.calls[op] += 1
        if op in self.views or op in (
            "aten.alias.default",
            "aten.slice.Tensor",
            "aten.select.int",
            "aten.permute.default",
        ):
            return result
        ins = list(tensors(args))
        outs = list(tensors([result]))
        dtype = {
            torch.bfloat16: "bf16",
            torch.float32: "f32",
            torch.float16: "f16",
            torch.int64: "i64",
        }
        desc = [[dtype.get(t.dtype, str(t.dtype)), list(t.shape)] for t in ins]
        key = json.dumps({self.kinds.get(op, op): desc}, separators=(",", ":"))
        ns = self.db.get(key)
        kind = "table"
        if ns is None:
            kind = "estimate"
            size = sum(t.numel() * t.element_size() for t in ins + outs)
            flops = 0
            if (
                op in ("aten.mm.default", "aten.bmm.default", "aten.addmm.default")
                and outs
            ):
                flops = 2 * outs[0].numel() * ins[-1].shape[-2]
            # Configurable fallback prior, not a device measurement.
            ns = round(
                float(os.getenv("SR_LAUNCH_NS", "4000"))
                + max(
                    size / float(os.getenv("SR_GBPS", "600")),
                    flops / (1000 * float(os.getenv("SR_TFLOPS", "80"))),
                )
            )
        self.counts[kind] += 1
        self.events.append(
            dict(
                pid=self.rank,
                tid=0,
                ph="X",
                cat="operator",
                name=op,
                ts=self.ns / 1000,
                dur=ns / 1000,
                args=dict(source=kind, inputs=desc),
            )
        )
        self.ns += ns
        return result


def instruments(record, root, store):
    # Capture logical reads only under the chosen data directory. Do not copy arbitrary files.
    old_open = builtins.open
    store.mkdir(parents=True, exist_ok=True)

    def note(op, p, offset, buf):
        if not buf:
            return
        p = Path(p).resolve()
        if not p.is_relative_to(root):
            return
        h = hashlib.sha256(buf).hexdigest()
        if op == "write":
            dest = store / h
            if not dest.exists():
                dest.write_bytes(buf)
        record.access.append(
            dict(
                op=op,
                path=p.relative_to(root).as_posix(),
                offset=offset,
                size=len(buf),
                sha256=h,
                at_ns=record.ns,
                seq=len(record.access),
            )
        )

    class Reader:
        def __init__(self, f):
            self.f = f

        def __getattr__(self, n):
            return getattr(self.f, n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self.f.__exit__(*a)

        def __iter__(self):
            return self

        def __next__(self):
            line = self.readline()
            if not line:
                raise StopIteration
            return line

        def call(self, method, *a, **kw):
            pos = self.f.tell()
            result = getattr(self.f, method)(*a, **kw)
            note(
                "read",
                self.f.name,
                pos,
                bytes(memoryview(a[0]).cast("B")[:result])
                if method == "readinto"
                else result,
            )
            return result

        def read(self, *a, **kw):
            return self.call("read", *a, **kw)

        def readinto(self, *a, **kw):
            return self.call("readinto", *a, **kw)

        def readline(self, *a, **kw):
            return self.call("readline", *a, **kw)

    def wrap_open(fn):
        @functools.wraps(fn)
        def opened(file, mode="r", *args, **kw):
            f = fn(file, mode, *args, **kw)
            if (
                mode in ("rb", "br")
                and isinstance(file, (str, os.PathLike))
                and Path(file).resolve().is_relative_to(root)
                and Path(file).suffix not in (".pt", ".pth", ".pkl", ".pyc")
            ):
                return Reader(f)
            return f

        return opened

    builtins.open = wrap_open(old_open)
    io.open = wrap_open(io.open)
    get = np.memmap.__getitem__

    def sliced(x, index):
        y = get(x, index)
        if (
            isinstance(index, slice)
            and x.ndim == 1
            and index.step in (1, None)
            and x.filename
            and x.flags.c_contiguous
        ):
            # Derive offset relative to the base mapping, including nested slices.
            parent = x
            while isinstance(parent.base, np.memmap):
                parent = parent.base
            start = (
                x.offset
                + x.ctypes.data
                - parent.ctypes.data
                + index.indices(len(x))[0] * x.itemsize
            )
            note("read", x.filename, start, y.tobytes())
        return y

    np.memmap.__getitem__ = sliced
    save, load = torch.save, torch.load

    def snapshot(op, f):
        if isinstance(f, (str, os.PathLike)) and Path(f).resolve().is_relative_to(root):
            with old_open(f, "rb") as file:
                note(op, f, 0, file.read())

    def saved(obj, f, *a, **kw):
        ans = save(obj, f, *a, **kw)
        snapshot("write", f)
        return ans

    def loaded(f, *a, **kw):
        if a:
            a = (device(a[0]), *a[1:])
        else:
            kw["map_location"] = device(kw.get("map_location", "cpu"))
        ans = load(f, *a, **kw)
        snapshot("read", f)
        return ans

    torch.save, torch.load = saved, loaded


def patch_distributed():
    import torch.distributed as dist

    original = dist.init_process_group

    def start(backend=None, *a, **kw):
        if str(backend).lower() == "nccl":
            backend = "gloo"
        if "SR_STORE" in os.environ:
            kw.update(
                store=dist.FileStore(
                    os.environ["SR_STORE"], int(os.environ["WORLD_SIZE"])
                ),
                world_size=int(os.environ["WORLD_SIZE"]),
                rank=int(os.environ["RANK"]),
            )
        return original(backend, *a, **kw)

    dist.init_process_group = start
    base = torch.nn.parallel.DistributedDataParallel

    class DDP(base):
        def __init__(self, module, device_ids=None, output_device=None, *a, **kw):
            super().__init__(module, None, None, *a, **kw)

    torch.nn.parallel.DistributedDataParallel = DDP
    torch.cuda.set_device = lambda *a, **kw: None
    torch.cuda.synchronize = lambda *a, **kw: None
    torch.nn.Module.cuda = lambda self, *a, **kw: self.cpu()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("output", type=Path)
    p.add_argument("script", type=Path)
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if torch.version.cuda is not None:
        raise RuntimeError("CPU-only torch required")
    torch.set_num_threads(1)
    torch.manual_seed(41)
    rank = int(os.environ.get("RANK", "0"))
    record = Timeline(rank)
    script = a.script.resolve()
    src = hashlib.sha256(script.read_bytes()).hexdigest()
    sys.argv = [str(script), *a.args]
    sys.path.insert(0, str(script.parent))
    patch_distributed()
    instruments(record, a.root.resolve(), a.output.resolve().parent / "payloads")
    with Route(), record:
        runpy.run_path(str(script), run_name="__main__")
    if not record.events:
        raise ValueError("No tensor calls")
    if hashlib.sha256(script.read_bytes()).hexdigest() != src:
        raise RuntimeError("Source changed")
    dump(
        a.output,
        dict(
            traceEvents=record.events,
            io=record.access,
            rank=rank,
            calls=record.calls,
            counts=record.counts,
            script_sha256=src,
            torch=torch.__version__,
            cuda=torch.version.cuda,
        ),
    )
    print("ScaleReplay", record.counts, "captured I/O", len(record.access))


if __name__ == "__main__":
    main()
