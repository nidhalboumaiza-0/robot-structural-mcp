"""Helpers compartidos de copia y clonado de elementos, propiedades de barra y cargas."""

from __future__ import annotations

import math
from typing import Any, Callable

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import as_iface, unverified
from ...core.formatting import enum_name, num
from ...core.geometry import GEO_TOL
from ...core.guard import _delete_created, _free_numbers
from ...core.labels import generated_records
from ...core.session import Session

_COPY_HINT = "Copia o edita los elementos manualmente en Robot."
_SPLIT_HINT = "Divide o interseca las barras manualmente en Robot (Edición > Dividir / Intersecar)."
_COPYABLE_LOADS = {"NODE_FORCE", "BAR_UNIFORM", "BAR_FORCE_CONCENTRATED"}


def all_node_coords(s: Session) -> dict[int, tuple[float, float, float]]:
    """Mapa número_nudo -> (x, y, z) de todos los nudos del modelo."""
    col = s.structure.Nodes.GetAll()
    return {
        int(nd.Number): (float(nd.X), float(nd.Y), float(nd.Z))
        for i in range(1, col.Count + 1)
        for nd in (as_iface(col.Get(i), "IRobotNode", s.om),)
    }


def find_coincident(coords_map: dict[int, tuple[float, float, float]], p: tuple[float, float, float]) -> int | None:
    """Devuelve el primer nudo dentro de GEO_TOL del punto p, o None."""
    return next((n for n, q in coords_map.items() if math.dist(p, q) < GEO_TOL), None)


def panel_vertices(panel: Any, om: Any) -> list[tuple[float, float, float]]:
    """Lee los vértices de contorno de un panel IRobotObjObject."""
    geo = unverified("IRobotObjObject.Main.GetGeometry", lambda: panel.Main.GetGeometry(), _COPY_HINT)
    contour = as_iface(geo, "IRobotGeoContour", om)
    segs = unverified("IRobotGeoContour.Segments", lambda: contour.Segments, _COPY_HINT)
    out = []
    for i in range(1, int(segs.Count) + 1):
        seg = as_iface(segs.Get(i), "IRobotGeoSegment", om)
        p1 = unverified("IRobotGeoSegment.P1", lambda sg=seg: sg.P1, _COPY_HINT)
        out.append((float(p1.X), float(p1.Y), float(p1.Z)))
    return out


def copy_bar_props(om: Any, src: Any, dst: Any) -> None:
    """Copia tipo estructural, Gamma, sección, material, relajación, offset, cable y axialidad."""
    lt = om.IRobotLabelType
    dst.StructuralType = src.StructuralType
    dst.Gamma = src.Gamma
    dst.TrussBar = src.TrussBar
    dst.TensionCompression = src.TensionCompression
    for ltype in (lt.I_LT_BAR_SECTION, lt.I_LT_BAR_MATERIAL, lt.I_LT_BAR_CABLE):
        if src.HasLabel(ltype):
            dst.SetLabel(ltype, str(src.GetLabelName(ltype)))
    if src.HasLabel(lt.I_LT_BAR_RELEASE):
        dst.SetLabel(lt.I_LT_BAR_RELEASE, str(src.GetLabelName(lt.I_LT_BAR_RELEASE)))
        dst.ReversedRelease = src.ReversedRelease
    if src.HasLabel(lt.I_LT_BAR_OFFSET):
        dst.SetOffset(str(src.GetLabelName(lt.I_LT_BAR_OFFSET)), bool(src.ReversedOffset))


def duplicate_record(om: Any, scase: Any, src_rec: Any, new_objs: list[int], skip_values: tuple[int, ...] = ()) -> None:
    """Clona un registro de carga simple cambiando los objetos destino."""
    new_rec = as_iface(scase.Records.Get(scase.Records.New(src_rec.Type)), "IRobotLoadRecord", om)
    new_rec.Objects.FromText(" ".join(str(x) for x in new_objs))
    for i in range(64):
        if i in skip_values:
            continue
        try:
            v = float(src_rec.GetValue(i))
            if v != 0.0:
                new_rec.SetValue(i, v)
        except Exception:
            pass
    if str(src_rec.Description):
        new_rec.Description = str(src_rec.Description)


