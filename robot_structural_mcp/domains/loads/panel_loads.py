"""Cargas sobre paneles y revestimientos: uniformes, en contorno, lineales, puntuales e hidrostáticas."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import unverified
from ...core.formatting import num
from ...core.session import Session, canonical_selection
from ..geometry._poly import panel_contour_vertices, plane_basis, poly_contained_in_poly, poly_contains_point, project_2d
from ._tributary import BarGeom, compute_tributary_widths
from .cladding import (
    cladding_direction,
    model_bars_3d,
    resolve_surface_targets,
)
from .models import (
    CladdingUniformLoad,
    PanelContourLoad,
    PanelLinearLoad,
    PanelPointLoad,
    PanelUniformLoad,
)

_SURF_HINT = "Define la carga superficial o sobre revestimiento manualmente en Robot (Cargas > Superficie)."


def _selection_for_ids(s: Session, obj_type: Any, ids: list[int]) -> Any:
    sel = s.structure.Selections.Create(obj_type)
    for num_id in ids:
        sel.AddOne(int(num_id))
    return sel


def _add_surface_objects(s: Session, record: Any, panel_ids: list[int], cladding_objs: list[Any]) -> None:
    ot = s.om.IRobotObjectType
    if panel_ids:
        record.Objects.Add(_selection_for_ids(s, ot.I_OT_PANEL, panel_ids))
    if cladding_objs:
        record.Objects.Add(_selection_for_ids(s, getattr(ot, "I_OT_OBJECT", ot.I_OT_PANEL), [int(c.Number) for c in cladding_objs]))


def _surface_objects_for_ids(s: Session, panel_ids: list[int], cladding_objs: list[Any]) -> list[tuple[int, Any]]:
    om = s.om
    srv = s.structure.Objects
    out = [(pid, om.IRobotObjObject(srv.Get(pid))) for pid in panel_ids]
    out.extend((int(c.Number), c) for c in cladding_objs)
    return out


def _validate_pts_inside(surfaces: list[tuple[int, Any]], pts_3d: list[tuple[float, float, float]], om: Any, what: str) -> None:
    """Verifica coplanaridad y contención de un punto, segmento o polígono en todos los paneles destino."""
    for obj_num, obj in surfaces:
        verts = panel_contour_vertices(obj, om)
        if len(verts) < 3:
            continue
        origin, normal, u, v = plane_basis(verts)
        outer_2d, _ = project_2d(verts, origin, normal, u, v)
        pts_2d, max_off = project_2d(pts_3d, origin, normal, u, v)
        if max_off > 0.01:
            raise ToolError(f"El {what} no es coplanar con el objeto {obj_num} (desviación {max_off * 1e3:.2f} mm).")
        if len(pts_2d) == 1:
            if not poly_contains_point(pts_2d[0], outer_2d, tol=0.01):
                raise ToolError(f"El punto cae fuera del contorno del objeto {obj_num}.")
        elif len(pts_2d) == 2:
            mid = ((pts_2d[0][0] + pts_2d[1][0]) / 2.0, (pts_2d[0][1] + pts_2d[1][1]) / 2.0)
            if not all(poly_contains_point(p, outer_2d, tol=0.01) for p in (*pts_2d, mid)):
                raise ToolError(f"La línea queda fuera del contorno del objeto {obj_num}.")
        else:
            if not poly_contained_in_poly(pts_2d, outer_2d, tol=0.01):
                raise ToolError(f"El contorno de carga queda fuera del objeto {obj_num}.")


def _write_surface_uniform_record(om: Any, records: Any, ids: list[int], obj_type: Any, s: Session, values: dict[Any, float], local: bool) -> Any:
    surface = om.IRobotUniformRecordValues
    rec = records.Get(records.New(om.IRobotLoadRecordType.I_LRT_UNIFORM))
    for k, v in values.items():
        if v:
            rec.SetValue(int(k), v * 1e3)
    if local:
        rec.SetValue(int(surface.I_URV_LOCAL_SYSTEM), 1.0)
    sel = _selection_for_ids(s, obj_type, ids)
    rec.Objects.Add(sel)
    return rec


def _write_tributary_bars(
    s: Session, records: Any, cladding: Any, bars_3d: list[BarGeom], px: float, py: float, pz: float, local: bool
) -> tuple[int, list[dict[str, Any]]]:
    om = s.om
    uniform = om.IRobotBarUniformRecordValues
    verts = panel_contour_vertices(cladding, om)
    _, direction, _ = cladding_direction(cladding, om)
    widths = compute_tributary_widths(verts, direction, bars_3d)
    breakdown: list[dict[str, Any]] = []
    written = 0
    for item in widths:
        w = float(item["width_m"])
        b_num = int(item["bar"])
        rec = records.Get(records.New(om.IRobotLoadRecordType.I_LRT_BAR_UNIFORM))
        if px:
            rec.SetValue(int(uniform.I_BURV_PX), px * w * 1e3)
        if py:
            rec.SetValue(int(uniform.I_BURV_PY), py * w * 1e3)
        if pz:
            rec.SetValue(int(uniform.I_BURV_PZ), pz * w * 1e3)
        if local:
            rec.SetValue(int(uniform.I_BURV_LOCAL), 1.0)
        sel = s.structure.Selections.Create(om.IRobotObjectType.I_OT_BAR)
        sel.AddOne(b_num)
        rec.Objects.Add(sel)
        written += 1
        breakdown.append({"bar": b_num, "width_m": w, "pz_kn_m": num(pz * w, 4), "px_kn_m": num(px * w, 4), "py_kn_m": num(py * w, 4)})
    return written, breakdown


def prepare_surface_uniform(
    s: Session, records: Any, load: PanelUniformLoad | CladdingUniformLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga superficial uniforme en paneles mallados y/o revestimientos (claddings)."""
    om = s.om
    ot = om.IRobotObjectType
    surface = om.IRobotUniformRecordValues
    values = {surface.I_URV_PX: load.px_kn_m2, surface.I_URV_PY: load.py_kn_m2, surface.I_URV_PZ: load.pz_kn_m2}
    if not any(values.values()):
        raise ToolError(f"Una carga '{load.type}' tiene todas sus componentes en cero.")
    if isinstance(load, CladdingUniformLoad):
        panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.claddings, allow_panels=False, allow_claddings=True)
        mode = load.method
        target_desc = {"claddings": canonical_selection(" ".join(str(int(c.Number)) for c in cladding_objs))}
    else:
        panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
        mode = "auto"
        all_ids = [str(i) for i in panel_ids] + [str(int(c.Number)) for c in cladding_objs]
        target_desc = {"objects": canonical_selection(" ".join(all_ids))}
    bars_3d = model_bars_3d(s) if cladding_objs else []
    if mode == "tributary" and cladding_objs:
        for cl in cladding_objs:
            verts = panel_contour_vertices(cl, om)
            _, direction, _ = cladding_direction(cl, om)
            compute_tributary_widths(verts, direction, bars_3d)
    clad_ids = [int(c.Number) for c in cladding_objs]
    desc: dict[str, Any] = {
        **load.model_dump(exclude={"panels", "claddings"}),
        **target_desc,
        "objects_count": len(panel_ids) + len(cladding_objs),
        "not_found": missing,
    }
    if panel_ids and not cladding_objs:
        desc["method"] = "robot_panel"
    elif mode == "tributary":
        desc["method"] = "tributary"
    else:
        desc["method"] = "robot_cladding"

    def write() -> int:
        count = 0
        if panel_ids:
            _write_surface_uniform_record(om, records, panel_ids, ot.I_OT_PANEL, s, values, load.local)
            count += 1
        if cladding_objs:
            used_trib = mode == "tributary"
            if not used_trib:
                rec_before = int(records.Count)
                try:
                    obj_type = getattr(ot, "I_OT_OBJECT", ot.I_OT_PANEL)
                    rec = _write_surface_uniform_record(om, records, clad_ids, obj_type, s, values, load.local)
                    if int(rec.Objects.Count) == 0:
                        if int(records.Count) > rec_before:
                            records.Delete(int(records.Count))
                        if mode == "robot_cladding":
                            raise ToolError("Robot no aceptó objetos de revestimiento en I_LRT_UNIFORM.")
                        used_trib = True
                    else:
                        desc["method"] = "robot_cladding"
                        count += 1
                except Exception:
                    while int(records.Count) > rec_before:
                        records.Delete(int(records.Count))
                    if mode == "robot_cladding":
                        raise
                    used_trib = True
            if used_trib:
                desc["method"] = "tributary"
                trib_all: list[dict[str, Any]] = []
                for cl in cladding_objs:
                    n_wr, br = _write_tributary_bars(s, records, cl, bars_3d, load.px_kn_m2, load.py_kn_m2, load.pz_kn_m2, load.local)
                    count += n_wr
                    trib_all.extend(br)
                desc["tributary_bars"] = trib_all
        return count

    return desc, write


