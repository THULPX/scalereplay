import json
import tempfile
import unittest
from pathlib import Path

from scalereplay.plan import compile_trace, dump, learn
from scalereplay.runtime import build_schedule, launch, read_slice, storage_op


class ReplayTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.src = self.root / "trace.json"
        dump(
            self.src,
            dict(
                traceEvents=[
                    dict(pid=7, tid=1, ph="X", name="gemm", ts=20, dur=4000),
                    dict(pid=7, tid=2, ph="X", name="comm", ts=1020, dur=2500),
                ]
            ),
        )

    def test_overlap(self):
        plan = compile_trace(self.src, 40, 1.5)
        self.assertEqual(plan["duration_ns"], 6000000)
        ranks, lanes, ticks = build_schedule(plan, 1, 2)
        self.assertEqual(len(ranks), 20)
        self.assertEqual(ticks, [0, 1500000, 5250000, 6000000])

    def test_empty(self):
        with self.assertRaises(ValueError):
            compile_trace(self.src, category=["nonexistent"])

    def test_robust_update(self):
        db = self.root / "db"
        self.assertEqual(learn(db, "A", 2, [3, 100, 3]), 1.5)
        self.assertEqual(learn(db, "A", 2, [4] * 31), 2.0)
        self.assertEqual(learn(db, "B", 10, [20]), 1.0)

    def test_bad_read(self):
        with self.assertRaises(EOFError):
            read_slice(self.src, 0, 5000)
        with self.assertRaises(ValueError):
            read_slice(self.src, -1, 3)
        with self.assertRaises(ValueError):
            storage_op(
                (
                    "input",
                    0,
                    dict(root=self.root, paths=["../escape"], size=1),
                    self.root,
                )
            )
        with self.assertRaises(IOError):
            storage_op(
                (
                    "input",
                    0,
                    dict(
                        root=self.root,
                        requests={"0": [dict(path="trace.json", size=3, sha256="bad")]},
                    ),
                    self.root,
                )
            )

    def test_multi_process(self):
        cfg = dict(
            root=str(self.root),
            prefetch={"0": [dict(at_ns=1000000, path="trace.json", size=4, offset=2)]},
            checkpoint_bytes=187,
        )
        file = self.root / "plan"
        dump(file, compile_trace(self.src, 21, storage=cfg))
        run = launch(file, self.root)
        a, b = run["worker_stats"]
        self.assertEqual(a["bytes"]["read"], 4)
        self.assertEqual(b["bytes"]["restore"], 1870)
        self.assertNotEqual(a["pid"], b["pid"])
        self.assertEqual(sorted(a["ranks"] + b["ranks"]), list(range(21)))
        log = json.loads((self.root / run["id"] / "io-0.json").read_bytes())
        self.assertGreaterEqual(log[0]["start_ns"], log[0]["request_ns"])
