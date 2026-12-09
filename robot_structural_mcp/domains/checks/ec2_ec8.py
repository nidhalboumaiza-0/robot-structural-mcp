"""Verificaciones de Eurocódigo 2 (vigas/pilares) y Eurocódigo 8 (derivas/P-Delta) sobre Robot (8.3)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Callable, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page, window
from ...core.geometry import is_column
from ...core.labels import section_item
from ...core.results_query import query_results
from ...core.schema import READ_ONLY, Cases, Limit, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection
from ...engineering.ec2 import (
    ec2_beam_bending,
    ec2_column_interaction,
    ec2_column_required_steel,
    ec2_column_slenderness,
    ec2_shear,
)
from ...engineering.ec8_checks import ec8_interstorey_drift, ec8_p_delta_theta
from ...engineering.spectral import ForceVec, beam_spectral_bounds, column_spectral_demands, split_station_forces
from ..results.common import _cases, _results
from .aci318 import _build_case_plans
from .nec_data import storey_raw

_STATIONS = (0.0, 0.25, 0.5, 0.75, 1.0)


def _bulk_force_lookup(
    s: Session, bar_ids: list[int], source_cases: set[int]
) -> tuple[Callable[[int, int, float], ForceVec], str]:
    sel = s.structure.Selections.Create(s.om.IRobotObjectType.I_OT_BAR)
    for bid in bar_ids:
        sel.AddOne(bid)
    rows, method = query_results(s, "bars", sel, sorted(source_cases), ["FX", "FY", "FZ", "MY", "MZ"], points=5)
    table: dict[tuple[int, int, float], ForceVec] = {}
    for row in rows:
        vals = row["values"]
        pos = float(row["position"] if row["position"] is not None else 0.0)
        vec: ForceVec = (
            float(vals.get("FX", 0.0)) * 1e3,
            float(vals.get("FY", 0.0)) * 1e3,
            float(vals.get("FZ", 0.0)) * 1e3,
            float(vals.get("MY", 0.0)) * 1e6,
            float(vals.get("MZ", 0.0)) * 1e6,
        )
        table[(int(row["object"]), int(row["case"]), round(pos, 4))] = vec

    def read_vec(bar_num: int, case_num: int, x: float) -> ForceVec:
        key = (bar_num, case_num, round(x, 4))
        if key in table:
            return table[key]
        best = min(
            ((abs(p - x), v) for (b, c, p), v in table.items() if b == bar_num and c == case_num),
            default=(0.0, (0.0, 0.0, 0.0, 0.0, 0.0)),
            key=lambda item: item[0],
        )
        return best[1]

    return read_vec, method


def _ec2_beam_item(
    bar_num: int,
    info: dict[str, Any],
    cover_mm: float,
    fck: float,
    fy: float,
    fyt: float,
    alpha_cc: float,
    provided: dict[str, float] | None,
    case_plans: list[tuple[int, list[tuple[int, float]] | None, list[tuple[int, float]] | None]],
    read_vec: Callable[[int, int, float], ForceVec],
) -> tuple[dict[str, Any], list[str]]:
    bw = float(info["b_cm"]) * 10.0
    h = float(info["h_cm"]) * 10.0
    bf = float(info["bf_cm"]) * 10.0 if "bf_cm" in info else None
    hf = float(info.get("hf_cm", 0.0)) * 10.0
    d = h - cover_mm
    ac_mm2 = bw * h + ((bf - bw) * hf if bf and bf > bw and hf > 0 else 0.0)

    mu_pos, pos_case, pos_x = 0.0, case_plans[0][0], 0.0
    mu_neg, neg_case, neg_x = 0.0, case_plans[0][0], 0.0
    worst_vz, vz_case, vz_x, vz_n = -1.0, case_plans[0][0], 0.0, 0.0
    for cnum, non_spec, spec in case_plans:
        for x in _STATIONS:
            if spec is None:
                n, _, vz, my, _ = read_vec(bar_num, cnum, x)
                if my > mu_pos:
                    mu_pos, pos_case, pos_x = my, cnum, x
                if -my > mu_neg:
                    mu_neg, neg_case, neg_x = -my, cnum, x
                if abs(vz) > worst_vz:
                    worst_vz, vz_case, vz_x, vz_n = abs(vz), cnum, x, n
            else:
                st, eq = split_station_forces(
                    [(f, read_vec(bar_num, cid, x)) for cid, f in (non_spec or [])],
                    [(f, read_vec(bar_num, cid, x)) for cid, f in spec],
                )
                bnds = beam_spectral_bounds(st, eq)
                if bnds["my_max"] > mu_pos:
                    mu_pos, pos_case, pos_x = bnds["my_max"], cnum, x
                if -bnds["my_min"] > mu_neg:
                    mu_neg, neg_case, neg_x = -bnds["my_min"], cnum, x
                if bnds["vz_max"] > worst_vz:
                    worst_vz, vz_case, vz_x, vz_n = bnds["vz_max"], cnum, x, bnds["n_min_shear"]

    top = ec2_beam_bending(mu_neg / 1e6, bw, h, d, fck_mpa=fck, fyk_mpa=fy, bf_mm=bf, hf_mm=hf, alpha_cc=alpha_cc)
    bot = ec2_beam_bending(mu_pos / 1e6, bw, h, d, fck_mpa=fck, fyk_mpa=fy, alpha_cc=alpha_cc)
    as_long_mm2 = max(top["as_req_cm2"], bot["as_req_cm2"]) * 100.0
    shr = ec2_shear(worst_vz / 1e3, bw, d, as_long_mm2, n_ed_kn=vz_n / 1e3, ac_mm2=ac_mm2, fck_mpa=fck, fyk_mpa=fyt, alpha_cc=alpha_cc)

    problems: list[str] = []
    if top["exceeds_as_max"] or bot["exceeds_as_max"]:
        problems.append("armadura longitudinal supera As,max = 0.04·Ac (EC2 §9.2.1.1)")
    if not shr["ok"]:
        problems.append("cortante supera VRd,max con cot θ = 1.0 (EC2 §6.2.3)")

    util = None
    gov = {"case": neg_case if mu_neg >= mu_pos else pos_case, "position_x": neg_x if mu_neg >= mu_pos else pos_x, "check": "bending"}
    if provided:
        u_vals = []
        if "as_top_cm2" in provided and provided["as_top_cm2"] > 0:
            u_vals.append(("bending_top", neg_case, neg_x, top["as_req_cm2"] / provided["as_top_cm2"]))
        if "as_bottom_cm2" in provided and provided["as_bottom_cm2"] > 0:
            u_vals.append(("bending_bottom", pos_case, pos_x, bot["as_req_cm2"] / provided["as_bottom_cm2"]))
        if "asw_s_cm2_m" in provided and provided["asw_s_cm2_m"] > 0:
            u_vals.append(("shear", vz_case, vz_x, shr["asw_s_req_cm2_m"] / provided["asw_s_cm2_m"]))
        if u_vals:
            best = max(u_vals, key=lambda x: x[3])
            util = num(best[3], 3)
            gov = {"check": best[0], "case": best[1], "position_x": best[2]}
            if best[3] > 1.0:
                problems.append(f"armadura dispuesta insuficiente en {best[0]} (utilización={util})")

    out = {
        "as_top_req_cm2": num(top["as_req_cm2"], 2),
        "as_bottom_req_cm2": num(bot["as_req_cm2"], 2),
        "as_min_cm2": num(bot["as_min_cm2"], 2),
        "v_ed_kn": num(worst_vz / 1e3, 2),
        "v_rd_c_kn": num(shr["v_rd_c_kn"], 2),
        "asw_s_req_cm2_m": num(shr["asw_s_req_cm2_m"], 2),
        "cot_theta": num(shr["cot_theta"], 2),
        "utilization": util,
        "governing": gov,
    }
    return out, problems


def _ec2_column_item(
    bar: Any,
    info: dict[str, Any],
    length_m: float,
    cover_mm: float,
    fck: float,
    fy: float,
    fyt: float,
    alpha_cc: float,
    provided: dict[str, float] | None,
    case_plans: list[tuple[int, list[tuple[int, float]] | None, list[tuple[int, float]] | None]],
    read_vec: Callable[[int, int, float], ForceVec],
) -> tuple[dict[str, Any], list[str]]:
    b, h = float(info["b_cm"]) * 10.0, float(info["h_cm"]) * 10.0
    demand_meta: list[tuple[int, float, str | None, tuple[float, float, float]]] = []
    worst_vz, worst_vy, vz_n, vy_n = 0.0, 0.0, 0.0, 0.0
    for cnum, non_spec, spec in case_plans:
        for x in (0.0, 1.0):
            if spec is None:
                n, vy, vz, my, mz = read_vec(bar.Number, cnum, x)
                demand_meta.append((cnum, x, None, (n / 1e3, my / 1e6, mz / 1e6)))
                if abs(vz) > worst_vz:
                    worst_vz, vz_n = abs(vz), n
                if abs(vy) > worst_vy:
                    worst_vy, vy_n = abs(vy), n
            else:
                st, eq = split_station_forces(
                    [(f, read_vec(bar.Number, cid, x)) for cid, f in (non_spec or [])],
                    [(f, read_vec(bar.Number, cid, x)) for cid, f in spec],
                )
                for p, my, mz, signs in column_spectral_demands(st, eq):
                    demand_meta.append((cnum, x, signs, (p / 1e3, my / 1e6, mz / 1e6)))
                bnds = beam_spectral_bounds(st, eq)
                if bnds["vz_max"] > worst_vz:
                    worst_vz, vz_n = bnds["vz_max"], bnds["n_min_shear"]
                if bnds["vy_max"] > worst_vy:
                    worst_vy, vy_n = bnds["vy_max"], bnds["n_min_shear"]

    demands = [m[3] for m in demand_meta]
    as_req_mm2, gov_idx = ec2_column_required_steel(demands, b, h, cover_mm, fck_mpa=fck, fyk_mpa=fy, alpha_cc=alpha_cc)
    problems: list[str] = []
    if as_req_mm2 is None:
        problems.append("ni con As = 4 %·Ac cumple interacción biaxial EC2 §5.8.9")
    as_eval = (provided["as_total_cm2"] * 100.0) if (provided and "as_total_cm2" in provided) else (as_req_mm2 or 0.04 * b * h)
    worst_u, worst_meta = -1.0, demand_meta[gov_idx]
    for cnum, x, signs, (n_kn, my_knm, mz_knm) in demand_meta:
        u = ec2_column_interaction(n_kn, my_knm, mz_knm, b, h, cover_mm, as_eval, fck_mpa=fck, fyk_mpa=fy, alpha_cc=alpha_cc)["utilization"]
        if u > worst_u:
            worst_u, worst_meta = u, (cnum, x, signs, (n_kn, my_knm, mz_knm))
    if worst_u > 1.0 and as_req_mm2 is not None:
        problems.append(f"armadura dispuesta insuficiente en interacción N-My-Mz (utilización={worst_u:.3f})")

    n_max_kn = max(d[0] for d in demands)
    slend = ec2_column_slenderness(max(0.5, length_m), h, n_max_kn, b, fck_mpa=fck)
    shr_z = ec2_shear(worst_vz / 1e3, b, h - cover_mm, 0.5 * as_eval, n_ed_kn=vz_n / 1e3, ac_mm2=b * h, fck_mpa=fck, fyk_mpa=fyt, alpha_cc=alpha_cc)
    shr_y = ec2_shear(worst_vy / 1e3, h, b - cover_mm, 0.5 * as_eval, n_ed_kn=vy_n / 1e3, ac_mm2=b * h, fck_mpa=fck, fyk_mpa=fyt, alpha_cc=alpha_cc)
    if not (shr_z["ok"] and shr_y["ok"]):
        problems.append("cortante en pilar supera VRd,max")

    gov_out: dict[str, Any] = {
        "case": worst_meta[0],
        "position_x": worst_meta[1],
        "ned_kn": num(worst_meta[3][0], 2),
        "med_y_knm": num(worst_meta[3][1], 2),
        "med_z_knm": num(worst_meta[3][2], 2),
    }
    if worst_meta[2] is not None:
        gov_out["signs"] = worst_meta[2]
    out = {
        "as_req_cm2": num(as_req_mm2 / 100.0, 2) if as_req_mm2 is not None else None,
        "utilization": num(worst_u, 3),
        "governing": gov_out,
        "slenderness": {
            "lambda": num(slend["lambda"], 2),
            "lambda_lim": num(slend["lambda_lim"], 2),
            "second_order_required": slend["second_order_required"],
        },
        "asw_s_req_cm2_m": num(max(shr_z["asw_s_req_cm2_m"], shr_y["asw_s_req_cm2_m"]), 2),
    }
    return out, problems


def _work_check_ec2_members(
    s: Session,
    cases: str,
    fck_mpa: float,
    fy_mpa: float,
    fyt_mpa: float | None,
    cover_mm: float,
    alpha_cc: float,
    provided_steel: dict[str, dict[str, float]] | None,
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    limit: Limit,
    offset: Offset,
) -> dict[str, Any]:
    om, fyt = s.om, fyt_mpa or fy_mpa
    _, status = _results(s)
    case_list = _cases(s, cases, strict=True)
    case_plans, source_cases = _build_case_plans(s, case_list)
    col = s.structure.Bars.GetMany(bar_selection(s, selection, section, storey, structural_type))
    total = col.Count
    indexes = window(total, offset, limit)
    bars = [om.IRobotBar(col.Get(i)) for i in indexes]
    read_vec, query_method = _bulk_force_lookup(s, [int(b.Number) for b in bars], source_cases)

    lt = om.IRobotLabelType.I_LT_BAR_SECTION
    sections: dict[str, dict[str, Any]] = {}
    items, skipped, failing = [], [], 0
    prov_map = provided_steel or {}
    allowed_shapes = {"CONCR_BEAM_RECT", "CONCR_COL_R", "CONCR_BEAM_T", "T_BEAM", "RECTANGLE"}
    for bar in bars:
        kind = enum_name(bar.StructuralType)
        a, z = (om.IRobotNode(s.structure.Nodes.Get(n)) for n in (bar.StartNode, bar.EndNode))
        p1, p2 = (float(a.X), float(a.Y), float(a.Z)), (float(z.X), float(z.Y), float(z.Z))
        if kind not in ("BEAM", "COLUMN"):
            kind = "COLUMN" if is_column(p1, p2) else "BEAM"
        length_m = math.dist(p1, p2)
        name = str(bar.GetLabelName(lt)) if bar.HasLabel(lt) else None
        if name and name not in sections:
            sections[name] = section_item(s, s.structure.Labels.Get(lt, name))
        info = sections.get(name or "", {})
        if info.get("shape") not in allowed_shapes or "b_cm" not in info or "h_cm" not in info:
            skipped.append({"bar": int(bar.Number), "kind": kind, "section": name, "shape": info.get("shape")})
            continue
        prov = prov_map.get(str(bar.Number)) or (prov_map.get(name) if name else None)
        if kind == "BEAM":
            detail, problems = _ec2_beam_item(int(bar.Number), info, cover_mm, fck_mpa, fy_mpa, fyt, alpha_cc, prov, case_plans, read_vec)
        else:
            detail, problems = _ec2_column_item(bar, info, length_m, cover_mm, fck_mpa, fy_mpa, fyt, alpha_cc, prov, case_plans, read_vec)
        items.append({"bar": int(bar.Number), "kind": kind, "section": name, **detail, "passes": not problems, "problems": problems})
        failing += bool(problems)
    return {
        "code": "EN 1992-1-1:2004",
        "results_status": status,
        "query_method": query_method,
        "cases": case_list,
        "materials": {"fck_mpa": fck_mpa, "fy_mpa": fy_mpa, "fyt_mpa": fyt, "cover_mm": cover_mm, "alpha_cc": alpha_cc},
        "summary": {"checked": len(items), "failing": failing, "skipped": skipped},
        **page(total, offset, limit, items),
    }


async def robot_check_ec2_members(
    cases: Cases,
    fck_mpa: Annotated[float, Field(ge=12, le=90, description="Resistencia característica fck del hormigón en MPa.")] = 25.0,
    fy_mpa: Annotated[float, Field(ge=240, le=600, description="Límite elástico fyk del acero en MPa.")] = 500.0,
    fyt_mpa: Annotated[float | None, Field(ge=240, le=600, description="Límite elástico de los estribos (MPa). Omitir = fy.")] = None,
    cover_mm: Annotated[float, Field(ge=15, le=120, description="Recubrimiento mecánico d' al centro de barras (mm).")] = 40.0,
    alpha_cc: Annotated[float, Field(gt=0, le=1.0, description="Coeficiente αcc para resistencia a compresión (1.0 por defecto).")] = 1.0,
    provided_steel: Annotated[dict[str, dict[str, float]] | None, Field(description="Acero dispuesto opcional por sección o número de barra ({'V30x50': {'as_bottom_cm2': 10.1, 'as_top_cm2': 6.0, 'asw_s_cm2_m': 5.0}} o {'as_total_cm2': 16.0}).")] = None,
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Comprueba vigas (rectangulares/T) y pilares rectangulares de hormigón según Eurocódigo 2 (solo lectura)."""
    return await on_robot(
        lambda s: _work_check_ec2_members(
            s, cases, fck_mpa, fy_mpa, fyt_mpa, cover_mm, alpha_cc, provided_steel, selection, section, storey, structural_type, limit, offset
        )
    )


