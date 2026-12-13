"""Snapshot SDK metadata only. No access to upstream or account required."""

import asyncio
import json

from server import mcp


async def schemas():
    return [t.model_dump(by_alias=True, exclude_none=True, mode="json") for t in await mcp.list_tools()]


if __name__ == "__main__":
    print(json.dumps(asyncio.run(schemas()), sort_keys=True, ensure_ascii=False, indent=2))
