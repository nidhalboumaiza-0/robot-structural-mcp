"""Creación geométrica de huecos en paneles y muros verticales por pisos."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute, _free_numbers
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session
from ._poly import panel_contour_vertices, panel_openings_map, plane_basis, poly_inside_poly, polys_overlap, project_2d
from .edit_ops import Point3D

_PANEL_HINT = "Crea huecos o muros manualmente en Robot (Geometría > Huecos / Muros)."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Point2D(_Strict):
    x: float = Field(description="Coordenada X en m.")
    y: float = Field(description="Coordenada Y en m.")


def _validate_opening_poly(s: Session, panel_num: int, points: list[Point3D]) -> list[tuple[float, float, float]]:
    om, srv = s.om, s.structure.Objects
    if not srv.Exist(panel_num):
        raise ToolError(f"No existe el panel {panel_num}.")
    panel = om.IRobotObjObject(srv.Get(panel_num))
    p_verts = panel_contour_vertices(panel, om)
    if len(p_verts) < 3:
        raise ToolError(f"El objeto {panel_num} no tiene contorno poligonal válido.")
    pts = [(p.x, p.y, p.z) for p in points]
    if len({tuple(round(c, 6) for c in v) for v in pts}) != len(pts):
        raise ToolError("Hay vértices repetidos en el hueco.")
    origin, normal, u, v = plane_basis(p_verts)
    outer_2d, _ = project_2d(p_verts, origin, normal, u, v)
    hole_2d, max_off = project_2d(pts, origin, normal, u, v)
    if max_off > 1e-3:
        raise ToolError(f"El hueco no es coplanar con el panel {panel_num} (desviación {max_off * 1e3:.2f} mm).")
    area2 = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(hole_2d, hole_2d[1:] + hole_2d[:1])))
    if area2 < 1e-6:
        raise ToolError("El contorno del hueco no tiene área.")
    if not poly_inside_poly(hole_2d, outer_2d):
        raise ToolError(f"El hueco debe quedar completamente dentro del contorno del panel {panel_num} sin cruzar sus bordes.")
    for existing in panel_openings_map(s).get(panel_num, []):
        ex_2d, _ = project_2d([tuple(pt) for pt in existing["vertices"]], origin, normal, u, v)
        if polys_overlap(hole_2d, ex_2d):
            raise ToolError(f"El hueco se cruza o solapa con el hueco existente {existing['number']}.")
    return pts


def _work_add_panel_opening(
    s: Session, panel_number: int, points: list[Point3D], dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om, srv = s.om, s.structure.Objects
    pts = _validate_opening_poly(s, panel_number, points)
    chosen = _free_numbers(srv, set())()
    created: list[int] = []
    plan = {"opening_number": chosen, "parent_panel": panel_number, "vertices": [[num(c) for c in p] for p in pts]}

    def apply() -> dict[str, Any]:
        arr = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
        arr.SetSize(len(pts))
        for i, (x, y, z) in enumerate(pts, start=1):
            arr.Set(i, x, y, z)
        srv.CreateContour(chosen, arr)
        if not srv.Exist(chosen):
            raise ToolError(f"Robot no creó el contorno de hueco {chosen}.")
        created.append(chosen)
        obj = om.IRobotObjObject(srv.Get(chosen))
        unverified("IRobotObjObject.Main.Attribs.Meshed", lambda: setattr(obj.Main.Attribs, "Meshed", 0), _PANEL_HINT)  # API: unverified
        obj.Initialize()
        obj.Update()
        holes = panel_openings_map(s).get(panel_number, [])
        if not any(h["number"] == chosen for h in holes):
            raise ToolError(f"Robot creó el objeto {chosen} pero no quedó registrado como hueco del panel {panel_number}.")
        return {"opening_after": next(h for h in holes if h["number"] == chosen)}

    return _execute(
        s, tool="robot_add_panel_opening", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_PANEL, created),
    )


async def robot_add_panel_opening(
    panel_number: Annotated[int, Field(ge=1, description="Número del panel existente donde abrir el hueco.")],
    points: Annotated[list[Point3D], Field(min_length=3, max_length=50, description="Vértices del hueco en orden (m), sin repetir el primero.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Abre un hueco poligonal o rectangular dentro de un panel existente validando contención y sin solapes."""
    return await on_robot(lambda s: _work_add_panel_opening(s, panel_number, points, dry_run, discard_results))


def _select_storeys(s: Session, storey_start: str, storey_end: str | None) -> list[tuple[str, float, float]]:
    mngr = s.structure.Storeys
    all_st = sorted(
        ((str(st.Name), float(st.Level), float(st.TopLevel)) for i in range(1, mngr.Count + 1) for st in (mngr.Get(i),)),
        key=lambda row: row[1],
    )
    names = [r[0] for r in all_st]
    if storey_start not in names:
        raise ToolError(f"No existe el piso '{storey_start}'. Pisos: {names}.")
    i0 = names.index(storey_start)
    if storey_end is None:
        return [all_st[i0]]
    if storey_end not in names:
        raise ToolError(f"No existe el piso '{storey_end}'. Pisos: {names}.")
    i1 = names.index(storey_end)
    lo, hi = min(i0, i1), max(i0, i1)
    return all_st[lo : hi + 1]


