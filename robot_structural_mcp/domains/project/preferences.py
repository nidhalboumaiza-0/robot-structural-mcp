"""Preferencias del proyecto: unidades de pantalla, normas de diseño y bases de datos activas."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.guard import _execute
from ...core.schema import OVERWRITE, READ_ONLY, DryRun
from ...core.session import Session
from ..sections.catalog import _names_cache, active_databases

_PREFS_HINT = "Configura este ajuste manualmente en Robot (Herramientas > Preferencias del proyecto)."
_UNITS_HINT = "Configura las unidades de visualización en Robot (Preferencias del proyecto > Unidades y formatos)."
_COMPLEX_UNIT_KEYS = frozenset({"moment"})

_CODE_HINTS: dict[str, list[str]] = {
    "steel": ["EN 1993-1:2005/AC:2009", "NF EN 1993-1-1:2005", "ANSI/AISC 360-16", "BS 5950"],
    "steel_connections": ["EN 1993-1-8:2005", "ANSI/AISC 360-16"],
    "timber": ["EN 1995-1-1:2004", "NDS 2018"],
    "rc_real": ["ACI 318-19", "EN 1992-1-1:2004"],
    "rc_theoretical": ["ACI 318-19", "EN 1992-1-1:2004", "BAEL 91"],
    "foundations": ["ACI 318-19", "EN 1997-1:2004"],
    "snow_wind": ["ASCE 7-16", "EN 1991-1-3/1-4"],
    "seismic": ["ASCE 7-16", "EN 1998-1:2004", "IBC 2018"],
    "moving_loads": ["EN 1991-2", "AASHTO LRFD"],
    "combinations": ["ACI 318-19", "EN 1990:2002", "ASCE 7-16"],
}


class UnitSetting(BaseModel):
    """Configuración de una magnitud de visualización en Robot."""

    unit: Annotated[str, Field(min_length=1, description="Símbolo de unidad principal, p. ej. 'm', 'mm', 'kN', 'MPa'.")]
    unit2: Annotated[
        str | None,
        Field(description="Segunda unidad para magnitudes compuestas (p. ej. 'm' en momento kN*m)."),
    ] = None
    precision: Annotated[int | None, Field(ge=0, le=12, description="Decimales de presentación (0-12).")] = None
    exponential: Annotated[
        bool | None, Field(description="true = notación científica exponencial; false = decimal normal.")
    ] = None


def _code_type_map(om: Any) -> dict[str, Any]:
    ct = om.IRobotCodeType
    return {
        "steel": unverified("IRobotCodeType.I_CT_STEEL_STRUCTURES", lambda: ct.I_CT_STEEL_STRUCTURES, _PREFS_HINT),  # API: unverified
        "steel_connections": unverified("IRobotCodeType.I_CT_STEEL_CONNECTIONS", lambda: ct.I_CT_STEEL_CONNECTIONS, _PREFS_HINT),  # API: unverified
        "timber": unverified("IRobotCodeType.I_CT_TIMBER_STRUCTURES", lambda: ct.I_CT_TIMBER_STRUCTURES, _PREFS_HINT),  # API: unverified
        "rc_real": unverified("IRobotCodeType.I_CT_RC_REAL_REINF", lambda: ct.I_CT_RC_REAL_REINF, _PREFS_HINT),  # API: unverified
        "rc_theoretical": unverified("IRobotCodeType.I_CT_RC_THEORETICAL_REINF", lambda: ct.I_CT_RC_THEORETICAL_REINF, _PREFS_HINT),  # API: unverified
        "foundations": unverified("IRobotCodeType.I_CT_FOUNDATIONS_DESIGN", lambda: ct.I_CT_FOUNDATIONS_DESIGN, _PREFS_HINT),  # API: unverified
        "snow_wind": unverified("IRobotCodeType.I_CT_SNOW_WIND_LOADS", lambda: ct.I_CT_SNOW_WIND_LOADS, _PREFS_HINT),  # API: unverified
        "seismic": unverified("IRobotCodeType.I_CT_SEISMIC_LOADS", lambda: ct.I_CT_SEISMIC_LOADS, _PREFS_HINT),  # API: unverified
        "moving_loads": unverified("IRobotCodeType.I_CT_MOVING_LOADS", lambda: ct.I_CT_MOVING_LOADS, _PREFS_HINT),  # API: unverified
        "combinations": unverified("IRobotCodeType.I_CT_CODE_COMBINATIONS", lambda: ct.I_CT_CODE_COMBINATIONS, _PREFS_HINT),  # API: unverified
    }


def _unit_type_map(om: Any) -> dict[str, Any]:
    ut = om.IRobotUnitType
    return {
        "structure_dimension": unverified("IRobotUnitType.I_UT_STRUCTURE_DIMENSION", lambda: ut.I_UT_STRUCTURE_DIMENSION, _UNITS_HINT),  # API: unverified
        "section_dimension": unverified("IRobotUnitType.I_UT_SECTION_DIMENSION", lambda: ut.I_UT_SECTION_DIMENSION, _UNITS_HINT),  # API: unverified
        "displacement": unverified("IRobotUnitType.I_UT_DISPLACEMENT", lambda: ut.I_UT_DISPLACEMENT, _UNITS_HINT),  # API: unverified
        "force": unverified("IRobotUnitType.I_UT_FORCE", lambda: ut.I_UT_FORCE, _UNITS_HINT),  # API: unverified
        "moment": unverified("IRobotUnitType.I_UT_MOMENT", lambda: ut.I_UT_MOMENT, _UNITS_HINT),  # API: unverified
        "stress": unverified("IRobotUnitType.I_UT_STRESS", lambda: ut.I_UT_STRESS, _UNITS_HINT),  # API: unverified
        "mass": unverified("IRobotUnitType.I_UT_MASS", lambda: ut.I_UT_MASS, _UNITS_HINT),  # API: unverified
        "temperature": unverified("IRobotUnitType.I_UT_TEMPERATURE", lambda: ut.I_UT_TEMPERATURE, _UNITS_HINT),  # API: unverified
    }


def _read_unit(units_mngr: Any, unit_enum: Any, *, complex_unit: bool) -> dict[str, Any]:
    data = unverified("IRobotUnitMngr.Get", lambda: units_mngr.Get(unit_enum), _UNITS_HINT)  # API: unverified
    info: dict[str, Any] = {
        "unit": str(unverified("IRobotUnitData.Name", lambda: data.Name, _UNITS_HINT)),  # API: unverified
        "precision": int(unverified("IRobotUnitData.Precision", lambda: data.Precision, _UNITS_HINT)),  # API: unverified
        "exponential": bool(unverified("IRobotUnitData.E", lambda: data.E, _UNITS_HINT)),  # API: unverified
    }
    if complex_unit:
        name2 = unverified("IRobotUnitComplexData.Name2", lambda: data.Name2, _UNITS_HINT)  # API: unverified
        if name2:
            info["unit2"] = str(name2)
    return info


def _read_materials_database(prefs: Any) -> str | None:
    mat_db = unverified("IRobotProjectPreferences.Materials", lambda: prefs.Materials, _PREFS_HINT)  # API: unverified
    if mat_db is None:
        return None
    name = unverified("IRobotMaterialDatabase.Name", lambda: mat_db.Name, _PREFS_HINT)  # API: unverified
    return str(name) if name else None


def _read_sections_found(prefs: Any) -> list[str]:
    found = unverified("IRobotProjectPreferences.SectionsFound", lambda: prefs.SectionsFound, _PREFS_HINT)  # API: unverified
    return [str(found.GetDatabase(i).Name) for i in range(1, int(found.Count) + 1)]


def _work_get_preferences(s: Session) -> dict[str, Any]:
    prefs = s.project.Preferences
    codes: dict[str, str | None] = {}
    for key, code_enum in _code_type_map(s.om).items():
        val = unverified("IRobotProjectPreferences.GetActiveCode", lambda ce=code_enum: prefs.GetActiveCode(ce), _PREFS_HINT)  # API: unverified
        codes[key] = str(val) if val else None
    units: dict[str, dict[str, Any]] = {}
    units_mngr = unverified("IRobotProjectPreferences.Units", lambda: prefs.Units, _UNITS_HINT)  # API: unverified
    for key, unit_enum in _unit_type_map(s.om).items():
        units[key] = _read_unit(units_mngr, unit_enum, complex_unit=key in _COMPLEX_UNIT_KEYS)
    return {
        "display_units": units,
        "api_units_note": (
            "Las herramientas del servidor y RobotOM usan internamente unidades SI "
            "(m, N, N·m, Pa, N/m³, rad) independientemente de estas unidades de visualización."
        ),
        "codes": codes,
        "materials_database": _read_materials_database(prefs),
        "sections_databases_active": [name for name, _ in active_databases(s)],
        "sections_databases_available": _read_sections_found(prefs),
    }


async def robot_get_preferences() -> dict[str, Any]:
    """Lee las preferencias del proyecto: unidades de visualización, normas activas y bases de datos.

    Devuelve {display_units, api_units_note, codes:{steel, steel_connections, timber, rc_real,
    rc_theoretical, foundations, snow_wind, seismic, moving_loads, combinations},
    materials_database, sections_databases_active, sections_databases_available}.
    Las preferencias de visualización no cambian las unidades SI internas del servidor.
    """
    return await on_robot(_work_get_preferences)


def _validate_requests(
    s: Session,
    current: dict[str, Any],
    codes: dict[str, str] | None,
    units: dict[str, UnitSetting] | None,
    materials_database: str | None,
    sections_database: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if codes is None and units is None and materials_database is None and sections_database is None:
        raise ToolError("Indica al menos una preferencia a cambiar: codes, units, materials_database o sections_database.")
    code_map = _code_type_map(s.om)
    if codes:
        unknown_keys = sorted(set(codes) - set(code_map))
        if unknown_keys:
            raise ToolError(f"Categorías de norma desconocidas: {unknown_keys}. Válidas: {sorted(code_map)}.")
        for key, val in codes.items():
            if not val or not val.strip():
                raise ToolError(f"El nombre de norma para '{key}' no puede estar vacío.")
    unit_map = _unit_type_map(s.om)
    if units:
        unknown_u = sorted(set(units) - set(unit_map))
        if unknown_u:
            raise ToolError(f"Magnitudes de unidad desconocidas: {unknown_u}. Válidas: {sorted(unit_map)}.")
    if materials_database is not None and not materials_database.strip():
        raise ToolError("El nombre de materials_database no puede estar vacío.")
    if sections_database is not None:
        sec_clean = sections_database.strip()
        if not sec_clean:
            raise ToolError("El nombre de sections_database no puede estar vacío.")
        known = current["sections_databases_available"] or current["sections_databases_active"]
        if known and sec_clean.upper() not in {n.upper() for n in known}:
            raise ToolError(f"La base de secciones '{sections_database}' no está disponible. Válidas: {known}.")
    return code_map, unit_map


def _apply_unit(units_mngr: Any, unit_enum: Any, key: str, cfg: UnitSetting) -> None:
    data = unverified("IRobotUnitMngr.Get", lambda: units_mngr.Get(unit_enum), _UNITS_HINT)  # API: unverified

    def _write_fields() -> None:
        data.Name = cfg.unit  # API: unverified
        if cfg.unit2 is not None and key in _COMPLEX_UNIT_KEYS:
            data.Name2 = cfg.unit2  # API: unverified
        if cfg.precision is not None:
            data.Precision = cfg.precision  # API: unverified
        if cfg.exponential is not None:
            data.E = cfg.exponential  # API: unverified

    unverified("IRobotUnitData", _write_fields, _UNITS_HINT)
    unverified("IRobotUnitMngr.Set", lambda: units_mngr.Set(unit_enum, data), _UNITS_HINT)  # API: unverified


def _snapshot_unit_data(
    units_mngr: Any, keys: list[str], unit_map: dict[str, Any]
) -> dict[str, tuple[str, str | None, int, bool]]:
    saved: dict[str, tuple[str, str | None, int, bool]] = {}
    for key in keys:
        u = _read_unit(units_mngr, unit_map[key], complex_unit=key in _COMPLEX_UNIT_KEYS)
        saved[key] = (u["unit"], u.get("unit2"), u["precision"], u["exponential"])
    return saved


def _apply_codes(
    prefs: Any, wanted_codes: dict[str, str], code_map: dict[str, Any], saved_codes: dict[str, str]
) -> None:
    for key, code_name in wanted_codes.items():
        code_enum = code_map[key]
        saved_codes[key] = str(
            unverified("IRobotProjectPreferences.GetActiveCode", lambda ce=code_enum: prefs.GetActiveCode(ce), _PREFS_HINT) or ""  # API: unverified
        )
        ok = unverified("IRobotProjectPreferences.SetActiveCode", lambda ce=code_enum, cn=code_name: prefs.SetActiveCode(ce, cn), _PREFS_HINT)  # API: unverified
        after_code = str(
            unverified("IRobotProjectPreferences.GetActiveCode", lambda ce=code_enum: prefs.GetActiveCode(ce), _PREFS_HINT) or ""  # API: unverified
        )
        if ok is False or after_code != code_name:
            raise ToolError(
                f"Norma '{code_name}' no válida o no disponible para '{key}'. "
                f"Activa actual: '{after_code}'. Ejemplos válidos en Robot: {_CODE_HINTS.get(key, [])}."
            )


def _apply_databases(
    s: Session, prefs: Any, materials_database: str | None, sections_database: str | None, saved_sec_active: list[str]
) -> None:
    if materials_database is not None:
        dt_mat = unverified("IRobotDatabaseType.I_DT_MATERIALS", lambda: s.om.IRobotDatabaseType.I_DT_MATERIALS, _PREFS_HINT)  # API: unverified
        prefs.SetCurrentDatabase(dt_mat, materials_database)
        after_mat = _read_materials_database(prefs)
        if after_mat is not None and after_mat.upper() != materials_database.upper():
            raise ToolError(f"Robot no activó la base de materiales '{materials_database}' (quedó '{after_mat}').")
    if sections_database is not None:
        if sections_database.upper() not in {n.upper() for n in saved_sec_active}:
            prefs.SectionsActive.Add(sections_database)
            _names_cache.pop(sections_database, None)
        prefs.SetCurrentDatabase(s.om.IRobotDatabaseType.I_DT_SECTIONS, sections_database)
        if sections_database.upper() not in {n.upper() for n, _ in active_databases(s)}:
            raise ToolError(f"Robot no activó la base de secciones '{sections_database}'. Activas: {[n for n, _ in active_databases(s)]}.")


def _apply_units_cfg(
    prefs: Any, units: dict[str, UnitSetting], unit_map: dict[str, Any], saved_units: dict[str, tuple[str, str | None, int, bool]]
) -> None:
    units_mngr = unverified("IRobotProjectPreferences.Units", lambda: prefs.Units, _UNITS_HINT)  # API: unverified
    saved_units.update(_snapshot_unit_data(units_mngr, list(units), unit_map))
    for key, cfg in units.items():
        _apply_unit(units_mngr, unit_map[key], key, cfg)
    unverified("IRobotUnitMngr.Refresh", lambda: units_mngr.Refresh(), _UNITS_HINT)  # API: unverified
    for key, cfg in units.items():
        after_u = _read_unit(units_mngr, unit_map[key], complex_unit=key in _COMPLEX_UNIT_KEYS)
        if after_u["unit"] != cfg.unit:
            raise ToolError(f"Robot no aceptó la unidad '{cfg.unit}' para '{key}' (quedó '{after_u['unit']}').")


def _work_set_preferences(
    s: Session,
    codes: dict[str, str] | None,
    units: dict[str, UnitSetting] | None,
    materials_database: str | None,
    sections_database: str | None,
    dry_run: bool,
) -> dict[str, Any]:
    prefs = s.project.Preferences
    current = _work_get_preferences(s)
    code_map, unit_map = _validate_requests(s, current, codes, units, materials_database, sections_database)
    wanted: dict[str, Any] = {}
    if codes:
        wanted["codes"] = {k: v.strip() for k, v in codes.items()}
    if units:
        wanted["units"] = {k: v.model_dump(exclude_none=True) for k, v in units.items()}
    if materials_database is not None:
        wanted["materials_database"] = materials_database.strip()
    if sections_database is not None:
        wanted["sections_database"] = sections_database.strip()
    plan: dict[str, Any] = {
        "action": "set_preferences",
        "requested": wanted,
        "current_snapshot": {
            "codes": {k: current["codes"].get(k) for k in (codes or {})},
            "display_units": {k: current["display_units"].get(k) for k in (units or {})},
            "materials_database": current["materials_database"],
            "sections_databases_active": current["sections_databases_active"],
        },
    }
    if codes:
        plan["code_validation_note"] = "RobotOM valida cada norma con SetActiveCode al aplicar."
    saved_codes: dict[str, str] = {}
    saved_mat_db, saved_sec_active = current["materials_database"], list(current["sections_databases_active"])
    saved_units: dict[str, tuple[str, str | None, int, bool]] = {}

    def apply() -> dict[str, Any]:
        if wanted.get("codes"):
            _apply_codes(prefs, wanted["codes"], code_map, saved_codes)
        _apply_databases(s, prefs, wanted.get("materials_database"), wanted.get("sections_database"), saved_sec_active)
        if units:
            _apply_units_cfg(prefs, units, unit_map, saved_units)
        return {"preferences_after": _work_get_preferences(s)}

    def rollback() -> list[str]:
        reverted: list[str] = []
        for key, prev in saved_codes.items():
            if prev and unverified("IRobotProjectPreferences.SetActiveCode", lambda k=key, p=prev: prefs.SetActiveCode(code_map[k], p), _PREFS_HINT):  # API: unverified
                reverted.append(f"code:{key}")
        if materials_database is not None and saved_mat_db:
            dt_mat = unverified("IRobotDatabaseType.I_DT_MATERIALS", lambda: s.om.IRobotDatabaseType.I_DT_MATERIALS, _PREFS_HINT)  # API: unverified
            prefs.SetCurrentDatabase(dt_mat, saved_mat_db)
            reverted.append("materials_database")
        if sections_database is not None and saved_sec_active:
            prefs.SetCurrentDatabase(s.om.IRobotDatabaseType.I_DT_SECTIONS, saved_sec_active[0])
            reverted.append("sections_database")
        if saved_units:
            units_mngr = unverified("IRobotProjectPreferences.Units", lambda: prefs.Units, _UNITS_HINT)  # API: unverified
            for key, (u1, u2, prec, exp) in saved_units.items():
                _apply_unit(units_mngr, unit_map[key], key, UnitSetting(unit=u1, unit2=u2, precision=prec, exponential=exp))
                reverted.append(f"unit:{key}")
            unverified("IRobotUnitMngr.Refresh", lambda: units_mngr.Refresh(), _UNITS_HINT)  # API: unverified
        return reverted

    return _execute(
        s, tool="robot_set_preferences", dry_run=dry_run, discard_results=False, plan=plan, apply=apply, affects_results=False, rollback=rollback
    )


async def robot_set_preferences(
    codes: Annotated[
        dict[str, str] | None,
        Field(
            description="Mapa categoría->nombre exacto de norma, p. ej. {'steel': 'ANSI/AISC 360-16', 'rc_theoretical': 'ACI 318-19'}. "
            "Categorías: steel, steel_connections, timber, rc_real, rc_theoretical, foundations, snow_wind, seismic, moving_loads, combinations."
        ),
    ] = None,
    units: Annotated[
        dict[str, UnitSetting] | None,
        Field(
            description="Mapa magnitud->{unit, unit2?, precision?, exponential?}. Magnitudes: structure_dimension, "
            "section_dimension, displacement, force, moment, stress, mass, temperature."
        ),
    ] = None,
    materials_database: Annotated[
        str | None, Field(description="Nombre de la base de materiales a activar, p. ej. 'EUROCODE', 'ACI', 'BS'.")
    ] = None,
    sections_database: Annotated[
        str | None, Field(description="Nombre de la base de perfiles a activar como prioritaria, p. ej. 'EURO', 'AISC', 'ARCLR'.")
    ] = None,
    dry_run: DryRun = True,
) -> dict[str, Any]:
    """Configura normas de diseño, bases de datos y unidades de visualización en Preferencias del proyecto.

    No invalida los resultados FEM vigentes del modelo (solo cambia preferencias de proyecto, códigos de diseño y visualización).
    Valida categorías, bases de secciones y la aceptación real de Robot al aplicar, releyendo la configuración final.
    Devuelve {dry_run, applied, …, requested, current_snapshot, next_step? | preferences_after}.
    """
    return await on_robot(lambda s: _work_set_preferences(s, codes, units, materials_database, sections_database, dry_run))


def register_read(mcp: MCPServer) -> None:
    """Registra la herramienta de lectura de preferencias del proyecto."""
    mcp.tool(name="robot_get_preferences", title="Leer preferencias del proyecto", annotations=READ_ONLY)(robot_get_preferences)


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de escritura de preferencias del proyecto."""
    mcp.tool(name="robot_set_preferences", title="Configurar preferencias del proyecto", annotations=OVERWRITE)(robot_set_preferences)
