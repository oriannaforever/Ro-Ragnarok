"""Exercise OAuth resource checks, TLS, quota and isolation without a third-party account."""

import asyncio
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from unittest.mock import patch

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from gateway import Access
from live_check import RetryRejectedOnce, call, connect


def identity(tmp):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (tmp / "issuer.pub").write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    (tmp / "access.json").write_text(json.dumps({"user-a": "a", "user-b": "b"}))
    return key


def sign(key, subject="user-a", **changes):
    now = int(time.time())
    claims = {
        "iss": os.environ["RO_ISSUER"],
        "sub": subject,
        "scope": "ro:read",
        "iat": now,
        "exp": now + 300,
        "aud": os.environ["RO_ORIGIN"] + "/mcp",
        "client_id": "client-test",
    }
    return jwt.encode({**claims, **changes}, key, algorithm="RS256", headers={"typ": "at+jwt"})


def settings(tmp, origin):
    return dict(
        RO_ISSUER="https://issuer.invalid",
        RO_CLIENT_IDS="client-test",
        RO_ORIGIN=origin,
        RO_PUBLIC_KEY=str(tmp / "issuer.pub"),
        RO_ACCESS_FILE=str(tmp / "access.json"),
    )


class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_bounded_rate_retry(self):
        for statuses, delay, expected in [
            ([429, 200], "2", 2),
            ([429, 429], "1", 2),
            ([429], "999", 1),
            ([503], "1", 1),
        ]:
            observed = []

            def handle(request, statuses=statuses, delay=delay, observed=observed):
                status = statuses[len(observed)]
                observed.append(request.content)
                return httpx.Response(status, headers={"Retry-After": delay})

            with patch("live_check.asyncio.sleep") as wait:
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(handle), auth=RetryRejectedOnce()
                ) as client:
                    response = await client.post("http://localhost/mcp", content=b"same request")
                self.assertEqual(observed, [b"same request"] * expected)
                self.assertEqual(response.status_code, statuses[-1])
                self.assertEqual(wait.await_count, expected - 1)


class TokenTests(unittest.TestCase):
    def test_allowlist_and_claims(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, settings(Path(d), "https://test.invalid")),
        ):
            key = identity(Path(d))
            access = Access()
            self.assertEqual(access.authorize("Bearer " + sign(key)), "a")
            for change in [
                {"subject": "user-c"},
                {"aud": "untrusted"},
                {"iss": "other"},
                {"scope": "other"},
                {"exp": 1},
                {"client_id": "other"},
                {"exp": int(time.time()) + 3700},
            ]:
                with self.subTest(change=change):
                    self.assertIsNone(access.authorize("Bearer " + sign(key, **change)))
            self.assertIsNone(
                access.authorize(
                    "Bearer " + sign(rsa.generate_private_key(public_exponent=65537, key_size=2048))
                )
            )
            self.assertIsNone(access.authorize("Bearer invalid"))

    def test_fail_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(KeyError):
            Access()


def tls(tmp):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
        .sign(key, hashes.SHA256())
    )
    (tmp / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp / "tls.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )


@contextmanager
def serving(seconds=30):
    with tempfile.TemporaryDirectory() as d, socket.socket() as sock:
        tmp = Path(d)
        key = identity(tmp)
        tls(tmp)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        origin = f"https://127.0.0.1:{port}"
        env = {
            **settings(tmp, origin),
            "PORT": str(port),
            "HOST": "127.0.0.1",
            "RO_TLS_KEY": str(tmp / "tls.pem"),
            "RO_TLS_CERT": str(tmp / "cert.pem"),
            "RO_CA_FILE": str(tmp / "cert.pem"),
            "RO_RPM": "12",
            "RO_TIMEOUT": str(seconds),
            "RO_CONCURRENCY": "2",
            "RO_REQUEST_BYTES": "131072",
        }
        with patch.dict(os.environ, env), (tmp / "log").open("w") as log:
            proc = subprocess.Popen([sys.executable, "server.py"], stdout=log, stderr=log)
            try:
                with httpx.Client(
                    verify=ssl.create_default_context(cafile=env["RO_CA_FILE"]), base_url=origin
                ) as client:
                    for _ in range(300):
                        if proc.poll() is not None:
                            raise RuntimeError("Server exited before readiness")
                        try:
                            if client.get("/readyz").status_code == 200:
                                break
                        except httpx.ConnectError:
                            pass
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("Readiness timeout")
                    yield client, origin, key, tmp
            finally:
                proc.terminate()
                proc.wait(timeout=15)


@unittest.skipUnless(os.getenv("RO_NATIVE_TESTS") == "1", "Private native data required")
class TransportTests(unittest.TestCase):
    def test_tls_and_revocation(self):
        with serving() as (client, origin, key, tmp):
            a, b = sign(key), sign(key, "user-b")
            url = origin + "/mcp"
            headers = {"Authorization": "Bearer " + a}
            self.assertEqual(client.get("/healthz").status_code, 200)
            res = client.post("/mcp")
            self.assertEqual(res.status_code, 401)
            self.assertIn("resource_metadata", res.headers["www-authenticate"])
            self.assertEqual(client.get("/.well-known/oauth-protected-resource/mcp").json()["resource"], url)
            self.assertEqual(
                client.post("/mcp", headers={**headers, "Origin": "https://untrusted.invalid"}).status_code,
                403,
            )
            self.assertEqual(client.post("/mcp", headers=headers, content=b"x" * 131073).status_code, 413)
            self.assertEqual(client.post("/mcp", headers=headers, content=b"[" * 32).status_code, 400)

            async def compute(token, case):
                f = json.loads(Path(".private/native", case + ".json").read_text())
                async with connect(url, token) as session:
                    r = await call(session, "calculate_build", build=f["build"], overrides=f["overrides"])
                    self.assertEqual(r["damage"]["total_damage"], f["reference"]["damage_total_damage"])
                    return r["source"]["upstream_commit"]

            async def concurrent():
                return await asyncio.gather(compute(a, "physical"), compute(b, "magic"))

            self.assertEqual(len(set(asyncio.run(concurrent()))), 1)
            for _ in range(12):
                response = client.post("/mcp", headers=headers, content=b"[]")
            self.assertEqual(response.status_code, 429)
            (tmp / "access.json").write_text(json.dumps({"user-b": "b"}))
            self.assertEqual(client.post("/mcp", headers=headers).status_code, 401)
            asyncio.run(compute(b, "swapped"))
            logs = (tmp / "log").read_text()
            for private in (a, b, "monster_luk", "user-a", "右手"):
                self.assertNotIn(private, logs)
            self.assertIn("active=1", logs)

    def test_deadline(self):
        with serving(0.001) as (client, origin, key, tmp):

            async def timeout():
                async with connect(origin + "/mcp", sign(key)) as session:
                    result = await session.call_tool("engine_info", {})
                    self.assertTrue(result.isError)
                    self.assertIn("timed out", result.content[0].text)
                    self.assertEqual(len((await session.list_tools()).tools), 19)

            asyncio.run(timeout())
            self.assertEqual(client.get("/readyz").status_code, 200)
