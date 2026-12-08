"""Dominio de verificaciones normativas (solo lectura): NEC-SE-DS 2015 y ACI 318-19."""

from mcp.server.mcpserver import MCPServer

from .aci318 import register as register_aci318
from .nec import register as register_nec


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de verificación normativa (NEC y ACI 318-19)."""
    register_nec(mcp)
    register_aci318(mcp)
