"""Apoyos lineales (bordes de panel y barras sobre terreno elástico) y terreno elástico superficial (Winkler)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import M_TO_CM, N_TO_KN, num
from ...core.geometry import GEO_TOL
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from ..geometry._poly import panel_contour_vertices
from ..geometry.edit_ops import Point3D
from .write import _snapshot_node_support, _write_node_support_data

UpliftMode = Literal["none", "plus", "minus"]
_LINE_HINT = "Configura apoyos lineales o terreno elástico manualmente en Robot (Apoyos / Espesores)."


def _panel_edges_summary(s: Session, panel_num: int) -> tuple[Any, Any, list[dict[str, Any]]]:
    om = s.om
    if not s.structure.Objects.Exist(panel_num):
        raise ToolError(f"No existe el panel {panel_num}.")
    panel = om.IRobotObjObject(s.structure.Objects.Get(panel_num))
    edges = unverified("IRobotObjPartMain.Edges", lambda: panel.Main.Edges, _LINE_HINT)  # API: unverified
    verts = panel_contour_vertices(panel, om)
    lt_edge = om.IRobotLabelType.I_LT_EDGE_SUPPORT
    cnt = int(edges.Count)
    out: list[dict[str, Any]] = []
    for idx in range(1, cnt + 1):
        edge = om.IRobotObjEdge(edges.Get(idx))
        p1 = verts[idx - 1] if idx - 1 < len(verts) else (0.0, 0.0, 0.0)
        p2 = verts[idx % len(verts)] if verts else (0.0, 0.0, 0.0)
        cur = str(edge.GetLabelName(lt_edge)) if edge.HasLabel(lt_edge) else None
        out.append({"edge_index": idx, "p1": [num(c) for c in p1], "p2": [num(c) for c in p2], "length_m": num(math.dist(p1, p2), 3), "current_support": cur})
    return panel, edges, out


def _match_edge_index(
    s: Session,
    edges_info: list[dict[str, Any]],
    edge_index: int | None,
    edge_nodes: list[int] | None,
    edge_points: list[Point3D] | None,
) -> int:
    selectors = sum(x is not None for x in (edge_index, edge_nodes, edge_points))
    if selectors > 1:
        raise ToolError("Indica solo uno de: edge_index, edge_nodes o edge_points.")
    if edge_index is not None:
        if edge_index < 1 or edge_index > len(edges_info):
            raise ToolError(f"edge_index={edge_index} fuera de rango (1..{len(edges_info)}).")
        return edge_index
    if edge_nodes is not None:
        if len(edge_nodes) != 2:
            raise ToolError("edge_nodes debe contener exactamente 2 números de nudo.")
        na, nb = edge_nodes
        for n in (na, nb):
            if not s.structure.Nodes.Exist(n):
                raise ToolError(f"No existe el nudo {n}.")
        pa_node = s.om.IRobotNode(s.structure.Nodes.Get(na))
        pb_node = s.om.IRobotNode(s.structure.Nodes.Get(nb))
        pa = (float(pa_node.X), float(pa_node.Y), float(pa_node.Z))
        pb = (float(pb_node.X), float(pb_node.Y), float(pb_node.Z))
    else:
        assert edge_points is not None
        if len(edge_points) != 2:
            raise ToolError("edge_points debe contener exactamente 2 coordenadas.")
        pa = (edge_points[0].x, edge_points[0].y, edge_points[0].z)
        pb = (edge_points[1].x, edge_points[1].y, edge_points[1].z)
    for item in edges_info:
        e1, e2 = tuple(item["p1"]), tuple(item["p2"])
        if (math.dist(pa, e1) < GEO_TOL and math.dist(pb, e2) < GEO_TOL) or (math.dist(pa, e2) < GEO_TOL and math.dist(pb, e1) < GEO_TOL):
            return int(item["edge_index"])
    raise ToolError("Ningún borde del panel coincide con los dos puntos/nudos indicados.")


def _work_assign_line_support(
    s: Session,
    support: str | None,
    panel_number: int | None,
    edge_index: int | None,
    edge_nodes: list[int] | None,
    edge_points: list[Point3D] | None,
    bars_selection: str | None,
    bar_ky_kn_m2: float | None,
    bar_kz_kn_m2: float | None,
    bar_hx_knm_rad_m: float | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    if panel_number is None and bars_selection is None:
        raise ToolError("Indica panel_number (borde de panel) o bars_selection (barra sobre terreno elástico).")
    om, labels = s.om, s.structure.Labels
    lt_sup, lt_edge = om.IRobotLabelType.I_LT_SUPPORT, om.IRobotLabelType.I_LT_EDGE_SUPPORT
    lt_bg = om.IRobotLabelType.I_LT_BAR_ELASTIC_GROUND

    # Si piden solo listar los bordes del panel en dry_run
    if panel_number is not None and edge_index is None and edge_nodes is None and edge_points is None:
        _, _, edges_info = _panel_edges_summary(s, panel_number)
        if not dry_run:
            raise ToolError("Elige un borde indicando edge_index, edge_nodes o edge_points.")
        return {"dry_run": True, "applied": False, "panel_number": panel_number, "panel_edges": edges_info}

    target_edge_idx: int | None = None
    prev_edge_sup: str | None = None
    needs_clone_to_edge = False
    edges_info: list[dict[str, Any]] = []
    if panel_number is not None:
        if not support:
            raise ToolError("Indica 'support' (nombre del apoyo nodal o de borde) para asignar al borde.")
        if not (labels.Exist(lt_edge, support) or labels.Exist(lt_sup, support)):
            raise ToolError(f"No existe el apoyo '{support}' en Robot. Defínelo primero con robot_define_support.")
        needs_clone_to_edge = not bool(labels.Exist(lt_edge, support))
        _, _, edges_info = _panel_edges_summary(s, panel_number)
        target_edge_idx = _match_edge_index(s, edges_info, edge_index, edge_nodes, edge_points)
        prev_edge_sup = edges_info[target_edge_idx - 1]["current_support"]

    bar_nums: list[int] = []
    bar_label_name = support
    create_bar_ground = False
    if bars_selection is not None:
        chosen_b, bcount, _ = _resolve(s, om.IRobotObjectType.I_OT_BAR, bars_selection, "barras")
        bar_nums = [int(chosen_b.Get(i)) for i in range(1, bcount + 1)]
        if any(x is not None for x in (bar_ky_kn_m2, bar_kz_kn_m2, bar_hx_knm_rad_m)):
            bar_label_name = support or f"BG_{int(bar_kz_kn_m2 or 0)}_{int(bar_ky_kn_m2 or 0)}"
            create_bar_ground = True
        else:
            if not bar_label_name or not labels.Exist(lt_bg, bar_label_name):
                raise ToolError("Para barras indica bar_kz_kn_m2 / bar_ky_kn_m2 o una etiqueta existente de terreno elástico de barra.")

    plan: dict[str, Any] = {"support": support or bar_label_name}
    if target_edge_idx is not None:
        plan["panel_edge"] = {"panel": panel_number, "edge_index": target_edge_idx, "previous": prev_edge_sup, "clones_from_node_support": needs_clone_to_edge}
    if bar_nums:
        plan["bars_elastic_ground"] = {"bars": bar_nums, "label": bar_label_name, "ky_kn_m2": bar_ky_kn_m2, "kz_kn_m2": bar_kz_kn_m2, "hx_knm_rad_m": bar_hx_knm_rad_m}

    created_labels: list[tuple[Any, str]] = []
    prev_bars: dict[int, str | None] = {}

    def apply() -> dict[str, Any]:
        if target_edge_idx is not None and support is not None and panel_number is not None:
            if needs_clone_to_edge and not labels.Exist(lt_edge, support):
                src_snap = _snapshot_node_support(om, om.IRobotNodeSupportData(labels.Get(lt_sup, support).Data))
                elbl = labels.Create(lt_edge, support)
                old_spr = {d: float(src_snap.get("springs", {}).get(a, 0.0)) for d, (a, _) in (("UX", ("KX", 1)), ("UY", ("KY", 1)), ("UZ", ("KZ", 1)), ("RX", ("HX", 1)), ("RY", ("HY", 1)), ("RZ", ("HZ", 1))) if src_snap.get("springs", {}).get(a, 0.0)}
                _write_node_support_data(om, om.IRobotNodeSupportData(elbl.Data), src_snap["fixed"], old_spr, {}, src_snap.get("one_way", {}))
                labels.Store(elbl)
                created_labels.append((lt_edge, support))
            panel = om.IRobotObjObject(s.structure.Objects.Get(panel_number))
            edge = om.IRobotObjEdge(panel.Main.Edges.Get(target_edge_idx))
            edge.SetLabel(lt_edge, support)
            panel.Update()
            if not edge.HasLabel(lt_edge) or str(edge.GetLabelName(lt_edge)) != support:
                raise ToolError(f"El borde {target_edge_idx} del panel {panel_number} no conservó el apoyo '{support}'.")
        if bar_nums and bar_label_name is not None:
            if create_bar_ground:
                existed_bg = bool(labels.Exist(lt_bg, bar_label_name))
                blbl = labels.Get(lt_bg, bar_label_name) if existed_bg else labels.Create(lt_bg, bar_label_name)
                bgd = om.IRobotBarElasticGroundData(blbl.Data)
                if bar_ky_kn_m2 is not None:
                    bgd.KY = float(bar_ky_kn_m2) / N_TO_KN
                if bar_kz_kn_m2 is not None:
                    bgd.KZ = float(bar_kz_kn_m2) / N_TO_KN
                if bar_hx_knm_rad_m is not None:
                    bgd.HX = float(bar_hx_knm_rad_m) / N_TO_KN
                labels.Store(blbl)
                if not existed_bg:
                    created_labels.append((lt_bg, bar_label_name))
            for bn in bar_nums:
                bar = om.IRobotBar(s.structure.Bars.Get(bn))
                prev_bars[bn] = str(bar.GetLabelName(lt_bg)) if bar.HasLabel(lt_bg) else None
                bar.SetLabel(lt_bg, bar_label_name)
        return {"assigned_edge": target_edge_idx, "assigned_bars": len(bar_nums)}

    def rollback() -> list[Any]:
        reverted: list[Any] = []
        if target_edge_idx is not None and panel_number is not None and s.structure.Objects.Exist(panel_number):
            pobj = om.IRobotObjObject(s.structure.Objects.Get(panel_number))
            edge = om.IRobotObjEdge(pobj.Main.Edges.Get(target_edge_idx))
            edge.SetLabel(lt_edge, prev_edge_sup) if prev_edge_sup else edge.RemoveLabel(lt_edge)
            reverted.append(f"edge:{panel_number}:{target_edge_idx}")
        for bn, old_bg in reversed(list(prev_bars.items())):
            b = om.IRobotBar(s.structure.Bars.Get(bn))
            b.SetLabel(lt_bg, old_bg) if old_bg else b.RemoveLabel(lt_bg)
            reverted.append(f"bar:{bn}")
        for ltype, lname in reversed(created_labels):
            if labels.Exist(ltype, lname):
                labels.Delete(ltype, lname)  # API: unverified
                reverted.append(f"label:{lname}")
        return reverted

    return _execute(s, tool="robot_assign_line_support", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


async def robot_assign_line_support(
    support: Annotated[str | None, Field(description="Nombre del apoyo a asignar (existente o creado con robot_define_support).")] = None,
    panel_number: Annotated[int | None, Field(ge=1, description="Número de panel cuyo borde se apoya.")] = None,
    edge_index: Annotated[int | None, Field(ge=1, description="Índice 1-based del borde; omitir en dry_run=true para listar todos los bordes.")] = None,
    edge_nodes: Annotated[list[int] | None, Field(description="Alternativa: dos números de nudo del borde [n1, n2].")] = None,
    edge_points: Annotated[list[Point3D] | None, Field(description="Alternativa: dos coordenadas extremas del borde [{x,y,z}, ...].")] = None,
    bars_selection: Annotated[str | None, Field(description="Alternativa/adicional: barras sobre lecho elástico (I_LT_BAR_ELASTIC_GROUND).")] = None,
    bar_ky_kn_m2: Annotated[float | None, Field(gt=0, description="Rigidez lateral Y para barras en kN/m² (kN/m por m).")] = None,
    bar_kz_kn_m2: Annotated[float | None, Field(gt=0, description="Rigidez vertical Z para barras en kN/m² (kN/m por m).")] = None,
    bar_hx_knm_rad_m: Annotated[float | None, Field(gt=0, description="Rigidez torsional X para barras en kN·m/rad/m.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna apoyos lineales a bordes de panel (I_LT_EDGE_SUPPORT) o terreno elástico a barras (I_LT_BAR_ELASTIC_GROUND)."""
    return await on_robot(
        lambda s: _work_assign_line_support(
            s, support, panel_number, edge_index, edge_nodes, edge_points, bars_selection, bar_ky_kn_m2, bar_kz_kn_m2, bar_hx_knm_rad_m, dry_run, discard_results
        )
    )


