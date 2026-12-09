"""Dominio de generación de notas de cálculo e informes de proyecto."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .calc_note import register_calc_note
from .generate import register_report_generator


def register_read(_mcp: MCPServer) -> None:
    """Este dominio no expone herramientas de solo lectura."""


def register_write(mcp: MCPServer) -> None:
    """Registra exportación de nota de cálculo Robot e informe MCP DOCX/HTML."""
    register_calc_note(mcp)
    register_report_generator(mcp)
