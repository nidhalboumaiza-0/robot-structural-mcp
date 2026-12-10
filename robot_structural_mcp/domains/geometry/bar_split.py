"""División e intersección 3D de barras preservando etiquetas, relajaciones extremas y cargas."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.geometry import GEO_TOL
from ...core.guard import _delete_created, _execute, _free_numbers, _resolve
from ...core.labels import generated_records
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from ._copy_helpers import all_node_coords as _all_node_coords
from ._copy_helpers import copy_bar_props as _copy_bar_props
from ._copy_helpers import duplicate_record as _duplicate_record
from ._copy_helpers import extract_trapezoid_points as _extract_trapezoid_points
from ._copy_helpers import find_coincident as _find_coincident
from ._copy_helpers import restore_load_record as _restore_load_record
from ._copy_helpers import slice_trapezoid as _slice_trapezoid
from ._copy_helpers import snapshot_load_record as _snapshot_load_record
from ._copy_helpers import trap_rel_id as _trap_rel_id
from ._copy_helpers import write_trapezoid_points as _write_trapezoid_points

_SPLIT_HINT = "Divide o interseca las barras manualmente en Robot (Edición > Dividir / Intersecar)."
_SPLITTABLE_LOADS = {"BAR_UNIFORM", "BAR_DEAD", "BAR_FORCE_CONCENTRATED", "BAR_FORCE_CONCENTRATE", "BAR_TRAPEZOIDALE"}
_REL_DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")
_STIFF_ATTRS = ("KX", "KY", "KZ", "HX", "HY", "HZ")


def _closest_segment_params(
    a1: tuple[float, float, float],
    b1: tuple[float, float, float],
    a2: tuple[float, float, float],
    b2: tuple[float, float, float],
) -> tuple[float, float, float]:
    d1 = (b1[0] - a1[0], b1[1] - a1[1], b1[2] - a1[2])
    d2 = (b2[0] - a2[0], b2[1] - a2[1], b2[2] - a2[2])
    r = (a1[0] - a2[0], a1[1] - a2[1], a1[2] - a2[2])
    a = sum(v * v for v in d1)
    e = sum(v * v for v in d2)
    f = sum(u * v for u, v in zip(d2, r))
    if a <= 1e-12 and e <= 1e-12:
        return 0.0, 0.0, math.dist(a1, a2)
    if a <= 1e-12:
        t = max(0.0, min(1.0, f / e))
        s = 0.0
    else:
        c = sum(u * v for u, v in zip(d1, r))
        if e <= 1e-12:
            t = 0.0
            s = max(0.0, min(1.0, -c / a))
        else:
            b = sum(u * v for u, v in zip(d1, d2))
            denom = a * e - b * b
            s = max(0.0, min(1.0, (b * f - c * e) / denom)) if denom > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t, s = 0.0, max(0.0, min(1.0, -c / a))
            elif t > 1.0:
                t, s = 1.0, max(0.0, min(1.0, (b - c) / a))
    p1 = (a1[0] + s * d1[0], a1[1] + s * d1[1], a1[2] + s * d1[2])
    p2 = (a2[0] + t * d2[0], a2[1] + t * d2[1], a2[2] + t * d2[2])
    return s, t, math.dist(p1, p2)


def _has_release_dofs(end_data: Any) -> bool:
    return any(enum_name(getattr(end_data, d)) not in ("NONE", "FIXED") for d in _REL_DOFS)


def _copy_end_release_side(src_end: Any, dst_end: Any) -> None:
    for attr in _REL_DOFS + _STIFF_ATTRS:
        setattr(dst_end, attr, getattr(src_end, attr))


def _ensure_split_release_label(s: Session, src_name: str, side: str, reversed_rel: bool) -> str | None:
    om, labels = s.om, s.structure.Labels
    lt_rel = om.IRobotLabelType.I_LT_BAR_RELEASE
    src_data = om.IRobotBarReleaseData(labels.Get(lt_rel, src_name).Data)
    eff_end = (src_data.EndNode if reversed_rel else src_data.StartNode) if side == "start" else (src_data.StartNode if reversed_rel else src_data.EndNode)
    if not _has_release_dofs(eff_end):
        return None
    derived = f"{src_name}_{'S' if side == 'start' else 'E'}"[:40]
    lbl = labels.Get(lt_rel, derived) if labels.Exist(lt_rel, derived) else labels.Create(lt_rel, derived)
    dst_data = om.IRobotBarReleaseData(lbl.Data)
    fix_val = om.IRobotBarEndReleaseValue.I_BERV_NONE
    for d in _REL_DOFS:
        setattr(dst_data.StartNode, d, fix_val)
        setattr(dst_data.EndNode, d, fix_val)
    _copy_end_release_side(eff_end, dst_data.StartNode if side == "start" else dst_data.EndNode)
    labels.Store(lbl)
    return derived


def _inspect_bar_loads(s: Session, bar_cuts: dict[int, list[float]], bar_lengths: dict[int, float]) -> list[dict[str, Any]]:
    om = s.om
    fcv = om.IRobotBarForceConcentrateRecordValues
    cases = s.structure.Cases.GetAll()
    split_set = set(bar_cuts)
    plans: list[dict[str, Any]] = []
    trap_rel_id: int | None = None
    for c_idx in range(1, cases.Count + 1):
        case = as_iface(cases.Get(c_idx), "IRobotCase", om)
        if enum_name(case.Type) != "SIMPLE":
            continue
        scase = as_iface(case, "IRobotSimpleCase", om)
        gen = generated_records(om, scase.Records)
        for r_idx in range(1, scase.Records.Count + 1):
            if r_idx in gen:
                continue
            rec = as_iface(scase.Records.Get(r_idx), "IRobotLoadRecord", om)
            if enum_name(rec.ObjectType) != "BAR":
                continue
            objs = [int(rec.Objects.Get(j)) for j in range(1, rec.Objects.Count + 1)]
            hit_bars = [b for b in objs if b in split_set]
            if not hit_bars:
                continue
            kind = enum_name(rec.Type)
            if kind not in _SPLITTABLE_LOADS:
                raise ToolError(
                    f"La carga tipo '{kind}' en el caso {int(case.Number)} (barras {hit_bars}) no se puede "
                    "repartir automáticamente al dividir barras. Quítala o divídela en Robot."
                )
            keep_bars = [b for b in objs if b not in split_set]
            per_bar: dict[int, list[tuple[int, Any]]] = {}
            for bn in hit_bars:
                cuts = [0.0, *bar_cuts[bn], 1.0]
                if kind in ("BAR_FORCE_CONCENTRATED", "BAR_FORCE_CONCENTRATE"):
                    pos = float(rec.GetValue(int(fcv.I_BFCRV_X)))
                    is_rel = bool(rec.GetValue(int(fcv.I_BFCRV_REL)))
                    u = max(0.0, min(1.0, pos if is_rel else (pos / bar_lengths[bn])))
                    idx = next((k for k in range(len(cuts) - 1) if cuts[k] - 1e-9 <= u <= cuts[k + 1] + 1e-9), len(cuts) - 2)
                    local_u = (u - cuts[idx]) / max(1e-9, cuts[idx + 1] - cuts[idx])
                    per_bar[bn] = [(idx, num(max(0.0, min(1.0, local_u)), 6))]
                elif kind == "BAR_TRAPEZOIDALE":
                    if trap_rel_id is None:
                        trap_rel_id = _trap_rel_id(om)
                    tpts = _extract_trapezoid_points(om, rec, bar_lengths[bn], trap_rel_id)
                    items = []
                    for k, (t0, t1) in enumerate(zip(cuts, cuts[1:])):
                        sliced = _slice_trapezoid(tpts, t0, t1, bar_lengths[bn])
                        if sliced is not None:
                            items.append((k, sliced))
                    per_bar[bn] = items
                else:
                    per_bar[bn] = [(k, None) for k in range(len(cuts) - 1)]
            plans.append(
                {
                    "case": int(case.Number),
                    "scase": scase,
                    "record_index": r_idx,
                    "rec": rec,
                    "kind": kind,
                    "keep_bars": keep_bars,
                    "per_bar": per_bar,
                    "trap_rel_id": trap_rel_id,
                }
            )
    return plans


def _build_split_plan(s: Session, bar_cuts: dict[int, list[float]]) -> tuple[dict[str, Any], dict[int, list[int]], list[dict[str, Any]]]:
    om = s.om
    coords = _all_node_coords(s)
    take_n = _free_numbers(s.structure.Nodes, set(coords))
    take_b = _free_numbers(s.structure.Bars, set())
    nodes_to_create, bars_to_create, bar_lengths = [], [], {}
    new_bar_ids_by_old: dict[int, list[int]] = {}
    for bn, cuts in sorted(bar_cuts.items()):
        bar = om.IRobotBar(s.structure.Bars.Get(bn))
        na, nb = int(bar.StartNode), int(bar.EndNode)
        pa, pb = coords[na], coords[nb]
        bar_lengths[bn] = math.dist(pa, pb)
        seq_nodes = [na]
        for t in cuts:
            pt = (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]), pa[2] + t * (pb[2] - pa[2]))
            hit = _find_coincident(coords, pt)
            if hit is not None:
                seq_nodes.append(hit)
            else:
                nid = take_n()
                coords[nid] = pt
                nodes_to_create.append({"number": nid, "coords": [num(c) for c in pt]})
                seq_nodes.append(nid)
        seq_nodes.append(nb)
        piece_ids = []
        for idx, (u, v) in enumerate(zip(seq_nodes, seq_nodes[1:])):
            if u != v:
                bid = take_b()
                piece_ids.append(bid)
                bars_to_create.append({"number": bid, "source": bn, "piece": idx, "pieces_total": len(seq_nodes) - 1, "start_node": u, "end_node": v})
        new_bar_ids_by_old[bn] = piece_ids
    load_plans = _inspect_bar_loads(s, bar_cuts, bar_lengths)
    summary = {
        "method": "python",
        "bars_to_divide": sorted(bar_cuts),
        "nodes_to_create": nodes_to_create,
        "bars_to_create": bars_to_create,
        "loads_to_split": [{"case": lp["case"], "kind": lp["kind"], "targets": len(lp["per_bar"])} for lp in load_plans],
    }
    return summary, new_bar_ids_by_old, load_plans


def _apply_split_plan(
    s: Session,
    tool_name: str,
    bar_cuts: dict[int, list[float]],
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, lt = s.om, s.om.IRobotLabelType
    summary, new_by_old, load_plans = _build_split_plan(s, bar_cuts)
    created_nodes, created_bars = [], []
    created_recs: list[tuple[Any, int]] = []
    saved_src_objs: list[tuple[Any, str]] = []
    deleted_recs_backup: list[tuple[Any, dict[str, Any]]] = []
    deleted_bars_backup: list[tuple[int, int, int, Any]] = []

    def apply() -> dict[str, Any]:
        for nd in summary["nodes_to_create"]:
            x, y, z = nd["coords"]
            s.structure.Nodes.Create(nd["number"], x, y, z)
            if s.structure.Nodes.Exist(nd["number"]):
                created_nodes.append(nd["number"])
        for binfo in summary["bars_to_create"]:
            src_bar = om.IRobotBar(s.structure.Bars.Get(binfo["source"]))
            s.structure.Bars.Create(binfo["number"], binfo["start_node"], binfo["end_node"])
            if s.structure.Bars.Exist(binfo["number"]):
                created_bars.append(binfo["number"])
            dst_bar = om.IRobotBar(s.structure.Bars.Get(binfo["number"]))
            _copy_bar_props(om, src_bar, dst_bar)
            dst_bar.RemoveLabel(lt.I_LT_BAR_RELEASE)
            if src_bar.HasLabel(lt.I_LT_BAR_RELEASE):
                rname = str(src_bar.GetLabelName(lt.I_LT_BAR_RELEASE))
                rev = bool(src_bar.ReversedRelease)
                if binfo["piece"] == 0:
                    slbl = _ensure_split_release_label(s, rname, "start", rev)
                    if slbl:
                        dst_bar.SetLabel(lt.I_LT_BAR_RELEASE, slbl)
                if binfo["piece"] == binfo["pieces_total"] - 1:
                    elbl = _ensure_split_release_label(s, rname, "end", rev)
                    if elbl:
                        dst_bar.SetLabel(lt.I_LT_BAR_RELEASE, elbl)
        to_delete: list[tuple[Any, int, dict[str, Any]]] = []
        fcv = om.IRobotBarForceConcentrateRecordValues
        for lp in load_plans:
            scase, src_rec = lp["scase"], lp["rec"]
            is_trap = lp["kind"] == "BAR_TRAPEZOIDALE"
            for old_bn, items in lp["per_bar"].items():
                pieces = new_by_old[old_bn]
                for p_idx, payload in items:
                    before_cnt = scase.Records.Count
                    _duplicate_record(om, scase, src_rec, [pieces[p_idx]], skip_values=tuple(range(8)) if is_trap else ())
                    if scase.Records.Count > before_cnt:
                        created_recs.append((scase, scase.Records.Count))
                        if payload is not None:
                            new_rec = scase.Records.Get(scase.Records.Count)
                            if is_trap:
                                _write_trapezoid_points(om, new_rec, lp["trap_rel_id"], payload)
                            else:
                                new_rec.SetValue(int(fcv.I_BFCRV_REL), 1.0)
                                new_rec.SetValue(int(fcv.I_BFCRV_X), payload)
            if lp["keep_bars"]:
                saved_src_objs.append((src_rec, str(src_rec.Objects.ToText())))
                src_rec.Objects.FromText(" ".join(str(x) for x in lp["keep_bars"]))
            else:
                to_delete.append((scase, lp["record_index"], _snapshot_load_record(om, src_rec)))
        for scase, d_idx, snap in sorted(to_delete, key=lambda item: item[1], reverse=True):
            scase.Records.Delete(d_idx)
            deleted_recs_backup.append((scase, snap))
            for idx_c, (cr_sc, cr_idx) in enumerate(created_recs):
                if cr_sc is scase and cr_idx > d_idx:
                    created_recs[idx_c] = (cr_sc, cr_idx - 1)
        sel_del = s.structure.Selections.Create(om.IRobotObjectType.I_OT_BAR)
        for bn in sorted(bar_cuts):
            ob = om.IRobotBar(s.structure.Bars.Get(bn))
            deleted_bars_backup.append((bn, int(ob.StartNode), int(ob.EndNode), ob))
            sel_del.AddOne(bn)
        s.structure.Bars.DeleteMany(sel_del)
        return {"method": "python", "created_nodes": len(created_nodes), "created_bars": len(created_bars), "removed_bars": len(bar_cuts)}

    def rollback() -> list[Any]:
        reverted: list[Any] = []
        for scase, ridx in sorted(created_recs, key=lambda item: item[1], reverse=True):
            if ridx <= scase.Records.Count:
                scase.Records.Delete(ridx)
                reverted.append(f"load:{ridx}")
        for src_rec, old_txt in reversed(saved_src_objs):
            src_rec.Objects.FromText(old_txt)
        for scase, snap in reversed(deleted_recs_backup):
            _restore_load_record(om, scase, snap)
            reverted.append(f"restore_load:{snap['objects']}")
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_BAR, created_bars))
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_NODE, created_nodes))
        return reverted

    return _execute(s, tool=tool_name, dry_run=dry_run, discard_results=discard_results, plan=summary, apply=apply, affects_results=True, rollback=rollback)


def _work_divide_bars(
    s: Session, selection: str, parts: int | None, positions: list[float] | None, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    if (parts is None) == (positions is None):
        raise ToolError("Indica exactamente uno de: parts (>= 2) o positions (lista de 0 < x < 1).")
    if parts is not None:
        raw_cuts = [i / parts for i in range(1, parts)]
    else:
        assert positions is not None
        if not positions or any(not (0.0 < p < 1.0) for p in positions):
            raise ToolError("Todas las posiciones relativas deben cumplir 0 < x < 1.")
        raw_cuts = sorted(positions)
    chosen, count, _ = _resolve(s, s.om.IRobotObjectType.I_OT_BAR, selection, "barras")
    bar_cuts: dict[int, list[float]] = {}
    for i in range(1, count + 1):
        bn = int(chosen.Get(i))
        length = float(s.om.IRobotBar(s.structure.Bars.Get(bn)).Length)
        clean = [t for t in raw_cuts if t * length > GEO_TOL and (1.0 - t) * length > GEO_TOL]
        if any((b - a) * length < GEO_TOL for a, b in zip(clean, clean[1:])):
            raise ToolError(f"La barra {bn} (L={num(length, 3)} m) generaría tramos menores que {GEO_TOL * 1e3:.1f} mm.")
        bar_cuts[bn] = clean
    return _apply_split_plan(s, "robot_divide_bars", bar_cuts, dry_run, discard_results)


async def robot_divide_bars(
    selection: Annotated[str, Field(min_length=1, description="Barras explícitas a dividir, p. ej. '1 2' o '1to4'.")],
    parts: Annotated[int | None, Field(ge=2, le=50, description="Número de partes iguales.")] = None,
    positions: Annotated[list[float] | None, Field(description="Posiciones relativas interiores (0 < x < 1).")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Divide barras en partes iguales o posiciones relativas, conservando secciones, relajaciones extremas y cargas (Python)."""
    return await on_robot(lambda s: _work_divide_bars(s, selection, parts, positions, dry_run, discard_results))


