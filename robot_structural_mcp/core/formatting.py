"""Utilidades de formato, enumeraciones de RobotOM, paginación y constantes de unidades."""

from __future__ import annotations

import re
from typing import Any

# Factores de conversión entre unidades de la API (N, N·m, m, kg) y las del servidor (kN, kN·m, mm, cm, MPa, t)
N_TO_KN = 1e-3
NM_TO_KNM = 1e-3
M_TO_MM = 1e3
M_TO_CM = 100.0
M2_TO_CM2 = 1e4
M3_TO_CM3 = 1e6
M4_TO_CM4 = 1e8
PA_TO_MPA = 1e-6
KG_M3_TO_KN_M3 = 1e-3
KG_TO_T = 1e-3

_ENUM_PREFIX = re.compile(r"^I_[A-Z]+_")
# Robot define varios nombres para el mismo valor; se devuelve siempre el más claro.
_ENUM_ALIASES = {
    "EFF": "ULS",
    "DEP": "SLS",
    "ACC": "ALS",
    "EXPLOATATION": "LIVE",
    "STATIC_FLAMBEMENT": "STATIC_BUCKLING",
    "STATIC_NONLINEAR_FLAMBEMENT": "STATIC_NONLINEAR_BUCKLING",
    "TEMPORAR": "TIME_HISTORY",
}


def enum_name(value: Any) -> str:
    """'I_CN_PERMANENT' -> 'PERMANENT', resolviendo alias. Valores sin nombre devuelven el número."""
    name = _ENUM_PREFIX.sub("", str(value.ToString()))
    return _ENUM_ALIASES.get(name, name)


def num(value: float, digits: int = 6) -> float:
    """Redondea un número flotante a `digits` decimales."""
    return round(float(value), digits)


def page(total: int, offset: int, limit: int, items: list[Any]) -> dict[str, Any]:
    """Envuelve una lista paginada con metadatos total, count, offset, has_more y next_offset."""
    end = offset + len(items)
    out: dict[str, Any] = {"total": total, "count": len(items), "offset": offset, "has_more": end < total}
    if end < total:
        out["next_offset"] = end
    out["items"] = items
    return out


def window(total: int, offset: int, limit: int) -> range:
    """Índices 1-based de la página pedida dentro de una colección de Robot."""
    return range(offset + 1, min(offset + limit, total) + 1)
