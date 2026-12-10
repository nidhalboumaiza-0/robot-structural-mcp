"""Herramientas de solo lectura del dominio de cargas: casos, combinaciones y cargas aplicadas."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface
from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page
from ...core.labels import generated_records as _generated_records
from ...core.schema import READ_ONLY, Limit, Offset
from ...core.session import Session, canonical_selection
from .masses import read_mass_case_summary

_CASE_KIND = {"SIMPLE": "simple", "COMBINATION": "combination", "CODE_COMBINATION": "code_combination", "MOBILE": "mobile"}

# Tipo de carga de Robot -> (enumeración de sus valores, unidades de las componentes P/F/M/C)
_LOAD_VALUES = {
    "NODE_FORCE": ("IRobotNodeForceRecordValues", "F kN, C (momento) kN·m"),
    "NODE_DISPLACEMENT": ("IRobotNodeDisplacementRecordValues", "U mm, R mrad"),
    "BAR_FORCE_CONCENTRATED": ("IRobotBarForceConcentrateRecordValues", "F kN, C (momento) kN·m; X posición"),
    "BAR_MOMENT_DISTRIBUTED": ("IRobotBarMomentDistributedRecordValues", "M kN·m/m"),
    "BAR_UNIFORM": ("IRobotBarUniformRecordValues", "P kN/m"),
    "BAR_TRAPEZOIDALE": ("IRobotBarTrapezoidaleRecordValues", "P kN/m; X1, X2 posiciones"),
    "BAR_THERMAL": ("IRobotBarThermalRecordValues", "ΔT °C"),
    "DEAD": ("IRobotDeadRecordValues", "X, Y, Z = coeficiente y sentido del peso propio"),
    "BAR_DEAD": ("IRobotBarDeadRecordValues", "X, Y, Z = coeficiente y sentido del peso propio"),
    "UNIFORM": ("IRobotUniformRecordValues", "P kN/m²"),
    "IN_CONTOUR": ("IRobotInContourRecordValues", "P kN/m²"),
    "IN_3_POINTS": ("IRobotIn3PointsRecordValues", "P kN/m²"),
    "PRESSURE": ("IRobotPressureRecordValues", "P kN/m², γ kN/m³, H m"),
    "SURFACE_ON_OBJECT": ("IRobotSurfaceOnObjectRecordValues", "P kN/m²"),
    "LINEAR_ON_EDGES": ("IRobotLinearOnEdgesRecordValues", "P kN/m, M kN·m/m"),
    "LINEAR_3D": ("IRobotLinear3DRecordValues", "P kN/m, M kN·m/m"),
    "NODE_FORCE_IN_POINT": ("IRobotNodeForceInPointRecordValues", "F kN, M kN·m"),
    "MASS_ACTIVATION": ("IRobotMassActivationRecordValues", "conversión carga->masa (CASE_NUM, FACTOR)"),
    "NODE_FORCE_MASS": ("IRobotNodeForceRecordValues", "F/masa t (1 t = 1000 kg)"),
    "BAR_UNIFORM_MASS": ("IRobotBarUniformRecordValues", "P/masa t/m (1 t/m = 1000 kg/m)"),
}
_FORCE_VALUE = re.compile(r"^[PFMC][XYZ]\d?$")  # componentes en N, N/m o N/m² -> se pasan a k
_DISPLACEMENT_VALUE = re.compile(r"^[UR][XYZ]$")  # m -> mm y rad -> mrad


def _work_list_load_cases(s: Session, kind: str, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    col = s.structure.Cases.GetAll()
    matched = []
    for i in range(1, col.Count + 1):
        case = as_iface(col.Get(i), "IRobotCase", om)
        case_kind = _CASE_KIND.get(enum_name(case.Type), "other")
        if kind == "all" or case_kind == kind or (kind == "combination" and case_kind == "code_combination"):
            matched.append((case, case_kind))
    items = []
    for case, case_kind in matched[offset : offset + limit]:
        item: dict[str, Any] = {
            "number": case.Number,
            "name": str(case.Name),
            "kind": case_kind,
            "nature": enum_name(case.Nature),
            "analysis": enum_name(case.AnalizeType),
        }
        if item["nature"].lstrip("-").isdigit():  # p. ej. el caso modal no tiene naturaleza
            item["nature"] = "UNDEFINED"
        if case_kind == "simple":
            records = as_iface(case, "IRobotSimpleCase", om).Records
            generated = _generated_records(om, records)
            item["load_records"] = records.Count - len(generated)
            item["generated_records"] = len(generated)
        items.append(item)
    out = page(len(matched), offset, limit, items)
    mass_info = read_mass_case_summary(s)
    if mass_info.get("available"):
        out["mass_case"] = mass_info
    return out


async def robot_list_load_cases(
    kind: Annotated[
        Literal["all", "simple", "combination"],
        Field(description="'simple' = casos básicos (PP, CM, CV, sismo…); 'combination' = combinaciones; 'all' = todo."),
    ] = "all",
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista casos de carga: número, nombre, naturaleza y tipo de análisis.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, name, kind,
    nature (PERMANENT | LIVE | WIND | SNOW | SEISMIC…), analysis
    (STATIC_LINEAR | DYNAMIC_MODAL | DYNAMIC_SPECTRAL | COMB…), load_records?, generated_records?}]}.
    load_records es el número de cargas definidas por el usuario en un caso simple (las de
    robot_list_loads); generated_records, las que Robot genera al repartir paneles a barras.
    Los factores de las combinaciones están en robot_list_combinations.
    """
    return await on_robot(lambda s: _work_list_load_cases(s, kind, limit, offset))


