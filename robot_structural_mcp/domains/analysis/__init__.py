"""Dominio de análisis avanzado: modal, sísmico, pandeo, P-Delta/no lineal, combinaciones y verificación de modelo."""

from mcp.server.mcpserver import MCPServer

from . import buckling, code_combinations, modal, model_check, nonlinear, seismic


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura de pandeo y verificación de modelo."""
    buckling.register_read(mcp)
    model_check.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura de análisis modal, sísmico, no lineal, pandeo y combinaciones."""
    modal.register_write(mcp)
    seismic.register_write(mcp)
    nonlinear.register_write(mcp)
    buckling.register_write(mcp)
    code_combinations.register_write(mcp)


__all__ = ["register_read", "register_write"]
