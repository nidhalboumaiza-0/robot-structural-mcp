"""Diseño y lectura de armaduras teóricas en hormigón (paneles y barras) con ConcrReinfEngine (8.2)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import M2_TO_CM2, num, page, window
from ...core.schema import READ_ONLY, Limit, Offset, Selection
from ...core.session import Session, bar_selection
from ..checks.aci318 import _work_rc_members
from ..geometry._poly import panel_contour_vertices
from ..results.common import _cases, _results
from ..results.panel_results import _panel_mesh_nodes

RC_DESIGN_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
_RC_HINT = "Calcula o consulta el armado teórico manualmente en Robot (Dimensionnement > Ferraillage théorique)."

_PANEL_METHOD_MAP = {
    "wood_armer": "I_RCM_WOOD_ARMER",
    "analytical": "I_RCM_ANALYTICAL",
    "nen": "I_RCM_NEN",
}


def _active_rc_code(s: Session) -> str | None:
    try:
        ct = unverified("IRobotCodeType.I_CT_RC_THEORETICAL_REINF", lambda: s.om.IRobotCodeType.I_CT_RC_THEORETICAL_REINF, _RC_HINT)  # API: unverified
        val = unverified("IRobotProjectPreferences.GetActiveCode", lambda: s.project.Preferences.GetActiveCode(ct), _RC_HINT)  # API: unverified
        return str(val) if val else None
    except Exception:
        return None


def _read_panel_reinf(s: Session, panel_sel: Any, *, limit: int, offset: Offset) -> dict[str, Any]:
    res = s.structure.Results
    fe_srv = res.FiniteElems
    total = int(panel_sel.Count)
    indexes = window(total, offset, limit)
    objs = s.structure.Objects
    items: list[dict[str, Any]] = []
    for idx in indexes:
        pid = int(panel_sel.Get(idx))
        pobj = s.om.IRobotObjObject(objs.Get(pid))
        verts = panel_contour_vertices(pobj, s.om)
        mesh_nodes = _panel_mesh_nodes(s, pobj, verts) if len(verts) >= 3 else []
        pts: list[dict[str, Any]] = []
        for eid, nid, xyz in mesh_nodes:
            rf = fe_srv.Reinforcement(eid or pid, nid)
            if bool(getattr(rf, "CalcError", False)):
                continue
            pts.append(
                {
                    "node": nid,
                    "element": eid,
                    "xyz": [num(c, 4) for c in xyz],
                    "ax_top_cm2_m": num(float(rf.AX_TOP) * M2_TO_CM2, 3),
                    "ax_bottom_cm2_m": num(float(rf.AX_BOTTOM) * M2_TO_CM2, 3),
                    "ay_top_cm2_m": num(float(rf.AY_TOP) * M2_TO_CM2, 3),
                    "ay_bottom_cm2_m": num(float(rf.AY_BOTTOM) * M2_TO_CM2, 3),
                    "a_min_cm2_m": num(float(getattr(rf, "A_MIN", 0.0)) * M2_TO_CM2, 3),
                }
            )
        maxima = {}
        for k in ("ax_top_cm2_m", "ax_bottom_cm2_m", "ay_top_cm2_m", "ay_bottom_cm2_m"):
            if pts:
                best = max(pts, key=lambda r: r[k])
                maxima[k] = {"value": best[k], "node": best["node"], "element": best["element"], "xyz": best["xyz"]}
        items.append({"panel": pid, "points_count": len(pts), "maxima": maxima, "map": pts})
    return page(total, offset, limit, items)


def _read_bar_reinf_robot(s: Session, bar_sel: Any, *, limit: int, offset: Offset) -> tuple[dict[str, Any] | None, str | None]:
    """Intenta leer armado teórico de barras mediante MemberRequiredReinf / Results.Bars; si RobotOM no expone valores, informa ruta manual."""
    try:
        concr = unverified("IRobotProject.ConcrReinfEngine", lambda: s.project.ConcrReinfEngine, _RC_HINT)
        mr = concr.MemberRequiredReinf
        calc_sel = mr.GetCalculatedMembers()
        calc_ids = {int(calc_sel.Get(i)) for i in range(1, int(calc_sel.Count) + 1)}
    except Exception as exc:
        return None, f"Módulo MemberRequiredReinf no accesible ({exc}). Ruta manual FR: Dimensionnement > Ferraillage théorique - barres."

    req_ids = [int(bar_sel.Get(i)) for i in range(1, int(bar_sel.Count) + 1)]
    bars = [b for b in req_ids if b in calc_ids]
    if not bars:
        return {"total": 0, "count": 0, "items": []}, "No hay barras calculadas en MemberRequiredReinf (Dimensionnement > Ferraillage théorique - barres)."

    # RobotOM no documenta valores escalares de armado teórico As_top/As_bot/Asw de barras en IRobotResultServer.
    reinf_srv = getattr(s.structure.Results.Bars, "Reinforcement", None)  # API: unverified
    if reinf_srv is None:
        return (
            {"calculated_bars": bars, "items": []},
            "MemberRequiredReinf calculó las barras, pero RobotOM no expone la lectura escalar As_long/As_shear por barra en IRobotBarResultServer. Consulta en Robot (Dimensionnement > Ferraillage théorique - barres) o usa el respaldo ACI Python.",
        )

    sliced = bars[offset : offset + limit]
    items = []
    for bid in sliced:
        val = unverified("IRobotBarResultServer.Reinforcement", lambda b=bid: reinf_srv.Value(b, 0, 0.5), _RC_HINT)  # API: unverified
        items.append(
            {
                "bar": bid,
                "as_top_cm2": num(float(getattr(val, "AsTop", 0.0)) * M2_TO_CM2, 3),  # API: unverified
                "as_bottom_cm2": num(float(getattr(val, "AsBottom", 0.0)) * M2_TO_CM2, 3),  # API: unverified
                "as_shear_cm2_m": num(float(getattr(val, "AsShear", 0.0)) * M2_TO_CM2, 3),  # API: unverified
            }
        )
    return page(len(bars), offset, limit, items), None


def _fill_sel(target_sel: Any, case_ids: list[int]) -> None:
    target_sel.Clear()
    for cid in case_ids:
        target_sel.AddOne(int(cid))


def _work_run_rc_design(
    s: Session,
    targets: Literal["bars", "panels", "both"],
    bars: Selection,
    panels: Selection,
    uls_cases: str | None,
    sls_cases: str | None,
    cover_mm: float | None,
    fc_mpa: float,
    fy_mpa: float,
    panel_method: Literal["wood_armer", "analytical", "nen"],
    allow_aci_fallback: bool,
) -> dict[str, Any]:
    _, status = _results(s)
    code = _active_rc_code(s)
    uls_ids = [c["number"] for c in _cases(s, uls_cases, strict=True)] if uls_cases else []
    sls_ids = [c["number"] for c in _cases(s, sls_cases, strict=True)] if sls_cases else []

    concr = unverified("IRobotProject.ConcrReinfEngine", lambda: s.project.ConcrReinfEngine, _RC_HINT)
    out: dict[str, Any] = {"results_status": status, "code": code, "targets": targets, "parameters": {"cover_mm": cover_mm, "fc_mpa": fc_mpa, "fy_mpa": fy_mpa, "panel_method": panel_method}}

    if targets in ("panels", "both"):
        psel = s.select(s.om.IRobotObjectType.I_OT_PANEL, panels)
        if int(psel.Count) > 0:
            sre = concr.SlabRequiredReinf
            sp = sre.Params
            sp.Panels.Clear()
            sp.Panels.Add(psel)
            if uls_ids:
                _fill_sel(sp.CasesULS, uls_ids)
            if sls_ids:
                _fill_sel(sp.CasesSLS, sls_ids)
            rcm = getattr(s.om, "IRobotReinforceCalcMethods", None)  # API: unverified
            m_attr = _PANEL_METHOD_MAP[panel_method]
            if rcm is not None and hasattr(rcm, m_attr):
                sp.Method = getattr(rcm, m_attr)  # API: unverified
            ok = bool(sre.Calculate())
            calc_panels = sre.GetCalculatedPanels()
            panel_res = _read_panel_reinf(s, calc_panels, limit=50, offset=0)
            out["panels"] = {"method": "robot_slab_required_reinf", "calculated": ok, **panel_res}

    if targets in ("bars", "both"):
        bsel = bar_selection(s, bars, None, None, None)
        if int(bsel.Count) > 0:
            bar_res = None
            bar_note = None
            try:
                mre = concr.MemberRequiredReinf
                mp = mre.Params
                mp.Members.Clear()
                mp.Members.Add(bsel)
                if uls_ids:
                    _fill_sel(mp.CasesULS, uls_ids)
                if sls_ids:
                    _fill_sel(mp.CasesSLS, sls_ids)
                mp.CombULS = bool(uls_ids)
                mp.CombSLS = bool(sls_ids)
                calc_ok = bool(mre.Calculate())
                bar_res, bar_note = _read_bar_reinf_robot(s, bsel, limit=50, offset=0)
                if bar_res is not None:
                    bar_res["calculated"] = calc_ok
            except Exception as exc:
                bar_note = f"No se pudo ejecutar MemberRequiredReinf ({exc}). Ruta manual FR: Dimensionnement > Ferraillage théorique - barres."

            needs_aci = allow_aci_fallback and (bar_res is None or not bar_res.get("items"))
            if needs_aci and uls_cases:
                aci = _work_rc_members(s, uls_cases, fc_mpa, fy_mpa, fy_mpa, (cover_mm or 40.0) / 10.0, 2, bars, None, None, None, 50, 0)
                out["bars"] = {"method": "python_aci318_fallback", "manual_hint_fr": "Dimensionnement > Ferraillage théorique - barres", "robot_note": bar_note, "aci318": aci}
            else:
                out["bars"] = {"method": "robot_member_required_reinf", **({"note": bar_note} if bar_note else {}), **(bar_res or {})}

    return out


def _work_get_rc_reinforcement(
    s: Session,
    targets: Literal["bars", "panels", "both"],
    bars: Selection,
    panels: Selection,
    limit: int,
    offset: Offset,
) -> dict[str, Any]:
    _, status = _results(s)
    out: dict[str, Any] = {"results_status": status, "code": _active_rc_code(s), "units": {"panels": "cm2/m", "bars_long": "cm2", "bars_shear": "cm2/m"}}
    if targets in ("panels", "both"):
        psel = s.select(s.om.IRobotObjectType.I_OT_PANEL, panels)
        out["panels"] = _read_panel_reinf(s, psel, limit=limit, offset=offset) if int(psel.Count) > 0 else {"total": 0, "items": []}
    if targets in ("bars", "both"):
        bsel = bar_selection(s, bars, None, None, None)
        bar_res, note = _read_bar_reinf_robot(s, bsel, limit=limit, offset=offset) if int(bsel.Count) > 0 else ({"total": 0, "items": []}, None)
        out["bars"] = {**(bar_res or {}), **({"note": note} if note else {})}
    return out


async def robot_run_rc_design(
    targets: Annotated[Literal["bars", "panels", "both"], Field(description="Elementos a dimensionar: 'bars', 'panels' o 'both'.")] = "both",
    bars: Selection = None,
    panels: Selection = None,
    uls_cases: Annotated[str | None, Field(description="Casos/combinaciones ELU (p. ej. '101to120').")] = None,
    sls_cases: Annotated[str | None, Field(description="Casos/combinaciones ELS.")] = None,
    cover_mm: Annotated[float | None, Field(gt=0, description="Recubrimiento nominal de cálculo (mm) para el respaldo ACI.")] = None,
    fc_mpa: Annotated[float, Field(gt=0, description="Resistencia f'c del hormigón (MPa) para respaldo ACI.")] = 25.0,
    fy_mpa: Annotated[float, Field(gt=0, description="Límite elástico fy del acero (MPa) para respaldo ACI.")] = 420.0,
    panel_method: Annotated[Literal["wood_armer", "analytical", "nen"], Field(description="Método de cálculo teórico en losas/muros.")] = "wood_armer",
    allow_aci_fallback: Annotated[bool, Field(description="true = si RobotOM no devuelve As en barras, calcula respaldo ACI 318.")] = True,
) -> dict[str, Any]:
    """Calcula armaduras teóricas de hormigón en Robot (ConcrReinfEngine) para paneles y barras, con respaldo ACI 318."""
    return await on_robot(
        lambda s: _work_run_rc_design(s, targets, bars, panels, uls_cases, sls_cases, cover_mm, fc_mpa, fy_mpa, panel_method, allow_aci_fallback)
    )


async def robot_get_rc_reinforcement(
    targets: Annotated[Literal["bars", "panels", "both"], Field(description="Armadura a leer: 'bars', 'panels' o 'both'.")] = "both",
    bars: Selection = None,
    panels: Selection = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lee resultados existentes de armado teórico en paneles (cm²/m con ubicación máxima y mapa) y barras."""
    return await on_robot(lambda s: _work_get_rc_reinforcement(s, targets, bars, panels, limit, offset))


def register_rc_read(mcp: MCPServer) -> None:
    """Registra robot_get_rc_reinforcement (solo lectura)."""
    mcp.tool(name="robot_get_rc_reinforcement", title="Leer armaduras teóricas de hormigón", annotations=READ_ONLY)(robot_get_rc_reinforcement)


def register_rc_write(mcp: MCPServer) -> None:
    """Registra robot_run_rc_design en el servidor MCP."""
    mcp.tool(name="robot_run_rc_design", title="Calcular armado teórico de hormigón", annotations=RC_DESIGN_ANNOTATIONS)(robot_run_rc_design)
