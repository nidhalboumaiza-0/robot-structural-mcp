"""Dominio de cargas: casos de carga, combinaciones (incl. NEC) y cargas aplicadas."""

from mcp.server.mcpserver import MCPServer

from . import cladding, read, write


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura de cargas y revestimientos."""
    read.register_read(mcp)
    cladding.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura de cargas y revestimientos."""
    write.register_write(mcp)
    cladding.register_write(mcp)


__all__ = ["register_read", "register_write"]
