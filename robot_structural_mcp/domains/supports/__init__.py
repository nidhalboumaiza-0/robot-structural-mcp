"""Dominio de apoyos nodales, lineales y terreno elástico: lectura, definición, asignación y retirada."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import linear, remove, write
from .read import register_read


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura de apoyos nodales, lineales, terreno elástico y retirada."""
    write.register_write(mcp)
    linear.register_write(mcp)
    remove.register_write(mcp)


__all__ = ["register_read", "register_write"]
