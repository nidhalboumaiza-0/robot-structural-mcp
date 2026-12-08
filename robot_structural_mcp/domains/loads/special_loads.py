"""Cargas especiales: desplazamientos impuestos en nudos y presión hidrostática 3D en paneles."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import unverified
from ...core.guard import _resolve
from ...core.session import Session, canonical_selection
from ...engineering.hydrostatic import hydrostatic_resultant
from ..geometry._poly import panel_contour_vertices
from .cladding import resolve_surface_targets
from .models import NodeDisplacementLoad, PanelHydrostaticLoad
from .panel_loads import _selection_for_ids, _surface_objects_for_ids

_NODE_DISP_HINT = "Define desplazamientos impuestos en nudos manualmente en Robot (Cargas > Definición de cargas > Nudo > Desplazamientos impuestos)."
_HYDRO_HINT = "Define la carga hidrostática manualmente en Robot (Cargas > Superficie > Presión hidrostática)."
_PRESSURE_DIR = {"local_z": 2.0, "neg_local_z": 2.0, "global_x": 0.0, "global_y": 1.0, "global_z": 5.0}


def _write_clipped_hydro_contour(
    s: Session, records: Any, kinds: Any, obj_num: int, is_clad: bool, res: dict[str, Any], load: PanelHydrostaticLoad, sign: float
) -> None:
    """Respaldo exacto cuando I_LRT_PRESSURE no está disponible: contorno sumergido con variación lineal."""
    om = s.om
    ot = om.IRobotObjectType
    clipped = [tuple(float(c) for c in v) for v in res["clipped_vertices"]]
    # Tres puntos no colineales de la zona sumergida para definir el plano de presiones p(z).
    p1 = min(clipped, key=lambda v: v[2])
    others = [v for v in clipped if v != p1]
    p2 = max(others, key=lambda v: math.hypot(v[0] - p1[0], v[1] - p1[1], v[2] - p1[2]))
    p3 = max(
        (v for v in others if v != p2),
        key=lambda v: math.hypot(
            (p2[1] - p1[1]) * (v[2] - p1[2]) - (p2[2] - p1[2]) * (v[1] - p1[1]),
            (p2[2] - p1[2]) * (v[0] - p1[0]) - (p2[0] - p1[0]) * (v[2] - p1[2]),
            (p2[0] - p1[0]) * (v[1] - p1[1]) - (p2[1] - p1[1]) * (v[0] - p1[0]),
        ),
    )
    comp_prefix = {"local_z": "PZ", "neg_local_z": "PZ", "global_x": "PX", "global_y": "PY", "global_z": "PZ"}[load.direction]
    icrv = unverified("IRobotInContourRecordValues", lambda: om.IRobotInContourRecordValues, _HYDRO_HINT)  # API: unverified
    rec = records.Get(records.New(kinds.I_LRT_IN_CONTOUR))
    contour = om.IRobotLoadRecordInContour(rec)
    contour.SetValue(int(unverified("IRobotInContourRecordValues.I_ICRV_NPOINTS", lambda: icrv.I_ICRV_NPOINTS, _HYDRO_HINT)), float(len(clipped)))  # API: unverified
    for idx, (x, y, z) in enumerate(clipped, start=1):
        contour.SetContourPoint(idx, x, y, z)
    for idx, (x, y, z) in enumerate((p1, p2, p3), start=1):
        contour.SetPoint(idx, x, y, z)
        p_kpa = sign * load.gamma_kn_m3 * max(0.0, load.fluid_level_z_m - z)
        attr = f"I_ICRV_{comp_prefix}{idx}"
        contour.SetValue(int(unverified(f"IRobotInContourRecordValues.{attr}", lambda a=attr: getattr(icrv, a), _HYDRO_HINT)), p_kpa * 1e3)  # API: unverified
    if load.direction in ("local_z", "neg_local_z"):
        contour.SetValue(int(unverified("IRobotInContourRecordValues.I_ICRV_LOCAL", lambda: icrv.I_ICRV_LOCAL, _HYDRO_HINT)), 1.0)  # API: unverified
    target_ot = getattr(ot, "I_OT_OBJECT", ot.I_OT_PANEL) if is_clad else ot.I_OT_PANEL
    contour.Objects.Add(_selection_for_ids(s, target_ot, [obj_num]))


def prepare_panel_hydrostatic(
    s: Session, records: Any, load: PanelHydrostaticLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga hidrostática nativa (I_LRT_PRESSURE) o por contorno sumergido recortado."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    panel_ids, cladding_objs, missing = resolve_surface_targets(s, load.panels, allow_panels=True, allow_claddings=True)
    surfaces = _surface_objects_for_ids(s, panel_ids, cladding_objs)
    per_panel: list[tuple[int, dict[str, Any]]] = []
    sign = -1.0 if load.direction == "neg_local_z" else 1.0
    for obj_num, obj in surfaces:
        verts = panel_contour_vertices(obj, om)
        res = hydrostatic_resultant(verts, load.fluid_level_z_m, load.gamma_kn_m3)
        if not res["submerged"] or res["force_kn"] <= 1e-6:
            zs = [v[2] for v in verts] if verts else [0.0]
            raise ToolError(f"Todo el objeto {obj_num} (z mín={min(zs):.3f} m) está sobre la cota del líquido ({load.fluid_level_z_m:.3f} m).")
        per_panel.append((obj_num, res))
    desc: dict[str, Any] = {
        "type": "panel_hydrostatic",
        "objects": canonical_selection(" ".join(str(i) for i, _ in surfaces)),
        "objects_count": len(surfaces),
        "not_found": missing,
        "fluid_level_z_m": load.fluid_level_z_m,
        "gamma_kn_m3": load.gamma_kn_m3,
        "direction": load.direction,
        "resultants": [{"object": obj_num, **res} for obj_num, res in per_panel],
    }

    def write() -> int:
        is_clad = {int(c.Number) for c in cladding_objs}
        has_partial = any(res["partial"] for _, res in per_panel)
        try:
            prv = unverified("IRobotPressureRecordValues", lambda: om.IRobotPressureRecordValues, _HYDRO_HINT)  # API: unverified
            ro_id = int(unverified("IRobotPressureRecordValues.I_PRV_RO", lambda: prv.I_PRV_RO, _HYDRO_HINT))  # API: unverified
            h_id = int(unverified("IRobotPressureRecordValues.I_PRV_H", lambda: prv.I_PRV_H, _HYDRO_HINT))  # API: unverified
            dir_id = int(unverified("IRobotPressureRecordValues.I_PRV_DIRECTION", lambda: prv.I_PRV_DIRECTION, _HYDRO_HINT))  # API: unverified
            for obj_num, _ in per_panel:
                rec = records.Get(records.New(kinds.I_LRT_PRESSURE))
                rec.SetValue(ro_id, sign * load.gamma_kn_m3 * 1e3)
                rec.SetValue(h_id, float(load.fluid_level_z_m))
                rec.SetValue(dir_id, _PRESSURE_DIR[load.direction])
                target_ot = getattr(ot, "I_OT_OBJECT", ot.I_OT_PANEL) if obj_num in is_clad else ot.I_OT_PANEL
                rec.Objects.Add(_selection_for_ids(s, target_ot, [obj_num]))
            desc["method"] = "robot_pressure"
            return len(per_panel)
        except ToolError as exc:
            for obj_num, res in per_panel:
                try:
                    _write_clipped_hydro_contour(s, records, kinds, obj_num, obj_num in is_clad, res, load, sign)
                except ToolError:
                    if has_partial:
                        raise ToolError(
                            f"No se pudo aplicar carga hidrostática parcial sin IRobotPressureRecordValues ni contorno lineal ({exc})."
                        ) from exc
                    raise
            desc["method"] = "clipped_contour"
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