def snapshot_load_record(om: Any, rec: Any) -> dict[str, Any]:
    """Captura un registro de carga simple para poder restaurarlo si falla el lote."""
    vals: dict[int, float] = {}
    for i in range(64):
        try:
            v = float(rec.GetValue(i))
            if v != 0.0:
                vals[i] = v
        except Exception:
            pass
    points: list[tuple[float, float, float, float]] = []
    if enum_name(rec.Type) == "BAR_TRAPEZOIDALE":
        trap = om.IRobotLoadRecordBarTrapezoidal(rec)
        for idx in range(1, int(trap.PointCount) + 1):
            px, py, pz, x = trap.GetPoint(idx, 0.0, 0.0, 0.0, 0.0)[-4:]
            points.append((float(x), float(px), float(py), float(pz)))
    return {
        "type": rec.Type,
        "objects": str(rec.Objects.ToText()),
        "description": str(rec.Description),
        "values": vals,
        "points": points,
    }


def restore_load_record(om: Any, scase: Any, snap: dict[str, Any]) -> None:
    """Recrea un registro de carga borrado a partir de su instantánea."""
    new_rec = as_iface(scase.Records.Get(scase.Records.New(snap["type"])), "IRobotLoadRecord", om)
    if snap["objects"]:
        new_rec.Objects.FromText(snap["objects"])
    for i, val in snap["values"].items():
        new_rec.SetValue(i, val)
    if snap["description"]:
        new_rec.Description = snap["description"]
    if snap["points"]:
        trap = om.IRobotLoadRecordBarTrapezoidal(new_rec)
        trap.PointCount = len(snap["points"])
        for idx, (x, px, py, pz) in enumerate(snap["points"], start=1):
            trap.SetPoint(idx, px, py, pz, x)


def trap_rel_id(om: Any) -> int:
    """Identificador I_BTRV_RELATIVE para coordenadas relativas en carga trapezoidal."""
    btrv = om.IRobotBarTrapezoidaleRecordValues
    return int(unverified("IRobotBarTrapezoidaleRecordValues.I_BTRV_RELATIVE", lambda: btrv.I_BTRV_RELATIVE, _SPLIT_HINT))


def extract_trapezoid_points(om: Any, rec: Any, length: float, rel_id: int) -> list[tuple[float, float, float, float]]:
    """Extrae vértices [(u_rel, px, py, pz)] ordenados a lo largo de una barra de longitud `length`."""
    is_rel = bool(rec.GetValue(rel_id))
    trap = om.IRobotLoadRecordBarTrapezoidal(rec)
    cnt = int(trap.PointCount)
    if cnt < 2:
        raise ToolError("Registro BAR_TRAPEZOIDALE sin puntos suficientes para dividir.")
    pts = []
    for idx in range(1, cnt + 1):
        px, py, pz, x = trap.GetPoint(idx, 0.0, 0.0, 0.0, 0.0)[-4:]
        pts.append((float(x) if is_rel else (float(x) / length), float(px), float(py), float(pz)))
    pts.sort(key=lambda item: item[0])
    return pts


def _interp_trapezoid(pts: list[tuple[float, float, float, float]], u: float) -> tuple[float, float, float]:
    if u <= pts[0][0] + 1e-12:
        return pts[0][1], pts[0][2], pts[0][3]
    for (u0, px0, py0, pz0), (u1, px1, py1, pz1) in zip(pts, pts[1:]):
        if u <= u1 + 1e-12:
            frac = 0.0 if (u1 - u0) <= 1e-12 else (u - u0) / (u1 - u0)
            return px0 + frac * (px1 - px0), py0 + frac * (py1 - py0), pz0 + frac * (pz1 - pz0)
    return pts[-1][1], pts[-1][2], pts[-1][3]


