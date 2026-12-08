"""Captura los esquemas de todas las herramientas del servidor MCP (normal y solo lectura).

Uso:  .venv\\Scripts\\python.exe scripts\\snapshot_tools.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = ROOT / "tests" / "fixtures" / "tool_snapshot.json"

_BOOTSTRAP = (
    "import sys, types, runpy; "
    "sys.modules.setdefault('clr', types.ModuleType('clr')); "
    "runpy.run_module('robot_structural_mcp.server', run_name='__main__')"
)


def _dump_tool(tool: Any) -> dict[str, Any]:
    ann = tool.annotations
    return {
        "name": tool.name,
        "title": tool.title,
        "annotations": ann.model_dump() if ann is not None else None,
        "description": tool.description,
        "inputSchema": tool.input_schema,
    }


async def _collect_mode(read_only: bool) -> list[dict[str, Any]]:
    env = dict(os.environ)
    if read_only:
        env["ROBOT_MCP_READ_ONLY"] = "1"
    else:
        env.pop("ROBOT_MCP_READ_ONLY", None)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", _BOOTSTRAP],
        cwd=str(ROOT),
        env=env,
    )
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
    return [_dump_tool(t) for t in tools]


async def collect_snapshot() -> dict[str, list[dict[str, Any]]]:
    normal = await _collect_mode(False)
    read_only = await _collect_mode(True)
    return {"normal": normal, "read_only": read_only}


def main() -> int:
    snapshot = asyncio.run(collect_snapshot())
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(SNAPSHOT_PATH, "w", encoding="utf-8", newline="\r\n") as fh:
        json.dump(snapshot, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"Snapshot guardado en {SNAPSHOT_PATH} (normal={len(snapshot['normal'])}, read_only={len(snapshot['read_only'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
