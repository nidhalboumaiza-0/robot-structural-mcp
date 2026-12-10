"""Lectura masiva tabular y envolventes sobre múltiples casos o combinaciones (7.1 y 7.4)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface
from ...core.connection import on_robot
from ...core.formatting import enum_name, page
from ...core.results_query import normalize_quantities, quantity_units, query_results
from ...core.schema import READ_ONLY, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection, parse_selection
from .common import _results, _supported_nodes


def resolve_bulk_cases(
    s: Session,
    cases: str | None,
    case_filter: Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"] = "ALL",
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    """Resuelve cualquier número de casos/combinaciones (incl. 100+) sin mezclar componentes no pedidos."""
    om = s.om
    srv = s.structure.Cases
    wanted: list[int] | None = None
    if cases is not None:
        seen: dict[int, None] = {}
        for a, b, step in parse_selection(cases):
            if (b - a) // step > 5000:
                raise ToolError(f"El rango de casos {a}-{b} es demasiado amplio.")
            seen.update(dict.fromkeys(range(a, b + 1, step)))
        wanted = list(seen)
    col = srv.GetAll()
    by_num: dict[int, Any] = {}
    names: dict[int, str] = {}
    for i in range(1, int(col.Count) + 1):
        c = as_iface(col.Get(i), "IRobotCase", om)
        n = int(c.Number)
        by_num[n] = c
        names[n] = str(c.Name)
    cand_nums = [n for n in wanted if n in by_num] if wanted is not None else sorted(by_num)
    selected: list[dict[str, Any]] = []
    combo_meta: dict[int, dict[str, Any]] = {}
    for num_c in cand_nums:
        c = by_num[num_c]
        ctype = enum_name(c.Type)
        if case_filter == "SIMPLE" and ctype != "SIMPLE":
            continue
        if case_filter in ("COMBINATION", "ULS", "SLS", "ALS") and ctype not in ("COMBINATION", "CODE_COMBINATION"):
            continue
        cmb_type = None
        if ctype == "COMBINATION":
            cmb = as_iface(c, "IRobotCaseCombination", om)
            cmb_type = enum_name(cmb.CombinationType)
            if case_filter in ("ULS", "SLS", "ALS") and cmb_type != case_filter:
                continue
            mngr = cmb.CaseFactors
            factors = [
                {"case": int(cf.CaseNumber), "name": names.get(int(cf.CaseNumber), ""), "factor": float(cf.Factor)}
                for j in range(1, int(mngr.Count) + 1)
                for cf in (as_iface(mngr.Get(j), "IRobotCaseFactor", om),)
            ]
            combo_meta[num_c] = {"name": names[num_c], "type": cmb_type, "factors": factors}
        selected.append({"number": num_c, "name": names[num_c], "type": ctype, "analysis": enum_name(c.AnalizeType)})
    if not selected:
        raise ToolError("No hay casos o combinaciones coincidentes con el filtro indicado.")
    return selected, combo_meta


def _select_elements(
    s: Session,
    object_type: Literal["nodes", "reactions", "bars", "panels"],
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
) -> Any:
    ot = s.om.IRobotObjectType
    if object_type == "bars":
        return bar_selection(s, selection, section, storey, structural_type)
    if object_type == "reactions":
        return _supported_nodes(s, selection)
    if object_type == "panels":
        return s.select(ot.I_OT_PANEL, selection)
    return s.select(ot.I_OT_NODE, selection)


def _work_query_results(
    s: Session,
    object_type: Literal["nodes", "reactions", "bars", "panels"],
    cases: str | None,
    case_filter: Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"],
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    quantities: list[str] | None,
    points: int,
    limit: int | None,
    offset: Offset,
) -> dict[str, Any]:
    _, status = _results(s)
    case_list, _ = resolve_bulk_cases(s, cases, case_filter)
    elem_sel = _select_elements(s, object_type, selection, section, storey, structural_type)
    if int(elem_sel.Count) == 0:
        raise ToolError("La selección no contiene ningún elemento.")
    qs = normalize_quantities(object_type, quantities)
    units = quantity_units(qs)
    all_rows, method = query_results(s, object_type, elem_sel, [c["number"] for c in case_list], qs, points=points, allow_fallback=True)
    if limit is None:
        compact = [[r["object"], r["case"], r["position"], *(r["values"].get(q) for q in qs)] for r in all_rows]
        paged: dict[str, Any] = {"total": len(all_rows), "count": len(all_rows), "offset": 0, "has_more": False}
    else:
        paged = page(len(all_rows), offset, limit, all_rows[offset : offset + limit])
        compact = [[r["object"], r["case"], r["position"], *(r["values"].get(q) for q in qs)] for r in paged.pop("items")]
    return {
        "results_status": status,
        "method": method,
        "object_type": object_type,
        "cases_count": len(case_list),
        "columns": ["object", "case", "position", *qs],
        "units": units,
        **paged,
        "rows": compact,
    }


async def robot_query_results(
    object_type: Annotated[Literal["nodes", "reactions", "bars", "panels"], Field(description="Tipo de resultado: nudos, reacciones, barras o paneles.")],
    cases: Annotated[str | None, Field(description="Casos o combinaciones (p. ej. '101to250'). Omitir = usa case_filter.")] = None,
    case_filter: Annotated[Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"], Field(description="Filtro si se omite 'cases'.")] = "ALL",
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    quantities: Annotated[list[str] | None, Field(description="Magnitudes concretas (UX..RZ, REAC_FX..MZ, FX..MZ, STRESS_MAX/MIN, MXX..QYY). Omitir = todas las del tipo.")] = None,
    points: Annotated[int, Field(ge=2, le=11, description="Estaciones por barra (solo object_type='bars').")] = 3,
    limit: Annotated[int, Field(ge=1, le=50000, description="Filas por página (hasta 50000 para lectura masiva).")] = 500,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Consulta masiva de resultados con Results.Query y paginación interna en tabla compacta."""
    return await on_robot(
        lambda s: _work_query_results(s, object_type, cases, case_filter, selection, section, storey, structural_type, quantities, points, limit, offset)
    )


