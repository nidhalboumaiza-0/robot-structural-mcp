"""Dominio de secciones, materiales, espesores y catálogos de perfiles."""

from .read import register_read
from .write import register_write

__all__ = ["register_read", "register_write"]
