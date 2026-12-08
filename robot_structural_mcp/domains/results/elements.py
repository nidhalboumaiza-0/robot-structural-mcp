"""Lectura de resultados por elemento: reacciones, desplazamientos, esfuerzos y flechas."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import num, page, window
from ...core.results_query import query_results
from ...core.schema import READ_ONLY, Cases, Limit, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection
from ...engineering.deflection import DEFLECTION_STATIONS, max_absolute_deflection_z
from .common import MAX_READS, _cases, _check_budget, _displacement_dict, _force_dict, _results, _supported_nodes


def _force_from_row(vals: dict[str, Any], prefix: str = "") -> dict[str, float]:
    return {
        f"{name.lower()}_{'kn' if name[0] == 'F' else 'knm'}": vals[f"{prefix}{name}"]
        for name in ("FX", "FY", "FZ", "MX", "MY", "MZ")
    }


def _disp_from_row(vals: dict[str, Any]) -> dict[str, float]:
    return {
        f"{name.lower()}_{'mm' if name[0] == 'U' else 'rad'}": vals[name]
        for name in ("UX", "UY", "UZ", "RX", "RY", "RZ")
    }


def _try_elements_bulk(
    s: Session,
    object_type: Literal["reactions", "nodes", "bars"],
    elem_ids: list[int],
    case_ids: list[int],
    *,
    points: int = 3,
) -> list[dict[str, Any]] | None:
    ot = s.om.IRobotObjectType
    sel = s.structure.Selections.Create(ot.I_OT_BAR if object_type == "bars" else ot.I_OT_NODE)
    for oid in elem_ids:
        sel.AddOne(int(oid))
    try:
        rows, _ = query_results(s, object_type, sel, case_ids, None, points=points, allow_fallback=False)
        return rows
    except ToolError:
        return None


def _work_reactions(s: Session, cases: str, selection: Selection, limit: Limit, offset: Offset) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases)
    col = s.structure.Nodes.GetMany(_supported_nodes(s, selection))
    total = col.Count
    indexes = window(total, offset, limit)
    node_ids = [int(s.om.IRobotNode(col.Get(i)).Number) for i in indexes]
    case_ids = [c["number"] for c in case_list]
    reactions = res.Nodes.Reactions
    items: list[dict[str, Any]] = []
    method = "direct"
    if len(indexes) * len(case_list) > MAX_READS:
        rows = _try_elements_bulk(s, "reactions", node_ids, case_ids)
        if rows is None:
            _check_budget(len(indexes), len(case_list), "nudos apoyados")
        method = "robot_query"
        by_pair = {(int(r["object"]), int(r["case"])): _force_from_row(r["values"], "REAC_") for r in rows}  # type: ignore[union-attr]
        for node in node_ids:
            items.append({"node": node, "by_case": [{"case": cid, **by_pair[(node, cid)]} for cid in case_ids if (node, cid) in by_pair]})
    else:
        for node in node_ids:
            by_case = [{"case": c["number"], **_force_dict(reactions.Value(node, c["number"]))} for c in case_list]
            items.append({"node": node, "by_case": by_case})
    totals = []
    for c in case_list:
        total_reaction = reactions.Sum(c["number"])
        totals.append(
            {
                "case": c["number"],
                "sum_fx_kn": num(total_reaction.FX / 1e3, 3),
                "sum_fy_kn": num(total_reaction.FY / 1e3, 3),
                "sum_fz_kn": num(total_reaction.FZ / 1e3, 3),
            }
        )
    return {"results_status": status, "method": method, "cases": case_list, "totals": totals, **page(total, offset, limit, items)}


async def robot_get_reactions(
    cases: Cases,
    selection: Selection = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Reacciones en los nudos apoyados (ejes globales, kN y kN·m) y su suma por caso.

    Devuelve {results_status, cases:[{number, name, analysis}], totals:[{case, sum_fx_kn,
    sum_fy_kn, sum_fz_kn}], total, count, offset, has_more, next_offset?,
    items:[{node, by_case:[{case, fx_kn, fy_kn, fz_kn, mx_knm, my_knm, mz_knm}]}]}.
    'totals' es la suma de reacciones de toda la estructura: en casos de gravedad sum_fz_kn
    es el peso aplicado; en casos sísmicos sum_fx_kn / sum_fy_kn es el cortante basal del caso.
    FZ positivo = hacia arriba. 'selection' filtra nudos; por defecto, todos los apoyados.
    'totals' no depende de la paginación: si solo quieres el peso o el cortante basal,
    llama con limit=1.
    """
    return await on_robot(lambda s: _work_reactions(s, cases, selection, limit, offset))


