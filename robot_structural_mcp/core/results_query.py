"""Motor de consulta masiva de resultados con RobotOM Results.Query y respaldo por lotes."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from .api import unverified
from .formatting import num
from .session import Session

_QUERY_HINT = "Consulta los resultados por partes más pequeñas (limit ≤ 500) o directamente en Robot."

# Cantidad lógica -> (prefijo IRobotExtremeValueType, unidad salida, escala Robot->salida, decimales)
_QUANTITY_SPECS: dict[str, tuple[str, str, float, int]] = {
    "UX": ("I_EVT_DISPLACEMENT_NODE_UX", "mm", 1e3, 4),
    "UY": ("I_EVT_DISPLACEMENT_NODE_UY", "mm", 1e3, 4),
    "UZ": ("I_EVT_DISPLACEMENT_NODE_UZ", "mm", 1e3, 4),
    "RX": ("I_EVT_DISPLACEMENT_NODE_RX", "rad", 1.0, 7),
    "RY": ("I_EVT_DISPLACEMENT_NODE_RY", "rad", 1.0, 7),
    "RZ": ("I_EVT_DISPLACEMENT_NODE_RZ", "rad", 1.0, 7),
    "REAC_FX": ("I_EVT_REACTION_FX", "kN", 1e-3, 3),
    "REAC_FY": ("I_EVT_REACTION_FY", "kN", 1e-3, 3),
    "REAC_FZ": ("I_EVT_REACTION_FZ", "kN", 1e-3, 3),
    "REAC_MX": ("I_EVT_REACTION_MX", "kN·m", 1e-3, 3),
    "REAC_MY": ("I_EVT_REACTION_MY", "kN·m", 1e-3, 3),
    "REAC_MZ": ("I_EVT_REACTION_MZ", "kN·m", 1e-3, 3),
    "FX": ("I_EVT_FORCE_BAR_FX", "kN", 1e-3, 3),
    "FY": ("I_EVT_FORCE_BAR_FY", "kN", 1e-3, 3),
    "FZ": ("I_EVT_FORCE_BAR_FZ", "kN", 1e-3, 3),
    "MX": ("I_EVT_FORCE_BAR_MX", "kN·m", 1e-3, 3),
    "MY": ("I_EVT_FORCE_BAR_MY", "kN·m", 1e-3, 3),
    "MZ": ("I_EVT_FORCE_BAR_MZ", "kN·m", 1e-3, 3),
    "STRESS_MAX": ("I_EVT_STRESS_BAR_SMAX", "MPa", 1e-6, 3),
    "STRESS_MIN": ("I_EVT_STRESS_BAR_SMIN", "MPa", 1e-6, 3),
}

_FE_QUANTITIES = {"MXX", "MYY", "MXY", "NXX", "NYY", "NXY", "QXX", "QYY"}

DEFAULT_QUANTITIES = {
    "nodes": ["UX", "UY", "UZ", "RX", "RY", "RZ"],
    "reactions": ["REAC_FX", "REAC_FY", "REAC_FZ", "REAC_MX", "REAC_MY", "REAC_MZ"],
    "bars": ["FX", "FY", "FZ", "MX", "MY", "MZ"],
    "panels": ["MXX", "MYY", "MXY", "NXX", "NYY", "NXY"],
}


def normalize_quantities(object_type: str, quantities: list[str] | None) -> list[str]:
    """Valida y normaliza la lista de magnitudes solicitadas para un tipo de objeto."""
    if not quantities:
        return list(DEFAULT_QUANTITIES[object_type])
    out: list[str] = []
    for raw in quantities:
        q = raw.strip().upper()
        if q not in _QUANTITY_SPECS and q not in _FE_QUANTITIES:
            allowed = sorted(set(_QUANTITY_SPECS) | _FE_QUANTITIES)
            raise ToolError(f"Magnitud '{raw}' no admitida. Disponibles: {allowed}.")
        if object_type == "panels" and q not in _FE_QUANTITIES:
            raise ToolError(f"Para 'panels' usa magnitudes de EF ({sorted(_FE_QUANTITIES)}), no '{raw}'.")
        if object_type in ("nodes", "reactions") and not (q.startswith(("U", "R")) or q.startswith("REAC_")):
            raise ToolError(f"La magnitud '{raw}' corresponde a barras o paneles, no a '{object_type}'.")
        if object_type == "bars" and q not in ("FX", "FY", "FZ", "MX", "MY", "MZ", "STRESS_MAX", "STRESS_MIN"):
            raise ToolError(f"La magnitud '{raw}' no corresponde a barras.")
        if q not in out:
            out.append(q)
    return out


def quantity_units(quantities: list[str]) -> dict[str, str]:
    """Mapa {magnitud: unidad} para encabezados de tabla y exportación."""
    units: dict[str, str] = {}
    for q in quantities:
        if q in _QUANTITY_SPECS:
            units[q] = _QUANTITY_SPECS[q][1]
        elif q in _FE_QUANTITIES:
            units[q] = "kN·m/m" if q[0] == "M" else "kN/m"
    return units


def _row_meta(row: Any, rpt: Any, obj_type: str) -> tuple[int, int, float | None]:
    if obj_type == "bars":
        p_bar = unverified("IRobotResultParamType.I_RPT_BAR", lambda: int(rpt.I_RPT_BAR), _QUERY_HINT)  # API: unverified
        obj_id = int(unverified("IRobotResultRow.GetParam", lambda: row.GetParam(p_bar), _QUERY_HINT))  # API: unverified
        pos_fn = getattr(rpt, "I_RPT_POSITION", None)  # API: unverified
        pos = (
            float(unverified("IRobotResultRow.GetParam", lambda: row.GetParam(int(pos_fn)), _QUERY_HINT))  # API: unverified
            if pos_fn is not None
            else None
        )
    else:
        p_node = unverified("IRobotResultParamType.I_RPT_NODE", lambda: int(rpt.I_RPT_NODE), _QUERY_HINT)  # API: unverified
        obj_id = int(unverified("IRobotResultRow.GetParam", lambda: row.GetParam(p_node), _QUERY_HINT))  # API: unverified
        pos = None
    case_param = getattr(rpt, "I_RPT_CASE", None) or getattr(rpt, "I_RPT_LOAD_CASE", None)  # API: unverified
    if case_param is None:
        raise ToolError(f"Esta versión de Robot no expone IRobotResultParamType.I_RPT_CASE en la API. {_QUERY_HINT}")
    case_id = int(unverified("IRobotResultRow.GetParam", lambda: row.GetParam(int(case_param)), _QUERY_HINT))  # API: unverified
    return obj_id, case_id, num(pos, 4) if pos is not None else None


def _try_native_query(
    s: Session,
    object_type: str,
    elem_sel: Any,
    case_ids: list[int],
    quantities: list[str],
    points: int,
) -> list[dict[str, Any]] | None:
    """Intenta la consulta masiva paginada mediante Results.Query / IRobotResultQueryParams."""
    if object_type == "panels" or any(q in _FE_QUANTITIES for q in quantities):
        return None
    om = s.om
    ot = om.IRobotObjectType
    try:
        ct_qp = unverified(
            "IRobotComponentType.I_CT_RESULT_QUERY_PARAMS",
            lambda: om.IRobotComponentType.I_CT_RESULT_QUERY_PARAMS,  # API: unverified
            _QUERY_HINT,
        )
        qp = unverified(
            "IRobotResultQueryParams",
            lambda: om.IRobotResultQueryParams(s.app.CmpntFactory.Create(ct_qp)),  # API: unverified
            _QUERY_HINT,
        )
        ct_rs = getattr(om.IRobotComponentType, "I_CT_RESULT_ROW_SET", None)  # API: unverified
        row_set = unverified(
            "IRobotResultRowSet",
            lambda: om.IRobotResultRowSet(s.app.CmpntFactory.Create(ct_rs)) if ct_rs is not None else om.RobotResultRowSet(),  # API: unverified
            _QUERY_HINT,
        )
        rpt = unverified("IRobotResultParamType", lambda: om.IRobotResultParamType, _QUERY_HINT)  # API: unverified
        evt = unverified("IRobotExtremeValueType", lambda: om.IRobotExtremeValueType, _QUERY_HINT)  # API: unverified
        rqrt = om.IRobotResultQueryReturnType

        target_ot = ot.I_OT_BAR if object_type == "bars" else ot.I_OT_NODE
        qp.Selection.Set(target_ot, elem_sel)
        case_sel = s.structure.Selections.Create(ot.I_OT_CASE)
        for cid in case_ids:
            case_sel.AddOne(int(cid))
        qp.Selection.Set(ot.I_OT_CASE, case_sel)
        if object_type == "bars":
            div_param = getattr(rpt, "I_RPT_BAR_ELEMENT_DIV_COUNT", None)  # API: unverified
            if div_param is not None:
                qp.SetParam(int(div_param), int(points))

        id_pairs: list[tuple[str, int, float, int]] = []
        qp.ResultIds.SetSize(len(quantities))
        for idx, q in enumerate(quantities, start=1):
            evt_name, _, scale, digits = _QUANTITY_SPECS[q]
            evt_id = int(unverified(f"IRobotExtremeValueType.{evt_name}", lambda n=evt_name: getattr(evt, n), _QUERY_HINT))  # API: unverified
            qp.ResultIds.Set(idx, evt_id)
            id_pairs.append((q, evt_id, scale, digits))

        rows: list[dict[str, Any]] = []
        more_code = int(rqrt.I_RQRT_MORE_AVAILABLE)
        while True:
            ret = int(s.structure.Results.Query(qp, row_set))
            ok = bool(unverified("IRobotResultRowSet.MoveFirst", lambda: row_set.MoveFirst(), _QUERY_HINT))  # API: unverified
            while ok:
                cur = unverified("IRobotResultRowSet.CurrentRow", lambda: row_set.CurrentRow, _QUERY_HINT)  # API: unverified
                obj_id, case_id, pos = _row_meta(cur, rpt, object_type)
                vals = {
                    q: num(
                        float(unverified("IRobotResultRow.GetValue", lambda eid=evt_id: cur.GetValue(eid), _QUERY_HINT)) * scale,  # API: unverified
                        digits,
                    )
                    for q, evt_id, scale, digits in id_pairs
                }
                rows.append({"object": obj_id, "case": case_id, "position": pos, "values": vals})
                ok = bool(unverified("IRobotResultRowSet.MoveNext", lambda: row_set.MoveNext(), _QUERY_HINT))  # API: unverified
            if ret != more_code:
                break
        return rows
    except ToolError:
        return None
    except Exception:
        return None


def _batched_fallback(
    s: Session,
    object_type: str,
    elem_ids: list[int],
    case_ids: list[int],
    quantities: list[str],
    points: int,
) -> list[dict[str, Any]]:
    """Respaldo por lotes sobre servidores por elemento cuando Results.Query no está disponible."""
    res = s.structure.Results
    rows: list[dict[str, Any]] = []
    stations = [k / (points - 1) for k in range(points)] if points > 1 else [0.0]

    if object_type in ("nodes", "reactions"):
        reac_srv = res.Nodes.Reactions if any(q.startswith("REAC_") for q in quantities) else None
        disp_srv = res.Nodes.Displacements if any(q.startswith(("U", "R")) for q in quantities) else None
        for nid in elem_ids:
            for cid in case_ids:
                rdata = reac_srv.Value(nid, cid) if reac_srv is not None else None
                ddata = disp_srv.Value(nid, cid) if disp_srv is not None else None
                vals: dict[str, float] = {}
                for q in quantities:
                    _, _, scale, digits = _QUANTITY_SPECS[q]
                    if q.startswith("REAC_"):
                        vals[q] = num(float(getattr(rdata, q.split("_", 1)[1])) * scale, digits)
                    else:
                        vals[q] = num(float(getattr(ddata, q)) * scale, digits)
                rows.append({"object": nid, "case": cid, "position": None, "values": vals})
        return rows

    if object_type == "bars":
        f_srv = res.Bars.Forces if any(q in ("FX", "FY", "FZ", "MX", "MY", "MZ") for q in quantities) else None
        s_srv = res.Bars.Stresses if any(q.startswith("STRESS_") for q in quantities) else None
        for bid in elem_ids:
            for cid in case_ids:
                for pos in stations:
                    fdata = f_srv.Value(bid, cid, pos) if f_srv is not None else None
                    sdata = s_srv.Value(bid, cid, pos) if s_srv is not None else None
                    vals = {}
                    for q in quantities:
                        _, _, scale, digits = _QUANTITY_SPECS[q]
                        if q in ("FX", "FY", "FZ", "MX", "MY", "MZ"):
                            vals[q] = num(float(getattr(fdata, q)) * scale, digits)
                        elif q == "STRESS_MAX":
                            vals[q] = num(float(sdata.Smax) * scale, digits)
                        else:
                            vals[q] = num(float(sdata.Smin) * scale, digits)
                    rows.append({"object": bid, "case": cid, "position": num(pos, 4), "values": vals})
        return rows

    # Panels (esfuerzos de elementos finitos extremos globales por panel)
    om = s.om
    params = om.IRobotFeExtremeParams(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_FE_EXTREME_PARAMS))
    for pid in elem_ids:
        for cid in case_ids:
            params.PanelSel = str(pid)
            params.CaseSel = str(cid)
            vals = {}
            for q in quantities:
                params.ResultId = getattr(om.IRobotFeResultType, f"I_FRT_DETAILED_{q}")
                mv = res.FiniteElems.MaxValue(params)
                vals[q] = num(float(mv.Value) / 1e3, 3) if mv.IsAvailable else None  # type: ignore[assignment]
            rows.append({"object": pid, "case": cid, "position": None, "values": vals})
    return rows


def query_results(
    s: Session,
    object_type: Literal["nodes", "reactions", "bars", "panels"] | str,
    elem_sel: Any,
    case_ids: list[int],
    quantities: list[str] | None = None,
    *,
    points: int = 3,
    allow_fallback: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    """Ejecuta consulta masiva devolviendo (filas [{object, case, position, values}], método)."""
    qs = normalize_quantities(object_type, quantities)
    elem_ids = [int(elem_sel.Get(i)) for i in range(1, int(elem_sel.Count) + 1)]
    if not elem_ids or not case_ids:
        return [], "robot_query"
    native = _try_native_query(s, object_type, elem_sel, case_ids, qs, points)
    if native is not None:
        return native, "robot_query"
    if not allow_fallback:
        raise ToolError(f"La API nativa Results.Query no está disponible para '{object_type}'. {_QUERY_HINT}")
    return _batched_fallback(s, object_type, elem_ids, case_ids, qs, points), "batched_fallback"
