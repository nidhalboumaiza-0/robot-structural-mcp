"""Dominio de geometría: nudos, barras, propiedades, enlaces rígidos, paneles, pisos, ejes y borrado."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import bar_labels, bar_props, links, nodes_edit
from .layout import register_layout
from .read import register_read as _register_geo_read
from .write import register_elements


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de geometría y enlaces."""
    _register_geo_read(mcp)
    links.register_read(mcp)


def register_write(mcp: MCPServer) -> None:
    """Registra todas las herramientas de escritura de geometría, propiedades, enlaces, pisos y ejes."""
    register_elements(mcp)
    nodes_edit.register_write(mcp)
    bar_labels.register_write(mcp)
    bar_props.register_write(mcp)
    links.register_write(mcp)
    register_layout(mcp)


__all__ = ["register_read", "register_write"]
