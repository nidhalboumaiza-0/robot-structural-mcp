"""Acceso compartido a bases de datos activas y nombres de perfiles del catálogo de Robot."""

from __future__ import annotations

import re
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.session import Session

_FAMILY = re.compile(r"^[^\d\s]+")  # 'IPE 200' -> 'IPE'; 'HEA 300' -> 'HEA'; 'L 50x5' -> 'L'
_names_cache: dict[str, list[str]] = {}  # nombre de base -> perfiles (leerlos cuesta una llamada COM cada uno)


def _key(name: str) -> str:
    """Forma comparable de un nombre de perfil: sin espacios ni mayúsculas ('ipe200' = 'IPE 200')."""
    return re.sub(r"\s+", "", name).upper()


def family(name: str) -> str:
    """Prefijo de familia en mayúsculas ('IPE 200' -> 'IPE')."""
    match = _FAMILY.match(name.strip())
    return match.group(0).upper() if match else name.strip().upper()


def active_databases(s: Session) -> list[tuple[str, Any]]:
    """[(nombre, base)] de las bases de secciones activas, en el orden de prioridad de Robot."""
    sdl = s.project.Preferences.SectionsActive
    cast = getattr(s.om, "IRobotSectionDatabase", None)
    out = []
    for i in range(1, int(sdl.Count) + 1):
        db = sdl.GetDatabase(i)
        if cast is not None:
            try:
                db = cast(db)
            except Exception:  # ya viene con su interfaz
                pass
        out.append((str(db.Name), db))
    return out


def database_names(db_name: str, db: Any) -> list[str]:
    """Todos los perfiles de una base (en caché durante la vida del servidor)."""
    if db_name not in _names_cache:
        names = db.GetAll()
        _names_cache[db_name] = [str(names.Get(i)) for i in range(1, int(names.Count) + 1)]
    return _names_cache[db_name]


def _pick_databases(s: Session, database: str | None) -> list[tuple[str, Any]]:
    dbs = active_databases(s)
    if not dbs:
        raise ToolError("El proyecto no tiene bases de secciones activas. Añádelas en Robot (Preferencias del proyecto > Bases de datos).")
    if database is None:
        return dbs
    chosen = [(name, db) for name, db in dbs if name.upper() == database.strip().upper()]
    if not chosen:
        raise ToolError(f"La base '{database}' no está activa. Bases activas: {[n for n, _ in dbs]}.")
    return chosen


def resolve_catalog_range(range_expr: str, dbs: list[tuple[str, Any]]) -> list[str]:
    """Expande un rango tipo 'HEA 100..HEA 400' o 'HEA 100..400' según el orden del catálogo."""
    if ".." not in range_expr:
        raise ToolError("Formato de range inválido. Usa '<perfil inicio>..<perfil fin>', p. ej. 'HEA 100..HEA 400'.")
    start_raw, end_raw = (part.strip() for part in range_expr.split("..", 1))
    if not start_raw or not end_raw:
        raise ToolError("Indica ambos extremos en range, p. ej. 'HEA 100..HEA 400'.")
    fam_a = family(start_raw)
    if not any(ch.isalpha() for ch in end_raw):
        end_raw = f"{fam_a} {end_raw}"
    fam_b = family(end_raw)
    if fam_a != fam_b:
        raise ToolError(f"Los extremos del rango pertenecen a familias distintas ('{fam_a}' y '{fam_b}').")
    key_a, key_b = _key(start_raw), _key(end_raw)
    for db_name, db in dbs:
        names = database_names(db_name, db)
        keys = [_key(n) for n in names]
        if key_a in keys and key_b in keys:
            ia, ib = keys.index(key_a), keys.index(key_b)
            lo, hi = min(ia, ib), max(ia, ib)
            return [names[i] for i in range(lo, hi + 1) if family(names[i]) == fam_a]
    raise ToolError(
        f"No se encontraron ambos extremos '{start_raw}' y '{end_raw}' en una misma base activa. "
        "Consulta robot_list_catalog_sections."
    )