def _work_get_envelope(
    s: Session,
    object_type: Literal["nodes", "reactions", "bars", "panels"],
    cases: str | None,
    case_filter: Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"],
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    quantities: list[str] | None,
    points: int,
    limit: int | None,
    offset: Offset,
) -> dict[str, Any]:
    _, status = _results(s)
    case_list, combo_meta = resolve_bulk_cases(s, cases, case_filter)
    elem_sel = _select_elements(s, object_type, selection, section, storey, structural_type)
    if int(elem_sel.Count) == 0:
        raise ToolError("La selección no contiene ningún elemento.")
    qs = normalize_quantities(object_type, quantities)
    units = quantity_units(qs)
    all_rows, base_method = query_results(s, object_type, elem_sel, [c["number"] for c in case_list], qs, points=points, allow_fallback=True)
    grouped: dict[int, dict[str, dict[str, Any]]] = {}
    for row in all_rows:
        oid, cid, pos = int(row["object"]), int(row["case"]), row["position"]
        obj_env = grouped.setdefault(oid, {})
        for q in qs:
            val = row["values"].get(q)
            if val is None:
                continue
            slot = obj_env.get(q)
            if slot is None:
                obj_env[q] = {
                    "unit": units[q],
                    "max": {"value": val, "case": cid, "position": pos},
                    "min": {"value": val, "case": cid, "position": pos},
                }
            else:
                if val > slot["max"]["value"]:
                    slot["max"] = {"value": val, "case": cid, "position": pos}
                if val < slot["min"]["value"]:
                    slot["min"] = {"value": val, "case": cid, "position": pos}
    ordered_ids = [int(elem_sel.Get(i)) for i in range(1, int(elem_sel.Count) + 1) if int(elem_sel.Get(i)) in grouped]
    sliced = ordered_ids if limit is None else ordered_ids[offset : offset + limit]
    items = [{"object": oid, "envelopes": grouped[oid]} for oid in sliced]
    paged_meta = (
        {"total": len(ordered_ids), "count": len(items), "offset": 0, "has_more": False, "items": items}
        if limit is None
        else page(len(ordered_ids), offset, limit, items)
    )
    return {
        "results_status": status,
        "method": f"python_envelope_over_{base_method}",
        "envelope_note": "Robot Extremes solo devuelve el máximo global de toda la selección; la envolvente por objeto se calcula en Python sobre la consulta masiva.",
        "object_type": object_type,
        "cases_evaluated": len(case_list),
        "combinations_components": combo_meta or None,
        "units": units,
        **paged_meta,
    }


async def robot_get_envelope(
    object_type: Annotated[Literal["nodes", "reactions", "bars", "panels"], Field(description="Tipo de objeto: nodes, reactions, bars o panels.")],
    cases: Annotated[str | None, Field(description="Casos o combinaciones (p. ej. '101to250'). Omitir = usa case_filter.")] = None,
    case_filter: Annotated[Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"], Field(description="Filtro por tipo de combinación/caso si se omite 'cases'.")] = "ULS",
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    quantities: Annotated[list[str] | None, Field(description="Magnitudes a envolver. Omitir = todas las del tipo.")] = None,
    points: Annotated[int, Field(ge=2, le=11, description="Estaciones por barra (solo 'bars').")] = 3,
    limit: Annotated[int, Field(ge=1, le=2000, description="Objetos por página.")] = 200,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Envolvente máxima y mínima por elemento y magnitud sobre cualquier número de combinaciones (sin doble conteo)."""
    return await on_robot(
        lambda s: _work_get_envelope(s, object_type, cases, case_filter, selection, section, storey, structural_type, quantities, points, limit, offset)
    )


def register_bulk(mcp: MCPServer) -> None:
    """Registra las herramientas masivas de consulta y envolvente."""
    mcp.tool(name="robot_query_results", title="Consulta masiva de resultados", annotations=READ_ONLY)(robot_query_results)
    mcp.tool(name="robot_get_envelope", title="Envolvente por elemento y magnitud", annotations=READ_ONLY)(robot_get_envelope)
