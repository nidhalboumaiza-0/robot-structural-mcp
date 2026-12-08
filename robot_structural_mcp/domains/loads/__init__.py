"""Dominio de cargas: casos de carga, combinaciones (incl. NEC) y cargas aplicadas."""

from mcp.server.mcpserver import MCPServer

from . import audit, cladding, edit_loads, masses, read, wind_snow, write


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura de cargas, revestimientos y auditoría."""
    read.register_read(mcp)
    cladding.register_read(mcp)
    audit.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura de cargas, revestimientos, masas y clima."""
    write.register_write(mcp)
    cladding.register_write(mcp)
    edit_loads.register_write(mcp)
    masses.register_write(mcp)
    wind_snow.register_write(mcp)


__all__ = ["register_read", "register_write"]
