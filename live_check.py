"""MCP SDK client for private readiness checks. Never send a token to plaintext remote URLs."""

import asyncio
import os
import ssl
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from parity import compare_snapshots

TOOLS = set(
    """engine_info search_items get_item get_enchants search_skills get_skill search_jobs
search_monsters get_monster prepare_build calculate_build compare_builds compare_engine_snapshots
generate_equipment_candidates optimize_equipment explain_build_difference landgris_status
landgris_native_compute create_character_build""".split()
)


class RetryRejectedOnce(httpx.Auth):
    """Used only by the private test client. Only retry pre-dispatch 429s."""

    requires_request_body = True

    async def async_auth_flow(self, request):
        response = yield request
        if response.status_code != 429:
            return
        retry = response.headers.get("retry-after", "")
        if not retry.isascii() or not retry.isdecimal() or len(retry) > 2 or not 1 <= int(retry) <= 61:
            return
        await response.aread()
        await asyncio.sleep(int(retry))
        yield request


@asynccontextmanager
async def connect(url, token=None, *, retry_rejected=False):
    u = urlsplit(url)
    if (
        (u.scheme != "https" and not (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")))
        or u.username
        or u.password
        or u.query
        or u.fragment
        or u.path != "/mcp"
    ):
        raise ValueError("Supply the trusted HTTPS /mcp endpoint, or use loopback")
    if token is None:
        token = Path(os.environ.get("RO_TOKEN_FILE", ".private/token")).read_text().strip()
    tls = ssl.create_default_context(cafile=os.getenv("RO_CA_FILE"))
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        timeout=65,
        follow_redirects=False,
        verify=tls,
        auth=RetryRejectedOnce() if retry_rejected else None,
    ) as client:
        async with streamable_http_client(url, http_client=client, terminate_on_close=False) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def call(session, name, **params):
    result = await session.call_tool(name, params)
    if result.isError:
        raise RuntimeError(name + " failed: " + result.content[0].text[:320])
    if result.structuredContent is None:
        raise RuntimeError(name + " returned no structured data")
    return result.structuredContent


async def mcp_check(url, fixture):
    async with connect(url) as session:
        listed = await session.list_tools()
        names = {t.name for t in listed.tools}
        if names != TOOLS or not all(
            t.annotations and t.annotations.readOnlyHint and t.annotations.destructiveHint is False
            for t in listed.tools
        ):
            raise RuntimeError("Wrong tool set or unsafe annotations")
        info = await call(session, "engine_info")
        if not info["revision_matches"] or not info["item_count"]:
            raise RuntimeError("Unexpected server runtime")
        if not fixture:
            raise RuntimeError("Missing native reference")
        actual = await call(
            session,
            "calculate_build",
            detailed=True,
            build=fixture["build"],
            overrides=fixture["overrides"],
            include_kro=fixture.get("include_kro", False),
        )
        report = compare_snapshots(
            actual, fixture["reference"], fixture["fields"], fixture.get("tolerance", 0)
        )
        if actual["upstream_commit"] != fixture["source"]["commit"] or not report["all_match"]:
            raise RuntimeError(
                "Live mismatch: " + str([f["primary_path"] for f in report["fields"] if not f["match"]])
            )
        return {
            "tool_count": len(names),
            "fields_checked": len(report["fields"]),
            "commit": actual["upstream_commit"],
        }
