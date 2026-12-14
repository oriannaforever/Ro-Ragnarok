"""Private, stateless MCP transport. One gateway process per replica."""

import asyncio
import json
import logging
import os
import time
from collections import Counter, defaultdict, deque
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import jwt
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

import worker


def secure_origin(value):
    u = urlsplit(value)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.password is not None
        or u.fragment
        or u.query
    ):
        raise ValueError("Expected operator-controlled HTTPS URL")
    return u


class Access:
    """One explicit auth mode. Read the allowlist on every request for revocation."""

    def __init__(self):
        self.path = Path(os.environ["RO_ACCESS_FILE"])
        self.issuer = os.getenv("RO_ISSUER")
        self.origin = os.getenv("RO_ORIGIN", "")
        self.resource = self.origin + "/mcp"
        self.authority = ""
        if self.origin:
            u = secure_origin(self.origin)
            if u.path or u.netloc != u.hostname and u.port is None:
                raise ValueError("RO_ORIGIN must be a bare HTTPS origin")
            self.authority = u.netloc
        if self.issuer:
            secure_origin(self.issuer)
            if not self.origin:
                raise ValueError("Missing RO_ORIGIN")
            self.key = Path(os.environ["RO_PUBLIC_KEY"]).read_bytes()
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

            self.key = serialization.load_pem_public_key(self.key)
            if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
                raise ValueError("Expected an RSA public key of at least 2048 bits")
            self.clients = set(os.environ["RO_CLIENT_IDS"].split(","))
            if "" in self.clients:
                raise ValueError("Specify OAuth client IDs")
        self.users()

    def users(self):
        data = json.loads(self.path.read_text())
        if (
            not isinstance(data, dict)
            or not data
            or any(not k or not isinstance(v, str) or not v for k, v in data.items())
        ):
            raise ValueError("Invalid access map")
        if not self.issuer and any(len(k) != 64 or any(c not in "0123456789abcdef" for c in k) for k in data):
            raise ValueError("Use only SHA-256 token digests as keys")
        return data

    def authorize(self, auth):
        kind, _, token = auth.partition(" ")
        if kind.lower() != "bearer" or not 32 <= len(token) <= 8192 or not token.isascii():
            return None
        try:
            if self.issuer:
                if jwt.get_unverified_header(token).get("typ") != "at+jwt":
                    return None
                claims = jwt.decode(
                    token,
                    self.key,
                    algorithms=["RS256"],
                    issuer=self.issuer,
                    audience=self.resource,
                    options={
                        "require": [
                            "exp",
                            "iat",
                            "sub",
                            "client_id",
                            "scope",
                            "aud",
                            "iss",
                        ],
                        "strict_aud": True,
                    },
                )
                if (
                    claims["client_id"] not in self.clients
                    or "ro:read" not in claims["scope"].split()
                    or claims["exp"] - claims["iat"] > 3600
                ):
                    return None
                key = claims["sub"]
            else:
                key = sha256(token.encode()).hexdigest()
            return self.users().get(key)
        except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError, OSError):
            return None

    def challenge(self):
        if not self.issuer:
            return "Bearer"
        return f'Bearer resource_metadata="{self.origin}/.well-known/oauth-protected-resource/mcp", scope="ro:read"'


def positive_int(name, default, maximum):
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= maximum:
        raise ValueError(f"Invalid {name}")
    return value


def check_json(value, depth=0):
    if depth > 16:
        raise ValueError("Excess nesting")
    if isinstance(value, dict):
        for k, v in value.items():
            if len(k) > 256:
                raise ValueError("Oversize key")
            check_json(v, depth + 1)
    elif isinstance(value, list):
        for v in value:
            check_json(v, depth + 1)
    elif isinstance(value, str) and len(value) > 8192:
        raise ValueError("Oversize string")
    elif isinstance(value, (float, int)) and not -1e30 <= value <= 1e30:
        raise ValueError("Out of range")