def _work_define_elastic_ground(
    s: Session,
    name: str,
    kz_kn_m3: float,
    thickness_cm: float | None,
    base_thickness: str | None,
    material: str | None,
    uplift: UpliftMode,
    kx_kn_m3: float | None,
    ky_kn_m3: float | None,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    if kx_kn_m3 is not None or ky_kn_m3 is not None:
        raise ToolError(
            "IRobotThicknessData solo expone ElasticFoundation vertical (Kz en kN/m³), no Kx/Ky horizontales por panel. "
            "Para restringir desplazamiento horizontal en una losa de cimentación añade resortes KX/KY en nudos o bordes."
        )
    om, labels = s.om, s.structure.Labels
    lt_thk, lt_mat = om.IRobotLabelType.I_LT_PANEL_THICKNESS, om.IRobotLabelType.I_LT_MATERIAL
    exists = bool(labels.Exist(lt_thk, name))
    affected = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_PANEL, lt_thk, name).Count if exists else 0
    if exists and not overwrite:
        raise ToolError(f"Ya existe el espesor/terreno elástico '{name}' ({affected} paneles). Usa otro nombre u overwrite=true.")
    if base_thickness and not labels.Exist(lt_thk, base_thickness):
        raise ToolError(f"No existe el espesor base '{base_thickness}'.")
    if thickness_cm is None and base_thickness is None and not exists:
        raise ToolError("Indica thickness_cm o base_thickness para definir el espesor de la losa sobre terreno elástico.")
    if material and not (labels.Exist(lt_mat, material) or labels.IsAvailable(lt_mat, material)):
        raise ToolError(f"No existe el material '{material}'.")

    plan = {
        "action": "redefine" if exists else "create",
        "elastic_ground": {"name": name, "kz_kn_m3": kz_kn_m3, "thickness_cm": thickness_cm, "base_thickness": base_thickness, "material": material, "uplift": uplift},
        "panels_affected": affected,
    }
    prev_ef = 0.0

    def apply() -> dict[str, Any]:
        nonlocal prev_ef
        lbl = labels.Get(lt_thk, name) if exists else labels.Create(lt_thk, name)
        td = om.IRobotThicknessData(lbl.Data)
        if exists:
            prev_ef = float(getattr(td, "ElasticFoundation", 0.0) or 0.0)
        if base_thickness:
            src_td = om.IRobotThicknessData(labels.Get(lt_thk, base_thickness).Data)
            td.ThicknessType = src_td.ThicknessType
            td.MaterialName = material or str(src_td.MaterialName)
            om.IRobotThicknessHomoData(td.Data).ThickConst = om.IRobotThicknessHomoData(src_td.Data).ThickConst
        elif thickness_cm is not None:
            td.ThicknessType = om.IRobotThicknessType.I_TT_HOMOGENEOUS
            om.IRobotThicknessHomoData(td.Data).ThickConst = thickness_cm / M_TO_CM
            if material:
                td.MaterialName = material
        elif material:
            td.MaterialName = material
        unverified("IRobotThicknessData.ElasticFoundation", lambda: setattr(td, "ElasticFoundation", kz_kn_m3 / N_TO_KN), _LINE_HINT)  # API: unverified
        if uplift != "none":
            tut = getattr(om, "IRobotThicknessUpliftType", None)
            u_mem = "I_TUT_PLUS" if uplift == "plus" else "I_TUT_MINUS"
            u_val = unverified(f"IRobotThicknessUpliftType.{u_mem}", lambda: getattr(tut, u_mem), _LINE_HINT)  # API: unverified
            unverified("IRobotThicknessData.Uplift", lambda: setattr(td, "Uplift", u_val), _LINE_HINT)  # API: unverified
        labels.Store(lbl)
        stored_td = om.IRobotThicknessData(labels.Get(lt_thk, name).Data)
        stored_kz = num(float(stored_td.ElasticFoundation) * N_TO_KN, 2)
        if abs(stored_kz - kz_kn_m3) > max(1.0, 0.01 * kz_kn_m3):
            raise ToolError(f"Robot guardó ElasticFoundation={stored_kz} kN/m³ en vez de {kz_kn_m3}.")
        return {"elastic_ground_after": {"name": name, "kz_kn_m3": stored_kz, "thickness_cm": num(om.IRobotThicknessHomoData(stored_td.Data).ThickConst * M_TO_CM, 2)}}

    def rollback() -> list[str]:
        if not exists and labels.Exist(lt_thk, name):
            labels.Delete(lt_thk, name)  # API: unverified
            return [name] if not labels.Exist(lt_thk, name) else []
        if exists and labels.Exist(lt_thk, name):
            lbl = labels.Get(lt_thk, name)
            om.IRobotThicknessData(lbl.Data).ElasticFoundation = prev_ef
            labels.Store(lbl)
            return [f"restored:{name}"]
        return []

    return _execute(
        s, tool="robot_define_elastic_ground", dry_run=dry_run, discard_results=discard_results,
        plan=plan, apply=apply, affects_results=affected > 0, rollback=rollback,
    )