def slice_trapezoid(pts: list[tuple[float, float, float, float]], t0: float, t1: float, length: float) -> list[tuple[float, float, float, float]] | None:
    """Recorta puntos trapezoidales al subtramo [t0, t1] devolviendo coordenadas locales relativas."""
    lo, hi = max(t0, pts[0][0]), min(t1, pts[-1][0])
    if (hi - lo) * length <= GEO_TOL:
        return None
    u_nodes = [lo, *(u for u, *_ in pts if lo + 1e-9 < u < hi - 1e-9), hi]
    span = max(1e-12, t1 - t0)
    return [(num(max(0.0, min(1.0, (u - t0) / span)), 6), *(num(c, 6) for c in _interp_trapezoid(pts, u))) for u in u_nodes]


def write_trapezoid_points(om: Any, rec: Any, rel_id: int, pts: list[tuple[float, float, float, float]]) -> None:
    """Escribe los vértices locales relativos de una carga BAR_TRAPEZOIDALE."""
    trap = om.IRobotLoadRecordBarTrapezoidal(rec)
    trap.PointCount = len(pts)
    for idx, (u, px, py, pz) in enumerate(pts, start=1):
        trap.SetPoint(idx, px, py, pz, u)
    rec.SetValue(rel_id, 1.0)


def _collect_copy_loads(s: Session, node_map: dict[int, int], bar_map: dict[int, int]) -> list[tuple[Any, Any, list[int]]]:
    om = s.om
    cases = s.structure.Cases.GetAll()
    copies: list[tuple[Any, Any, list[int]]] = []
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
            kind = enum_name(rec.Type)
            if kind not in _COPYABLE_LOADS:
                continue
            src_ids = [int(rec.Objects.Get(j)) for j in range(1, rec.Objects.Count + 1)]
            pool = node_map if kind == "NODE_FORCE" else bar_map
            mapped = [pool[sid] for sid in src_ids if sid in pool]
            if mapped:
                copies.append((scase, rec, mapped))
    return copies


def plan_step_copy(
    s: Session,
    base_nodes: list[int],
    bar_nums: list[int],
    panel_nums: list[int],
    step_fn: Callable[[tuple[float, float, float]], tuple[float, float, float]],
    n_copies: int,
    copy_supports: bool,
) -> dict[str, Any]:
    """Calcula nudos nuevos/reutilizados, barras y paneles de n copias sucesivas."""
    om = s.om
    coords = all_node_coords(s)
    take_n = _free_numbers(s.structure.Nodes, set(coords))
    take_b = _free_numbers(s.structure.Bars, set())
    take_p = _free_numbers(s.structure.Objects, set())
    nodes_to_create, nodes_reused, bars_to_create, panels_to_create, support_copies = [], [], [], [], []
    step_maps: list[tuple[dict[int, int], dict[int, int]]] = []
    for copy_idx in range(1, n_copies + 1):
        nmap: dict[int, int] = {}
        bmap: dict[int, int] = {}
        for nid in base_nodes:
            pt = coords[nid]
            for _ in range(copy_idx):
                pt = step_fn(pt)
            hit = find_coincident(coords, pt)
            if hit is not None:
                nmap[nid] = hit
                nodes_reused.append({"source": nid, "reused": hit})
            else:
                new_id = take_n()
                coords[new_id] = pt
                nmap[nid] = new_id
                nodes_to_create.append({"number": new_id, "source": nid, "coords": [num(c) for c in pt]})
                if copy_supports:
                    nd = om.IRobotNode(s.structure.Nodes.Get(nid))
                    if nd.HasLabel(om.IRobotLabelType.I_LT_SUPPORT):
                        support_copies.append((new_id, str(nd.GetLabelName(om.IRobotLabelType.I_LT_SUPPORT))))
        for bid in bar_nums:
            bar = om.IRobotBar(s.structure.Bars.Get(bid))
            na, nb = nmap[int(bar.StartNode)], nmap[int(bar.EndNode)]
            if na != nb:
                new_b = take_b()
                bmap[bid] = new_b
                bars_to_create.append({"number": new_b, "source": bid, "start_node": na, "end_node": nb})
        for pid in panel_nums:
            verts = panel_vertices(om.IRobotObjObject(s.structure.Objects.Get(pid)), om)
            t_verts = []
            for v in verts:
                pv = v
                for _ in range(copy_idx):
                    pv = step_fn(pv)
                t_verts.append([num(c) for c in pv])
            panels_to_create.append({"number": take_p(), "source": pid, "vertices": t_verts})
        step_maps.append((nmap, bmap))
    return {
        "nodes_to_create": nodes_to_create, "nodes_reused": nodes_reused,
        "bars_to_create": bars_to_create, "panels_to_create": panels_to_create,
        "support_copies": support_copies, "step_maps": step_maps,
    }