def _work_node_displacements(s: Session, cases: str, selection: Selection, limit: Limit, offset: Offset) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases)
    col = s.structure.Nodes.GetMany(s.select(s.om.IRobotObjectType.I_OT_NODE, selection))
    total = col.Count
    indexes = window(total, offset, limit)
    node_ids = [int(s.om.IRobotNode(col.Get(i)).Number) for i in indexes]
    case_ids = [c["number"] for c in case_list]
    items: list[dict[str, Any]] = []
    method = "direct"
    if len(indexes) * len(case_list) > MAX_READS:
        rows = _try_elements_bulk(s, "nodes", node_ids, case_ids)
        if rows is None:
            _check_budget(len(indexes), len(case_list), "nudos")
        method = "robot_query"
        by_pair = {(int(r["object"]), int(r["case"])): _disp_from_row(r["values"]) for r in rows}  # type: ignore[union-attr]
        for node in node_ids:
            items.append({"node": node, "by_case": [{"case": cid, **by_pair[(node, cid)]} for cid in case_ids if (node, cid) in by_pair]})
    else:
        displacements = res.Nodes.Displacements
        for node in node_ids:
            by_case = [{"case": c["number"], **_displacement_dict(displacements.Value(node, c["number"]))} for c in case_list]
            items.append({"node": node, "by_case": by_case})
    return {"results_status": status, "method": method, "cases": case_list, **page(total, offset, limit, items)}


