"""Dominio de resultados calculados: reacciones, desplazamientos, barras, paneles, envolventes, modos y pisos."""

from .export import register_export as register_write
from .read import register_read

__all__ = ["register_read", "register_write"]
