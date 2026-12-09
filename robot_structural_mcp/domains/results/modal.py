"""Formas modales (eigenvectores) y ampliación de tabla modal con masas efectivas y convergencia (7.3)."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page, window
from ...core.schema import READ_ONLY, Limit, Offset, Selection
from ...core.session import Session
from .common import _modal_case, _results

_MODAL_HINT = "Consulta los vectores propios o parámetros modales en Robot (Resultados > Avanzado > Análisis modal)."


def _resolve_modal_case(s: Session, case: int | None) -> tuple[int, Any, int]:
    server = s.structure.Cases
    if case is None:
        number = _modal_case(s)
        if number is None:
            raise ToolError("El modelo no tiene ningún caso de análisis modal.")
    else:
        number = case
        if not server.Exist(number):
            raise ToolError(f"No existe el caso {number}. Consulta robot_list_load_cases.")
    robot_case = server.Get(number)
    if enum_name(robot_case.Type) != "SIMPLE":
        raise ToolError(f"El caso {number} es una combinación; indica el caso modal.")
    count = int(s.om.IRobotSimpleCase(robot_case).ModesCount)
    if count <= 0:
        raise ToolError(f"El caso {number} ('{robot_case.Name}') no tiene modos calculados.")
    return number, robot_case, count


def modal_mode_extra(eigen_val: Any, current: Any, total: Any) -> dict[str, Any]:
    """Campos adicionales para cada modo en robot_get_modal_results (masas efectivas, precisión, participación)."""
    tx_t = float(total.UX) / 1e3
    ty_t = float(total.UY) / 1e3
    tz_t = float(total.UZ) / 1e3
    extra: dict[str, Any] = {
        "effective_mass_t": {
            "ux": num(float(current.UX) / 100.0 * tx_t, 4),
            "uy": num(float(current.UY) / 100.0 * ty_t, 4),
            "uz": num(float(current.UZ) / 100.0 * tz_t, 4),
        }
    }
    for attr, key, digits in (
        ("EigenValue", "eigenvalue", 4),
        ("Damping", "damping_pct", 3),
        ("Precision", "precision", 8),
        ("Energy", "energy", 4),
    ):
        val = getattr(eigen_val, attr, None)
        if val is not None:
            extra[key] = num(float(val), digits)
    part = getattr(eigen_val, "AvPartCoeff", None)
    if part is not None:
        if isinstance(part, (int, float)):
            extra["participation_coeff"] = num(float(part), 5)
        else:
            pf = {ax.lower(): num(float(getattr(part, ax)), 5) for ax in ("UX", "UY", "UZ") if getattr(part, ax, None) is not None}
            if pf:
                extra["participation_factor"] = pf
    return extra


def modal_table_meta(s: Session, robot_case: Any, total: Any, eigen_vals: list[Any]) -> dict[str, Any]:
    """Campos globales adicionales para robot_get_modal_results: masa total (kg) y convergencia."""
    out: dict[str, Any] = {
        "total_mass_kg": {"x": num(float(total.UX), 2), "y": num(float(total.UY), 2), "z": num(float(total.UZ), 2)}
    }
    precisions = [float(v.Precision) for v in eigen_vals if getattr(v, "Precision", None) is not None]
    conv: dict[str, Any] = {}
    if precisions:
        conv["max_measured_precision"] = max(precisions)
    try:
        sc = s.om.IRobotSimpleCase(robot_case)
        mp = s.om.IRobotModalAnalysisParams(sc.GetAnalysisParams())
        conv["method"] = enum_name(mp.Method)
        conv["mass_matrix"] = enum_name(mp.MassMatrix)
        conv["tolerance"] = float(mp.Tolerance)
        conv["max_iterations"] = int(mp.IterationsCount)
        conv["modes_requested"] = int(mp.ModesCount)
        conv["target_mass_participation_pct"] = float(mp.MassParticipation)
        conv["sturm_verification"] = bool(mp.SturmVerification)
    except Exception:
        pass
    if conv:
        out["convergence"] = conv
    return out


def _try_query_eigenvectors(
    s: Session,
    node_sel: Any,
    case_num: int,
    modes_req: list[int],
) -> dict[tuple[int, int], dict[str, float]] | None:
    """Intenta leer vectores modales en lote con Results.Query + I_RPT_MODE."""
    om = s.om
    ot = om.IRobotObjectType
    try:
        ct_qp = unverified("IRobotComponentType.I_CT_RESULT_QUERY_PARAMS", lambda: om.IRobotComponentType.I_CT_RESULT_QUERY_PARAMS, _MODAL_HINT)  # API: unverified
        qp = om.IRobotResultQueryParams(s.app.CmpntFactory.Create(ct_qp))
        ct_rs = getattr(om.IRobotComponentType, "I_CT_RESULT_ROW_SET", None)  # API: unverified
        row_set = om.IRobotResultRowSet(s.app.CmpntFactory.Create(ct_rs)) if ct_rs is not None else om.RobotResultRowSet()  # API: unverified
        rpt = om.IRobotResultParamType
        evt = om.IRobotExtremeValueType
        rqrt = om.IRobotResultQueryReturnType
        p_node = int(unverified("IRobotResultParamType.I_RPT_NODE", lambda: rpt.I_RPT_NODE, _MODAL_HINT))  # API: unverified
        p_mode = int(unverified("IRobotResultParamType.I_RPT_MODE", lambda: rpt.I_RPT_MODE, _MODAL_HINT))  # API: unverified
        evt_ids = {c: int(unverified(f"IRobotExtremeValueType.I_EVT_DISPLACEMENT_NODE_{c}", lambda c=c: getattr(evt, f"I_EVT_DISPLACEMENT_NODE_{c}"), _MODAL_HINT)) for c in ("UX", "UY", "UZ", "RX", "RY", "RZ")}  # API: unverified

        qp.Selection.Set(ot.I_OT_NODE, node_sel)
        csel = s.structure.Selections.Create(ot.I_OT_CASE)
        csel.AddOne(case_num)
        qp.Selection.Set(ot.I_OT_CASE, csel)
        qp.SetParam(p_mode, modes_req[0] if len(modes_req) == 1 else 0)
        qp.ResultIds.SetSize(6)
        for idx, eid in enumerate(evt_ids.values(), start=1):
            qp.ResultIds.Set(idx, eid)

        raw: dict[tuple[int, int], dict[str, float]] = {}
        more_code = int(rqrt.I_RQRT_MORE_AVAILABLE)
        wanted = set(modes_req)
        while True:
            ret = int(s.structure.Results.Query(qp, row_set))
            ok = bool(unverified("IRobotResultRowSet.MoveFirst", lambda: row_set.MoveFirst(), _MODAL_HINT))  # API: unverified
            while ok:
                cur = row_set.CurrentRow
                nid = int(cur.GetParam(p_node))
                m_idx = int(cur.GetParam(p_mode))
                if m_idx in wanted:
                    raw[(nid, m_idx)] = {c: float(cur.GetValue(eid)) for c, eid in evt_ids.items()}
                ok = bool(row_set.MoveNext())
            if ret != more_code:
                break
        return raw or None
    except Exception:
        return None


def _read_single_eigenvector(res: Any, nid: int, case_num: int, mode: int) -> dict[str, float]:
    try:
        eig = unverified("IRobotAdvancedResultServer.Eigenvectors", lambda: res.Advanced.Eigenvectors, _MODAL_HINT)  # API: unverified
        vec = unverified("IRobotEigenvectorsServer.Value", lambda: eig.Value(nid, case_num, mode), _MODAL_HINT)  # API: unverified
        return {c: float(getattr(vec, c)) for c in ("UX", "UY", "UZ", "RX", "RY", "RZ")}
    except ToolError:
        disp = unverified(
            "IRobotNodeDisplacementServer.DynValue",
            lambda: res.Nodes.Displacements.DynValue(nid, case_num, mode),  # API: unverified
            _MODAL_HINT,
        )
        return {c: float(getattr(disp, c)) for c in ("UX", "UY", "UZ", "RX", "RY", "RZ")}


def _work_mode_shapes(
    s: Session,
    case: int | None,
    modes: list[int] | None,
    selection: Selection,
    limit: int,
    offset: Offset,
) -> dict[str, Any]:
    res, status = _results(s)
    number, robot_case, count = _resolve_modal_case(s, case)
    modes_req = list(dict.fromkeys(modes)) if modes else list(range(1, min(count, 3) + 1))
    bad = [m for m in modes_req if m < 1 or m > count]
    if bad:
        raise ToolError(f"Modos fuera de rango (1..{count}): {bad}.")

    node_sel = s.select(s.om.IRobotObjectType.I_OT_NODE, selection)
    col = s.structure.Nodes.GetMany(node_sel)
    total = int(col.Count)
    if total == 0:
        raise ToolError("La selección no contiene nudos.")
    indexes = window(total, offset, limit)
    node_ids = [int(s.om.IRobotNode(col.Get(i)).Number) for i in indexes]
    page_sel = s.structure.Selections.Create(s.om.IRobotObjectType.I_OT_NODE)
    for nid in node_ids:
        page_sel.AddOne(nid)

    bulk_raw = _try_query_eigenvectors(s, page_sel, number, modes_req)
    method = "robot_query" if bulk_raw is not None else "eigenvectors_server"
    by_mode_raw: dict[int, dict[int, dict[str, float]]] = {}
    for m in modes_req:
        by_mode_raw[m] = {
            nid: (bulk_raw[(nid, m)] if bulk_raw and (nid, m) in bulk_raw else _read_single_eigenvector(res, nid, number, m))
            for nid in node_ids
        }

    # Normalizar también respecto al máximo desplazamiento nodal de traslación del modo (= 1.0)
    scales: dict[int, float] = {}
    for m in modes_req:
        peak = max(
            (math.sqrt(v["UX"] ** 2 + v["UY"] ** 2 + v["UZ"] ** 2) for v in by_mode_raw[m].values()),
            default=1.0,
        )
        scales[m] = peak if peak > 1e-12 else 1.0

    items = []
    for nid in node_ids:
        mode_map = {}
        for m in modes_req:
            raw = by_mode_raw[m][nid]
            sc = scales[m]
            mode_map[str(m)] = {
                "ux": num(raw["UX"] / sc, 5), "uy": num(raw["UY"] / sc, 5), "uz": num(raw["UZ"] / sc, 5),
                "rx": num(raw["RX"] / sc, 6), "ry": num(raw["RY"] / sc, 6), "rz": num(raw["RZ"] / sc, 6),
                "raw": {c.lower(): num(raw[c], 6) for c in ("UX", "UY", "UZ", "RX", "RY", "RZ")},
            }
        items.append({"node": nid, "modes": mode_map})

    return {
        "results_status": status,
        "method": method,
        "case": number,
        "name": str(robot_case.Name),
        "modes_requested": modes_req,
        "normalization": "unit_peak_translation_over_selected_nodes (raw conserva el vector propio devuelto por Robot)",
        **page(total, offset, limit, items),
    }


async def robot_get_mode_shapes(
    case: Annotated[int | None, Field(ge=1, description="Caso modal. Omitir = primer caso modal.")] = None,
    modes: Annotated[list[int] | None, Field(description="Números de modo a leer (p. ej. [1, 2]). Omitir = primeros 3.")] = None,
    selection: Selection = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Desplazamientos modales por nudo (formas modales normalizadas y vector propio bruto) paginados."""
    return await on_robot(lambda s: _work_mode_shapes(s, case, modes, selection, limit, offset))


def register_modal(mcp: MCPServer) -> None:
    """Registra robot_get_mode_shapes en el servidor MCP."""
    mcp.tool(name="robot_get_mode_shapes", title="Formas modales por nudo", annotations=READ_ONLY)(robot_get_mode_shapes)
