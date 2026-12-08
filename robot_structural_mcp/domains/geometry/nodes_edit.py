"""Edición de nudos: desplazamiento controlado con guardas geométricas y estructurales."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.geometry import GEO_TOL
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection

_MOVE_HINT = "Mueve los nudos manualmente en Robot (Geometría > Nudos o tabla de Nudos)."


def _nodal_load_nodes(s: Session) -> set[int]:
    om = s.om
    cases = s.structure.Cases.GetAll()
    loaded: set[int] = set()
    for i in range(1, cases.Count + 1):
        case = om.IRobotCase(cases.Get(i))
        if enum_name(case.Type) != "SIMPLE":
            continue
        records = om.IRobotSimpleCase(case).Records
        for r_idx in range(1, records.Count + 1):
            rec = records.Get(r_idx)
            if enum_name(rec.ObjectType) != "NODE":
                continue
            objs = rec.Objects
            for o_idx in range(1, objs.Count + 1):
                loaded.add(int(objs.Get(o_idx)))
    return loaded


def _panel_contour_nodes(s: Session, targets: dict[int, tuple[float, float, float]]) -> dict[int, list[int]]:
    om = s.om
    panels = s.structure.Objects.GetMany(s.select(om.IRobotObjectType.I_OT_PANEL, None))
    hits: dict[int, list[int]] = {}
    contour_type = unverified("IRobotGeoObjectType.I_GOT_CONTOUR", lambda: om.IRobotGeoObjectType.I_GOT_CONTOUR, _MOVE_HINT)  # API: unverified
    for i in range(1, panels.Count + 1):
        panel = om.IRobotObjObject(panels.Get(i))
        p_num = int(panel.Number)
        geo = unverified("IRobotObjObject.Main.GetGeometry", lambda p=panel: p.Main.GetGeometry(), _MOVE_HINT)  # API: unverified
        geo_type = unverified("IRobotGeoObject.Type", lambda g=geo: g.Type, _MOVE_HINT)  # API: unverified
        if geo is None or enum_name(geo_type) != enum_name(contour_type):
            continue
        contour = om.IRobotGeoContour(geo)
        segs = unverified("IRobotGeoContour.Segments", lambda c=contour: c.Segments, _MOVE_HINT)  # API: unverified
        verts: list[tuple[float, float, float]] = []
        for s_idx in range(1, int(segs.Count) + 1):
            seg = segs.Get(s_idx)
            p1 = unverified("IRobotGeoSegment.P1", lambda sg=seg: sg.P1, _MOVE_HINT)  # API: unverified
            verts.append((float(p1.X), float(p1.Y), float(p1.Z)))
        for n_num, n_xyz in targets.items():
            if any(math.dist(n_xyz, v) < GEO_TOL for v in verts):
                hits.setdefault(n_num, []).append(p_num)
    return hits


def _target_coords(
    nodes_srv: Any,
    om: Any,
    target_nums: list[int],
    dx: float,
    dy: float,
    dz: float,
    x: float | None,
    y: float | None,
    z: float | None,
) -> tuple[dict[int, tuple[float, float, float]], dict[int, tuple[float, float, float]]]:
    has_abs = any(v is not None for v in (x, y, z))
    has_delta = abs(dx) > 0.0 or abs(dy) > 0.0 or abs(dz) > 0.0
    if has_abs and has_delta:
        raise ToolError("No mezcles desplazamiento relativo (dx, dy, dz) con coordenadas absolutas (x, y, z).")
    if not has_abs and not has_delta:
        raise ToolError("Indica un desplazamiento (dx, dy o dz) o coordenadas destino (x, y o z).")
    all_nodes = nodes_srv.GetAll()
    all_xyz: dict[int, tuple[float, float, float]] = {}
    for i in range(1, all_nodes.Count + 1):
        nd = om.IRobotNode(all_nodes.Get(i))
        all_xyz[int(nd.Number)] = (float(nd.X), float(nd.Y), float(nd.Z))
    moved_old: dict[int, tuple[float, float, float]] = {}
    moved_new: dict[int, tuple[float, float, float]] = {}
    for n in target_nums:
        ox, oy, oz = all_xyz[n]
        nx = (x if x is not None else ox) if has_abs else ox + dx
        ny = (y if y is not None else oy) if has_abs else oy + dy
        nz = (z if z is not None else oz) if has_abs else oz + dz
        moved_old[n] = (ox, oy, oz)
        moved_new[n] = (nx, ny, nz)
        all_xyz[n] = (nx, ny, nz)
    return moved_old, all_xyz


def _validate_geometry_after(s: Session, target_nums: list[int], final_xyz: dict[int, tuple[float, float, float]]) -> list[int]:
    target_set = set(target_nums)
    for n in target_nums:
        p_n = final_xyz[n]
        for other, p_other in final_xyz.items():
            if other == n:
                continue
            if math.dist(p_n, p_other) < GEO_TOL:
                raise ToolError(f"El movimiento haría coincidir los nudos {n} y {other} (< {GEO_TOL * 1e3:.1f} mm).")
    bars_col = s.structure.Bars.GetAll()
    affected_bars: list[int] = []
    for i in range(1, bars_col.Count + 1):
        bar = s.om.IRobotBar(bars_col.Get(i))
        a, b = int(bar.StartNode), int(bar.EndNode)
        if a in target_set or b in target_set:
            affected_bars.append(int(bar.Number))
            if math.dist(final_xyz[a], final_xyz[b]) < GEO_TOL:
                raise ToolError(f"La barra {int(bar.Number)} (nudos {a}-{b}) quedaría de longitud nula.")
    return sorted(affected_bars)


def _write_node_xyz(node: Any, xyz: tuple[float, float, float]) -> None:
    nx, ny, nz = xyz

    def _assign() -> None:
        node.X = nx  # API: unverified
        node.Y = ny  # API: unverified
        node.Z = nz  # API: unverified

    unverified("IRobotNode.X", _assign, _MOVE_HINT)


def _collect_move_risks(
    s: Session, target_nums: list[int], moved_old: dict[int, tuple[float, float, float]], dry_run: bool,
    allow_supported: bool, allow_loaded: bool, allow_panel_nodes: bool,
) -> tuple[list[int], list[int], dict[int, list[int]]]:
    om, nodes_srv = s.om, s.structure.Nodes
    supported = [n for n in target_nums if om.IRobotNode(nodes_srv.Get(n)).HasLabel(om.IRobotLabelType.I_LT_SUPPORT)]
    loaded_set = _nodal_load_nodes(s)
    loaded = [n for n in target_nums if n in loaded_set]
    panel_hits = _panel_contour_nodes(s, moved_old)
    if not dry_run:
        if supported and not allow_supported:
            raise ToolError(f"Los nudos {supported} tienen apoyo asignado. Repite con allow_supported=true para moverlos.")
        if loaded and not allow_loaded:
            raise ToolError(f"Los nudos {loaded} tienen cargas nodales. Repite con allow_loaded=true para moverlos.")
        if panel_hits and not allow_panel_nodes:
            raise ToolError(
                f"Los nudos {sorted(panel_hits)} coinciden con contornos de panel {panel_hits} "
                "(Robot no actualiza el contorno solo). Repite con allow_panel_nodes=true si estás seguro."
            )
    return supported, loaded, panel_hits


def _work_move_nodes(
    s: Session,
    selection: str,
    dx: float,
    dy: float,
    dz: float,
    x: float | None,
    y: float | None,
    z: float | None,
    allow_supported: bool,
    allow_loaded: bool,
    allow_panel_nodes: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    nodes_srv = s.structure.Nodes
    chosen, count, not_found = _resolve(s, om.IRobotObjectType.I_OT_NODE, selection, "nudos")
    target_nums = [int(chosen.Get(i)) for i in range(1, count + 1)]
    moved_old, final_xyz = _target_coords(nodes_srv, om, target_nums, dx, dy, dz, x, y, z)
    affected_bars = _validate_geometry_after(s, target_nums, final_xyz)
    supported, loaded, panel_hits = _collect_move_risks(
        s, target_nums, moved_old, dry_run, allow_supported, allow_loaded, allow_panel_nodes
    )
    moves = [{"number": n, "from": [num(c) for c in moved_old[n]], "to": [num(c) for c in final_xyz[n]]} for n in target_nums]
    plan: dict[str, Any] = {
        "selection": canonical_selection(str(chosen.ToText())),
        "not_found": not_found,
        "moves": moves,
        "affected_bars": affected_bars,
        "supported_nodes": supported,
        "loaded_nodes": loaded,
        "panel_contour_nodes": panel_hits,
    }
    applied_nums: list[int] = []

    def apply() -> dict[str, Any]:
        after_list = []
        for n in target_nums:
            _write_node_xyz(om.IRobotNode(nodes_srv.Get(n)), final_xyz[n])
            applied_nums.append(n)
            re_node = om.IRobotNode(nodes_srv.Get(n))
            got = (float(re_node.X), float(re_node.Y), float(re_node.Z))
            if math.dist(got, final_xyz[n]) > 1e-6:
                raise ToolError(f"Robot guardó el nudo {n} en {got} en lugar de {final_xyz[n]}.")
            after_list.append({"number": n, "x": num(got[0]), "y": num(got[1]), "z": num(got[2])})
        return {"nodes_after": after_list}

    def rollback() -> list[int]:
        for n in applied_nums:
            _write_node_xyz(om.IRobotNode(nodes_srv.Get(n)), moved_old[n])
        return list(applied_nums)

    return _execute(
        s, tool="robot_move_nodes", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True, rollback=rollback
    )


async def robot_move_nodes(
    selection: Annotated[str, Field(min_length=1, description="Números de nudo a mover, p. ej. '5' o '3 7 10'. No admite 'todos'.")],
    dx: Annotated[float, Field(description="Desplazamiento relativo ΔX en m.")] = 0.0,
    dy: Annotated[float, Field(description="Desplazamiento relativo ΔY en m.")] = 0.0,
    dz: Annotated[float, Field(description="Desplazamiento relativo ΔZ en m.")] = 0.0,
    x: Annotated[float | None, Field(description="Coordenada global absoluta destino X en m (no mezclar con dx/dy/dz).")] = None,
    y: Annotated[float | None, Field(description="Coordenada global absoluta destino Y en m.")] = None,
    z: Annotated[float | None, Field(description="Coordenada global absoluta destino Z en m.")] = None,
    allow_supported: Annotated[bool, Field(description="true = permite mover nudos que tienen apoyo.")] = False,
    allow_loaded: Annotated[bool, Field(description="true = permite mover nudos con cargas nodales.")] = False,
    allow_panel_nodes: Annotated[bool, Field(description="true = permite mover nudos situados en vértices de paneles.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Mueve nudos existentes por delta (dx, dy, dz) o a coordenadas absolutas (x, y, z) en metros.

    Rechaza cualquier movimiento que haga coincidir nudos (< 1 mm) o deje una barra de longitud nula.
    Lista en el ensayo (dry_run) nudos apoyados, cargados o en contornos de panel, exigiendo allow_*=true
    al aplicar. Relee las coordenadas finales. Devuelve {dry_run, applied, …, moves, affected_bars,
    supported_nodes, loaded_nodes, panel_contour_nodes, next_step? | nodes_after}.
    """
    return await on_robot(
        lambda s: _work_move_nodes(s, selection, dx, dy, dz, x, y, z, allow_supported, allow_loaded, allow_panel_nodes, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de edición de nudos."""
    mcp.tool(name="robot_move_nodes", title="Mover nudos existentes", annotations=OVERWRITE)(robot_move_nodes)
