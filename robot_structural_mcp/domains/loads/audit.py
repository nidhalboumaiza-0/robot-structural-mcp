"""Auditoría de cargas por caso simple: totales, resultantes, signos, duplicados y referencias (5.7)."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.labels import generated_records
from ...core.schema import READ_ONLY
from ...core.session import Session, parse_selection
from ...engineering.hydrostatic import hydrostatic_resultant
from ..geometry._poly import panel_contour_vertices, plane_basis
from ._tributary import contour_area_m2
from .cladding import _all_objects_map, _is_cladding_obj
from .edit_loads import _enum_id_map, record_fingerprint

_GRAVITY_NATURES = {"PERMANENT", "LIVE", "EXPLOATATION", "SNOW"}


def _model_audit_cache(s: Session) -> dict[str, Any]:
    om = s.om
    nodes_srv, bars_srv = s.structure.Nodes, s.structure.Bars
    nodes: dict[int, tuple[float, float, float]] = {}
    ncol = nodes_srv.GetMany(s.select(om.IRobotObjectType.I_OT_NODE, None))
    for i in range(1, int(ncol.Count) + 1):
        nd = om.IRobotNode(ncol.Get(i))
        nodes[int(nd.Number)] = (float(nd.X), float(nd.Y), float(nd.Z))
    bars: dict[int, tuple[float, tuple[float, float, float], tuple[float, float, float]]] = {}
    bcol = bars_srv.GetMany(s.select(om.IRobotObjectType.I_OT_BAR, None))
    for i in range(1, int(bcol.Count) + 1):
        bar = om.IRobotBar(bcol.Get(i))
        n1 = nodes.get(int(bar.StartNode), (0.0, 0.0, 0.0))
        n2 = nodes.get(int(bar.EndNode), (0.0, 0.0, 0.0))
        mid = ((n1[0] + n2[0]) / 2.0, (n1[1] + n2[1]) / 2.0, (n1[2] + n2[2]) / 2.0)
        dx, dy, dz = n2[0] - n1[0], n2[1] - n1[1], n2[2] - n1[2]
        length = float(bar.Length) if getattr(bar, "Length", None) else math.hypot(dx, dy, dz)
        axis_x = (dx / length, dy / length, dz / length) if length > 1e-9 else (1.0, 0.0, 0.0)
        bars[int(bar.Number)] = (length, mid, axis_x)
    surfaces: dict[int, tuple[list[tuple[float, float, float]], float, tuple[float, float, float], tuple[float, float, float], bool]] = {}
    for oid, obj in _all_objects_map(s).items():
        verts = panel_contour_vertices(obj, om)
        area = contour_area_m2(verts)
        if len(verts) >= 3:
            _, normal, _, _ = plane_basis(verts)
            cx = sum(v[0] for v in verts) / len(verts)
            cy = sum(v[1] for v in verts) / len(verts)
            cz = sum(v[2] for v in verts) / len(verts)
        else:
            normal, cx, cy, cz = (0.0, 0.0, 1.0), 0.0, 0.0, 0.0
        surfaces[oid] = (verts, area, (cx, cy, cz), normal, _is_cladding_obj(obj, om))
    return {"nodes": nodes, "bars": bars, "surfaces": surfaces}


def _bar_local_to_global(fx: float, fy: float, fz: float, axis_x: tuple[float, float, float]) -> tuple[float, float, float]:
    ux, uy, uz = axis_x
    if abs(ux) < 1e-6 and abs(uy) < 1e-6:
        vx, vy, vz = (0.0, 1.0, 0.0)
    else:
        hlen = math.hypot(-uy, ux)
        vx, vy, vz = (-uy / hlen, ux / hlen, 0.0)
    wx, wy, wz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return (fx * ux + fy * vx + fz * wx, fx * uy + fy * vy + fz * wy, fx * uz + fy * vz + fz * wz)


def _record_force_contrib(om: Any, rec: Any, cache: dict[str, Any]) -> tuple[tuple[float, float, float], tuple[float, float, float], bool, list[int]]:
    """Devuelve ((fx, fy, fz) kN, momento ponderado (rx*m, ry*m, rz*m), usa_cladding, obj_faltantes)."""
    kind = enum_name(rec.Type)
    id_map = _enum_id_map(om, kind)
    vals = {short: float(rec.GetValue(vid)) for short, vid in id_map.items()}
    try:
        otype = enum_name(rec.ObjectType)
        obj_ids = [int(rec.Objects.Get(j)) for j in range(1, int(rec.Objects.Count) + 1)]
    except Exception:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), False, []
    nodes, bars, surfaces = cache["nodes"], cache["bars"], cache["surfaces"]
    missing: list[int] = []
    hits_cladding = False
    fx = fy = fz = wx = wy = wz = 0.0

    def acc(dfx: float, dfy: float, dfz: float, pos: tuple[float, float, float]) -> None:
        nonlocal fx, fy, fz, wx, wy, wz
        fx += dfx
        fy += dfy
        fz += dfz
        w = math.hypot(dfx, dfy, dfz)
        wx += w * pos[0]
        wy += w * pos[1]
        wz += w * pos[2]

    if kind == "NODE_FORCE":
        dfx, dfy, dfz = vals.get("FX", 0.0) * 1e-3, vals.get("FY", 0.0) * 1e-3, vals.get("FZ", 0.0) * 1e-3
        for nid in obj_ids:
            if nid not in nodes:
                missing.append(nid)
            else:
                acc(dfx, dfy, dfz, nodes[nid])
    elif kind == "BAR_UNIFORM":
        lx, ly, lz = vals.get("PX", 0.0) * 1e-3, vals.get("PY", 0.0) * 1e-3, vals.get("PZ", 0.0) * 1e-3
        is_loc = vals.get("LOCAL", 0.0) > 0.5
        for bid in obj_ids:
            if bid not in bars:
                missing.append(bid)
            else:
                length, mid, ax = bars[bid]
                gx, gy, gz = _bar_local_to_global(lx, ly, lz, ax) if is_loc else (lx, ly, lz)
                acc(gx * length, gy * length, gz * length, mid)
    elif kind == "BAR_FORCE_CONCENTRATED":
        lx, ly, lz = vals.get("FX", 0.0) * 1e-3, vals.get("FY", 0.0) * 1e-3, vals.get("FZ", 0.0) * 1e-3
        is_loc = vals.get("LOCAL", 0.0) > 0.5
        for bid in obj_ids:
            if bid not in bars:
                missing.append(bid)
            else:
                _, mid, ax = bars[bid]
                gx, gy, gz = _bar_local_to_global(lx, ly, lz, ax) if is_loc else (lx, ly, lz)
                acc(gx, gy, gz, mid)
    elif kind == "BAR_TRAPEZOIDALE":
        tr = om.IRobotLoadRecordBarTrapezoidal(rec)
        if int(tr.PointCount) >= 2:
            p1, p2 = tr.GetPoint(1, 0.0, 0.0, 0.0, 0.0)[-4:], tr.GetPoint(2, 0.0, 0.0, 0.0, 0.0)[-4:]
            avg = (0.5 * (p1[0] + p2[0]) * 1e-3, 0.5 * (p1[1] + p2[1]) * 1e-3, 0.5 * (p1[2] + p2[2]) * 1e-3)
            is_rel = vals.get("RELATIVE", 0.0) > 0.5
            for bid in obj_ids:
                if bid not in bars:
                    missing.append(bid)
                else:
                    length, mid, ax = bars[bid]
                    span = abs(p2[3] - p1[3]) * (length if is_rel else 1.0)
                    acc(avg[0] * span, avg[1] * span, avg[2] * span, mid)
    elif kind in ("UNIFORM", "SURFACE_ON_OBJECT", "PRESSURE"):
        for oid in obj_ids:
            if oid not in surfaces:
                missing.append(oid)
            else:
                verts, area, cent, normal, is_clad = surfaces[oid]
                if is_clad:
                    hits_cladding = True
                if kind == "PRESSURE":
                    gamma_kpa_m = vals.get("RO", 0.0) * 1e-3
                    h_lvl = vals.get("H", 0.0)
                    hr = hydrostatic_resultant(verts, h_lvl, abs(gamma_kpa_m))
                    mag = hr.get("force_kn", 0.0) * (1.0 if gamma_kpa_m >= 0 else -1.0)
                    pos = tuple(hr["center"]) if hr.get("submerged") else cent
                    acc(mag * normal[0], mag * normal[1], mag * normal[2], pos)  # type: ignore[arg-type]
                else:
                    px, py, pz = vals.get("PX", 0.0) * 1e-3, vals.get("PY", 0.0) * 1e-3, vals.get("PZ", 0.0) * 1e-3
                    is_loc = vals.get("LOCAL_SYSTEM", 0.0) > 0.5
                    if is_loc:
                        acc(pz * area * normal[0], pz * area * normal[1], pz * area * normal[2], cent)
                    else:
                        acc(px * area, py * area, pz * area, cent)
    else:
        pool = nodes if otype == "NODE" else (bars if otype == "BAR" else surfaces)
        for oid in obj_ids:
            if oid not in pool:
                missing.append(oid)
    return (fx, fy, fz), (wx, wy, wz), hits_cladding, missing


def _audit_one_case(s: Session, rcase: Any, cache: dict[str, Any], expected: dict[int, float] | None) -> dict[str, Any]:
    om = s.om
    cnum, cname, cnat = int(rcase.Number), str(rcase.Name), enum_name(rcase.Nature)
    records = om.IRobotSimpleCase(rcase).Records
    gen = generated_records(om, records)
    seen_fps: dict[tuple[Any, ...], int] = {}
    duplicates: list[dict[str, Any]] = []
    deleted_refs: list[dict[str, Any]] = []
    unmeshed_claddings: list[int] = []
    suspicious: list[str] = []
    fx = fy = fz = wx = wy = wz = 0.0
    user_count = 0
    for idx in range(1, int(records.Count) + 1):
        if idx in gen:
            continue
        user_count += 1
        rec = as_iface(records.Get(idx), "IRobotLoadRecord", om)
        kind = enum_name(rec.Type)
        fp = record_fingerprint(om, rec)
        if fp in seen_fps:
            duplicates.append({"first_index": seen_fps[fp], "duplicate_index": idx, "type": kind})
        else:
            seen_fps[fp] = idx
        (dfx, dfy, dfz), (dwx, dwy, dwz), hit_clad, missing = _record_force_contrib(om, rec, cache)
        fx += dfx
        fy += dfy
        fz += dfz
        wx += dwx
        wy += dwy
        wz += dwz
        if missing:
            deleted_refs.append({"index": idx, "type": kind, "missing_objects": missing})
        if hit_clad and len(gen) == 0:
            unmeshed_claddings.append(idx)
        if cnat in _GRAVITY_NATURES and dfz > 1e-3:
            suspicious.append(f"Registro {idx} ({kind}) en caso gravitatorio '{cname}' ({cnat}) apunta hacia arriba (+Z={dfz:+.2f} kN).")
        if kind in ("DEAD", "BAR_DEAD") and float(rec.GetValue(int(om.IRobotDeadRecordValues.I_DRV_Z))) > 0:
            suspicious.append(f"Registro {idx} ({kind}) tiene peso propio positivo (+Z hacia arriba).")
    w_tot = abs(fx) + abs(fy) + abs(fz)
    if cnat in _GRAVITY_NATURES and fz > 1e-3 and not suspicious:
        suspicious.append(f"Caso gravitatorio '{cname}' ({cnat}) tiene fuerza neta vertical hacia arriba (ΣFz={fz:+.2f} kN).")
    pos = [num(wx / w_tot, 3), num(wy / w_tot, 3), num(wz / w_tot, 3)] if w_tot > 1e-6 else None
    item: dict[str, Any] = {
        "case": cnum,
        "name": cname,
        "nature": cnat,
        "records": user_count,
        "generated_records": len(gen),
        "empty": user_count == 0,
        "sum_fx_kn": num(fx, 3),
        "sum_fy_kn": num(fy, 3),
        "sum_fz_kn": num(fz, 3),
        "resultant_pos_m": pos,
        "duplicated_records": duplicates,
        "deleted_object_refs": deleted_refs,
        "unmeshed_cladding_loads": unmeshed_claddings,
        "suspicious_sign": suspicious,
    }
    if expected and cnum in expected:
        exp_val = float(expected[cnum])
        diff = fz - exp_val
        pct = (diff / exp_val * 100.0) if abs(exp_val) > 1e-9 else None
        item["expected_comparison"] = {
            "expected_fz_kn": num(exp_val, 3),
            "actual_fz_kn": num(fz, 3),
            "diff_kn": num(diff, 3),
            "diff_pct": num(pct, 2) if pct is not None else None,
        }
    return item


def _work_audit_loads(s: Session, cases: str | None, expected: dict[int, float] | None) -> dict[str, Any]:
    om = s.om
    cases_srv = s.structure.Cases
    wanted = {n for a, b, step in parse_selection(cases) for n in range(a, b + 1, step)} if cases else None
    cache = _model_audit_cache(s)
    col = cases_srv.GetAll()
    audited: list[dict[str, Any]] = []
    for i in range(1, int(col.Count) + 1):
        rcase = om.IRobotCase(col.Get(i))
        cnum = int(rcase.Number)
        if wanted is not None and cnum not in wanted:
            continue
        if enum_name(rcase.Type) != "SIMPLE":
            continue
        audited.append(_audit_one_case(s, rcase, cache, expected))
    if wanted is not None and not audited:
        raise ToolError(f"Ninguno de los casos '{cases}' existe como caso simple.")
    flags = {
        "empty_cases": [c["case"] for c in audited if c["empty"]],
        "cases_with_suspicious_sign": [c["case"] for c in audited if c["suspicious_sign"]],
        "cases_with_duplicates": [c["case"] for c in audited if c["duplicated_records"]],
        "cases_with_deleted_refs": [c["case"] for c in audited if c["deleted_object_refs"]],
        "cases_with_unmeshed_claddings": [c["case"] for c in audited if c["unmeshed_cladding_loads"]],
    }
    return {"total_cases": len(audited), "cases": audited, "flags": flags}


async def robot_audit_loads(
    cases: Annotated[str | None, Field(description="Casos simples a auditar (ej. '1to4'). Omitir = todos los simples.")] = None,
    expected: Annotated[dict[int, float] | None, Field(description="Totales verticales esperados opcionales {caso: fz_kn} para comparar en %.")] = None,
) -> dict[str, Any]:
    """Audita cargas de casos simples: ΣFx/Fy/Fz, punto resultante, casos vacíos, duplicados, referencias rotas y signos sospechosos."""
    return await on_robot(lambda s: _work_audit_loads(s, cases, expected))


def register_read(mcp: MCPServer) -> None:
    """Registra la herramienta de auditoría de cargas."""
    mcp.tool(name="robot_audit_loads", title="Auditar cargas por caso", annotations=READ_ONLY)(robot_audit_loads)
