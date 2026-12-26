import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scalereplay.export import export
from scalereplay.plan import compile_trace, dump
from scalereplay.runtime import launch
from scalereplay.storage import Store


class V2Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = dict(
            root=str(self.base), payloads=str(self.base), output=str(self.base / "out")
        )
        self.buf = b"abcxyz"
        self.h = hashlib.sha256(self.buf).hexdigest()
        (self.base / self.h).write_bytes(self.buf)
        self.w = dict(
            op="write",
            path="sub/ckpt",
            offset=0,
            size=6,
            at_ns=50000,
            seq=0,
            sha256=self.h,
        )
        self.read = dict(self.w, op="read", seq=1, at_ns=90000)

    def test_read_after_write(self):
        (self.base / "sub").mkdir()
        (self.base / "sub/ckpt").write_bytes(b"prior")
        s = Store(dict(self.cfg, records=[self.w, self.read]))
        records = s.replay("case")["log"]
        self.assertEqual(records[1]["observed"], self.h)
        self.assertGreaterEqual(records[1]["begin_ns"], records[0]["end_ns"])
        self.assertEqual((self.base / "sub/ckpt").read_bytes(), b"prior")

    def test_path_and_integrity(self):
        s = Store(self.cfg)
        for key in ["../BAD", "/etc", "C:/x", "sub/../x"]:
            with self.assertRaises(ValueError):
                s.operation(dict(self.w, path=key), {}, "case", 0)
        (self.base / self.h).write_bytes(b"corrupt")
        with self.assertRaises(IOError):
            s.operation(self.w, {}, "case", 0)

    def test_nested_trace(self):
        def event(ph, t):
            return dict(ph=ph, ts=t, pid=1, tid=2, name="test")

        file = self.base / "t.json"
        dump(file, [event("B", 1), event("B", 2), event("E", 4), event("E", 7)])
        plan = compile_trace(file)
        self.assertEqual(plan["duration_ns"], 6000)
        self.assertEqual(len(plan["lanes"]["1"]), 2)
        dump(file, [event("E", 2)])
        with self.assertRaises(ValueError):
            compile_trace(file)

    def test_multirank_export(self):
        f = self.base / "plan"
        dump(
            f,
            dict(
                version=1,
                ranks=["0"],
                lanes={"0": [[0, 110000, "f", 0]]},
                copies=3,
                duration_ns=110000,
                factor=1.0,
                storage=dict(self.cfg, lanes={"0": [self.w, self.read]}),
            ),
        )
        result = launch(f, self.base, fold=2)
        out = self.base / "chrome.json"
        export(f, self.base / result["id"], out)
        records = json.loads(out.read_bytes())["traceEvents"]
        self.assertEqual(sum(x.get("cat") == "io" for x in records), 6)
        self.assertEqual(result["workers"], 2)

    def test_same_tick_io_before_next_operator(self):
        file = self.base / "boundary.plan"
        dump(
            file,
            dict(
                version=1,
                ranks=["0"],
                lanes={"0": [[0, 50000, "first", 0], [50000, 110000, "second", 0]]},
                copies=1,
                duration_ns=110000,
                factor=1.0,
                storage=dict(
                    self.cfg, lanes={"0": [self.w, dict(self.read, at_ns=50000)]}
                ),
            ),
        )
        result = launch(file, self.base)
        dst = self.base / "time.json"
        export(file, self.base / result["id"], dst)
        events = {
            e["name"]: e
            for e in json.loads(dst.read_bytes())["traceEvents"]
            if e["ph"] == "X"
        }

        def finish(name):
            return events[name]["ts"] + events[name]["dur"]

        self.assertLessEqual(finish("first"), events["write"]["ts"] + 1e-6)
        self.assertLessEqual(finish("write"), events["read"]["ts"] + 1e-6)
        self.assertAlmostEqual(finish("read"), events["second"]["ts"])
