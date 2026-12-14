"""Private stdin worker. The hosting Site must authenticate the owner first."""

import inspect
import json
import resource
import signal
import sys
from types import UnionType
from typing import Any, get_args, get_origin, get_type_hints
from handlers import TOOLS


def accepts(value, t):
    origin = get_origin(t)
    params = get_args(t)
    if t is Any:
        return True
    if origin is UnionType:
        return any(accepts(value, k) for k in params)
    if origin is list:
        return isinstance(value, list) and all(accepts(v, params[0]) for v in value)
    if origin is dict:
        return isinstance(value, dict) and all(
            accepts(k, params[0]) and accepts(v, params[1]) for k, v in value.items()
        )
    return type(value) is t or (type(value) is int and t is float)


def main():
    signal.alarm(25)
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
    raw = sys.stdin.buffer.read(131073)
    if len(raw) > 131072:
        raise ValueError("Request too large")
    body = json.loads(raw)
    fn = TOOLS[body["name"]]
    args = body["arguments"]
    inspect.signature(fn).bind(**args)
    types = get_type_hints(fn)
    if not all(accepts(v, types[k]) for k, v in args.items()):
        raise ValueError("Invalid argument type")
    if args.get("max_variants", 4) > 4 or args.get("max_evaluations", 16) > 16:
        raise ValueError("Narrow the candidates")
    data = fn(**args)
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    if len(payload) > 2_000_000:
        raise ValueError("Narrow the result")
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError):
        sys.exit(2)
    except Exception:
        sys.exit("Tool unavailable. Check input, support and runtime.")
