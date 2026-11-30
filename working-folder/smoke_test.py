"""
End-to-end MCP smoke test: start obd2-mcp as a subprocess over stdio, list its
tools, and call each one the way Claude would.

Usage (from the repo root):
    .venv\\Scripts\\python.exe working-folder\\smoke_test.py                 # mock truck
    .venv\\Scripts\\python.exe working-folder\\smoke_test.py --port COM5     # real adapter

Safe on a real vehicle: clear_dtc is always called with confirm=false, so the
server refuses to erase anything.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(__file__).resolve().parent.parent
EXE = REPO / ".venv" / "Scripts" / "obd2-mcp.exe"


async def run(server_args: list[str], max_chars: int) -> None:
    params = StdioServerParameters(command=str(EXE), args=server_args)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            print("SERVER:", init.serverInfo.name, init.serverInfo.version)
            tools = (await s.list_tools()).tools
            print(f"TOOLS ({len(tools)}):", ", ".join(t.name for t in tools))
            for t in tools:
                schema = t.inputSchema or {}
                props, required = schema.get("properties", {}), schema.get("required", [])
                args: dict = {}
                for k in required:
                    kind = props.get(k, {}).get("type")
                    if "code" in k:
                        args[k] = "P0171"
                    elif kind == "boolean":
                        args[k] = False  # never confirm destructive actions
                    elif kind == "array":
                        args[k] = ["RPM"]
                    elif k == "brand":
                        args[k] = "dodge"
                    else:
                        args[k] = "all"
                res = await s.call_tool(t.name, args)
                text = "".join(c.text for c in res.content if hasattr(c, "text"))
                print(f"\n=== {t.name}({json.dumps(args)}) -> {'ERROR' if res.isError else 'ok'}")
                print(text[:max_chars] + (" ...[truncated]" if len(text) > max_chars else ""))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="COM port of a real adapter; omit for --mock")
    ap.add_argument("--max-chars", type=int, default=700, help="Truncate each tool result")
    a = ap.parse_args()
    server_args = ["--port", a.port] if a.port else ["--mock"]
    asyncio.run(run(server_args + ["--log-level", "WARNING"], a.max_chars))


if __name__ == "__main__":
    main()
