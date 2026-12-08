"""Cargas especiales: desplazamientos impuestos en nudos y presión hidrostática 3D en paneles."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import unverified
from ...core.formatting import num
from ...core.guard import _resolve
from ...core.session import Session, canonical_selection
from ..geometry._poly import panel_contour_vertices
from .cladding import resolve_surface_targets
from .models import NodeDisplacementLoad, PanelHydrostaticLoad
from .panel_loads import _selection_for_ids, _surface_objects_for_ids

_NODE_DISP_HINT = "Define desplazamientos impuestos en nudos manualmente en Robot (Cargas > Definición de cargas > Nudo > Desplazamientos impuestos)."
_HYDRO_HINT = "Define la carga hidrostática en 3 puntos manualmente en Robot (Cargas > Superficie)."


def _pick_hydrostatic_3pts(
    verts: list[tuple[float, float, float]], fluid_level_z_m: float, obj_num: int
) -> list[tuple[float, float, float]]:
    if len(verts) < 3:
        raise ToolError(f"El objeto {obj_num} no tiene vértices suficientes para calcular presión hidrostática.")
    zs = [v[2] for v in verts]
    if min(zs) >= fluid_level_z_m - 1e-6:
        raise ToolError(f"Todo el objeto {obj_num} (z mín={min(zs):.3f} m) está sobre la cota del líquido ({fluid_level_z_m:.3f} m).")
    p1 = min(verts, key=lambda v: v[2])
    others = [v for v in verts if v != p1]
    p2 = max(others, key=lambda v: (math.hypot(v[0] - p1[0], v[1] - p1[1], v[2] - p1[2]), -v[2]))
    best_p3, best_area = None, -1.0
    for cand in others:
        if cand == p2:
            continue
        ax, ay, az = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        bx, by, bz = cand[0] - p1[0], cand[1] - p1[1], cand[2] - p1[2]
        area2 = math.hypot(ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)
        if area2 > best_area:
            best_area = area2
            best_p3 = cand
    if best_p3 is None or best_area < 1e-6:
        raise ToolError(f"No hay 3 puntos no colineales válidos en el objeto {obj_num}.")
    return [p1, p2, best_p3]


def prepare_panel_hydrostatic(
    s: Session, records: Any, load: PanelHydrostaticLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga hidrostática en 3 puntos p(z) = γ · max(0, cota - z) por panel o revestimiento."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
    surfaces = _surface_objects_for_ids(s, panel_ids, cladding_objs)
    per_panel: list[tuple[int, Any, list[tuple[float, float, float, float]]]] = []
    sign = -1.0 if load.direction == "neg_local_z" else 1.0
    comp_prefix = {"local_z": "PZ", "neg_local_z": "PZ", "global_x": "PX", "global_y": "PY", "global_z": "PZ"}[load.direction]
    for obj_num, obj in surfaces:
        verts = panel_contour_vertices(obj, om)
        pts3 = _pick_hydrostatic_3pts(verts, load.fluid_level_z_m, obj_num)
        pts_with_p = [(x, y, z, sign * load.gamma_kn_m3 * max(0.0, load.fluid_level_z_m - z)) for x, y, z in pts3]
        per_panel.append((obj_num, obj, pts_with_p))
    desc = {
        "type": "panel_hydrostatic",
        "objects": canonical_selection(" ".join(str(i) for i, _ in surfaces)),
        "objects_count": len(surfaces),
        "not_found": missing,
        "fluid_level_z_m": load.fluid_level_z_m,
        "gamma_kn_m3": load.gamma_kn_m3,
        "direction": load.direction,
        "sample_points": [
            {"object": obj_num, "points": [{"x": num(x), "y": num(y), "z": num(z), "pressure_kpa": num(p, 3)} for x, y, z, p in pts_p]}
            for obj_num, _, pts_p in per_panel
        ],
    }

    def write() -> int:
        p3v = unverified("IRobotIn3PointsRecordValues", lambda: om.IRobotIn3PointsRecordValues, _HYDRO_HINT)  # API: unverified
        is_clad = {int(c.Number) for c in cladding_objs}
        for obj_num, _, pts_p in per_panel:
            rec = records.Get(records.New(kinds.I_LRT_IN_3_POINTS))
            rec3 = om.IRobotLoadRecordIn3Points(rec)
            for idx, (x, y, z, p_kpa) in enumerate(pts_p, start=1):
                rec3.SetPoint(idx, x, y, z)
                attr = f"I_3PRV_{comp_prefix}{idx}"
                vid = unverified(f"IRobotIn3PointsRecordValues.{attr}", lambda a=attr: getattr(p3v, a), _HYDRO_HINT)  # API: unverified
                rec3.SetValue(int(vid), p_kpa * 1e3)
            if load.direction in ("local_z", "neg_local_z"):
                loc_id = unverified("IRobotIn3PointsRecordValues.I_3PRV_LOCAL_SYSTEM", lambda: p3v.I_3PRV_LOCAL_SYSTEM, _HYDRO_HINT)  # API: unverified
                rec3.SetValue(int(loc_id), 1.0)
            target_ot = getattr(ot, "I_OT_OBJECT", ot.I_OT_PANEL) if obj_num in is_clad else ot.I_OT_PANEL
            rec3.Objects.Add(_selection_for_ids(s, target_ot, [obj_num]))
        return len(per_panel)

    return desc, write


def prepare_node_displacement(
    s: Session, records: Any, load: NodeDisplacementLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara desplazamientos o asientos impuestos en nudos (convierte mm -> m y mrad -> rad)."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    comps = (load.ux_mm, load.uy_mm, load.uz_mm, load.rx_mrad, load.ry_mrad, load.rz_mrad)
    if not any(comps):
        raise ToolError("Una carga 'node_displacement' tiene todas sus componentes en cero.")
    targets, count, not_found = _resolve(s, ot.I_OT_NODE, load.nodes, "nudos")
    desc = {**load.model_dump(exclude={"nodes"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}

    def write() -> int:
        ndrv = unverified("IRobotNodeDisplacementRecordValues", lambda: om.IRobotNodeDisplacementRecordValues, _NODE_DISP_HINT)  # API: unverified
        rec = records.Get(records.New(kinds.I_LRT_NODE_DISPLACEMENT))
        for attr, val in (
            ("I_NDRV_UX", load.ux_mm),
            ("I_NDRV_UY", load.uy_mm),
            ("I_NDRV_UZ", load.uz_mm),
            ("I_NDRV_RX", load.rx_mrad),
            ("I_NDRV_RY", load.ry_mrad),
            ("I_NDRV_RZ", load.rz_mrad),
        ):
            if val:
                vid = unverified(f"IRobotNodeDisplacementRecordValues.{attr}", lambda a=attr: getattr(ndrv, a), _NODE_DISP_HINT)  # API: unverified
                rec.SetValue(int(vid), val * 1e-3)
        rec.Objects.Add(targets)
        return 1

    return desc, write