async def robot_define_elastic_ground(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre del espesor con terreno elástico de Winkler.")],
    kz_kn_m3: Annotated[float, Field(gt=0, description="Módulo de balasto vertical Kz en kN/m³ (p. ej. 30000).")],
    thickness_cm: Annotated[float | None, Field(gt=0, le=500, description="Espesor de losa en cm (si se crea nuevo).")] = None,
    base_thickness: Annotated[str | None, Field(description="Alternativa: espesor existente del que copiar canto y material.")] = None,
    material: Annotated[str | None, Field(description="Material existente (robot_list_materials).")] = None,
    uplift: Annotated[UpliftMode, Field(description="Despegue sin tracción en terreno elástico: none | plus | minus.")] = "none",
    kx_kn_m3: Annotated[float | None, Field(gt=0, description="No soportado en espesores de panel Robot (rechazado explícitamente).")] = None,
    ky_kn_m3: Annotated[float | None, Field(gt=0, description="No soportado en espesores de panel Robot (rechazado explícitamente).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite actualizar un espesor existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define un lecho elástico de Winkler (Kz en kN/m³) sobre etiqueta de espesor de panel (IRobotThicknessData.ElasticFoundation)."""
    return await on_robot(
        lambda s: _work_define_elastic_ground(s, name, kz_kn_m3, thickness_cm, base_thickness, material, uplift, kx_kn_m3, ky_kn_m3, overwrite, dry_run, discard_results)
    )


def _work_assign_planar_support(s: Session, selection: str, support: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    ot_panel, lt_thk = om.IRobotObjectType.I_OT_PANEL, om.IRobotLabelType.I_LT_PANEL_THICKNESS
    if not labels.Exist(lt_thk, support):
        raise ToolError(f"No existe el terreno elástico '{support}'. Créalo antes con robot_define_elastic_ground.")
    ef = float(getattr(om.IRobotThicknessData(labels.Get(lt_thk, support).Data), "ElasticFoundation", 0.0) or 0.0)
    if ef <= 0.0:
        raise ToolError(f"El espesor '{support}' tiene ElasticFoundation=0. Usa uno definido con robot_define_elastic_ground.")
    chosen, count, not_found = _resolve(s, ot_panel, selection, "paneles")
    panel_nums = [int(chosen.Get(i)) for i in range(1, count + 1)]
    plan = {"support": support, "kz_kn_m3": num(ef * N_TO_KN, 2), "panels": panel_nums, "not_found": not_found}
    prev_thks: dict[int, str | None] = {}

    def apply() -> dict[str, Any]:
        for pn in panel_nums:
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pn))
            prev_thks[pn] = str(pobj.GetLabelName(lt_thk)) if pobj.HasLabel(lt_thk) else None
            pobj.SetLabel(lt_thk, support)
            pobj.Initialize()
            pobj.Update()
            if not pobj.HasLabel(lt_thk) or str(pobj.GetLabelName(lt_thk)) != support:
                raise ToolError(f"El panel {pn} no conservó '{support}'.")
        return {"assigned_panels": len(panel_nums)}

    def rollback() -> list[str]:
        reverted = []
        for pn, old_t in reversed(list(prev_thks.items())):
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pn))
            pobj.SetLabel(lt_thk, old_t) if old_t else pobj.RemoveLabel(lt_thk)
            pobj.Update()
            reverted.append(f"panel:{pn}")
        return reverted

    return _execute(s, tool="robot_assign_planar_support", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


async def robot_assign_planar_support(
    selection: Annotated[str, Field(description="Paneles de losa/cimentación a apoyar en terreno elástico, p. ej. '100' o '1to4'.")],
    support: Annotated[str, Field(description="Nombre del terreno elástico definido con robot_define_elastic_ground.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna una definición de terreno elástico de Winkler a los paneles indicados (losa de cimentación)."""
    return await on_robot(lambda s: _work_assign_planar_support(s, selection, support, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra apoyos lineales, definición de terreno elástico y asignación planar."""
    mcp.tool(name="robot_assign_line_support", title="Asignar apoyo lineal o lecho en barra", annotations=OVERWRITE)(robot_assign_line_support)
    mcp.tool(name="robot_define_elastic_ground", title="Definir terreno elástico (Winkler)", annotations=OVERWRITE)(robot_define_elastic_ground)
    mcp.tool(name="robot_assign_planar_support", title="Asignar terreno elástico a paneles", annotations=OVERWRITE)(robot_assign_planar_support)
