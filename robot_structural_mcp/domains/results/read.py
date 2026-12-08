"""Punto de entrada del dominio de resultados."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .bulk import register_bulk
from .common import MAX_READS, _cases, _check_budget, _modal_case, _results
from .elements import register_elements
from .summary import register_summary

__all__ = ["MAX_READS", "_cases", "_check_budget", "_modal_case", "_results", "register_read"]


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de resultados."""
    register_elements(mcp)
    register_summary(mcp)
    register_bulk(mcp)
