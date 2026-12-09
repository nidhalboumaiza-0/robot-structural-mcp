"""Punto de entrada del dominio de resultados."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .bar_stresses import register_bar_stresses
from .bulk import register_bulk
from .common import MAX_READS, _cases, _check_budget, _modal_case, _results
from .elements import register_elements
from .modal import register_modal
from .panel_results import register_panel_results
from .summary import register_summary

__all__ = ["MAX_READS", "_cases", "_check_budget", "_modal_case", "_results", "register_read"]


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de resultados."""
    register_elements(mcp)
    register_summary(mcp)
    register_bulk(mcp)
    register_bar_stresses(mcp)
    register_panel_results(mcp)
    register_modal(mcp)
