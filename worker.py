"""Run each tool in a disposable process forked from a clean, preloaded runtime."""

import asyncio
import json
import logging
import multiprocessing as mp
import os
import resource
import time
from contextlib import contextmanager
from functools import lru_cache, wraps
from threading import BoundedSemaphore

CTX = mp.get_context("forkserver")
CTX.set_forkserver_preload(["warmup"])
TOOLS = {}
SLOTS = BoundedSemaphore(int(os.getenv("RO_CONCURRENCY", "2")))
TIMEOUT = float(os.environ.get("RO_TIMEOUT", "30"))
if not 0 < TIMEOUT <= 120:
    raise ValueError("RO_TIMEOUT must be in (0,120]")


@contextmanager
def batch_lookup(name, mode):
    """Reuse only raw CSV lookups inside a single disposable worker, never results."""
    if name not in ("compare_builds", "optimize_equipment"):
        yield
        return
    import engine

    core, _, _ = engine.load_engine(mode)
    original = core.stage17_get_skill_row
    read = lru_cache(maxsize=256)(original)

    def lookup(data_dir, skill_id):
        row = read(data_dir, skill_id)
        # Pinned CSV rows contain scalar values. Preserve native copy semantics.
        return None if row is None else row.copy()

    core.stage17_get_skill_row = lookup
    try:
        yield
    finally:
        core.stage17_get_skill_row = original


def invoke(pipe, name, args, timeout):
    # Per-process ceilings also apply when rootless Docker has no cgroup driver.
    ceiling = 768 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))
    resource.setrlimit(resource.RLIMIT_CPU, (int(timeout) + 1, int(timeout) + 2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    from server import FUNCTIONS

    try:
        with batch_lookup(name, args.get("include_kro", False)):
            data = FUNCTIONS[name](**args)
        if name in (
            "compare_builds",
            "generate_equipment_candidates",
            "optimize_equipment",
            "explain_build_difference",
            "create_character_build",
        ):
            from engine import provenance

            data["source"] = provenance(args.get("include_kro", False))
        payload = json.dumps([True, data], ensure_ascii=False, allow_nan=False).encode()
        if len(payload) > 2_000_000:
            raise ValueError("Result too large. Use fewer candidates or a smaller page.")
    except ValueError as exc:
        payload = json.dumps([False, "INVALID_ARGUMENT: " + str(exc)[:360]]).encode()
    except Exception as exc:
        logging.getLogger("ro").error("tool_failure=%s", type(exc).__name__)
        payload = b'[false,"UNAVAILABLE: Calculation unavailable. Check data and configuration."]'
    pipe.send_bytes(payload)
    pipe.send_bytes(str(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss).encode())
    pipe.close()


def run(name, args, timeout=TIMEOUT):
    if not SLOTS.acquire(timeout=min(1, timeout)):
        raise ValueError("BUSY: Worker capacity reached. Retry after 1 second.")
    try:
        return execute(name, args, timeout)
    finally:
        SLOTS.release()


def execute(name, args, timeout):
    start = time.monotonic()
    with pipe_pair() as (reader, writer):
        proc = CTX.Process(target=invoke, args=(writer, name, args, timeout), daemon=True)
        proc.start()
        writer.close()
        try:
            if not reader.poll(max(0, timeout - (time.monotonic() - start))):
                raise TimeoutError("TIMEOUT: Tool timed out. Narrow the request.")
            ok, value = json.loads(reader.recv_bytes(2_000_000))
            memory = int(reader.recv_bytes(32))
            logging.getLogger("ro").warning(
                "worker_ok=%s duration_ms=%d rss_kib=%d", ok, 1000 * (time.monotonic() - start), memory
            )
            if not ok:
                raise ValueError(value)
            return value
        except (EOFError, OSError) as exc:
            if isinstance(exc, TimeoutError):
                raise
            raise RuntimeError("Worker stopped unexpectedly") from None
        finally:
            proc.join(0.05)
            if proc.is_alive():
                proc.kill()
                proc.join()
            proc.close()


@contextmanager
def pipe_pair():
    reader, writer = CTX.Pipe(duplex=False)
    with reader, writer:
        yield reader, writer


def register(mcp, annotations):
    def decorate(fn):
        TOOLS[fn.__name__] = fn

        @wraps(fn)
        async def isolated(**kwargs):
            return await asyncio.to_thread(run, fn.__name__, kwargs)

        mcp.tool(annotations=annotations)(isolated)
        return fn

    return decorate
