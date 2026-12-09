"""Dimensionamiento de zapatas aisladas rectangulares a partir de reacciones (8.4)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import num, page
from ...core.labels import section_item
from ...core.results_query import query_results
from ...core.schema import READ_ONLY, Cases, Limit, Offset, Selection
from ...core.session import Session
from ...engineering.footings import size_footing
from ..results.common import _cases, _results

_FOOTING_API_NOTE = (
    "Las interfaces IRConcrFooting* figuran en docs/robotom_api_summary.md sin métodos de creación/cálculo "
    "expandidos en docs/api_inventory.md; el dimensionamiento se calcula en Python (EC7 + EC2 §6.4) con reacciones de Robot."
)


def _support_nodes(s: Session, selection: Selection) -> tuple[list[int], Any]:
    om = s.om
    if selection:
        sel = s.select(om.IRobotObjectType.I_OT_NODE, selection)
    else:
        ps = getattr(om.IRobotPredefinedSelection, "I_PS_NODE_SUPPORTED", None)
        sel = s.structure.Selections.CreatePredefined(ps) if ps is not None else s.structure.Selections.CreateFull(om.IRobotObjectType.I_OT_NODE)
    nodes = []
    for i in range(1, int(sel.Count) + 1):
        nid = int(sel.Get(i))
        nd = om.IRobotNode(s.structure.Nodes.Get(nid))
        if nd.HasLabel(om.IRobotLabelType.I_LT_SUPPORT) or selection:
            nodes.append(nid)
    return nodes, sel


def _infer_column_dims(s: Session, node_ids: list[int], default_cx: float, default_cy: float) -> dict[int, tuple[float, float]]:
    om = s.om
    lt = om.IRobotLabelType.I_LT_BAR_SECTION
    dims: dict[int, tuple[float, float]] = {}
    targets = set(node_ids)
    try:
        bars = s.structure.Bars.GetAll()
    except Exception:
        return dims
    sec_cache: dict[str, tuple[float, float] | None] = {}
    for i in range(1, int(bars.Count) + 1):
        bar = om.IRobotBar(bars.Get(i))
        n1, n2 = int(bar.StartNode), int(bar.EndNode)
        hit = targets & {n1, n2}
        if not hit or not bar.HasLabel(lt):
            continue
        sname = str(bar.GetLabelName(lt))
        if sname not in sec_cache:
            info = section_item(s, s.structure.Labels.Get(lt, sname))
            sec_cache[sname] = (
                (float(info["b_cm"]) / 100.0, float(info["h_cm"]) / 100.0)
                if "b_cm" in info and "h_cm" in info
                else None
            )
        val = sec_cache[sname]
        if val is not None:
            for nid in hit:
                dims.setdefault(nid, (max(0.2, val[0]), max(0.2, val[1])))
    for nid in node_ids:
        dims.setdefault(nid, (default_cx, default_cy))
    return dims


def _tuple_from_row(vals: dict[str, Any]) -> tuple[float, float, float, float, float]:
    # Reacción en apoyo Robot: FZ > 0 hacia arriba equilibra compresión N en la zapata
    n_kn = float(vals.get("REAC_FZ", 0.0))
    mx_knm = float(vals.get("REAC_MX", 0.0))
    my_knm = float(vals.get("REAC_MY", 0.0))
    hx_kn = float(vals.get("REAC_FX", 0.0))
    hy_kn = float(vals.get("REAC_FY", 0.0))
    return (n_kn, mx_knm, my_knm, hx_kn, hy_kn)


def _pick_governing(
    by_case: dict[int, tuple[float, float, float, float, float]], case_ids: list[int]
) -> tuple[int, tuple[float, float, float, float, float]]:
    def score(t: tuple[float, float, float, float, float]) -> float:
        return abs(t[0]) + 3.0 * (abs(t[1]) + abs(t[2])) + abs(t[3]) + abs(t[4])

    best_cid = case_ids[0]
    for cid in case_ids:
        if score(by_case.get(cid, (0.0, 0.0, 0.0, 0.0, 0.0))) > score(by_case.get(best_cid, (0.0, 0.0, 0.0, 0.0, 0.0))):
            best_cid = cid
    return best_cid, by_case.get(best_cid, (0.0, 0.0, 0.0, 0.0, 0.0))


def _work_design_footings(
    s: Session,
    sls_cases: str,
    uls_cases: str,
    selection: Selection,
    bearing_mode: Literal["allowable", "ec7_drained", "ec7_undrained"],
    q_adm_kpa: float,
    soil_params: dict[str, float] | None,
    fck_mpa: float,
    fyk_mpa: float,
    cover_mm: float,
    column_width_m: float,
    column_depth_m: float,
    infer_column_from_bars: bool,
    limit: Limit,
    offset: Offset,
) -> dict[str, Any]:
    _, status = _results(s)
    sls_list = [c["number"] for c in _cases(s, sls_cases, strict=True)]
    uls_list = [c["number"] for c in _cases(s, uls_cases, strict=True)]
    node_ids, sel_all = _support_nodes(s, selection)
    if not node_ids:
        raise ToolError("No se encontraron nudos apoyados para dimensionar zapatas.")
    total = len(node_ids)
    page_ids = node_ids[offset : offset + limit]
    page_sel = s.structure.Selections.Create(s.om.IRobotObjectType.I_OT_NODE)
    for nid in page_ids:
        page_sel.AddOne(nid)
    all_cases = sorted(set(sls_list) | set(uls_list))
    rows, method = query_results(s, "reactions", page_sel, all_cases, ["REAC_FX", "REAC_FY", "REAC_FZ", "REAC_MX", "REAC_MY"])
    reac_map: dict[int, dict[int, tuple[float, float, float, float, float]]] = {}
    for r in rows:
        reac_map.setdefault(int(r["object"]), {})[int(r["case"])] = _tuple_from_row(r["values"])

    col_dims = (
        _infer_column_dims(s, page_ids, column_width_m, column_depth_m)
        if infer_column_from_bars
        else {nid: (column_width_m, column_depth_m) for nid in page_ids}
    )
    items: list[dict[str, Any]] = []
    passing = 0
    for nid in page_ids:
        c_map = reac_map.get(nid, {})
        sls_cid, sls_tup = _pick_governing(c_map, sls_list)
        uls_cid, uls_tup = _pick_governing(c_map, uls_list)
        cx, cy = col_dims[nid]
        res_f = size_footing(
            sls_tup,
            uls_tup,
            cx_m=cx,
            cy_m=cy,
            bearing_mode=bearing_mode,
            q_adm_kpa=q_adm_kpa,
            soil=soil_params,
            fck_mpa=fck_mpa,
            fyk_mpa=fyk_mpa,
            cover_m=cover_mm / 1000.0,
        )
        passing += bool(res_f["passes"])
        items.append(
            {
                "node": nid,
                "column_m": [num(cx, 3), num(cy, 3)],
                "B_m": res_f["B_m"],
                "L_m": res_f["L_m"],
                "h_m": res_f["h_m"],
                "n_sls_kn": num(sls_tup[0], 2),
                "n_uls_kn": num(uls_tup[0], 2),
                "sigma_max_kpa": num(res_f["sigma_max_kpa"], 2),
                "sigma_min_kpa": num(res_f["sigma_min_kpa"], 2),
                "pressure_shape": res_f["pressure_shape"],
                "as_x_cm2": num(res_f["as_x_cm2"], 2),
                "as_y_cm2": num(res_f["as_y_cm2"], 2),
                "punching_utilization": num(res_f["punching_utilization"], 3),
                "governing_sls_case": sls_cid,
                "governing_uls_case": uls_cid,
                "passes": res_f["passes"],
            }
        )
    return {
        "results_status": status,
        "query_method": method,
        "bearing_mode": bearing_mode,
        "api_note": _FOOTING_API_NOTE,
        "summary": {"total_nodes": total, "sized": len(items), "passing": passing, "failing": len(items) - passing},
        "columns": ["node", "B_m", "L_m", "h_m", "sigma_max_kpa", "as_x_cm2", "as_y_cm2", "governing_uls_case", "passes"],
        "rows": [[it["node"], it["B_m"], it["L_m"], it["h_m"], it["sigma_max_kpa"], it["as_x_cm2"], it["as_y_cm2"], it["governing_uls_case"], it["passes"]] for it in items],
        **page(total, offset, limit, items),
    }


async def robot_design_footings(
    sls_cases: Annotated[Cases, Field(description="Combinaciones de servicio (ELS) para verificar presiones sobre el terreno.")],
    uls_cases: Annotated[Cases, Field(description="Combinaciones últimas (ELU) para flexión y punzonamiento EC2.")],
    selection: Selection = None,
    bearing_mode: Annotated[Literal["allowable", "ec7_drained", "ec7_undrained"], Field(description="Criterio portante: allowable (q_adm), ec7_drained o ec7_undrained (Anexo D).")] = "allowable",
    q_adm_kpa: Annotated[float, Field(gt=0, description="Presión admisible del terreno q_adm en kPa (si bearing_mode='allowable').")] = 200.0,
    soil_params: Annotated[dict[str, float] | None, Field(description="Parámetros EC7 opcionales: phi_deg, c_kpa, cu_kpa, gamma_soil_kn_m3, df_m, gamma_rv.")] = None,
    fck_mpa: Annotated[float, Field(ge=12, le=90, description="fck del hormigón de la zapata (MPa).")] = 25.0,
    fyk_mpa: Annotated[float, Field(ge=240, le=600, description="fyk del acero de la zapata (MPa).")] = 500.0,
    cover_mm: Annotated[float, Field(ge=30, le=120, description="Recubrimiento mecánico d' inferior en mm.")] = 75.0,
    column_width_m: Annotated[float, Field(gt=0.1, le=3.0, description="Ancho por defecto del pilar cx (m).")] = 0.40,
    column_depth_m: Annotated[float, Field(gt=0.1, le=3.0, description="Canto por defecto del pilar cy (m).")] = 0.40,
    infer_column_from_bars: Annotated[bool, Field(description="true = deduce dimensiones del pilar conectado al nudo si tiene sección rectangular.")] = True,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Dimensiona zapatas aisladas rectangulares desde las reacciones en apoyos (solo lectura; exportable con robot_export_results)."""
    return await on_robot(
        lambda s: _work_design_footings(
            s, sls_cases, uls_cases, selection, bearing_mode, q_adm_kpa, soil_params, fck_mpa, fyk_mpa, cover_mm,
            column_width_m, column_depth_m, infer_column_from_bars, limit, offset,
        )
    )


def register_read(mcp: MCPServer) -> None:
    """Registra la herramienta de dimensionamiento de zapatas aisladas."""
    mcp.tool(name="robot_design_footings", title="Dimensionar zapatas aisladas (EC7/EC2)", annotations=READ_ONLY)(robot_design_footings)
