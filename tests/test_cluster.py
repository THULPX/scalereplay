"""Exercise the same independent commands used on separate hosts, via loopback."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class RemoteLaunch(unittest.TestCase):
    def test_independent_workers(self):
        with tempfile.TemporaryDirectory() as root:
            plan = Path(root) / "small.plan"
            plan.write_text(
                json.dumps(
                    dict(
                        version=1,
                        ranks=["7"],
                        copies=40,
                        lanes={"7": [[0, 5000000, "mm", 0]]},
                        duration_ns=5000000,
                        storage={},
                    )
                )
            )
            args = [
                sys.executable,
                "-u",
                "-m",
                "scalereplay.runtime",
                str(plan),
                "--out",
                root,
            ]
            with subprocess.Popen(
                args + ["--remote", "--port", "0"], stdout=subprocess.PIPE, text=True
            ) as leader:
                children = []
                try:
                    line = leader.stdout.readline().strip()
                    port = line.rsplit(",", 1)[1].strip(" )")
                    for i in [1, 0]:
                        children.append(
                            subprocess.Popen(
                                args + ["--worker", str(i), "--port", port]
                            )
                        )
                    stdout, _ = leader.communicate(timeout=20)
                    self.assertEqual(leader.returncode, 0)
                    self.assertEqual([c.wait(timeout=5) for c in children], [0, 0])
                    stats = json.loads(stdout)["worker_stats"]
                    self.assertEqual(
                        [s["ranks"] for s in stats],
                        [list(range(i, 40, 2)) for i in (0, 1)],
                    )
                finally:
                    for c in [leader, *children]:
                        if c.poll() is None:
                            c.kill()
                            c.wait()
