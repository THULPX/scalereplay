"""Windows adapter for upstream DLIO. Disable optional DFTracer instrumentation only."""

import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path[:0] = [str(ROOT / ".deps"), str(ROOT / "upstream/dlio")]
if os.name == "nt":
    lib = str(ROOT / ".deps/Library/bin")
    os.environ["PATH"] = lib + os.pathsep + os.environ["PATH"]
    handle = os.add_dll_directory(lib)
os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="1", I_MPI_FABRICS="shm")


class Disabled:
    def __init__(self, *a, **kw):
        pass

    def __getattr__(self, name):
        return self

    def __call__(self, *a, **kw):
        return a[0] if a and callable(a[0]) else self

    def iter(self, seq, **kw):
        return iter(seq)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


df = sys.modules["dftracer.python"] = types.ModuleType("dftracer.python")
df.dftracer = df.ai = Disabled()
df.dft_fn = Disabled
df.DFTRACER_ENABLE = False
import torch
from dlio_benchmark.main import DLIOMPI, DLIOBenchmark
from omegaconf import OmegaConf

assert torch.version.cuda is None, "Use CPU-only PyTorch"
mpi = DLIOMPI.get_instance()
mpi.initialize()
ms = int(sys.argv[1])
cfg = OmegaConf.load("upstream/dlio/dlio_benchmark/configs/workload/default.yaml")
cfg.workflow.update(generate_data=True, evaluation=False)
cfg.dataset.update(
    record_length_bytes=262144,
    record_dims=[512, 512],
    num_files_train=160,
    num_files_eval=0,
    data_folder="scratch/dlio",
    num_subfolders_eval=0,
)
cfg.reader.update(read_threads=0)
cfg.train.update(epochs=5, computation_time=ms / 1000)
cfg.output = dict(folder=f"results/dlio{ms}")
if mpi.rank() == 0:
    Path(cfg.output.folder).mkdir(exist_ok=True, parents=True)
    OmegaConf.save(cfg, cfg.output.folder + "/workload.yaml")
b = DLIOBenchmark(cfg)
b.initialize()
b.run()
b.finalize()
mpi.finalize()
