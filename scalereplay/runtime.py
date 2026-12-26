"""CPU-only distributed wall-clock replay. TCP is used for control and barriers only."""

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter_ns as now

from .plan import dump


def read_slice(path, offset, size):
    if size <= 0 or offset < 0:
        raise ValueError("Invalid range")
    with path.open("rb", buffering=0) as f:
        f.seek(offset)
        data = f.read(size)
    if len(data) != size:
        raise EOFError(f"Short read {path}, expected {size}, got {len(data)}")
    return data


def storage_op(job):
    stage, rank, cfg, base = job
    start = now()
    if stage == "input":
        target = Path(cfg["root"]).resolve()
        specs = cfg.get("requests", {}).get(str(rank))
        if specs is None:
            if "paths" not in cfg:
                return []
            paths = cfg["paths"]
            specs = [
                dict(
                    path=paths[rank % len(paths)],
                    offset=cfg.get("offset", 0),
                    size=cfg["size"],
                )
            ]
        logs = []
        for req in specs:
            path = (target / req["path"]).resolve()
            if not path.is_relative_to(target):
                raise ValueError("Invalid input path")
            start = now()
            data = read_slice(path, req.get("offset", 0), req["size"])
            digest = hashlib.sha256(data).hexdigest()
            if req.get("sha256", digest) != digest:
                raise IOError("Input checksum mismatch")
            logs.append(
                dict(
                    rank=rank,
                    op="read",
                    path=req["path"],
                    offset=req.get("offset", 0),
                    size=len(data),
                    sha256=digest,
                    ns=now() - start,
                )
            )
        return logs
    n = cfg["checkpoint_bytes"]
    dst = base / f"rank-{rank}.bin"
    temp = dst.with_suffix(".part")
    block = hashlib.shake_256(str(rank).encode()).digest(min(65536, n))
    digest = hashlib.sha256()
    with temp.open("xb") as f:
        for i in range(0, n, len(block)):
            data = block[: n - i]
            if f.write(data) != len(data):
                raise IOError("Short write")
            digest.update(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, dst)
    written = now()
    verify = hashlib.sha256()
    with dst.open("rb") as f:
        for buf in iter(lambda: f.read(65536), b""):
            verify.update(buf)
    if verify.digest() != digest.digest() or dst.stat().st_size != n:
        raise IOError("Bad checkpoint")
    end = now()
    return [
        dict(
            rank=rank,
            op=op,
            path=dst.name,
            offset=0,
            size=n,
            sha256=digest.hexdigest(),
            ns=t,
        )
        for op, t in [("publish", written - start), ("restore", end - written)]
    ]


def send(s, msg):
    s.sendall((json.dumps(msg) + "\n").encode())


def recv(f):
    line = f.readline(1048576)
    if not line:
        raise ConnectionError("Peer disconnected")
    return json.loads(line)


def build_schedule(plan, worker, workers):
    ranks = range(worker, len(plan["ranks"]) * plan["copies"], workers)
    lanes = [plan["lanes"][plan["ranks"][r % len(plan["ranks"])]] for r in ranks]
    ticks = sorted(
        {v for lane in lanes for e in lane for v in e[:2]} | {plan["duration_ns"]}
    )
    return ranks, lanes, ticks


def replay(ticks, mode, callbacks=None):
    # One queue per process. Equal timestamps coalesce, overlapping streams keep both endpoints.
    stamps = []
    prev = 0
    origin = now()
    for target in ticks:
        pause = target - prev if mode == "relative" else target - (now() - origin)
        if pause > 0:
            time.sleep(pause / 1e9)
        stamps.append(now() - origin)
        if callbacks and target in callbacks:
            for submit in callbacks[target]:
                submit(origin)
        prev = target
    return stamps


def issue_read(req, rank, cfg, origin):
    begin = now() - origin
    io = dict(root=cfg["root"], requests={str(rank): [req]})
    entry = storage_op(("input", rank, io, None))[0]
    entry.update(request_ns=req["at_ns"], start_ns=begin, finish_ns=now() - origin)
    return entry