def prepare_panel_contour(
    s: Session, records: Any, load: PanelContourLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga superficial limitada a un polígono interior al panel o revestimiento."""
    om = s.om
    kinds = om.IRobotLoadRecordType
    if not any((load.px_kn_m2, load.py_kn_m2, load.pz_kn_m2)):
        raise ToolError("Una carga 'panel_contour' tiene todas sus componentes en cero.")
    panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
    pts = [(p.x, p.y, p.z) for p in load.points]
    if len({tuple(round(c, 6) for c in v) for v in pts}) != len(pts):
        raise ToolError("Hay vértices repetidos en el contorno de carga.")
    surfaces = _surface_objects_for_ids(s, panel_ids, cladding_objs)
    _validate_pts_inside(surfaces, pts, om, "contorno de carga")
    all_ids = [str(i) for i, _ in surfaces]
    desc = {**load.model_dump(exclude={"panels"}), "objects": canonical_selection(" ".join(all_ids)), "objects_count": len(surfaces), "not_found": missing}

    def write() -> int:
        icrv = unverified("IRobotInContourRecordValues", lambda: om.IRobotInContourRecordValues, _SURF_HINT)  # API: unverified
        rec = records.Get(records.New(kinds.I_LRT_IN_CONTOUR))
        contour = om.IRobotLoadRecordInContour(rec)
        n_id = unverified("IRobotInContourRecordValues.I_ICRV_NPOINTS", lambda: icrv.I_ICRV_NPOINTS, _SURF_HINT)  # API: unverified
        contour.SetValue(int(n_id), float(len(pts)))
        for idx, (x, y, z) in enumerate(pts, start=1):
            contour.SetContourPoint(idx, x, y, z)
        for p_idx in range(1, 4):
            for suffix, val in (("PX", load.px_kn_m2), ("PY", load.py_kn_m2), ("PZ", load.pz_kn_m2)):
                if val:
                    attr = f"I_ICRV_{suffix}{p_idx}"
                    vid = unverified(f"IRobotInContourRecordValues.{attr}", lambda a=attr: getattr(icrv, a), _SURF_HINT)  # API: unverified
                    contour.SetValue(int(vid), val * 1e3)
        if load.local:
            loc_id = unverified("IRobotInContourRecordValues.I_ICRV_LOCAL", lambda: icrv.I_ICRV_LOCAL, _SURF_HINT)  # API: unverified
            contour.SetValue(int(loc_id), 1.0)
        if load.projected:
            proj_id = unverified("IRobotInContourRecordValues.I_ICRV_PROJECTION", lambda: icrv.I_ICRV_PROJECTION, _SURF_HINT)  # API: unverified
            contour.SetValue(int(proj_id), 1.0)
        _add_surface_objects(s, contour, panel_ids, cladding_objs)
        return 1

    return desc, write


def prepare_panel_linear(
    s: Session, records: Any, load: PanelLinearLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga lineal sobre bordes de panel/cladding o a lo largo de una recta 3D interior."""
    om = s.om
    kinds = om.IRobotLoadRecordType
    comps = (load.px_kn_m, load.py_kn_m, load.pz_kn_m, load.mx_knm_m, load.my_knm_m, load.mz_knm_m)
    if not any(comps):
        raise ToolError("Una carga 'panel_linear' tiene todas sus componentes en cero.")
    if (load.p1 is None) != (load.p2 is None):
        raise ToolError("En 'panel_linear' indica ambos puntos p1 y p2 para línea interior, o ninguno para bordes.")
    panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
    surfaces = _surface_objects_for_ids(s, panel_ids, cladding_objs)
    if load.p1 is not None and load.p2 is not None:
        p1, p2 = (load.p1.x, load.p1.y, load.p1.z), (load.p2.x, load.p2.y, load.p2.z)
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]) < 1e-4:
            raise ToolError("Los extremos p1 y p2 de la línea de carga no pueden coincidir.")
        _validate_pts_inside(surfaces, [p1, p2], om, "tramo lineal")
    desc = {
        **load.model_dump(exclude={"panels"}),
        "objects": canonical_selection(" ".join(str(i) for i, _ in surfaces)),
        "objects_count": len(surfaces),
        "not_found": missing,
    }

    def write() -> int:
        if load.p1 is not None and load.p2 is not None:
            lrv = unverified("IRobotLinear3DRecordValues", lambda: om.IRobotLinear3DRecordValues, _SURF_HINT)  # API: unverified
            rec = records.Get(records.New(kinds.I_LRT_LINEAR_3D))
            lin = om.IRobotLoadRecordLinear3D(rec)
            lin.SetPoint(1, load.p1.x, load.p1.y, load.p1.z)
            lin.SetPoint(2, load.p2.x, load.p2.y, load.p2.z)
            prefix = "I_L3DRV"
            enum_name_str = "IRobotLinear3DRecordValues"
        else:
            lrv = unverified("IRobotLinearOnEdgesRecordValues", lambda: om.IRobotLinearOnEdgesRecordValues, _SURF_HINT)  # API: unverified
            rec = records.Get(records.New(kinds.I_LRT_LINEAR_ON_EDGES))
            lin = rec
            prefix = "I_LOERV"
            enum_name_str = "IRobotLinearOnEdgesRecordValues"
        for suffix, val in (
            ("PX", load.px_kn_m), ("PY", load.py_kn_m), ("PZ", load.pz_kn_m),
            ("MX", load.mx_knm_m), ("MY", load.my_knm_m), ("MZ", load.mz_knm_m),
        ):
            if val:
                vid = unverified(f"{enum_name_str}.{prefix}_{suffix}", lambda a=f"{prefix}_{suffix}": getattr(lrv, a), _SURF_HINT)  # API: unverified
                lin.SetValue(int(vid), val * 1e3)
        if load.local:
            loc_id = unverified(f"{enum_name_str}.{prefix}_LOCAL_SYSTEM", lambda: getattr(lrv, f"{prefix}_LOCAL_SYSTEM"), _SURF_HINT)  # API: unverified
            lin.SetValue(int(loc_id), 1.0)
        _add_surface_objects(s, lin, panel_ids, cladding_objs)
        return 1

    return desc, write