def _work_create_walls_from_storeys(
    s: Session,
    polyline: list[Point2D],
    closed: bool,
    storey_start: str,
    storey_end: str | None,
    thickness: str,
    material: str | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    lt_thk, lt_mat = om.IRobotLabelType.I_LT_PANEL_THICKNESS, om.IRobotLabelType.I_LT_MATERIAL
    if not labels.Exist(lt_thk, thickness):
        raise ToolError(f"No existe el espesor '{thickness}'. Créalo antes con robot_define_thickness.")
    chosen_thk = thickness
    if material is not None:
        if not (labels.Exist(lt_mat, material) or labels.IsAvailable(lt_mat, material)):
            raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials con only_used=false.")
        cur_mat = str(om.IRobotThicknessData(labels.Get(lt_thk, thickness).Data).MaterialName)
        if cur_mat != material:
            chosen_thk = f"{thickness}_{material}"[:40]
    storeys = _select_storeys(s, storey_start, storey_end)
    pts = [(p.x, p.y) for p in polyline]
    segs = list(zip(pts, pts[1:] + ([pts[0]] if closed else [])))
    if any(math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-3 for a, b in segs):
        raise ToolError("Hay dos vértices consecutivos coincidentes en la polilínea.")
    take_p = _free_numbers(s.structure.Objects, set())
    to_create = [
        {"number": take_p(), "storey": st_name, "thickness": chosen_thk, "vertices": [[num(x1), num(y1), num(z0)], [num(x2), num(y2), num(z0)], [num(x2), num(y2), num(z1)], [num(x1), num(y1), num(z1)]]}
        for st_name, z0, z1 in storeys
        for (x1, y1), (x2, y2) in segs
    ]
    created: list[int] = []
    wall_type = unverified("IRobotObjectStructuralType.I_OST_WALL", lambda: om.IRobotObjectStructuralType.I_OST_WALL, _PANEL_HINT)  # API: unverified

    def apply() -> dict[str, Any]:
        if chosen_thk != thickness and not labels.Exist(lt_thk, chosen_thk):
            src_td = om.IRobotThicknessData(labels.Get(lt_thk, thickness).Data)
            new_lbl = labels.Create(lt_thk, chosen_thk)
            dst_td = om.IRobotThicknessData(new_lbl.Data)
            dst_td.ThicknessType, dst_td.MaterialName = src_td.ThicknessType, material
            if enum_name(src_td.ThicknessType) == "HOMOGENEOUS":
                om.IRobotThicknessHomoData(dst_td.Data).ThickConst = om.IRobotThicknessHomoData(src_td.Data).ThickConst
            labels.Store(new_lbl)
        for item in to_create:
            arr = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
            arr.SetSize(4)
            for i, (vx, vy, vz) in enumerate(item["vertices"], start=1):
                arr.Set(i, vx, vy, vz)
            s.structure.Objects.CreateContour(item["number"], arr)
            if s.structure.Objects.Exist(item["number"]):
                created.append(item["number"])
            p_obj = om.IRobotObjObject(s.structure.Objects.Get(item["number"]))
            p_obj.StructuralType, p_obj.Main.Attribs.Meshed = wall_type, 1
            p_obj.SetLabel(lt_thk, chosen_thk)
            p_obj.Initialize()
            p_obj.Update()
        return {"created_walls": len(created), "wall_numbers": created}

    return _execute(
        s, tool="robot_create_walls_from_storeys", dry_run=dry_run, discard_results=discard_results,
        plan={"walls": to_create, "storeys": [r[0] for r in storeys], "thickness": chosen_thk},
        apply=apply, affects_results=True, rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_PANEL, created),
    )


async def robot_create_walls_from_storeys(
    polyline: Annotated[list[Point2D], Field(min_length=2, max_length=50, description="Puntos (x, y) en planta (m) del eje de muros.")],
    storey_start: Annotated[str, Field(description="Nombre del piso inicial (robot_list_storeys).")],
    thickness: Annotated[str, Field(description="Nombre de espesor existente (robot_list_thicknesses).")],
    storey_end: Annotated[str | None, Field(description="Nombre del piso final (inclusive). Omitir = solo storey_start.")] = None,
    material: Annotated[str | None, Field(description="Material opcional (si difiere del espesor base, crea una variante).")] = None,
    closed: Annotated[bool, Field(description="true = cierra la polilínea conectando último punto con primero.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea muros verticales entre niveles de piso siguiendo una polilínea en planta."""
    return await on_robot(
        lambda s: _work_create_walls_from_storeys(s, polyline, closed, storey_start, storey_end, thickness, material, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra creación de huecos en paneles y muros desde pisos."""
    mcp.tool(name="robot_add_panel_opening", title="Añadir hueco en panel", annotations=WRITE)(robot_add_panel_opening)
    mcp.tool(name="robot_create_walls_from_storeys", title="Crear muros por pisos", annotations=WRITE)(robot_create_walls_from_storeys)