def _work_intersect_bars(s: Session, selection: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    chosen, count, _ = _resolve(s, s.om.IRobotObjectType.I_OT_BAR, selection, "barras")
    if count < 2:
        raise ToolError("robot_intersect_bars necesita al menos 2 barras.")
    om = s.om
    coords = _all_node_coords(s)
    bnums = [int(chosen.Get(i)) for i in range(1, count + 1)]
    cuts_map: dict[int, list[float]] = {b: [] for b in bnums}
    bars_meta = {b: (int(bar.StartNode), int(bar.EndNode), float(bar.Length)) for b in bnums for bar in (om.IRobotBar(s.structure.Bars.Get(b)),)}
    for i, b1 in enumerate(bnums):
        n1a, n1b, l1 = bars_meta[b1]
        for b2 in bnums[i + 1 :]:
            n2a, n2b, l2 = bars_meta[b2]
            if {n1a, n1b} & {n2a, n2b}:
                continue
            s_par, t_par, dist = _closest_segment_params(coords[n1a], coords[n1b], coords[n2a], coords[n2b])
            if dist < GEO_TOL:
                if s_par * l1 > GEO_TOL and (1.0 - s_par) * l1 > GEO_TOL:
                    cuts_map[b1].append(s_par)
                if t_par * l2 > GEO_TOL and (1.0 - t_par) * l2 > GEO_TOL:
                    cuts_map[b2].append(t_par)
    bar_cuts: dict[int, list[float]] = {}
    for bn, raw in cuts_map.items():
        if not raw:
            continue
        length = bars_meta[bn][2]
        dedup: list[float] = []
        for t in sorted(raw):
            if not dedup or (t - dedup[-1]) * length > GEO_TOL:
                dedup.append(t)
        if dedup:
            bar_cuts[bn] = dedup
    if not bar_cuts:
        return {"dry_run": dry_run, "applied": False, "method": "python", "bars_to_divide": [], "note": "No se encontraron cruces interiores 3D entre las barras."}
    return _apply_split_plan(s, "robot_intersect_bars", bar_cuts, dry_run, discard_results)


async def robot_intersect_bars(
    selection: Annotated[str, Field(min_length=1, description="Al menos 2 barras explícitas a intersecar entre sí.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Detecta cruces 3D entre barras seleccionadas (< 1 mm) y las divide creando nudos comunes (Python)."""
    return await on_robot(lambda s: _work_intersect_bars(s, selection, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra división e intersección de barras."""
    mcp.tool(name="robot_divide_bars", title="Dividir barras", annotations=OVERWRITE)(robot_divide_bars)
    mcp.tool(name="robot_intersect_bars", title="Intersecar barras 3D", annotations=OVERWRITE)(robot_intersect_bars)
