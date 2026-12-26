"""Compare the same request sequence against a plain, independent botocore client."""

import json
import math
import statistics as st
import sys
import time
import uuid
from pathlib import Path

import botocore.session
from botocore.config import Config

from scalereplay.plan import dump
from scalereplay.storage import Store, digest, recipe, server


def bench(root):
    src = root / "source/train/bridge"
    dest = root / "reference"
    base = dest / uuid.uuid4().hex[:8]
    cfg = recipe(src / "rank0.json", src / "work")
    cfg.update(output=str(base / "file"))
    rows = []
    with server(base) as url:
        s = Store(dict(cfg, endpoint=url))
        s.seed()
        slow = Store(dict(cfg, endpoint=url, resolve_each=True))
        f = Store(cfg)
        sdk = botocore.session.get_session().create_client(
            "s3",
            region_name="us-east-1",
            endpoint_url=url,
            aws_access_key_id="S3RVER",
            aws_secret_access_key="S3RVER",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                proxies={},
                retries={"max_attempts": 0},
            ),
        )
        sdk.head_object(Bucket="replay-data", Key="input/data/mini/train.bin")
        for i in range(8):
            keys = ["direct", "disk", "resolve", "replay"]
            for mode in keys[i % 4 :] + keys[: i % 4]:
                tag = f"{mode}-{i}"
                t0 = time.perf_counter_ns()
                if mode == "direct":
                    logs = []
                    for r in cfg["records"]:
                        t = time.perf_counter_ns()
                        if r["op"] == "read":
                            a = r["offset"]
                            b = a + r["size"] - 1
                            response = sdk.get_object(
                                Bucket="replay-data",
                                Key="input/" + r["path"],
                                Range=f"bytes={a}-{b}",
                            )
                            buf = response["Body"].read()
                            response["Body"].close()
                        else:
                            buf = (src / "payloads" / r["sha256"]).read_bytes()
                            sdk.put_object(
                                Bucket="replay-data",
                                Key=f"runs/{tag}/0/" + r["path"],
                                Body=buf,
                            )
                        assert digest(buf) == r["sha256"]
                        logs.append(
                            dict(
                                op=r["op"], seq=r["seq"], ns=time.perf_counter_ns() - t
                            )
                        )
                else:
                    logs = (
                        s if mode == "replay" else slow if mode == "resolve" else f
                    ).replay(tag, clock=False)["log"]
                wall = (time.perf_counter_ns() - t0) / 1e6
                reads = sorted(x["ns"] / 1e6 for x in logs if x["op"] == "read")
                rows.append(
                    dict(
                        rep=i,
                        mode=mode,
                        wall_ms=wall,
                        p50=st.median(reads),
                        p95=reads[math.ceil(len(reads) * 0.95) - 1],
                    )
                )
                dump(base / (tag + ".json"), logs)
        sdk.close()
        s.close()
        slow.close()
    wire = [json.loads(x) for x in (base / "wire.jsonl").read_text().splitlines()]
    direct = [x for x in wire if not x["id"] and x["method"] != "HEAD"]
    sim = [x for x in wire if x["id"].startswith("replay-")]

    def norm(x):
        return (
            x["method"],
            x["path"].replace("/direct-", "/replay-"),
            x["range"],
            x["status"],
            x["bytes"],
        )

    assert len(direct) == len(sim) == 1040 and list(map(norm, direct)) == list(
        map(norm, sim)
    )
    summary = {
        mode: {
            k: st.median(r[k] for r in rows if r["mode"] == mode)
            for k in ["p50", "p95", "wall_ms"]
        }
        for mode in keys
    }
    dump(
        dest / "report.json",
        dict(base=base.name, rows=rows, summary=summary, matched=len(sim)),
    )
    print(summary)


if __name__ == "__main__":
    bench(Path(sys.argv[1] if len(sys.argv) > 1 else "results/v2"))
