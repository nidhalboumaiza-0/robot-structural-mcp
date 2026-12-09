"""Lectura masiva y cálculo analítico de tensiones normales y cortantes en barras (7.2)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import M2_TO_CM2, M4_TO_CM4, M_TO_CM, num, page, window
from ...core.results_query import query_results
from ...core.schema import READ_ONLY, Limit, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection
from ...engineering.stress_cut import bar_analytic_stresses
from .bulk import resolve_bulk_cases
from .common import MAX_READS, _results

_STRESS_HINT = "Consulta las tensiones de barra en Robot (Resultados > Diagramas de tensiones)."


def _opt_dv(data: Any, dv: Any, name: str) -> float | None:
    member = getattr(dv, name, None)  # API: unverified
    if member is None:
        return None
    try:
        val = float(data.GetValue(member))
        return val if val > 0 else None
    except Exception:
        return None


def _section_geom(s: Session, sec_name: str, cache: dict[str, dict[str, float | None]]) -> dict[str, float | None] | None:
    if sec_name in cache:
        return cache[sec_name]
    lt = s.om.IRobotLabelType.I_LT_BAR_SECTION
    labels = s.structure.Labels
    if not sec_name or not labels.Exist(lt, sec_name):
        cache[sec_name] = {}
        return None
    data = s.om.IRobotBarSectionData(labels.Get(lt, sec_name).Data)
    dv = s.om.IRobotBarSectionDataValue
    area_cm2 = float(data.GetValue(dv.I_BSDV_AX)) * M2_TO_CM2
    iy_cm4 = float(data.GetValue(dv.I_BSDV_IY)) * M4_TO_CM4
    iz_cm4 = float(data.GetValue(dv.I_BSDV_IZ)) * M4_TO_CM4

    vy = (_opt_dv(data, dv, "I_BSDV_VY") or 0.0) * M_TO_CM
    vpy = (_opt_dv(data, dv, "I_BSDV_VPY") or 0.0) * M_TO_CM
    vz = (_opt_dv(data, dv, "I_BSDV_VZ") or 0.0) * M_TO_CM
    vpz = (_opt_dv(data, dv, "I_BSDV_VPZ") or 0.0) * M_TO_CM
    if vz <= 0 and (d := _opt_dv(data, dv, "I_BSDV_D")) is not None:
        vz = vpz = 0.5 * d * M_TO_CM
    if vy <= 0 and (bf := _opt_dv(data, dv, "I_BSDV_BF")) is not None:
        vy = vpy = 0.5 * bf * M_TO_CM
    if data.IsConcrete and (vz <= 0 or vy <= 0):
        cv = s.om.IRobotBarSectionConcreteDataValue
        concr = data.Concrete
        if vz <= 0:
            vz = vpz = 0.5 * float(concr.GetValue(cv.I_BSCDV_BEAM_H)) * M_TO_CM
        if vy <= 0:
            vy = vpy = 0.5 * float(concr.GetValue(cv.I_BSCDV_BEAM_B)) * M_TO_CM

    avy = _opt_dv(data, dv, "I_BSDV_AVY")  # API: unverified
    avz = _opt_dv(data, dv, "I_BSDV_AVZ")  # API: unverified
    geom = {
        "area_cm2": area_cm2,
        "iy_cm4": iy_cm4,
        "iz_cm4": iz_cm4,
        "cz_pos_cm": vz,
        "cz_neg_cm": vpz or vz,
        "cy_pos_cm": vy,
        "cy_neg_cm": vpy or vy,
        "avy_cm2": avy * M2_TO_CM2 if avy else None,
        "avz_cm2": avz * M2_TO_CM2 if avz else None,
    }
    cache[sec_name] = geom
    return geom


def _robot_stress_detail(res: Any, bar: int, cid: int, pos: float) -> dict[str, float] | None:
    try:
        srv = unverified("IRobotResultServer.Bars.Stresses", lambda: res.Bars.Stresses, _STRESS_HINT)
        sd = srv.Value(bar, cid, pos)
        out: dict[str, float] = {}
        for attr, key in (
            ("FXSX", "fxsx_mpa"),
            ("Smax", "smax_mpa"),
            ("Smin", "smin_mpa"),
            ("SmaxMY", "smax_my_mpa"),
            ("SminMY", "smin_my_mpa"),
            ("SmaxMZ", "smax_mz_mpa"),
            ("SminMZ", "smin_mz_mpa"),
            ("ShearY", "shear_y_mpa"),
            ("ShearZ", "shear_z_mpa"),
            ("Torsion", "torsion_mpa"),
        ):
            val = getattr(sd, attr, None)
            if val is not None:
                out[key] = num(float(val) / 1e6, 3)
        return out or None
    except ToolError:
        return None
    except Exception:
        return None


def _work_bar_stresses(
    s: Session,
    cases: str | None,
    case_filter: Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"],
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    points: int,
    limit: int,
    offset: Offset,
) -> dict[str, Any]:
    res, status = _results(s)
    case_list, _ = resolve_bulk_cases(s, cases, case_filter)
    bar_sel = bar_selection(s, selection, section, storey, structural_type)
    col = s.structure.Bars.GetMany(bar_sel)
    total = int(col.Count)
    if total == 0:
        raise ToolError("La selección no contiene ninguna barra.")
    indexes = window(total, offset, limit)
    lt_sec = s.om.IRobotLabelType.I_LT_BAR_SECTION
    bar_meta: dict[int, str] = {}
    page_sel = s.structure.Selections.Create(s.om.IRobotObjectType.I_OT_BAR)
    for idx in indexes:
        bar = s.om.IRobotBar(col.Get(idx))
        bnum = int(bar.Number)
        page_sel.AddOne(bnum)
        bar_meta[bnum] = str(bar.GetLabelName(lt_sec)) if bar.HasLabel(lt_sec) else ""

    case_ids = [c["number"] for c in case_list]
    qs = ["FX", "FY", "FZ", "MX", "MY", "MZ", "STRESS_MAX", "STRESS_MIN"]
    rows, method = query_results(s, "bars", page_sel, case_ids, qs, points=points, allow_fallback=True)
    include_detailed_server = len(rows) <= MAX_READS

    sec_cache: dict[str, dict[str, float | None]] = {}
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for r in rows:
        bid, cid = int(r["object"]), int(r["case"])
        pos = float(r["position"] or 0.0)
        vals = r["values"]
        sec_name = bar_meta.get(bid, "")
        geom = _section_geom(s, sec_name, sec_cache)
        analytic = (
            bar_analytic_stresses(
                vals["FX"], vals["FY"], vals["FZ"], vals["MX"], vals["MY"], vals["MZ"],
                area_cm2=geom["area_cm2"] or 0.0,
                iy_cm4=geom["iy_cm4"] or 0.0,
                iz_cm4=geom["iz_cm4"] or 0.0,
                cz_pos_cm=geom["cz_pos_cm"] or 0.0,
                cz_neg_cm=geom["cz_neg_cm"] or 0.0,
                cy_pos_cm=geom["cy_pos_cm"] or 0.0,
                cy_neg_cm=geom["cy_neg_cm"] or 0.0,
                avy_cm2=geom["avy_cm2"],
                avz_cm2=geom["avz_cm2"],
            )
            if geom
            else None
        )
        rob_st = _robot_stress_detail(res, bid, cid, pos) if include_detailed_server else None
        if rob_st is None and (vals.get("STRESS_MAX") is not None or vals.get("STRESS_MIN") is not None):
            rob_st = {"smax_mpa": vals.get("STRESS_MAX"), "smin_mpa": vals.get("STRESS_MIN")}
        st_entry = {
            "x": num(pos, 3),
            "forces": {"fx_kn": vals["FX"], "fy_kn": vals["FY"], "fz_kn": vals["FZ"], "mx_knm": vals["MX"], "my_knm": vals["MY"], "mz_knm": vals["MZ"]},
            "analytic_stresses_mpa": analytic,
            "robot_stresses_mpa": rob_st,
        }
        grouped.setdefault((bid, cid), []).append(st_entry)

    items = []
    for bid, sec_name in bar_meta.items():
        by_case = [{"case": cid, "stations": sorted(grouped.get((bid, cid), []), key=lambda st: st["x"])} for cid in case_ids]
        items.append({"bar": bid, "section": sec_name or None, "by_case": by_case})
    return {
        "results_status": status,
        "method": method,
        "cases_count": len(case_ids),
        "unit_stresses": "MPa",
        **page(total, offset, limit, items),
    }


async def robot_get_bar_stresses(
    cases: Annotated[str | None, Field(description="Casos o combinaciones (p. ej. '1', '101to150'). Omitir = usa case_filter.")] = None,
    case_filter: Annotated[Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"], Field(description="Filtro si se omite 'cases'.")] = "ALL",
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    points: Annotated[int, Field(ge=2, le=11, description="Estaciones por barra (2 = extremos, 3 = extremos + centro).")] = 3,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Tensiones normales (axial N, flexión My/Mz, fibra extrema Smax/Smin) y cortantes en barras (MPa).

    Combina la consulta masiva de esfuerzos con el cálculo analítico elástico de la sección y los valores
    nativos de Robot (Results.Bars.Stresses / I_EVT_STRESS_BAR_* cuando la API los expone).
    """
    return await on_robot(
        lambda s: _work_bar_stresses(s, cases, case_filter, selection, section, storey, structural_type, points, limit, offset)
    )


def register_bar_stresses(mcp: MCPServer) -> None:
    """Registra robot_get_bar_stresses en el servidor MCP."""
    mcp.tool(name="robot_get_bar_stresses", title="Tensiones normales y cortantes en barras", annotations=READ_ONLY)(robot_get_bar_stresses)
