"""Ejecución de verificación y dimensionamiento óptimo de barras/grupos en RDimServer (8.1)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import num, page
from ...core.guard import _execute
from ...core.schema import Cases, DiscardResults, DryRun, Limit, Offset, Selection
from ...core.session import Session
from ..results.common import _cases, _results
from .steel import active_steel_code, rdim_steel_server

_DESIGN_RUN_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
_RUN_HINT = "Ejecuta la verificación o dimensionamiento de acero en Robot (Dimensionnement > Calculs Acier)."


def _solve_targets(
    s: Session,
    rdm: Any,
    targets: Literal["members", "groups"],
    selection: Selection,
) -> list[int]:
    if targets == "members":
        sel = s.select(s.om.IRobotObjectType.I_OT_BAR, selection)
        ids = [int(sel.Get(i)) for i in range(1, int(sel.Count) + 1)]
        if not ids:
            raise ToolError("No hay barras en la selección para verificar.")
        return ids
    gs = rdm.GroupsService
    all_groups = [int(gs.GetUserNo(i)) for i in range(1, int(gs.Count) + 1)]
    if selection:
        wanted = {int(tok) for tok in selection.split() if tok.isdigit()}
        ids = [g for g in all_groups if g in wanted]
    else:
        ids = all_groups
    if not ids:
        raise ToolError("No hay grupos de dimensionamiento de acero disponibles; créalos con robot_create_steel_design_group.")
    return ids


def _read_code_check_label(det: Any) -> str:
    for attr in ("GovernCheck", "CheckName", "RatioType"):
        val = getattr(det, attr, None)  # API: unverified
        if val is not None and str(val).strip():
            return str(val)
    cr = getattr(det, "CodeRes", None)  # API: unverified
    if cr is not None:
        for attr in ("GovernCheck", "FormName", "Equation"):
            val = getattr(cr, attr, None)  # API: unverified
            if val is not None and str(val).strip():
                return str(val)
    return "combined_strength_stability"


def _parse_dim_result(obj_id: int, det: Any, *, is_size: bool) -> dict[str, Any]:
    ratio = float(unverified("IRDimDetailedRes.Ratio", lambda: det.Ratio, _RUN_HINT))  # API: unverified
    gov_case = str(getattr(det, "GovernCaseName", "") or getattr(det, "CaseName", "") or "-")  # API: unverified
    section = str(getattr(det, "ProfileName", "") or "-")  # API: unverified
    gov_check = _read_code_check_label(det)
    entry: dict[str, Any] = {
        "id": obj_id,
        "section": section,
        "ratio": num(ratio, 4),
        "pass": ratio <= 1.0,
        "governing_check": gov_check,
        "governing_case": gov_case,
    }
    if is_size:
        prop_sec = str(getattr(det, "OptimProfileName", "") or getattr(det, "OptProfileName", "") or section)  # API: unverified
        entry["proposed_section"] = prop_sec
    return entry


def _run_rdim(
    s: Session,
    mode: Literal["verify", "size"],
    targets: Literal["members", "groups"],
    target_ids: list[int],
    uls_ids: list[int],
    sls_ids: list[int],
    limit_state: Literal["ULS", "SLS", "BOTH"],
) -> list[dict[str, Any]]:
    om = s.om
    rdm = rdim_steel_server(s)
    eng = rdm.CalculEngine
    cp = eng.GetCalcParam()
    st_obj = om.IRDimStream(rdm.Connection.GetStream())  # API: unverified
    st_obj.Clear()
    st_obj.WriteText(" ".join(str(i) for i in target_ids))

    vt = om.IRDimCalcParamVerifType
    if targets == "groups":
        vtype = unverified("IRDimCalcParamVerifType.I_DCPVT_GROUPS_VERIF", lambda: vt.I_DCPVT_GROUPS_VERIF, _RUN_HINT)  # API: unverified
    else:
        vtype = unverified("IRDimCalcParamVerifType.I_DCPVT_MEMBERS_VERIF", lambda: vt.I_DCPVT_MEMBERS_VERIF, _RUN_HINT)  # API: unverified
    cp.SetObjsList(vtype, st_obj)

    ls_enum = om.IRDimCalcParamLimitStateType
    if limit_state in ("ULS", "BOTH") and uls_ids:
        st_uls = om.IRDimStream(rdm.Connection.GetStream())  # API: unverified
        st_uls.Clear()
        st_uls.WriteText(" ".join(str(i) for i in uls_ids))
        cp.SetUlsLoadsList(st_uls)
        if hasattr(ls_enum, "I_DCPLST_ULTIMATE"):
            cp.SetLimitState(ls_enum.I_DCPLST_ULTIMATE, 1)  # API: unverified
    if limit_state in ("SLS", "BOTH") and sls_ids:
        st_sls = om.IRDimStream(rdm.Connection.GetStream())  # API: unverified
        st_sls.Clear()
        st_sls.WriteText(" ".join(str(i) for i in sls_ids))
        cp.SetSlsLoadsList(st_sls)
        if hasattr(ls_enum, "I_DCPLST_SERVICEABILITY"):
            cp.SetLimitState(ls_enum.I_DCPLST_SERVICEABILITY, 1)  # API: unverified

    if mode == "size":
        opt = cp.GetOptimParam()
        if hasattr(opt, "Optimization"):
            opt.Optimization = 1  # API: unverified
        cp.SetOptimParam(opt)

    eng.SetCalcParam(cp)
    eng.Solve(None)
    all_res = eng.Results()
    parsed: list[dict[str, Any]] = []
    for oid in target_ids:
        det = unverified("IRDimAllRes.Get", lambda i=oid: all_res.Get(i), _RUN_HINT)  # API: unverified
        parsed.append(_parse_dim_result(oid, det, is_size=mode == "size"))
    return parsed


def _work_run_steel_design(
    s: Session,
    mode: Literal["verify", "size"],
    targets: Literal["members", "groups"],
    selection: Selection,
    uls_cases: Cases | None,
    sls_cases: Cases | None,
    limit_state: Literal["ULS", "SLS", "BOTH"],
    apply_sizing: bool,
    dry_run: bool,
    discard_results: bool,
    limit: int,
    offset: Offset,
) -> dict[str, Any]:
    _, status = _results(s)
    rdm = rdim_steel_server(s)
    target_ids = _solve_targets(s, rdm, targets, selection)
    uls_ids = [c["number"] for c in _cases(s, uls_cases, strict=True)] if uls_cases else []
    sls_ids = [c["number"] for c in _cases(s, sls_cases, strict=True)] if sls_cases else []
    code = active_steel_code(s)

    items = _run_rdim(s, mode, targets, target_ids, uls_ids, sls_ids, limit_state)
    sorted_worst = sorted(items, key=lambda x: x["ratio"], reverse=True)
    failing = sum(1 for x in items if not x["pass"])
    summary = {
        "total": len(items),
        "passing": len(items) - failing,
        "failing": failing,
        "max_ratio": sorted_worst[0]["ratio"] if sorted_worst else 0.0,
        "worst_members": sorted_worst[:5],
    }

    sizing_info: dict[str, Any] | None = None
    if mode == "size" and apply_sizing:
        if targets != "members":
            raise ToolError("apply_sizing=true solo aplica secciones directamente cuando targets='members'.")
        lt_sec = s.om.IRobotLabelType.I_LT_BAR_SECTION
        changes = {x["id"]: (x["section"], x["proposed_section"]) for x in items if x.get("proposed_section") and x["proposed_section"] != x["section"]}
        missing_secs = {new for _, new in changes.values() if not s.structure.Labels.Exist(lt_sec, new)}
        if missing_secs:
            raise ToolError(f"Las secciones propuestas no están cargadas en el proyecto: {sorted(missing_secs)}. Cárgalas con robot_add_steel_sections.")
        plan = {"changes": [{"bar": bid, "from": old, "to": new} for bid, (old, new) in changes.items()], "count": len(changes)}

        def _apply() -> dict[str, Any]:
            for bid, (_, new_sec) in changes.items():
                s.om.IRobotBar(s.structure.Bars.Get(bid)).SetLabel(lt_sec, new_sec)
            readback = [{"bar": bid, "section": str(s.om.IRobotBar(s.structure.Bars.Get(bid)).GetLabelName(lt_sec))} for bid in changes]
            return {"applied_sections": readback}

        def _undo() -> list[Any]:
            for bid, (old_sec, _) in changes.items():
                s.om.IRobotBar(s.structure.Bars.Get(bid)).SetLabel(lt_sec, old_sec)
            return list(changes)

        sizing_info = _execute(
            s,
            tool="robot_run_steel_design",
            plan=plan,
            dry_run=dry_run,
            discard_results=discard_results,
            affects_results=True,
            apply=_apply,
            rollback=_undo,
        )

    return {
        "results_status": status,
        "code": code,
        "mode": mode,
        "targets": targets,
        "limit_state": limit_state,
        "summary": summary,
        **({"sizing": sizing_info} if sizing_info is not None else {}),
        **page(len(items), offset, limit, items[offset : offset + limit]),
    }


async def robot_run_steel_design(
    mode: Annotated[Literal["verify", "size"], Field(description="'verify' = comprobar perfiles actuales; 'size' = proponer perfil más ligero válido.")] = "verify",
    targets: Annotated[Literal["members", "groups"], Field(description="Evaluar barras individuales o grupos de dimensionamiento.")] = "members",
    selection: Selection = None,
    uls_cases: Annotated[str | None, Field(description="Combinaciones ELU para resistencia/pandeo (p. ej. '101to120').")] = None,
    sls_cases: Annotated[str | None, Field(description="Combinaciones ELS para flechas (p. ej. '201to210').")] = None,
    limit_state: Annotated[Literal["ULS", "SLS", "BOTH"], Field(description="Estados límite a verificar.")] = "BOTH",
    apply_sizing: Annotated[bool, Field(description="Si mode='size' y true, aplica las secciones propuestas (exige dry_run=false y discard_results).")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Ejecuta verificación o dimensionamiento óptimo en Robot (RDimServer) según la norma activa en preferencias."""
    return await on_robot(
        lambda s: _work_run_steel_design(
            s, mode, targets, selection, uls_cases, sls_cases, limit_state, apply_sizing, dry_run, discard_results, limit, offset
        )
    )


def register_steel_run(mcp: MCPServer) -> None:
    """Registra robot_run_steel_design en el servidor MCP."""
    mcp.tool(name="robot_run_steel_design", title="Verificar o dimensionar acero en Robot", annotations=_DESIGN_RUN_ANNOTATIONS)(robot_run_steel_design)