def execute_copy_plan(s: Session, plan_data: dict[str, Any], copy_loads: bool) -> tuple[Callable[[], dict[str, Any]], Callable[[], list[Any]]]:
    """Devuelve (apply, rollback) para ejecutar un plan de copia."""
    om, lt = s.om, s.om.IRobotLabelType
    created_nodes, created_bars, created_panels = [], [], []
    created_recs: list[tuple[Any, int]] = []

    def apply() -> dict[str, Any]:
        for item in plan_data["nodes_to_create"]:
            x, y, z = item["coords"]
            s.structure.Nodes.Create(item["number"], x, y, z)
            if s.structure.Nodes.Exist(item["number"]):
                created_nodes.append(item["number"])
        for nid, sup in plan_data["support_copies"]:
            om.IRobotNode(s.structure.Nodes.Get(nid)).SetLabel(lt.I_LT_SUPPORT, sup)
        for item in plan_data["bars_to_create"]:
            s.structure.Bars.Create(item["number"], item["start_node"], item["end_node"])
            if s.structure.Bars.Exist(item["number"]):
                created_bars.append(item["number"])
            copy_bar_props(om, om.IRobotBar(s.structure.Bars.Get(item["source"])), om.IRobotBar(s.structure.Bars.Get(item["number"])))
        for item in plan_data["panels_to_create"]:
            arr = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
            arr.SetSize(len(item["vertices"]))
            for idx, (vx, vy, vz) in enumerate(item["vertices"], start=1):
                arr.Set(idx, vx, vy, vz)
            s.structure.Objects.CreateContour(item["number"], arr)
            if s.structure.Objects.Exist(item["number"]):
                created_panels.append(item["number"])
            src_p, dst_p = om.IRobotObjObject(s.structure.Objects.Get(item["source"])), om.IRobotObjObject(s.structure.Objects.Get(item["number"]))
            dst_p.Main.Attribs.Meshed = src_p.Main.Attribs.Meshed
            dst_p.StructuralType = src_p.StructuralType
            for ltype in (lt.I_LT_PANEL_THICKNESS, lt.I_LT_PANEL_CALC_MODEL):
                if src_p.HasLabel(ltype):
                    dst_p.SetLabel(ltype, str(src_p.GetLabelName(ltype)))
            dst_p.Initialize()
            dst_p.Update()
        if copy_loads:
            for nmap, bmap in plan_data["step_maps"]:
                for scase, src_rec, mapped in _collect_copy_loads(s, nmap, bmap):
                    before_cnt = scase.Records.Count
                    duplicate_record(om, scase, src_rec, mapped)
                    if scase.Records.Count > before_cnt:
                        created_recs.append((scase, scase.Records.Count))
        return {
            "method": "python", "created_nodes": len(created_nodes), "reused_nodes": len(plan_data["nodes_reused"]),
            "created_bars": len(created_bars), "created_panels": len(created_panels), "copied_load_records": len(created_recs),
        }

    def rollback() -> list[Any]:
        reverted: list[Any] = []
        for scase, ridx in reversed(created_recs):
            if ridx <= scase.Records.Count:
                scase.Records.Delete(ridx)
                reverted.append(f"load:{ridx}")
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_PANEL, created_panels))
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_BAR, created_bars))
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_NODE, created_nodes))
        return reverted

    return apply, rollback
