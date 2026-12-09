"""Dominio de verificaciones normativas (solo lectura): NEC-SE-DS 2015, ACI 318-19, EC2 y EC8."""

from mcp.server.mcpserver import MCPServer

from .aci318 import register as register_aci318
from .ec2_ec8 import register_ec2_ec8
from .nec import register as register_nec


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de verificación normativa (NEC, ACI 318-19, EC2 y EC8)."""
    register_nec(mcp)
    register_aci318(mcp)
    register_ec2_ec8(mcp)