def _work_check_ec8_drifts(
    s: Session,
    cases: str,
    q_d: float,
    nu: float,
    damage_class: Literal["brittle", "ductile", "fixed"],
    gravity_case: int | None,
    scale: float,
) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases, strict=True)
    numbers = [c["number"] for c in case_list]
    extra = [gravity_case] if gravity_case is not None else []
    if gravity_case is not None and not s.structure.Cases.Exist(gravity_case):
        raise ToolError(f"No existe gravity_case={gravity_case}.")
    rows = storey_raw(s, res, numbers + extra)
    out_storeys = []
    worst_util, all_pass = 0.0, True
    worst_info: dict[str, Any] = {}
    for row in rows:
        h = float(row["height"])
        by_case = []
        for cnum in numbers:
            d = row["by_case"][cnum]
            for ax in ("x", "y"):
                de = float(d[f"dr_{ax}"]) * scale
                chk = ec8_interstorey_drift(de, h, q_d=q_d, nu=nu, damage_class=damage_class)
                entry: dict[str, Any] = {
                    "case": cnum,
                    "direction": ax.upper(),
                    "dr_mm": num(chk["dr_mm"], 2),
                    "dr_nu_mm": num(chk["dr_nu_mm"], 2),
                    "limit_mm": num(chk["limit_mm"], 2),
                    "utilization": num(chk["utilization"], 3),
                    "passes": chk["passes"],
                }
                if gravity_case is not None:
                    p_tot = float(row["by_case"][gravity_case]["p"]) / 1e3
                    v_tot = float(d[f"v_{ax}"]) * scale / 1e3
                    pd = ec8_p_delta_theta(p_tot, chk["dr_mm"] / 1000.0, v_tot, h)
                    entry["theta"] = num(pd["theta"], 4)
                    entry["amplification"] = num(pd["amplification"], 3)
                    entry["p_delta_class"] = pd["classification"]
                    entry["passes"] = bool(entry["passes"] and pd["passes"])
                all_pass = all_pass and entry["passes"]
                if chk["utilization"] >= worst_util:
                    worst_util = chk["utilization"]
                    worst_info = {"storey": row["name"], **entry}
                by_case.append(entry)
        out_storeys.append({"storey": row["name"], "height_m": num(h, 3), "checks": by_case})
    return {
        "code": "EN 1998-1:2004 §4.4",
        "results_status": status,
        "params": {"q_d": q_d, "nu": nu, "damage_class": damage_class, "scale": scale, "gravity_case": gravity_case},
        "storeys": out_storeys,
        "summary": {"passes": all_pass, "max_utilization": num(worst_util, 3), "governing": worst_info},
    }


