"""Guardas para miembros de RobotOM marcados como '# API: unverified'."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

T = TypeVar("T")


def as_iface(obj: Any, iface_name: str, om: Any = None) -> Any:
    """Convierte un elemento de colección RobotOM a su interfaz explícita (pythonnet)."""
    if obj is None:
        return None
    mod = om
    if mod is None:
        from . import connection

        mod = connection._om
    caster = getattr(mod, iface_name, None) if mod is not None else None
    if callable(caster):
        return caster(obj)
    return obj

_MISSING_TYPES = {"AttributeError", "MissingMethodException", "MissingMemberException", "MissingFieldException"}
_MISSING_TEXT = (
    "member not found",
    "disp_e_membernotfound",
    "0x80020003",
    "unknown name",
    "does not contain a definition",
)
_DISP_E_MEMBERNOTFOUND = -2147352573  # 0x80020003


def _is_missing_member(exc: BaseException) -> bool:
    if type(exc).__name__ in _MISSING_TYPES:
        return True
    if getattr(exc, "HResult", None) == _DISP_E_MEMBERNOTFOUND:
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in _MISSING_TEXT)


def unverified(member: str, call: Callable[[], T], manual_hint: str) -> T:
    """Ejecuta una llamada o acceso COM no verificado y traduce la ausencia de miembro a ToolError."""
    try:
        return call()
    except Exception as exc:
        if _is_missing_member(exc):
            raise ToolError(f"Esta versión de Robot no expone {member} en la API. {manual_hint}") from exc
        raise
