"""Dominio de análisis avanzado: modal, pandeo, P-Delta/no lineal y verificación de modelo."""

from mcp.server.mcpserver import MCPServer

from . import buckling, modal, model_check, nonlinear


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura de pandeo y verificación de modelo."""
    buckling.register_read(mcp)
    model_check.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura de análisis modal, no lineal y pandeo."""
    modal.register_write(mcp)
    nonlinear.register_write(mcp)
    buckling.register_write(mcp)


__all__ = ["register_read", "register_write"]
