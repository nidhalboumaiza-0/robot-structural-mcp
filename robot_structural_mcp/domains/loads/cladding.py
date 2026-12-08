"""Soporte de revestimientos/bardages (claddings): inspección, creación, barras de apoyo y ancho tributario."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page, window
from ...core.guard import _delete_created, _execute, _free_numbers
from ...core.schema import READ_ONLY, WRITE, DiscardResults, DryRun, Limit, Offset, Selection
from ...core.session import Session, parse_selection
from ..geometry._poly import panel_contour_vertices, project_2d
from ..geometry.edit_ops import Point3D
from ._tributary import BarGeom, cladding_basis, contour_area_m2, detect_supporting_bars

_CLADDING_HINT = "Crea o consulta el revestimiento/bardage manualmente en Robot (Geometría > Propiedades adicionales > Revestimientos)."
_CLAD_TYPES = {"one_way_x": "I_CT_X", "one_way_y": "I_CT_Y", "two_way": "I_CT_XY"}
_CLAD_METHODS = {"trapezoidal": "I_CM_TRAPEZOIDAL", "grillage": "I_CM_GRILLAGE", "slab": "I_CM_SLAB_ANALYSIS"}
_DIR_MAP = {"X": "one_way_x", "Y": "one_way_y", "XY": "two_way"}
_METHOD_MAP = {"TRAPEZOIDAL": "trapezoidal", "TRIANGULAR": "triangular", "GRILLAGE": "grillage", "SLAB_ANALYSIS": "slab"}


def _is_cladding_obj(obj: Any, om: Any) -> bool:
    return bool(obj.HasLabel(om.IRobotLabelType.I_LT_CLADDING))


def model_bars_3d(s: Session) -> list[BarGeom]:
    """Coordenadas 3D de todas las barras del modelo para comprobaciones geométricas."""
    om = s.om
    nodes_srv, bars_srv = s.structure.Nodes, s.structure.Bars
    col = bars_srv.GetMany(s.select(om.IRobotObjectType.I_OT_BAR, None))
    out: list[BarGeom] = []
    for i in range(1, col.Count + 1):
        bar = om.IRobotBar(col.Get(i))
        n1 = om.IRobotNode(nodes_srv.Get(int(bar.StartNode)))
        n2 = om.IRobotNode(nodes_srv.Get(int(bar.EndNode)))
        out.append((int(bar.Number), (float(n1.X), float(n1.Y), float(n1.Z)), (float(n2.X), float(n2.Y), float(n2.Z))))
    return out


def _model_nodes_coords(s: Session) -> list[tuple[int, float, float, float]]:
    om = s.om
    col = s.structure.Nodes.GetMany(s.select(om.IRobotObjectType.I_OT_NODE, None))
    return [(int(n.Number), float(n.X), float(n.Y), float(n.Z)) for i in range(1, col.Count + 1) for n in (om.IRobotNode(col.Get(i)),)]


def _all_objects_map(s: Session) -> dict[int, Any]:
    """Mapa {número: IRobotObjObject} recorriendo paneles y objetos estructurales."""
    om = s.om
    ot = om.IRobotObjectType
    srv = s.structure.Objects
    found: dict[int, Any] = {}
    for kind_name in ("I_OT_OBJECT", "I_OT_PANEL"):
        obj_type = getattr(ot, kind_name, None)
        if obj_type is None:
            continue
        col = srv.GetMany(s.select(obj_type, None))
        for i in range(1, col.Count + 1):
            obj = om.IRobotObjObject(col.Get(i))
            found[int(obj.Number)] = obj
    return found


def resolve_surface_targets(
    s: Session, text: str, *, allow_panels: bool = True, allow_claddings: bool = True
) -> tuple[list[int], list[Any], int]:
    """Resuelve una selección en paneles mallados y/o revestimientos con errores claros si se confunden."""
    if not text or not text.strip():
        raise ToolError("Indica explícitamente qué paneles o revestimientos modificar (p. ej. '19to28').")
    om = s.om
    srv = s.structure.Objects
    all_objs = _all_objects_map(s)
    requested_ranges = parse_selection(text)
    panel_ids: list[int] = []
    claddings: list[Any] = []
    wrong_panels: list[int] = []
    wrong_claddings: list[int] = []
    openings: list[int] = []
    missing = 0
    seen: set[int] = set()
    for first, last, step in requested_ranges:
        for obj_num in range(first, last + 1, step):
            if obj_num in seen:
                continue
            seen.add(obj_num)
            obj = all_objs.get(obj_num)
            if obj is None and srv.Exist(obj_num):
                obj = om.IRobotObjObject(srv.Get(obj_num))
            if obj is None:
                missing += 1
                continue
            if _is_cladding_obj(obj, om):
                if allow_claddings:
                    claddings.append(obj)
                else:
                    wrong_claddings.append(obj_num)
            else:
                meshed = int(unverified("IRobotObjObject.Main.Attribs.Meshed", lambda o=obj: o.Main.Attribs.Meshed, _CLADDING_HINT))  # API: unverified
                has_thick = bool(obj.HasLabel(om.IRobotLabelType.I_LT_PANEL_THICKNESS))
                if not meshed and not has_thick:
                    openings.append(obj_num)
                elif allow_panels:
                    panel_ids.append(obj_num)
                else:
                    wrong_panels.append(obj_num)
    if wrong_claddings and not panel_ids:
        raise ToolError(f"Los objetos {wrong_claddings} son revestimientos/bardages (claddings), no paneles mallados.")
    if wrong_panels and not claddings:
        raise ToolError(f"Los objetos {wrong_panels} son paneles mallados, no revestimientos/bardages.")
    if openings and not panel_ids and not claddings:
        raise ToolError(f"Los objetos {openings} son huecos o contornos sin espesor ni revestimiento.")
    if not panel_ids and not claddings:
        raise ToolError(f"Ninguno de los objetos '{text}' existe en el modelo como panel o revestimiento.")
    return panel_ids, claddings, missing


def cladding_direction(obj: Any, om: Any) -> tuple[str | None, str, str]:
    """Devuelve (nombre_etiqueta, direction, method) de un objeto revestimiento."""
    lt = om.IRobotLabelType
    if not obj.HasLabel(lt.I_LT_CLADDING):
        return None, "two_way", "trapezoidal"
    lbl = obj.GetLabel(lt.I_LT_CLADDING)
    data = om.IRobotCladdingData(lbl.Data)
    raw_dir = enum_name(unverified("IRobotCladdingData.Type", lambda: data.Type, _CLADDING_HINT))  # API: unverified
    raw_method = enum_name(unverified("IRobotCladdingData.Method", lambda: data.Method, _CLADDING_HINT))  # API: unverified
    return str(lbl.Name), _DIR_MAP.get(raw_dir, raw_dir.lower()), _METHOD_MAP.get(raw_method, raw_method.lower())


def _describe_cladding(
    obj: Any, om: Any, bars_3d: list[BarGeom], all_nodes: list[tuple[int, float, float, float]]
) -> dict[str, Any]:
    verts = panel_contour_vertices(obj, om)
    lbl_name, direction, method = cladding_direction(obj, om)
    matched_nodes: list[int | None] = []
    for vx, vy, vz in verts:
        nid = next((n for n, nx, ny, nz in all_nodes if abs(nx - vx) <= 1e-3 and abs(ny - vy) <= 1e-3 and abs(nz - vz) <= 1e-3), None)
        matched_nodes.append(nid)
    item: dict[str, Any] = {
        "number": int(obj.Number),
        "label": lbl_name,
        "direction": direction,
        "distribution_method": method,
        "area_m2": num(contour_area_m2(verts), 4),
        "vertices": [[num(c) for c in v] for v in verts],
        "nodes": matched_nodes,
        "supporting_bars": detect_supporting_bars(verts, bars_3d),
    }
    if str(obj.Name):
        item["name"] = str(obj.Name)
    return item


def _work_list_claddings(s: Session, selection: Selection, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    all_objs = _all_objects_map(s)
    if selection:
        wanted = {n for a, b, step in parse_selection(selection) for n in range(a, b + 1, step)}
        objs = [all_objs[n] for n in sorted(wanted) if n in all_objs and _is_cladding_obj(all_objs[n], om)]
    else:
        objs = [all_objs[n] for n in sorted(all_objs) if _is_cladding_obj(all_objs[n], om)]
    bars_3d = model_bars_3d(s)
    all_nodes = _model_nodes_coords(s)
    items = [_describe_cladding(objs[i - 1], om, bars_3d, all_nodes) for i in window(len(objs), offset, limit)]
    return page(len(objs), offset, limit, items)


async def robot_list_claddings(
    selection: Selection = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista los revestimientos/bardages (claddings) con su contorno, área, sentido de reparto y barras de apoyo.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, name?, label,
    direction (one_way_x | one_way_y | two_way), distribution_method, area_m2, vertices, nodes,
    supporting_bars}]}. Útil cuando el modelo reparte cargas mediante bardages sin malla de EF.
    """
    return await on_robot(lambda s: _work_list_claddings(s, selection, limit, offset))


