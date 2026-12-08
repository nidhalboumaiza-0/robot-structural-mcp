"""Dominio de proyecto y conexión: salud, resumen, copias, apertura, creación, guardado y cálculo."""

from .read import register_read
from .write import register_write

__all__ = ["register_read", "register_write"]
