"""Dominio de secciones, materiales, espesores y catálogos de perfiles."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import custom, materials, read, shapes, write


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura del dominio de secciones."""
    read.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura de secciones y materiales."""
    write.register_write(mcp)
    custom.register_write(mcp)
    shapes.register_write(mcp)
    materials.register_write(mcp)


__all__ = ["register_read", "register_write"]