class Gateway:
    def __init__(self, app):
        self.app = app
        self.access = Access()
        self.capacity = positive_int("RO_CONCURRENCY", 2, 8)
        self.quota = positive_int("RO_RPM", 60, 10000)
        self.limit = positive_int("RO_REQUEST_BYTES", 131072, 1048576)
        self.active = 0
        self.waiting = 0
        self.slots = asyncio.BoundedSemaphore(self.capacity)
        self.counts = Counter()
        self.recent = defaultdict(deque)
        self.ready = False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        headers = Headers(scope=scope)

        async def respond(code, data=None, extra=None):
            await JSONResponse(
                data or {"status": code},
                status_code=code,
                headers={"Cache-Control": "no-store", **(extra or {})},
            )(scope, receive, send)

        if (
            self.access.authority
            and headers.get("host") != self.access.authority
            and path not in ("/healthz", "/readyz")
        ):
            return await respond(400)
        if path in ("/healthz", "/readyz") and scope["method"] == "GET":
            return await respond(200 if self.ready or path == "/healthz" else 503)
        if (
            self.access.issuer
            and path
            in (
                "/.well-known/oauth-protected-resource/mcp",
                "/.well-known/oauth-protected-resource",
            )
            and scope["method"] == "GET"
        ):
            return await respond(
                200,
                dict(
                    resource=self.access.resource,
                    authorization_servers=[self.access.issuer],
                    scopes_supported=["ro:read"],
                    bearer_methods_supported=["header"],
                ),
            )
        if path != "/mcp":
            return await respond(404)
        if scope["method"] != "POST":
            return await respond(405, extra={"Allow": "POST"})
        if headers.get("origin") and headers["origin"] != self.access.origin:
            return await respond(403)
        if len(headers.getlist("authorization")) != 1 or not (
            user := self.access.authorize(headers["authorization"])
        ):
            self.counts["denied"] += 1
            return await respond(401, extra={"WWW-Authenticate": self.access.challenge()})
        if not self.ready:
            return await respond(503)
        now = time.monotonic()
        hits = self.recent[user]
        while hits and hits[0] <= now - 60:
            hits.popleft()
        if len(hits) >= self.quota or self.waiting >= self.capacity * 2:
            self.counts["limited"] += 1
            return await respond(
                429,
                data={
                    "status": 429,
                    "error": "RATE_LIMIT" if len(hits) >= self.quota else "BUSY",
                },
                extra={
                    "Retry-After": str(max(1, int(hits[0] + 61 - now))) if len(hits) >= self.quota else "1"
                },
            )
        hits.append(now)
        if (
            headers.get("content-length", "0").isdigit()
            and len(headers.get("content-length", "0")) < 16
            and int(headers.get("content-length", "0")) > self.limit
        ):
            return await respond(413)
        if headers.get("content-encoding", "identity") != "identity":
            return await respond(415)
        self.waiting += 1
        try:
            async with asyncio.timeout(2):
                await self.slots.acquire()
        except TimeoutError:
            self.counts["limited"] += 1
            return await respond(429, {"status": 429, "error": "BUSY"}, {"Retry-After": "1"})
        finally:
            self.waiting -= 1
        self.active += 1
        try:
            if self.access.authorize(headers["authorization"]) != user:
                return await respond(401, extra={"WWW-Authenticate": self.access.challenge()})
            body = bytearray()
            try:
                async with asyncio.timeout(8):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        body.extend(message.get("body", b""))
                        if len(body) > self.limit:
                            return await respond(413)
                        if not message.get("more_body"):
                            break
                obj = json.loads(body)
                if not isinstance(obj, dict):
                    raise ValueError("Batch not supported")
                check_json(obj)
            except TimeoutError:
                return await respond(408)
            except (ValueError, RecursionError):
                return await respond(400)

            async def replay():
                nonlocal body
                if body is None:
                    return await receive()
                payload, body = bytes(body), None
                return {"type": "http.request", "body": payload, "more_body": False}

            async def counted(event):
                if event["type"] == "http.response.start":
                    self.counts[event["status"]] += 1
                if event["type"] == "http.response.body":
                    response = event.get("body", b"")
                    if b'"isError":true' in response or b'"error":{"code"' in response:
                        self.counts["errors"] += 1
                await send(event)

            await self.app(scope, replay, counted)
        finally:
            self.slots.release()
            self.active -= 1
            logging.getLogger("ro").warning("active=%d counts=%s", self.active, dict(self.counts))


def serve(mcp):
    import uvicorn

    logging.getLogger("ro").setLevel(logging.WARNING)
    gateway = Gateway(mcp.streamable_http_app())
    result = worker.run("engine_info", {}, timeout=60)
    if not result["revision_matches"] or not result["item_count"]:
        raise RuntimeError("Startup check failed")
    gateway.ready = True
    uvicorn.run(
        gateway,
        host=mcp.settings.host,
        port=mcp.settings.port,
        access_log=False,
        proxy_headers=False,
        log_level="warning",
        timeout_keep_alive=5,
        limit_concurrency=64,
        ssl_certfile=os.getenv("RO_TLS_CERT"),
        ssl_keyfile=os.getenv("RO_TLS_KEY"),
    )