def stream_reads(cfg, ranks, pool, ticks, mode, audit):
    """Open-loop prefetch. Drain before the end barrier even when reads run late."""
    callbacks = {}
    pending = []
    for rank in ranks:
        for req in cfg.get("prefetch", {}).get(str(rank), []):
            when = req["at_ns"]
            if not 0 <= when <= ticks[-1]:
                raise ValueError("Read outside replay window")

            def enqueue(origin, req=req, rank=rank):
                pending.append(pool.submit(issue_read, req, rank, cfg, origin))

            callbacks.setdefault(when, []).append(enqueue)
    timeline = sorted(set(ticks) | callbacks.keys())
    actual = dict(zip(timeline, replay(timeline, mode, callbacks)))
    audit.extend(x.result() for x in pending)
    return [actual[t] for t in ticks]


def worker(plan_path, addr, index, out):
    data = Path(plan_path).read_bytes()
    plan = json.loads(data)
    key = hashlib.sha256(data).hexdigest()
    with socket.create_connection(addr, timeout=180) as sock, sock.makefile("rb") as f:
        sock.settimeout(180 + plan["duration_ns"] / 1e9)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        send(sock, [index, key])
        setup = recv(f)
        if len(setup["id"]) != 12 or any(
            v not in "0123456789abcdef" for v in setup["id"]
        ):
            raise ValueError("Invalid run identifier")
        ranks, lanes, ticks = build_schedule(plan, index, setup["workers"])
        cfg = plan["storage"]
        out = Path(out) / setup["id"]
        out.mkdir(exist_ok=True, parents=True)
        base = (
            Path(cfg.get("checkpoint_root", out)) / setup["id"]
            if "checkpoint_root" in cfg
            else out / "checkpoint"
        )
        if cfg.get("checkpoint_bytes"):
            base.mkdir(parents=True, exist_ok=True)
        audit = []
        linked = "lanes" in cfg
        if linked:
            from .storage import coupled, persist_coupled, prepare
        if cfg.get("resources"):
            import psutil

            me = psutil.Process()
        cpu0 = time.process_time()
        with ThreadPoolExecutor(max_workers=cfg.get("threads", 4)) as pool:
            prepared = (
                prepare(cfg, ranks, out, pool)
                if linked and cfg.get("prepare")
                else None
            )
            send(sock, "ready")
            for phase in ("input", "clock", "checkpoint"):
                if recv(f) != phase:
                    raise RuntimeError("Order mismatch")
                if phase == "clock":
                    if linked:
                        result = coupled(
                            cfg,
                            ranks,
                            lanes,
                            plan,
                            setup["id"],
                            out,
                            index,
                            pool,
                            prepared,
                        )
                        send(sock, result[1])
                        continue
                    stamps = (
                        stream_reads(cfg, ranks, pool, ticks, setup["mode"], audit)
                        if cfg.get("prefetch")
                        else replay(ticks, setup["mode"])
                    )
                    send(sock, stamps[-1])
                else:
                    if (phase == "input" and ("paths" in cfg or "requests" in cfg)) or (
                        phase == "checkpoint" and cfg.get("checkpoint_bytes")
                    ):
                        for records in pool.map(
                            storage_op, [(phase, r, cfg, base) for r in ranks]
                        ):
                            audit.extend(records)
                    send(sock, "ok")
        cpu_ms = (time.process_time() - cpu0) * 1000
        usage = {}
        if cfg.get("resources"):
            mem = me.memory_full_info()
            usage = dict(
                uss=mem.uss, rss=mem.rss, threads=me.num_threads(), cpu_ms=cpu_ms
            )
        if linked:
            send(sock, dict(**persist_coupled(result, out, index), resources=usage))
            return
        mapped = dict(zip(ticks, stamps))
        errors = sorted(
            abs(mapped[t] - t) for lane in lanes for e in lane for t in e[:2]
        )
        dump(out / f"io-{index}.json", audit)
        with gzip.open(out / f"clock-{index}.csv.gz", "wt", newline="") as g:
            writer = csv.writer(g)
            writer.writerow(["target_ns", "replay_ns"])
            writer.writerows(zip(ticks, stamps))
        send(
            sock,
            dict(
                index=index,
                ranks=list(ranks),
                pid=os.getpid(),
                resources=usage,
                events=len(errors) // 2,
                ticks=len(ticks),
                p95_ms=errors[math.ceil(len(errors) * 0.95) - 1] / 1e6,
                mae_ms=sum(errors) / len(errors) / 1e6,
                end_ms=stamps[-1] / 1e6,
                bytes={
                    op: sum(e["size"] for e in audit if e["op"] == op)
                    for op in ("read", "publish", "restore")
                },
            ),
        )


