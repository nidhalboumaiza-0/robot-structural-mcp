"""Dominio de cargas: casos de carga, combinaciones (incl. NEC) y cargas aplicadas."""

from .read import register_read
from .write import register_write

__all__ = ["register_read", "register_write"]
