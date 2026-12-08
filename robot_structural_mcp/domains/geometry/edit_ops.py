"""Operaciones de edición de geometría en Python: copia múltiple y transformaciones 3D."""

from __future__ import annotations

import math
from typing import Annotated, Any, Callable, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.connection import on_robot
from ...core.formatting import num
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, WRITE, DiscardResults, DryRun
from ...core.session import Session
from ._copy_helpers import all_node_coords, execute_copy_plan, plan_step_copy
from .nodes_edit import _collect_move_risks, _validate_geometry_after, _write_node_xyz

TransformMode = Literal["translate", "rotate", "mirror"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Point3D(_Strict):
    x: float = Field(description="Coordenada X en m.")
    y: float = Field(description="Coordenada Y en m.")
    z: float = Field(description="Coordenada Z en m.")


def _transform_fn(
    mode: TransformMode,
    dx: float,
    dy: float,
    dz: float,
    origin: Point3D | None,
    axis: Point3D | None,
    angle_deg: float | None,
    plane_point: Point3D | None,
    plane_normal: Point3D | None,
) -> Callable[[tuple[float, float, float]], tuple[float, float, float]]:
    if mode == "translate":
        if abs(dx) + abs(dy) + abs(dz) == 0.0:
            raise ToolError("mode='translate' exige algún desplazamiento no nulo (dx, dy o dz).")
        return lambda p: (p[0] + dx, p[1] + dy, p[2] + dz)
    if mode == "rotate":
        if origin is None or axis is None or angle_deg is None:
            raise ToolError("mode='rotate' exige origin, axis y angle_deg.")
        norm = math.hypot(axis.x, axis.y, axis.z)
        if norm < 1e-9:
            raise ToolError("El vector axis no puede ser nulo.")
        kx, ky, kz = axis.x / norm, axis.y / norm, axis.z / norm
        ox, oy, oz = origin.x, origin.y, origin.z
        rad = math.radians(angle_deg)
        c, sn = math.cos(rad), math.sin(rad)

        def rot(p: tuple[float, float, float]) -> tuple[float, float, float]:
            vx, vy, vz = p[0] - ox, p[1] - oy, p[2] - oz
            dot = kx * vx + ky * vy + kz * vz
            cx, cy, cz = ky * vz - kz * vy, kz * vx - kx * vz, kx * vy - ky * vx
            return (
                ox + vx * c + cx * sn + kx * dot * (1.0 - c),
                oy + vy * c + cy * sn + ky * dot * (1.0 - c),
                oz + vz * c + cz * sn + kz * dot * (1.0 - c),
            )

        return rot
    if plane_point is None or plane_normal is None:
        raise ToolError("mode='mirror' exige plane_point y plane_normal.")
    norm = math.hypot(plane_normal.x, plane_normal.y, plane_normal.z)
    if norm < 1e-9:
        raise ToolError("plane_normal no puede ser nulo.")
    nx, ny, nz = plane_normal.x / norm, plane_normal.y / norm, plane_normal.z / norm
    px, py, pz = plane_point.x, plane_point.y, plane_point.z

    def mir(p: tuple[float, float, float]) -> tuple[float, float, float]:
        d = (p[0] - px) * nx + (p[1] - py) * ny + (p[2] - pz) * nz
        return (p[0] - 2.0 * d * nx, p[1] - 2.0 * d * ny, p[2] - 2.0 * d * nz)

    return mir


def _resolve_optional(s: Session, ot: Any, text: str | None, what: str) -> list[int]:
    if text is None:
        return []
    chosen, count, _ = _resolve(s, ot, text, what)
    return [int(chosen.Get(i)) for i in range(1, count + 1)]


def _gather_selection_ids(
    s: Session, nodes_selection: str | None, bars_selection: str | None, panels_selection: str | None
) -> tuple[list[int], list[int], list[int]]:
    ot = s.om.IRobotObjectType
    node_nums = _resolve_optional(s, ot.I_OT_NODE, nodes_selection, "nudos")
    bar_nums = _resolve_optional(s, ot.I_OT_BAR, bars_selection, "barras")
    panel_nums = _resolve_optional(s, ot.I_OT_PANEL, panels_selection, "paneles")
    if not (node_nums or bar_nums or panel_nums):
        raise ToolError("Indica al menos una selección explícita: nodes_selection, bars_selection o panels_selection.")
    node_set = list(dict.fromkeys(node_nums))
    for bid in bar_nums:
        bar = s.om.IRobotBar(s.structure.Bars.Get(bid))
        for ep in (int(bar.StartNode), int(bar.EndNode)):
            if ep not in node_set:
                node_set.append(ep)
    return node_set, bar_nums, panel_nums


def _work_copy_elements(
    s: Session,
    nodes_selection: str | None,
    bars_selection: str | None,
    panels_selection: str | None,
    dx: float,
    dy: float,
    dz: float,
    n_copies: int,
    copy_supports: bool,
    copy_loads: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    step_fn = _transform_fn("translate", dx, dy, dz, None, None, None, None, None)
    base_nodes, bar_nums, panel_nums = _gather_selection_ids(s, nodes_selection, bars_selection, panels_selection)
    plan_data = plan_step_copy(s, base_nodes, bar_nums, panel_nums, step_fn, n_copies, copy_supports)
    apply_fn, rollback_fn = execute_copy_plan(s, plan_data, copy_loads)
    plan = {
        "method": "python",
        "n_copies": n_copies,
        "vector_m": [dx, dy, dz],
        "copy_supports": copy_supports,
        "copy_loads": copy_loads,
        "nodes_to_create": plan_data["nodes_to_create"],
        "nodes_reused": plan_data["nodes_reused"],
        "bars_to_create": plan_data["bars_to_create"],
        "panels_to_create": plan_data["panels_to_create"],
    }
    return _execute(s, tool="robot_copy_elements", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply_fn, affects_results=True, rollback=rollback_fn)


async def robot_copy_elements(
    nodes_selection: Annotated[str | None, Field(description="Nudos a copiar explícitamente, p. ej. '1to4'.")] = None,
    bars_selection: Annotated[str | None, Field(description="Barras a copiar explícitamente (incluye sus nudos extremos).")] = None,
    panels_selection: Annotated[str | None, Field(description="Paneles a copiar explícitamente.")] = None,
    dx: Annotated[float, Field(description="Traslación ΔX por copia en m.")] = 0.0,
    dy: Annotated[float, Field(description="Traslación ΔY por copia en m.")] = 0.0,
    dz: Annotated[float, Field(description="Traslación ΔZ por copia en m.")] = 0.0,
    n_copies: Annotated[int, Field(ge=1, le=50, description="Número de copias consecutivas.")] = 1,
    copy_supports: Annotated[bool, Field(description="true = copia también los apoyos nodales.")] = False,
    copy_loads: Annotated[bool, Field(description="true = duplica cargas nodales y de barra sobre la selección.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Copia nudos, barras o paneles traslacionalmente reutilizando nudos coincidentes (< 1 mm) en Python."""
    return await on_robot(
        lambda s: _work_copy_elements(
            s, nodes_selection, bars_selection, panels_selection, dx, dy, dz, n_copies, copy_supports, copy_loads, dry_run, discard_results
        )
    )


def _work_transform_elements(
    s: Session,
    mode: TransformMode,
    copy: bool,
    nodes_selection: str | None,
    bars_selection: str | None,
    panels_selection: str | None,
    dx: float,
    dy: float,
    dz: float,
    origin: Point3D | None,
    axis: Point3D | None,
    angle_deg: float | None,
    plane_point: Point3D | None,
    plane_normal: Point3D | None,
    copy_supports: bool,
    copy_loads: bool,
    allow_supported: bool,
    allow_loaded: bool,
    allow_panel_nodes: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    fn = _transform_fn(mode, dx, dy, dz, origin, axis, angle_deg, plane_point, plane_normal)
    base_nodes, bar_nums, panel_nums = _gather_selection_ids(s, nodes_selection, bars_selection, panels_selection)
    if copy:
        plan_data = plan_step_copy(s, base_nodes, bar_nums, panel_nums, fn, 1, copy_supports)
        apply_fn, rollback_fn = execute_copy_plan(s, plan_data, copy_loads)
        plan = {
            "method": "python",
            "mode": mode,
            "copy": True,
            "nodes_to_create": plan_data["nodes_to_create"],
            "nodes_reused": plan_data["nodes_reused"],
            "bars_to_create": plan_data["bars_to_create"],
            "panels_to_create": plan_data["panels_to_create"],
        }
        return _execute(s, tool="robot_transform_elements", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply_fn, affects_results=True, rollback=rollback_fn)

    all_xyz = all_node_coords(s)
    old_coords = {n: all_xyz[n] for n in base_nodes}
    for n in base_nodes:
        all_xyz[n] = fn(all_xyz[n])
    affected_bars = _validate_geometry_after(s, base_nodes, all_xyz)
    supported, loaded, panel_hits = _collect_move_risks(
        s, base_nodes, old_coords, dry_run, allow_supported, allow_loaded, allow_panel_nodes
    )
    moves = [{"number": n, "from": [num(c) for c in old_coords[n]], "to": [num(c) for c in all_xyz[n]]} for n in base_nodes]
    plan = {
        "method": "python",
        "mode": mode,
        "copy": False,
        "moves": moves,
        "affected_bars": affected_bars,
        "supported_nodes": supported,
        "loaded_nodes": loaded,
        "panel_contour_nodes": panel_hits,
    }
    moved: list[int] = []

    def apply_inplace() -> dict[str, Any]:
        after_nodes = []
        for n in base_nodes:
            _write_node_xyz(s.om.IRobotNode(s.structure.Nodes.Get(n)), all_xyz[n])
            moved.append(n)
            re_nd = s.om.IRobotNode(s.structure.Nodes.Get(n))
            after_nodes.append({"number": n, "x": num(re_nd.X), "y": num(re_nd.Y), "z": num(re_nd.Z)})
        return {"method": "python", "nodes_after": after_nodes}

    def rollback_inplace() -> list[int]:
        for n in moved:
            _write_node_xyz(s.om.IRobotNode(s.structure.Nodes.Get(n)), old_coords[n])
        return list(moved)

    return _execute(
        s, tool="robot_transform_elements", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply_inplace, affects_results=True, rollback=rollback_inplace
    )


async def robot_transform_elements(
    mode: Annotated[TransformMode, Field(description="Transformación geométrica: translate | rotate | mirror.")],
    copy: Annotated[bool, Field(description="false = mueve en el sitio; true = crea copia transformada.")] = False,
    nodes_selection: Annotated[str | None, Field(description="Nudos explícitos a transformar.")] = None,
    bars_selection: Annotated[str | None, Field(description="Barras explícitas a transformar.")] = None,
    panels_selection: Annotated[str | None, Field(description="Paneles explícitos a copiar (solo con copy=true).")] = None,
    dx: Annotated[float, Field(description="Traslación ΔX en m (solo mode='translate').")] = 0.0,
    dy: Annotated[float, Field(description="Traslación ΔY en m (solo mode='translate').")] = 0.0,
    dz: Annotated[float, Field(description="Traslación ΔZ en m (solo mode='translate').")] = 0.0,
    origin: Annotated[Point3D | None, Field(description="Punto del eje de giro (solo mode='rotate').")] = None,
    axis: Annotated[Point3D | None, Field(description="Vector director del eje de giro (solo mode='rotate').")] = None,
    angle_deg: Annotated[float | None, Field(description="Ángulo de rotación en grados (regla mano derecha).")] = None,
    plane_point: Annotated[Point3D | None, Field(description="Punto del plano de simetría (solo mode='mirror').")] = None,
    plane_normal: Annotated[Point3D | None, Field(description="Normal del plano de simetría (solo mode='mirror').")] = None,
    copy_supports: Annotated[bool, Field(description="true = copia apoyos cuando copy=true.")] = False,
    copy_loads: Annotated[bool, Field(description="true = copia cargas cuando copy=true.")] = False,
    allow_supported: Annotated[bool, Field(description="true = permite mover nudos apoyados (copy=false).")] = False,
    allow_loaded: Annotated[bool, Field(description="true = permite mover nudos con cargas (copy=false).")] = False,
    allow_panel_nodes: Annotated[bool, Field(description="true = permite mover vértices de paneles (copy=false).")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Traslada, rota o refleja nudos, barras y paneles en el sitio o como copia (implementado en Python)."""
    return await on_robot(
        lambda s: _work_transform_elements(
            s, mode, copy, nodes_selection, bars_selection, panels_selection, dx, dy, dz, origin, axis, angle_deg,
            plane_point, plane_normal, copy_supports, copy_loads, allow_supported, allow_loaded, allow_panel_nodes, dry_run, discard_results,
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de copia y transformación 3D."""
    mcp.tool(name="robot_copy_elements", title="Copiar elementos traslacionalmente", annotations=WRITE)(robot_copy_elements)
    mcp.tool(name="robot_transform_elements", title="Transformar (trasladar, rotar o reflejar) elementos", annotations=OVERWRITE)(
        robot_transform_elements
    )