def _ensure_cladding_label(
    s: Session, name: str, direction: str, method: str, *, dry_run: bool
) -> tuple[bool, Callable[[], None]]:
    om = s.om
    lt = om.IRobotLabelType
    exists = bool(s.structure.Labels.Exist(lt.I_LT_CLADDING, name))
    if exists:
        return False, (lambda: None)

    def create() -> None:
        lbl = s.structure.Labels.Create(lt.I_LT_CLADDING, name)
        data = om.IRobotCladdingData(lbl.Data)
        ct_name = _CLAD_TYPES[direction]
        cm_name = _CLAD_METHODS[method]
        unverified(f"IRobotCladdingType.{ct_name}", lambda: setattr(data, "Type", getattr(om.IRobotCladdingType, ct_name)), _CLADDING_HINT)  # API: unverified
        unverified(f"IRobotCladdingMethod.{cm_name}", lambda: setattr(data, "Method", getattr(om.IRobotCladdingMethod, cm_name)), _CLADDING_HINT)  # API: unverified
        s.structure.Labels.Store(lbl)

    return (not dry_run or not exists), create


def _work_create_cladding(
    s: Session,
    points: list[Point3D] | None,
    nodes: list[int] | None,
    direction: str,
    method: str,
    label_name: str | None,
    number: int | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, srv = s.om, s.structure.Objects
    if (points is None) == (nodes is None):
        raise ToolError("Indica 'points' o 'nodes' (exactamente uno de los dos).")
    if nodes is not None:
        if len(nodes) < 3:
            raise ToolError("Se necesitan al menos 3 nudos para crear un revestimiento.")
        missing = [n for n in nodes if not s.structure.Nodes.Exist(n)]
        if missing:
            raise ToolError(f"No existen los nudos {missing}.")
        pts = [(float(nd.X), float(nd.Y), float(nd.Z)) for n in nodes for nd in (om.IRobotNode(s.structure.Nodes.Get(n)),)]
    else:
        assert points is not None
        if len(points) < 3:
            raise ToolError("Se necesitan al menos 3 vértices para crear un revestimiento.")
        pts = [(p.x, p.y, p.z) for p in points]
    if len({tuple(round(c, 6) for c in v) for v in pts}) != len(pts):
        raise ToolError("Hay vértices repetidos en el contorno del revestimiento.")
    origin, normal, lx, ly = cladding_basis(pts)
    _, max_off = project_2d(pts, origin, normal, lx, ly)
    if max_off > 1e-3:
        raise ToolError(f"Los vértices del revestimiento no son coplanares (desviación {max_off * 1e3:.2f} mm).")
    area = contour_area_m2(pts)
    if area < 1e-6:
        raise ToolError("El contorno del revestimiento tiene área nula.")
    if number is not None and srv.Exist(number):
        raise ToolError(f"Ya existe el objeto {number}. Usa otro número u omítelo.")
    chosen = number or _free_numbers(srv, set())()
    chosen_label = label_name or f"MCP_{direction.upper()}_{method[:4].upper()}"
    need_label, create_label = _ensure_cladding_label(s, chosen_label, direction, method, dry_run=dry_run)
    bars_3d = model_bars_3d(s)
    created_objs: list[int] = []
    created_labels: list[str] = []
    plan = {
        "cladding_number": chosen,
        "label": chosen_label,
        "direction": direction,
        "distribution_method": method,
        "area_m2": num(area, 4),
        "vertices": [[num(c) for c in p] for p in pts],
        "supporting_bars": detect_supporting_bars(pts, bars_3d),
    }

    def apply() -> dict[str, Any]:
        if need_label and not s.structure.Labels.Exist(om.IRobotLabelType.I_LT_CLADDING, chosen_label):
            create_label()
            created_labels.append(chosen_label)
        arr = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
        arr.SetSize(len(pts))
        for idx, (px, py, pz) in enumerate(pts, start=1):
            arr.Set(idx, px, py, pz)
        srv.CreateContour(chosen, arr)
        if not srv.Exist(chosen):
            raise ToolError(f"Robot no creó el contorno de revestimiento {chosen}.")
        created_objs.append(chosen)
        obj = om.IRobotObjObject(srv.Get(chosen))
        unverified("IRobotObjObject.Main.Attribs.Meshed", lambda: setattr(obj.Main.Attribs, "Meshed", 0), _CLADDING_HINT)  # API: unverified
        obj.SetLabel(om.IRobotLabelType.I_LT_CLADDING, chosen_label)
        obj.Initialize()
        obj.Update()
        if not obj.HasLabel(om.IRobotLabelType.I_LT_CLADDING):
            raise ToolError(f"El objeto {chosen} no conservó la etiqueta de revestimiento '{chosen_label}'.")
        return {"cladding_after": _describe_cladding(obj, om, bars_3d, _model_nodes_coords(s))}

    def rollback() -> list[Any]:
        out: list[Any] = list(_delete_created(s, om.IRobotObjectType.I_OT_PANEL, created_objs))
        for lname in created_labels:
            s.structure.Labels.Delete(om.IRobotLabelType.I_LT_CLADDING, lname)  # API: unverified
            out.append(lname)
        return out

    return _execute(
        s,
        tool="robot_create_cladding",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        affects_results=True,
        rollback=rollback,
    )


async def robot_create_cladding(
    points: Annotated[list[Point3D] | None, Field(min_length=3, max_length=50, description="Vértices 3D del contorno en orden (m), sin repetir el primero.")] = None,
    nodes: Annotated[list[int] | None, Field(min_length=3, max_length=50, description="Alternativa a points: números de nudos existentes en orden.")] = None,
    direction: Annotated[Literal["one_way_x", "one_way_y", "two_way"], Field(description="Sentido de reparto: one_way_x, one_way_y o two_way.")] = "two_way",
    method: Annotated[Literal["trapezoidal", "grillage", "slab"], Field(description="Método de reparto de Robot (IRobotCladdingMethod).")] = "trapezoidal",
    label_name: Annotated[str | None, Field(min_length=1, max_length=60, description="Nombre de etiqueta I_LT_CLADDING. Omitir = automática.")] = None,
    number: Annotated[int | None, Field(ge=1, description="Número de objeto. Omitir = siguiente libre.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea un revestimiento/bardage (cladding) no mallado con sentido de reparto a barras (sin añadir elementos finitos)."""
    return await on_robot(
        lambda s: _work_create_cladding(s, points, nodes, direction, method, label_name, number, dry_run, discard_results)
    )


def register_read(mcp: MCPServer) -> None:
    """Registra herramientas de solo lectura para revestimientos/bardages."""
    mcp.tool(name="robot_list_claddings", title="Listar revestimientos (claddings)", annotations=READ_ONLY)(robot_list_claddings)


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de escritura para revestimientos/bardages."""
    mcp.tool(name="robot_create_cladding", title="Crear revestimiento (cladding)", annotations=WRITE)(robot_create_cladding)
