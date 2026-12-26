"""Replay captured logical reads and writes, preserving byte ranges and read-after-write dependencies."""

import hashlib
import json
import os
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns as now

from .runtime import read_slice


def checked(root, key):
    root = Path(root).resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Outside input root")
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def recipe(trace, base):
    cap = json.loads(Path(trace).read_bytes())
    return dict(
        root=str(base), payloads=str(Path(trace).parent / "payloads"), records=cap["io"]
    )


class Store:
    """Persistent client. Request tags are thread-local even when workers share a pool."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.client = None
        self.context = threading.local()
        self.endpoint = cfg.get("endpoint")
        self.bucket = cfg.get("bucket", "replay-data")
        self.prefix = cfg.get("prefix", "input")
        if self.endpoint:
            import botocore.session

            self.session = botocore.session.get_session()
            self.connect()

    def connect(self):
        from urllib.parse import urlparse

        from botocore.config import Config

        local = urlparse(self.endpoint).hostname == "127.0.0.1"
        creds = (
            dict(aws_access_key_id="S3RVER", aws_secret_access_key="S3RVER")
            if local
            else {}
        )
        self.client = self.session.create_client(
            "s3",
            region_name=self.cfg.get("region", "us-east-1"),
            endpoint_url=self.endpoint,
            config=Config(
                retries={"max_attempts": 0},
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                max_pool_connections=self.cfg.get("pool_size", 10),
                connect_timeout=5,
                read_timeout=20,
                proxies={} if local else None,
            ),
            **creds,
        )

        def headers(params, **kw):
            if local:
                params["headers"].update(self.context.tags)

        self.client.meta.events.register("before-call.s3", headers)

    def close(self):
        if self.client:
            self.client.close()

    def send(self, key, data, req, rid, fail=False):
        if self.cfg.get("reopen"):
            self.close()
            self.connect()
        self.context.tags = {
            "x-replay-id": rid,
            "x-delay-ms": str(self.cfg.get("delay_ms", 0)),
            "x-test-retry": "once" if fail else "off",
        }
        if data is not None:
            reply = self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
            if (
                self.endpoint.startswith("http://127.0.0.1:")
                and reply["ETag"].strip(chr(34))
                != hashlib.md5(data, usedforsecurity=False).hexdigest()
            ):
                raise IOError("Object payload mismatch")
            return data, 200
        a = req["offset"]
        b = a + req["size"] - 1
        obj = self.client.get_object(
            Bucket=self.bucket, Key=key, Range=f"bytes={a}-{b}"
        )
        try:
            status = obj["ResponseMetadata"]["HTTPStatusCode"]
            if status != 206 or not obj["ContentRange"].startswith(f"bytes {a}-{b}/"):
                raise IOError("Range ignored")
            return obj["Body"].read(), status
        finally:
            obj["Body"].close()

    def operation(self, req, writes, run, rank):
        cfg = self.cfg
        key = req["path"]
        if (
            not key
            or "\\" in key
            or ":" in key
            or any(c in ("", ".", "..") for c in key.split("/"))
        ):
            raise ValueError("Invalid relative key")
        if cfg.get("resolve_each"):
            checked(cfg["root"], key)
        op = req["op"]
        if op not in ("read", "write") or req["offset"] < 0 or req["size"] < 1:
            raise ValueError("Invalid I/O record")
        rid = f"{run}-{rank}-{req['seq']}"
        start = now()
        retry = 0
        data = None
        if op == "write":
            if req["offset"] != 0:
                raise ValueError("Only whole checkpoint PUT is supported")
            data = checked(cfg["payloads"], req["sha256"]).read_bytes()
            if digest(data) != req["sha256"]:
                raise IOError("Bad source checkpoint")
            writes[key] = f"runs/{run}/{rank}/{key}"
        target = writes.get(key, self.prefix + "/" + key)
        if self.endpoint:
            from botocore.exceptions import ClientError

            while True:
                try:
                    buf, status = self.send(
                        target, data, req, rid, req["seq"] in cfg.get("faults", [])
                    )
                    break
                except ClientError as exc:
                    if exc.response["ResponseMetadata"]["HTTPStatusCode"] not in (
                        429,
                        500,
                        502,
                        503,
                        504,
                    ) or retry >= cfg.get("retries", 2):
                        raise
                    time.sleep(0.002 * 2**retry)
                    retry += 1
        elif data is not None:
            p = checked(cfg["output"], target)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + "." + uuid.uuid4().hex + ".part")
            with tmp.open("xb") as f:
                if f.write(data) != len(data):
                    raise IOError("Short write")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
            buf = p.read_bytes()
            status = 0
        else:
            p = (
                checked(cfg["output"], target)
                if key in writes
                else checked(cfg["root"], key)
            )
            buf = read_slice(p, req["offset"], req["size"])
            status = 0
        h = digest(buf)
        if h != req["sha256"] or len(buf) != req["size"]:
            raise IOError("Captured checksum or length differs")
        return dict(
            **req,
            rid=rid,
            target=target,
            status=status,
            retries=retry,
            observed=h,
            ns=now() - start,
        )

    def seed(self):
        writes = set()
        for req in self.cfg["records"]:
            k = req["path"]
            if req["op"] == "write":
                writes.add(k)
            if k not in writes:
                self.send(
                    self.prefix + "/" + k,
                    checked(self.cfg["root"], k).read_bytes(),
                    None,
                    "seed-" + k,
                )
                writes.add(k)

    def replay(self, run, rank=0, duration=0, clock=True, epoch=None):
        start = epoch or now()
        origin = start
        blocked = 0
        log = []
        writes = {}
        for r in self.cfg["records"]:
            deadline = start + r["at_ns"] + blocked
            wait = deadline - now()
            if clock and wait > 0:
                time.sleep(wait / 1e9)
            before = now()
            item = self.operation(r, writes, run, rank)
            after = now()
            blocked += after - before
            item.update(
                begin_ns=before - origin,
                end_ns=after - origin,
                deadline_ns=deadline - origin,
            )
            log.append(item)
        rest = start + duration + blocked - now()
        if clock and rest > 0:
            time.sleep(rest / 1e9)
        return dict(log=log, wall_ns=now() - start, blocked_ns=blocked, writes=writes)


@contextmanager
def server(folder):
    p = Path(folder).resolve()
    p.mkdir(exist_ok=True, parents=True)
    cmd = ["node", str(Path(__file__).resolve().parents[1] / "tools/v2/s3.cjs"), str(p)]
    s = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        port = int(s.stdout.readline())
        yield f"http://127.0.0.1:{port}"
    finally:
        if s.poll() is None:
            try:
                s.communicate("stop\n", timeout=12)
            except subprocess.TimeoutExpired:
                s.kill()
                s.wait()


def prepare(cfg, ranks, out, pool):
    local = threading.local()
    stores = []
    n = min(len(ranks), cfg.get("threads", 4))
    gate = threading.Barrier(n, timeout=90)
    shared = None
    if cfg.get("share_client") and cfg.get("endpoint"):
        if cfg.get("reopen"):
            raise ValueError("Cannot reopen a shared client")
        shared = Store(dict(cfg, output=str(out / "published"), pool_size=n))
        stores.append(shared)

    def init(_):
        try:
            if shared is None:
                local.store = Store(dict(cfg, output=str(out / "published")))
                stores.append(local.store)
            else:
                local.store = shared
            gate.wait()
        except BaseException:
            gate.abort()
            raise

    list(pool.map(init, range(n)))
    return local, stores


def coupled(cfg, ranks, lanes, plan, run, out, index, pool, prepared=None):
    """Keep a private clock per rank. A blocking read stalls only its consumer."""
    local, stores = prepared or (threading.local(), [])

    def lane(job):
        rank, events = job
        if not hasattr(local, "store"):
            local.store = Store(dict(cfg, output=str(out / "published")))
            stores.append(local.store)
        store = local.store
        recs = cfg["lanes"][str(plan["ranks"][rank % len(plan["ranks"])])]
        ticks = sorted({v for e in events for v in e[:2]} | {plan["duration_ns"]})
        todo = {}
        for r in recs:
            todo.setdefault(round(r["at_ns"] * plan["factor"]), []).append(r)
        writes = {}
        stamps = {}
        blocked = 0
        audit = []
        for t in sorted(set(ticks) | set(todo)):
            target = t + blocked
            left = origin + target - now()
            if left > 0:
                time.sleep(left / 1e9)
            stamps[t] = (now() - origin, target)
            for r in todo.get(t, []):
                before = now()
                item = store.operation(r, writes, run, rank)
                after = now()
                item.update(
                    rank=rank,
                    begin_ns=before - origin,
                    end_ns=after - origin,
                    deadline_ns=t + blocked,
                )
                audit.append(item)
                blocked += after - before
        end = now() - origin
        errors = [abs(stamps[t][0] - stamps[t][1]) for e in events for t in e[:2]]
        return rank, audit, stamps, errors, end, blocked

    origin = now()
    try:
        answers = list(pool.map(lane, zip(ranks, lanes)))
    finally:
        for s in stores:
            s.close()
    elapsed = now() - origin
    return answers, elapsed


def persist_coupled(result, out, index):
    import csv
    import gzip
    import math

    from .plan import dump

    answers, elapsed = result
    audit = [e for a in answers for e in a[1]]
    dump(out / f"io-{index}.json", audit)
    with gzip.open(out / f"lanes-{index}.csv.gz", "wt", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["rank", "model_ns", "replay_ns", "adjusted_target_ns"])
        for r, _, stamps, *_ in answers:
            writer.writerows(
                (r, t, actual, target) for t, (actual, target) in stamps.items()
            )
    errors = sorted(e for a in answers for e in a[3])
    return dict(
        index=index,
        pid=os.getpid(),
        ranks=[a[0] for a in answers],
        events=len(errors) // 2,
        end_ms=elapsed / 1e6,
        p95_ms=errors[math.ceil(0.95 * len(errors)) - 1] / 1e6,
        blocked_ms=[a[5] / 1e6 for a in answers],
        bytes={
            op: sum(e["size"] for e in audit if e["op"] == op)
            for op in ("read", "write")
        },
    )
