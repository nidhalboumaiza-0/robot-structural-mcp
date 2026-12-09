"""Dominio de control gráfico de vistas y capturas de pantalla."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .capture import register_capture
from .control import register_view_control


def register_read(_mcp: MCPServer) -> None:
    """Este dominio no expone herramientas de solo lectura."""


def register_write(mcp: MCPServer) -> None:
    """Registra control de vistas y captura PNG (no modifican el modelo estructural)."""
    register_view_control(mcp)
    register_capture(mcp)
