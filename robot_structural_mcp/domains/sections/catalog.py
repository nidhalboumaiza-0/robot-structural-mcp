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