def launch(
    plan_path,
    out="results/run",
    mode="deadline",
    fold=20,
    listen="127.0.0.1",
    port=0,
    remote=False,
):
    data = Path(plan_path).read_bytes()
    plan = json.loads(data)
    if plan["version"] != 1 or fold < 1 or mode not in ("deadline", "relative"):
        raise ValueError("Bad parameters")
    count = len(plan["ranks"]) * plan["copies"]
    if "lanes" in plan["storage"] and mode != "deadline":
        raise ValueError("Captured I/O requires deadline mode")
    n = math.ceil(count / fold)
    runid = uuid.uuid4().hex[:12]
    procs = []
    peers = {}
    server = socket.socket()
    try:
        server.settimeout(180)
        server.bind((listen, port))
        server.listen(n)
        if remote:
            print("Workers required", n, "at", server.getsockname(), flush=True)
        else:
            for i in range(n):
                procs.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "scalereplay.runtime",
                            str(plan_path),
                            "--worker",
                            str(i),
                            "--port",
                            str(server.getsockname()[1]),
                            "--host",
                            listen,
                            "--out",
                            str(out),
                        ]
                    )
                )
        for _ in range(n):
            c, _ = server.accept()
            c.settimeout(180 + plan["duration_ns"] / 1e9)
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            f = c.makefile("rb")
            i, h = recv(f)
            if h != hashlib.sha256(data).hexdigest() or i in peers or i not in range(n):
                c.close()
                raise ValueError("Worker plan or index mismatch")
            peers[i] = (c, f)
            send(c, dict(workers=n, id=runid, mode=mode))
        for c, f in peers.values():
            if recv(f) != "ready":
                raise RuntimeError("Worker not ready")
        timing = {}
        for phase in ("input", "clock", "checkpoint"):
            start = now()
            for c, f in peers.values():
                send(c, phase)
            for c, f in peers.values():
                recv(f)
            timing[phase] = (now() - start) / 1e6
        stats = [recv(peers[i][1]) for i in range(n)]
        for p in procs:
            if p.wait(timeout=30):
                raise RuntimeError("Worker failed")
        result = dict(
            id=runid,
            mode=mode,
            plan_hash=hashlib.sha256(data).hexdigest(),
            logical=count,
            workers=n,
            target_ms=plan["duration_ns"] / 1e6,
            phase_ms=timing,
            wall_ms=sum(timing.values()),
            worker_stats=stats,
        )
        dump(Path(out) / runid / "run.json", result)
        return result
    finally:
        for c, f in peers.values():
            f.close()
            c.close()
        server.close()
        for p in procs:
            if p.poll() is None:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("plan")
    parser.add_argument("--out", default="results/run")
    parser.add_argument("--mode", choices=["relative", "deadline"], default="deadline")
    parser.add_argument("--fold", type=int, default=20)
    parser.add_argument("--remote", action="store_true")
    parser.add_argument("--worker", type=int)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    a = parser.parse_args()
    if a.worker is not None:
        worker(a.plan, (a.host, a.port), a.worker, a.out)
    else:
        print(
            json.dumps(
                launch(a.plan, a.out, a.mode, a.fold, a.host, a.port, a.remote),
                indent=2,
            )
        )
