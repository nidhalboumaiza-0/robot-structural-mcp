"""Dominio de proyecto y conexión: salud, resumen, copias, preferencias, guardado y cálculo."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import preferences, read, write


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura del dominio de proyecto."""
    read.register_read(mcp)
    preferences.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura del dominio de proyecto."""
    write.register_write(mcp)
    preferences.register_write(mcp)


__all__ = ["register_read", "register_write"]
