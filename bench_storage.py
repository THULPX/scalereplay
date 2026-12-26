"""Compare identical, recorded byte ranges with local file and loopback S3 replay."""

import json
import math
import statistics as st
import sys
import uuid
from pathlib import Path

from scalereplay.plan import dump
from scalereplay.storage import Store, digest, recipe, server


def q(v, p):
    return sorted(v)[math.ceil(len(v) * p) - 1]


def benchmark(root):
    src = root / "source/train/bridge"
    dest = root / "storage"
    dest.mkdir(parents=True, exist_ok=True)
    cfg = recipe(src / "rank0.json", src / "work")
    cfg.update(output=str(dest / "disk"))
    assert len(cfg["records"]) == 130
    rows = []
    exp = {}
    cases = {
        "file": {},
        "fresh": {"reopen": True},
        "pool": {},
        "lag": {"delay_ms": 2},
        "retry": {"faults": [4, 32, 80, 109]},
    }
    base = dest / uuid.uuid4().hex[:8]
    with server(base) as url:
        bootstrap = Store(dict(cfg, endpoint=url))
        bootstrap.seed()
        for i in range(5):
            order = list(cases)
            for key in order[i:] + order[:i]:
                params = dict(cfg, **cases[key])
                if key != "file":
                    params["endpoint"] = url
                client = Store(params)
                tag = f"{key}{i}"
                if key != "file":
                    client.send(
                        "input/data/mini/train.bin", None, cfg["records"][0], "warm"
                    )
                res = client.replay(tag, clock=False)
                log = res["log"]
                assert len(log) == len(cfg["records"])
                for x, r in zip(log, cfg["records"]):
                    assert (
                        all(x[k] == v for k, v in r.items())
                        and x["observed"] == r["sha256"]
                    )
                    if key != "file":
                        exp[x["rid"]] = x
                req = next(x for x in reversed(log) if x["op"] == "write")
                if key != "file":
                    restored, _ = client.send(req["target"], None, req, "verify-" + tag)
                else:
                    restored = (Path(cfg["output"]) / req["target"]).read_bytes()
                assert digest(restored) == req["sha256"]
                client.close()
                dump(base / (tag + ".json"), res)
                reads = [x["ns"] / 1e6 for x in log if x["op"] == "read"]
                row = dict(
                    tag=tag,
                    method=key,
                    rep=i,
                    ms=res["wall_ns"] / 1e6,
                    read_med=st.median(reads),
                    read_p95=q(reads, 0.95),
                    retries=sum(x["retries"] for x in log),
                    restored=True,
                )
                rows.append(row)
                print(tag, row["ms"], flush=True)
        # A failed request without retries must be surfaced, not silently treated as success.
        bad = Store(dict(cfg, endpoint=url, faults=[0], retries=0))
        try:
            bad.replay("negative")
        except Exception as e:
            if (
                getattr(e, "response", {})
                .get("ResponseMetadata", {})
                .get("HTTPStatusCode")
                != 503
            ):
                raise
            dump(base / "negative.json", dict(status=503, propagated=True))
        else:
            raise AssertionError("503 was swallowed")
        finally:
            bad.close()
        bootstrap.close()
    wire = [json.loads(x) for x in (base / "wire.jsonl").read_text().splitlines()]
    for row in rows:
        if row["method"] == "file":
            continue
        reqs = [x for x in wire if x["id"].startswith(row["tag"] + "-")]
        ok = [x for x in reqs if x["status"] < 300]
        assert [x["id"] for x in ok] == [
            r for r in exp if r.startswith(row["tag"] + "-")
        ]
        assert len(ok) == 130 and len(reqs) == 130 + row["retries"]
        row["connections"] = len(set(x["port"] for x in reqs))
        for x in ok:
            r = exp[x["id"]]
            assert (
                x["path"] == "/replay-data/" + r["target"] and x["bytes"] == r["size"]
            )
            if r["op"] == "read":
                assert (
                    x["method"] == "GET"
                    and x["status"] == 206
                    and x["range"]
                    == f"bytes={r['offset']}-{r['offset'] + r['size'] - 1}"
                )
            else:
                assert x["method"] == "PUT" and x["status"] == 200
    summary = {}
    for k in cases:
        group = [x for x in rows if x["method"] == k]
        summary[k] = {
            a: st.median(x[a] for x in group)
            for a in ("ms", "read_med", "read_p95", "retries", "connections")
            if a in group[0]
        }
    dump(
        dest / "report.json",
        dict(
            base=base.name,
            rows=rows,
            summary=summary,
            verified=len(exp),
            read_bytes=sum(r["size"] for r in cfg["records"] if r["op"] == "read"),
            write_bytes=sum(r["size"] for r in cfg["records"] if r["op"] == "write"),
        ),
    )
    print(summary)


if __name__ == "__main__":
    benchmark(Path(sys.argv[1] if len(sys.argv) > 1 else "results/v2"))
