"""
nexusmail_server.py

MCP server bridging Odysseus to the NexusMail Context Processor backend
(https://github.com/HamidKhan1001/nexusmail-service).

Exposes email thread cleaning and priority scoring as MCP tools, routing
payloads to the FastAPI service running on localhost:8050.
"""

import asyncio
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mcp_servers._common import truncate

server = Server("nexusmail")

NEXUS_ENDPOINT = os.environ.get("NEXUS_ENDPOINT", "http://localhost:8050")


def _post_json(path: str, payload: dict) -> dict:
    url = f"{NEXUS_ENDPOINT}{path}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.URLError as exc:
        return {"error": str(exc), "hint": f"Is nexusmail-service running at {NEXUS_ENDPOINT}?"}


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="clean_email_context",
            description=(
                "Send a raw email thread to NexusMail for cleaning and priority scoring. "
                "Strips reply headers, footers, and signature blocks, then returns a "
                "condensed summary with an urgency rating."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "raw_body": {
                        "type": "string",
                        "description": "The raw email thread text to clean.",
                    },
                    "sender": {
                        "type": "string",
                        "description": "The sender's email address.",
                    },
                    "use_acevane": {
                        "type": "boolean",
                        "description": "Use AceVane mock engine (no cloud credits). Default: true.",
                        "default": True,
                    },
                },
                "required": ["raw_body", "sender"],
            },
        ),
        Tool(
            name="nexusmail_health",
            description="Check whether the NexusMail backend service is reachable.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "clean_email_context":
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _post_json(
                "/process-stream",
                {
                    "raw_body": arguments.get("raw_body", ""),
                    "sender": arguments.get("sender", ""),
                    "use_acevane": arguments.get("use_acevane", True),
                },
            ),
        )
        return [TextContent(type="text", text=truncate(json.dumps(result, indent=2)))]

    if name == "nexusmail_health":
        try:
            with urllib.request.urlopen(f"{NEXUS_ENDPOINT}/docs", timeout=5):
                status = {"status": "ok", "endpoint": NEXUS_ENDPOINT}
        except Exception as exc:
            status = {"status": "unreachable", "endpoint": NEXUS_ENDPOINT, "error": str(exc)}
        return [TextContent(type="text", text=json.dumps(status, indent=2))]

    return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