def prepare_panel_point(
    s: Session, records: Any, load: PanelPointLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara fuerza puntual en coordenadas (x, y, z) sobre un panel o revestimiento."""
    om = s.om
    kinds = om.IRobotLoadRecordType
    comps = (load.fx_kn, load.fy_kn, load.fz_kn, load.mx_knm, load.my_knm, load.mz_knm)
    if not any(comps):
        raise ToolError("Una carga 'panel_point' tiene todas sus fuerzas y momentos en cero.")
    panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
    surfaces = _surface_objects_for_ids(s, panel_ids, cladding_objs)
    pt = (load.point.x, load.point.y, load.point.z)
    _validate_pts_inside(surfaces, [pt], om, "punto de carga")
    desc = {
        **load.model_dump(exclude={"panels"}),
        "objects": canonical_selection(" ".join(str(i) for i, _ in surfaces)),
        "objects_count": len(surfaces),
        "not_found": missing,
    }

    def write() -> int:
        nfp = unverified("IRobotNodeForceInPointRecordValues", lambda: om.IRobotNodeForceInPointRecordValues, _SURF_HINT)  # API: unverified
        rec = records.Get(records.New(kinds.I_LRT_NODE_FORCE_IN_POINT))
        for attr, val in (
            ("I_NFIPRV_FX", load.fx_kn), ("I_NFIPRV_FY", load.fy_kn), ("I_NFIPRV_FZ", load.fz_kn),
            ("I_NFIPRV_MX", load.mx_knm), ("I_NFIPRV_MY", load.my_knm), ("I_NFIPRV_MZ", load.mz_knm),
        ):
            if val:
                vid = unverified(f"IRobotNodeForceInPointRecordValues.{attr}", lambda a=attr: getattr(nfp, a), _SURF_HINT)  # API: unverified
                rec.SetValue(int(vid), val * 1e3)
        unverified("IRobotLoadRecordPointAuxiliary.SetPoint", lambda: rec.SetPoint(1, pt[0], pt[1], pt[2]), _SURF_HINT)  # API: unverified
        _add_surface_objects(s, rec, panel_ids, cladding_objs)
        return 1

    return desc, write
