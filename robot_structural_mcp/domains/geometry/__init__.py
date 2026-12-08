"""Dominio de geometría: nudos, barras, paneles, pisos, ejes y borrado de elementos."""

from .layout import register_layout
from .read import register_read
from .write import register_elements


def register_write(mcp):
    """Registra todas las herramientas de escritura de geometría, pisos y ejes."""
    register_elements(mcp)
    register_layout(mcp)


__all__ = ["register_read", "register_write"]
