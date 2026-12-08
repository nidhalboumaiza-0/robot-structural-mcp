"""Dominio de apoyos nodales: lectura, definición y asignación."""

from .read import register_read
from .write import register_write

__all__ = ["register_read", "register_write"]