async def robot_check_ec8_drifts(
    cases: Cases,
    q_d: Annotated[float, Field(gt=0, le=12, description="Factor de comportamiento/desplazamiento qd para dr = qd·de.")] = 3.0,
    nu: Annotated[float, Field(gt=0, le=1.0, description="Factor de reducción ν del estado límite de limitación de daño (0.5 o 0.4).")] = 0.5,
    damage_class: Annotated[Literal["brittle", "ductile", "fixed"], Field(description="brittle = 0.005h, ductile = 0.0075h, fixed = 0.010h.")] = "brittle",
    gravity_case: Annotated[int | None, Field(ge=1, description="Caso/combinación de gravedad (sin mayorar) para evaluar sensibilidad P-Δ θ = Ptot·dr/(Vtot·h).")] = None,
    scale: Annotated[float, Field(gt=0, description="Factor de escala aplicado a las derivas sísmicas de Robot.")] = 1.0,
) -> dict[str, Any]:
    """Verifica derivas de entrepiso y sensibilidad P-Δ según Eurocódigo 8 EN 1998-1 §4.4 (solo lectura)."""
    return await on_robot(lambda s: _work_check_ec8_drifts(s, cases, q_d, nu, damage_class, gravity_case, scale))


def register_ec2_ec8(mcp: MCPServer) -> None:
    """Registra las herramientas de verificación según Eurocódigo 2 y Eurocódigo 8."""
    mcp.tool(name="robot_check_ec2_members", title="Verificar vigas y pilares (Eurocódigo 2)", annotations=READ_ONLY)(robot_check_ec2_members)
    mcp.tool(name="robot_check_ec8_drifts", title="Verificar derivas y P-Δ (Eurocódigo 8)", annotations=READ_ONLY)(robot_check_ec8_drifts)
