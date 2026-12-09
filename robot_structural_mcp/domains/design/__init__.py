"""Dominio de dimensionamiento con los módulos nativos de Robot (acero y hormigón)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .footings import register_read as register_footings_read
from .rc import register_rc_read, register_rc_write
from .steel import register_steel_setup
from .steel_run import register_steel_run


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura de armaduras calculadas y zapatas."""
    register_rc_read(mcp)
    register_footings_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra configuración y cálculo de dimensionamiento acero y hormigón."""
    register_steel_setup(mcp)
    register_steel_run(mcp)
    register_rc_write(mcp)