async def robot_get_node_displacements(
    cases: Cases,
    selection: Selection = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Desplazamientos (mm) y giros (rad) de nudos en ejes globales, por caso.

    Devuelve {results_status, cases, total, count, offset, has_more, next_offset?,
    items:[{node, by_case:[{case, ux_mm, uy_mm, uz_mm, rx_rad, ry_rad, rz_rad}]}]}.
    Son los valores del caso tal como se analizó, sin amplificar. Para el máximo de toda
    la estructura usa robot_get_result_extremes; para derivas, robot_get_storey_results.
    """
    return await on_robot(lambda s: _work_node_displacements(s, cases, selection, limit, offset))


def _work_bar_forces(
    s: Session,
    cases: str,
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    points: int,
    limit: Limit,
    offset: Offset,
) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases)
    col = s.structure.Bars.GetMany(bar_selection(s, selection, section, storey, structural_type))
    total = col.Count
    indexes = window(total, offset, limit)
    bar_ids = [int(s.om.IRobotBar(col.Get(i)).Number) for i in indexes]
    case_ids = [c["number"] for c in case_list]
    items: list[dict[str, Any]] = []
    method = "direct"
    if len(indexes) * len(case_list) * points > MAX_READS:
        rows = _try_elements_bulk(s, "bars", bar_ids, case_ids, points=points)
        if rows is None:
            _check_budget(len(indexes), len(case_list) * points, "barras")
        method = "robot_query"
        grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for r in rows:  # type: ignore[union-attr]
            key = (int(r["object"]), int(r["case"]))
            grouped.setdefault(key, []).append({"x": num(float(r["position"] or 0.0), 3), **_force_from_row(r["values"])})
        for bar in bar_ids:
            by_case = [{"case": cid, "stations": sorted(grouped.get((bar, cid), []), key=lambda st: st["x"])} for cid in case_ids]
            items.append({"bar": bar, "by_case": by_case})
    else:
        forces = res.Bars.Forces
        stations = [k / (points - 1) for k in range(points)]
        for bar in bar_ids:
            by_case = [
                {"case": c["number"], "stations": [{"x": num(x, 3), **_force_dict(forces.Value(bar, c["number"], x))} for x in stations]}
                for c in case_list
            ]
            items.append({"bar": bar, "by_case": by_case})
    return {"results_status": status, "method": method, "cases": case_list, **page(total, offset, limit, items)}


async def robot_get_bar_forces(
    cases: Cases,
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    points: Annotated[
        int, Field(ge=2, le=11, description="Estaciones por barra, equiespaciadas de 0 a 1 (2 = solo extremos).")
    ] = 3,
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Esfuerzos internos de barras en ejes locales (kN y kN·m), por caso y estación.

    Devuelve {results_status, cases, total, count, offset, has_more, next_offset?,
    items:[{bar, by_case:[{case, stations:[{x, fx_kn, fy_kn, fz_kn, mx_knm, my_knm, mz_knm}]}]}]}.
    x es la posición relativa (0 = nudo inicial, 1 = nudo final; cuáles son, en
    robot_list_bars: en una columna el inicial suele ser la base). Convención de Robot:
    FX > 0 = compresión; MY = flexión principal por gravedad (alrededor del eje local y;
    negativa en apoyos, positiva en vano), MZ = flexión lateral; FZ = cortante vertical,
    FY = cortante lateral; MX = torsión. En casos espectrales el signo no es físico: usa el
    valor absoluto o las combinaciones. Cada estación cuesta una lectura lenta: para
    máximos de muchas barras usa robot_get_result_extremes.
    """
    return await on_robot(lambda s: _work_bar_forces(s, cases, selection, section, storey, structural_type, points, limit, offset))


def _deflection_case_row(
    bar_num: int,
    start_node: int,
    end_node: int,
    start_pt: tuple[float, float, float],
    end_pt: tuple[float, float, float],
    gamma: float,
    length: float,
    case_num: int,
    reference: str,
    limit_ratio: float | None,
    deflections: Any,
    disp_fn: Any,
) -> tuple[dict[str, Any], float]:
    value = deflections.MaxValue(bar_num, case_num)
    x_abs: float | None = None
    if reference == "absolute":
        da, db = disp_fn(start_node, case_num), disp_fn(end_node, case_num)
        station_uz = [(x, float(deflections.Value(bar_num, case_num, x).UZ)) for x in DEFLECTION_STATIONS]
        uz, x_abs = max_absolute_deflection_z(station_uz, da, db, start_pt, end_pt, gamma)
    else:
        uz = abs(value.UZ)
    row: dict[str, Any] = {"case": case_num, "uz_mm": num(uz * 1e3, 3), "uy_mm": num(abs(value.UY) * 1e3, 3), "x_uz": num(value.PosUZ, 3)}
    if x_abs is not None:
        row["x_uz_absolute"] = num(x_abs, 3)
    row["l_over_uz"] = num(length / uz, 0) if uz > 1e-9 else None
    if limit_ratio:
        row["passes"] = uz <= length / limit_ratio
    return row, uz


def _work_bar_deflections(
    s: Session,
    cases: str,
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    limit_ratio: float | None,
    reference: str,
    limit: Limit,
    offset: Offset,
) -> dict[str, Any]:
    om = s.om
    res, status = _results(s)
    case_list = _cases(s, cases)
    col = s.structure.Bars.GetMany(bar_selection(s, selection, section, storey, structural_type))
    total = col.Count
    indexes = window(total, offset, limit)
    _check_budget(len(indexes), len(case_list) * (14 if reference == "absolute" else 1) + 2, "barras")
    nodes, deflections = s.structure.Nodes, res.Bars.Deflections
    displacements = res.Nodes.Displacements if reference == "absolute" else None
    node_coords: dict[int, tuple[float, float, float]] = {}
    node_disp: dict[tuple[int, int], tuple[float, float, float]] = {}

    def coords(node_num: int) -> tuple[float, float, float]:
        if node_num not in node_coords:
            node = om.IRobotNode(nodes.Get(node_num))
            node_coords[node_num] = (float(node.X), float(node.Y), float(node.Z))
        return node_coords[node_num]

    def disp(node_num: int, case_num: int) -> tuple[float, float, float]:
        if (node_num, case_num) not in node_disp:
            d = displacements.Value(node_num, case_num)  # type: ignore[union-attr]
            node_disp[(node_num, case_num)] = (float(d.UX), float(d.UY), float(d.UZ))
        return node_disp[(node_num, case_num)]

    items, worst = [], None
    for i in indexes:
        bar = om.IRobotBar(col.Get(i))
        start_pt, end_pt = coords(int(bar.StartNode)), coords(int(bar.EndNode))
        length = math.dist(start_pt, end_pt)
        gamma = float(getattr(bar, "Gamma", 0.0) or 0.0) if reference == "absolute" else 0.0
        by_case = []
        for c in case_list:
            row, uz = _deflection_case_row(
                bar.Number, int(bar.StartNode), int(bar.EndNode), start_pt, end_pt, gamma, length,
                c["number"], reference, limit_ratio, deflections, disp,
            )  # fmt: skip
            by_case.append(row)
            if uz > 0 and (worst is None or length / uz < worst["l_over_uz"]):
                worst = {"bar": bar.Number, "case": c["number"], "uz_mm": row["uz_mm"], "l_over_uz": row["l_over_uz"]}
        items.append({"bar": bar.Number, "length_m": num(length, 3), "by_case": by_case})
    out = {"results_status": status, "reference": reference, "cases": case_list, **page(total, offset, limit, items)}
    if worst:
        out["worst"] = worst  # de esta página
    return out


async def robot_get_bar_deflections(
    cases: Cases,
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    limit_ratio: Annotated[
        float | None, Field(gt=0, description="Denominador del límite L/n a comprobar (ACI 24.2.2: 240, 360 o 480). Omitir = no se comprueba.")
    ] = None,
    reference: Annotated[
        Literal["chord", "absolute"],
        Field(
            description="'chord' (por defecto) = respecto a la cuerda entre extremos deformados (vigas biapoyadas/continuas). "
            "'absolute' = UZ(x) + desplazamiento de extremos en eje local z interpolado en x, evaluado en 11 estaciones (0..1, voladizos)."
        ),
    ] = "chord",
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Flecha máxima de cada barra (mm) en ejes locales, por caso.

    Con reference='chord' (por defecto), mide respecto a la cuerda que une los extremos deformados:
    es la que corresponde en vigas entre apoyos o columnas para comparar con L/240, L/360 o L/480.
    Con reference='absolute', consulta Deflections.Value(barra, caso, x) en 11 estaciones
    equiespaciadas (0, 0.1 … 1), suma en cada una el desplazamiento nodal de los extremos
    proyectado sobre el eje local z de la barra (con bar.Gamma) e interpolado en x, y devuelve
    el máximo |absolute(x)| y su posición x_uz_absolute: úsalo en voladizos para obtener el
    desplazamiento real de la punta o en vigas sobre apoyos deformables.
    Devuelve {results_status, reference, cases, total, count, offset, has_more, next_offset?,
    items:[{bar, length_m, by_case:[{case, uz_mm, uy_mm, x_uz, x_uz_absolute?, l_over_uz,
    passes?}]}], worst?}. uz es la flecha en el eje local z (vertical en vigas), uy la lateral;
    x_uz la posición relativa (0-1) del máximo respecto a la cuerda y x_uz_absolute (cuando
    reference='absolute') la estación del máximo absoluto; l_over_uz = L/|uz|. Es la flecha
    elástica inmediata con la rigidez del modelo: para la diferida (ACI 24.2.4) multiplica la
    parte permanente por ξ/(1+50ρ'). Usa una combinación de servicio (SLS) o los casos por
    separado. Para limitarla a vigas, structural_type='BEAM'.
    """
    return await on_robot(
        lambda s: _work_bar_deflections(s, cases, selection, section, storey, structural_type, limit_ratio, reference, limit, offset)
    )


def register_elements(mcp: MCPServer) -> None:
    """Registra reacciones, desplazamientos de nudos, esfuerzos y flechas de barras."""
    mcp.tool(name="robot_get_reactions", title="Reacciones en apoyos", annotations=READ_ONLY)(robot_get_reactions)
    mcp.tool(name="robot_get_node_displacements", title="Desplazamientos de nudos", annotations=READ_ONLY)(robot_get_node_displacements)
    mcp.tool(name="robot_get_bar_forces", title="Esfuerzos en barras", annotations=READ_ONLY)(robot_get_bar_forces)
    mcp.tool(name="robot_get_bar_deflections", title="Flechas de vigas", annotations=READ_ONLY)(robot_get_bar_deflections)
