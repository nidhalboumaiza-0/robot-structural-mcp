"""Dominio de secciones, materiales, espesores y catálogos de perfiles."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import materials, read, write


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura del dominio de secciones."""
    read.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura del dominio de secciones y materiales."""
    write.register_write(mcp)
    materials.register_write(mcp)


__all__ = ["register_read", "register_write"]
