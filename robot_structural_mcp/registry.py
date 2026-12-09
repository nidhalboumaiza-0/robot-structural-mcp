"""Registro central de todas las herramientas del servidor MCP."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .domains import analysis, checks, design, geometry, loads, project, reports, results, sections, supports, views


def register_all(mcp: MCPServer, *, read_only: bool) -> None:
    """Registra herramientas de solo lectura y, salvo ROBOT_MCP_READ_ONLY=1, las de escritura."""
    for domain in (project, geometry, sections, supports, loads, analysis, results, checks, design):
        domain.register_read(mcp)
    if not read_only:
        for domain in (project, geometry, sections, supports, loads, analysis, results, views, reports, design):
            domain.register_write(mcp)