def _work_list_combinations(s: Session, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    col = s.structure.Cases.GetAll()
    names: dict[int, str] = {}
    combos = []
    for i in range(1, col.Count + 1):
        case = as_iface(col.Get(i), "IRobotCase", om)
        names[case.Number] = str(case.Name)
        if enum_name(case.Type) == "COMBINATION":
            combos.append(case)
    items = []
    for case in combos[offset : offset + limit]:
        combo = as_iface(case, "IRobotCaseCombination", om)
        mngr = combo.CaseFactors
        factors = [
            {"case": cf.CaseNumber, "case_name": names.get(cf.CaseNumber, ""), "factor": num(cf.Factor, 4)}
            for j in range(1, mngr.Count + 1)
            for cf in (as_iface(mngr.Get(j), "IRobotCaseFactor", om),)
        ]
        items.append(
            {
                "number": combo.Number,
                "name": str(combo.Name),
                "combination_type": enum_name(combo.CombinationType),
                "nature": enum_name(combo.Nature),
                "quadratic": bool(combo.Quadratic),
                "factors": factors,
                "expression": " + ".join(f"{f['factor']:g}·{f['case_name'] or f['case']}" for f in factors),
            }
        )
    return page(len(combos), offset, limit, items)


async def robot_list_combinations(limit: Limit = 100, offset: Offset = 0) -> dict[str, Any]:
    """Lista las combinaciones manuales con sus factores por caso.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, name,
    combination_type (ULS | SLS | ALS…), nature, quadratic, factors:[{case, case_name, factor}],
    expression}]}. expression es legible: '1.2·PP + 1.6·CV'. No incluye las combinaciones
    automáticas de reglamento (aparecen en robot_list_load_cases como code_combination).
    """
    return await on_robot(lambda s: _work_list_combinations(s, limit, offset))


def _describe_record(om: Any, record: Any, index: int, generated: set[int]) -> dict[str, Any]:
    kind = enum_name(record.Type)
    item: dict[str, Any] = {"index": index, "type": kind}
    if index in generated:
        item["generated"] = True
    try:
        item["object_type"] = enum_name(record.ObjectType)
        item["objects"] = canonical_selection(str(record.Objects.ToText())) or None
        item["objects_count"] = int(record.Objects.Count)
    except Exception:  # p. ej. el registro de espectro de un caso sísmico: Robot da E_FAIL
        item["objects"] = None
    if str(record.Description):
        item["description"] = str(record.Description)
    if kind in _LOAD_VALUES:
        enum, item["units"] = _LOAD_VALUES[kind]
        values = {}
        members = getattr(om, enum, None)
        if members is not None:
            for name in (n for n in dir(members) if n.startswith("I_")):
                short = name.split("_", 2)[-1]  # I_NFRV_FX -> FX
                value = float(record.GetValue(int(getattr(members, name))))
                if value:
                    if _FORCE_VALUE.match(short) or (kind == "PRESSURE" and short == "RO"):
                        scaled = value / 1e3
                    elif kind == "NODE_DISPLACEMENT" and _DISPLACEMENT_VALUE.match(short):
                        scaled = value * 1e3
                    else:
                        scaled = value
                    values[short] = num(scaled, 4)
        item["values"] = values
    if kind == "BAR_TRAPEZOIDALE":  # su forma va por puntos; GetValue da 0 en PX1..PZ2
        trapezoid = om.IRobotLoadRecordBarTrapezoidal(record)
        points = []
        for point in range(1, trapezoid.PointCount + 1):
            px, py, pz, x = trapezoid.GetPoint(point, 0.0, 0.0, 0.0, 0.0)[-4:]
            points.append({"x": num(x, 4), "px": num(px / 1e3, 4), "py": num(py / 1e3, 4), "pz": num(pz / 1e3, 4)})
        item["points"] = points
    elif kind in ("IN_3_POINTS", "PRESSURE"):
        try:
            r3 = om.IRobotLoadRecordIn3Points(record)
            item["points"] = [
                {"x": num(x), "y": num(y), "z": num(z)}
                for idx in range(1, 4)
                for x, y, z in (r3.GetPoint(idx, 0.0, 0.0, 0.0)[-3:],)
            ]
        except Exception:
            pass
    elif kind == "IN_CONTOUR":
        try:
            rc = om.IRobotLoadRecordInContour(record)
            npts = int(item.get("values", {}).get("NPOINTS", 0))
            if npts >= 3:
                item["contour"] = [
                    [num(x), num(y), num(z)]
                    for idx in range(1, npts + 1)
                    for x, y, z in (rc.GetContourPoint(idx, 0.0, 0.0, 0.0)[-3:],)
                ]
        except Exception:
            pass
    elif kind == "LINEAR_3D":
        try:
            rl = om.IRobotLoadRecordLinear3D(record)
            item["points"] = [
                {"x": num(x), "y": num(y), "z": num(z)}
                for idx in (1, 2)
                for x, y, z in (rl.GetPoint(idx, 0.0, 0.0, 0.0)[-3:],)
            ]
        except Exception:
            pass
    elif kind in ("NODE_FORCE_IN_POINT", "POINT_AUXILIARY"):
        try:
            x, y, z = record.GetPoint(1, 0.0, 0.0, 0.0)[-3:]
            item["point"] = {"x": num(x), "y": num(y), "z": num(z)}
        except Exception:
            pass
    return item


def _work_list_loads(s: Session, case: int, include_generated: bool, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    cases = s.structure.Cases
    if not cases.Exist(case):
        raise ToolError(f"No existe el caso {case}. Consulta robot_list_load_cases.")
    robot_case = as_iface(cases.Get(case), "IRobotCase", om)
    if enum_name(robot_case.Type) != "SIMPLE":
        raise ToolError(f"El caso {case} es una combinación; sus factores están en robot_list_combinations.")
    records = as_iface(robot_case, "IRobotSimpleCase", om).Records
    generated = _generated_records(om, records)
    chosen = [i for i in range(1, records.Count + 1) if include_generated or i not in generated]
    items = [_describe_record(om, as_iface(records.Get(idx), "IRobotLoadRecord", om), idx, generated) for idx in chosen[offset : offset + limit]]
    out = page(len(chosen), offset, limit, items)
    head = {"number": case, "name": str(robot_case.Name), "nature": enum_name(robot_case.Nature)}
    out_res = {"case": head, "generated_count": len(generated), **out}
    mass_info = read_mass_case_summary(s)
    if mass_info.get("available") and (mass_info["conversions"] or mass_info["direct_masses"]):
        out_res["mass_case"] = mass_info
    return out_res


async def robot_list_loads(
    case: Annotated[int, Field(ge=1, description="Número de un caso simple (ver robot_list_load_cases).")],
    include_generated: Annotated[
        bool,
        Field(description="true = incluir también las cargas que Robot genera al repartir paneles a barras."),
    ] = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista las cargas (registros) de un caso simple: tipo, elementos cargados y valores.

    Por defecto solo las definidas por el usuario, como la tabla de cargas de Robot. Robot
    genera además una carga BAR_UNIFORM por viga al repartir la carga de los paneles de reparto
    (generated_count dice cuántas); son la misma carga ya repartida: sumarlas a la del panel la
    cuenta dos veces. Devuelve {case:{number, name, nature}, generated_count, total, count,
    offset, has_more, next_offset?, items:[{index, type, generated?, object_type?, objects,
    objects_count?, description?, units?, values?, points?}]}. index es la posición del registro
    en Robot. points (solo BAR_TRAPEZOIDALE): [{x, px, py, pz}] vértices de la carga en kN/m;
    x relativa (0-1) si values.RELATIVE = 1, si no en m.
    objects es null si el registro no tiene elementos legibles (p. ej. el espectro de un caso
    sísmico, que trae su nombre en description y un type numérico).
    type: NODE_FORCE, BAR_UNIFORM, BAR_TRAPEZOIDALE, BAR_FORCE_CONCENTRATED, DEAD / BAR_DEAD (peso propio),
    UNIFORM (superficial en paneles), IN_CONTOUR, SURFACE_ON_OBJECT, LINEAR_ON_EDGES… values trae
    solo las componentes distintas de 0, con fuerzas en kN (por m o por m² según 'units'); los
    demás tipos se listan sin values. Ejes globales salvo que values incluya LOCAL / LOCAL_SYSTEM
    = 1. Sirve para auditar un caso: cargas que faltan, duplicadas o con signo equivocado (Z
    negativo = hacia abajo). Para el total aplicado usa robot_get_reactions (sum_fz_kn).
    """
    return await on_robot(lambda s: _work_list_loads(s, case, include_generated, limit, offset))


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de cargas y combinaciones."""
    mcp.tool(name="robot_list_load_cases", title="Listar casos de carga", annotations=READ_ONLY)(robot_list_load_cases)
    mcp.tool(name="robot_list_combinations", title="Listar combinaciones de carga", annotations=READ_ONLY)(robot_list_combinations)
    mcp.tool(name="robot_list_loads", title="Listar cargas de un caso", annotations=READ_ONLY)(robot_list_loads)
