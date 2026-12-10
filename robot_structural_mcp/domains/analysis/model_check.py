"""Verificación previa del modelo y diagnóstico de errores geométricos, apoyos, cargas y masas (6.5)."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver import MCPServer

from ...core.api import as_iface, unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name
from ...core.labels import generated_records
from ...core.schema import READ_ONLY
from ...core.session import Session
from ..geometry._poly import panel_contour_vertices, plane_basis, polys_overlap, project_2d
from ..loads._tributary import BarGeom, detect_supporting_bars
from ..loads.cladding import _all_objects_map, _is_cladding_obj
from ..loads.masses import read_mass_case_summary

_LINK_HINT = "Consulta uniones rígidas o compatibilidades manualmente en Robot."


def _linked_node_ids(s: Session) -> set[int]:
    """Nudos conectados mediante uniones rígidas o compatibilidades."""
    linked: set[int] = set()
    nodes_srv = s.structure.Nodes
    for srv_attr, a_attr, b_attr, single_b in (
        ("RigidLinks", "Master", "Slaves", False),
        ("CompatibleNodes", "Main", "Compatible", True),
    ):
        try:
            srv = unverified(f"IRobotNodeServer.{srv_attr}", lambda attr=srv_attr: getattr(nodes_srv, attr), _LINK_HINT)
            for i in range(1, int(srv.Count) + 1):
                item = srv.Get(i)
                linked.add(int(getattr(item, a_attr)))
                other = getattr(item, b_attr)
                if single_b:
                    linked.add(int(other))
                else:
                    for j in range(1, int(other.Count) + 1):
                        linked.add(int(other.Get(j)))
        except Exception:
            pass
    return linked


def _has_any_support(s: Session, nodes: dict[int, Any], bars: dict[int, Any], panels: list[Any]) -> bool:
    lt = s.om.IRobotLabelType
    if any(nd.HasLabel(lt.I_LT_SUPPORT) for nd in nodes.values()):
        return True
    if any(b.HasLabel(lt.I_LT_BAR_ELASTIC_GROUND) for b in bars.values()):
        return True
    for panel in panels:
        if panel.HasLabel(lt.I_LT_PANEL_THICKNESS):
            try:
                tdata = s.om.IRobotThicknessData(panel.GetLabel(lt.I_LT_PANEL_THICKNESS).Data)
                if float(unverified("IRobotThicknessData.ElasticFoundation", lambda td=tdata: td.ElasticFoundation, _LINK_HINT)) > 0:
                    return True
            except Exception:
                pass
        try:
            edges = unverified("IRobotObjPartMain.Edges", lambda p=panel: p.Main.Edges, _LINK_HINT)
            for e_idx in range(1, int(edges.Count) + 1):
                if edges.Get(e_idx).HasLabel(lt.I_LT_EDGE_SUPPORT):
                    return True
        except Exception:
            pass
    return False


def _probe_robot_check(s: Session) -> dict[str, Any]:
    ce = getattr(s.project, "CalcEngine", None)
    gen = getattr(s.structure, "IsCalcModelGenerated", None)
    chk_fn = getattr(ce, "CheckModel", None) or getattr(ce, "Check", None)
    if chk_fn is not None:
        try:
            return {"api_available": True, "result": str(chk_fn()), "calc_model_generated": bool(gen) if gen is not None else None}
        except Exception as exc:
            return {"api_available": True, "error": str(exc), "calc_model_generated": bool(gen) if gen is not None else None}
    return {"api_available": False, "calc_model_generated": bool(gen) if gen is not None else None}


def _check_geometry_and_bars(
    s: Session,
    nodes: dict[int, Any],
    bars: dict[int, Any],
    surfaces: list[Any],
    errors: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> tuple[list[BarGeom], list[tuple[int, list[tuple[float, float, float]]]]]:
    om = s.om
    lt = om.IRobotLabelType
    used_nodes = _linked_node_ids(s)
    no_sec, no_mat, zero_len, dup_bars = [], [], [], []
    seen_pairs: dict[tuple[int, int], int] = {}
    bars_3d: list[BarGeom] = []

    for bnum, bar in sorted(bars.items()):
        n1, n2 = int(bar.StartNode), int(bar.EndNode)
        used_nodes.update((n1, n2))
        if not bar.HasLabel(lt.I_LT_BAR_SECTION):
            no_sec.append(bnum)
        elif not bar.HasLabel(lt.I_LT_BAR_MATERIAL):
            try:
                sdata = om.IRobotBarSectionData(bar.GetLabel(lt.I_LT_BAR_SECTION).Data)
                if not str(getattr(sdata, "MaterialName", "") or "").strip():
                    no_mat.append(bnum)
            except Exception:
                no_mat.append(bnum)
        p1 = (float(nodes[n1].X), float(nodes[n1].Y), float(nodes[n1].Z)) if n1 in nodes else (0.0, 0.0, 0.0)
        p2 = (float(nodes[n2].X), float(nodes[n2].Y), float(nodes[n2].Z)) if n2 in nodes else (0.0, 0.0, 0.0)
        bars_3d.append((bnum, p1, p2))
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
        if float(bar.Length) < 1e-4 or dist < 1e-4 or n1 == n2:
            zero_len.append(bnum)
        key = (min(n1, n2), max(n1, n2))
        if key in seen_pairs:
            dup_bars.append([seen_pairs[key], bnum])
        else:
            seen_pairs[key] = bnum

    surf_verts: list[tuple[int, list[tuple[float, float, float]]]] = []
    node_coords = {nid: (float(nd.X), float(nd.Y), float(nd.Z)) for nid, nd in nodes.items()}
    for obj in surfaces:
        verts = panel_contour_vertices(obj, om)
        surf_verts.append((int(obj.Number), verts))
        for vx, vy, vz in verts:
            for nid, (nx, ny, nz) in node_coords.items():
                if abs(nx - vx) <= 1e-3 and abs(ny - vy) <= 1e-3 and abs(nz - vz) <= 1e-3:
                    used_nodes.add(nid)

    free_nodes = sorted(nid for nid in nodes if nid not in used_nodes)
    # Nodos coincidentes mediante rejilla espacial de 1 mm
    cell_map: dict[tuple[int, int, int], int] = {}
    coincident: list[list[int]] = []
    for nid, (nx, ny, nz) in sorted(node_coords.items()):
        ck = (round(nx / 1e-3), round(ny / 1e-3), round(nz / 1e-3))
        if ck in cell_map:
            coincident.append([cell_map[ck], nid])
        else:
            cell_map[ck] = nid

    if free_nodes:
        errors.append({"check": "free_nodes", "message": f"Nudos sueltos sin barras ni paneles: {free_nodes}", "objects": free_nodes})
    if no_sec:
        errors.append({"check": "bars_without_section", "message": f"Barras sin sección asignada: {no_sec}", "objects": no_sec})
    if no_mat:
        warnings.append({"check": "bars_without_material", "message": f"Barras sin material asignado: {no_mat}", "objects": no_mat})
    if zero_len:
        errors.append({"check": "zero_length_bars", "message": f"Barras de longitud nula: {zero_len}", "objects": zero_len})
    if dup_bars:
        errors.append({"check": "duplicated_bars", "message": f"Pares de barras duplicadas: {dup_bars}", "objects": dup_bars})
    if coincident:
        warnings.append({"check": "coincident_nodes", "message": f"Nudos coincidentes (<1 mm): {coincident}", "objects": coincident})
    return bars_3d, surf_verts


def _work_check_model(s: Session) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType
    ncol = s.structure.Nodes.GetMany(s.select(om.IRobotObjectType.I_OT_NODE, None))
    nodes = {int(n.Number): n for i in range(1, int(ncol.Count) + 1) for n in (om.IRobotNode(ncol.Get(i)),)}
    bcol = s.structure.Bars.GetMany(s.select(om.IRobotObjectType.I_OT_BAR, None))
    bars = {int(b.Number): b for i in range(1, int(bcol.Count) + 1) for b in (om.IRobotBar(bcol.Get(i)),)}
    all_objs = _all_objects_map(s)
    meshed_panels = [o for o in all_objs.values() if int(o.Main.Attribs.Meshed)]
    claddings = {int(o.Number): o for o in all_objs.values() if _is_cladding_obj(o, om)}

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    bars_3d, surf_verts = _check_geometry_and_bars(s, nodes, bars, list(all_objs.values()), errors, warnings)
    verts_by_id = dict(surf_verts)

    no_thick = sorted(int(p.Number) for p in meshed_panels if not p.HasLabel(lt.I_LT_PANEL_THICKNESS))
    if no_thick:
        errors.append({"check": "panels_without_thickness", "message": f"Paneles mallados sin espesor: {no_thick}", "objects": no_thick})

    # Solapes entre paneles mallados coplanares
    overlaps: list[list[int]] = []
    meshed_ids = sorted(int(p.Number) for p in meshed_panels)
    for i, p1 in enumerate(meshed_ids):
        v1 = verts_by_id.get(p1, [])
        if len(v1) < 3:
            continue
        org, nrm, u, v = plane_basis(v1)
        poly1, _ = project_2d(v1, org, nrm, u, v)
        for p2 in meshed_ids[i + 1 :]:
            v2 = verts_by_id.get(p2, [])
            if len(v2) < 3:
                continue
            poly2, off = project_2d(v2, org, nrm, u, v)
            if off <= 1e-3 and polys_overlap(poly1, poly2):
                overlaps.append([p1, p2])
    if overlaps:
        warnings.append({"check": "overlapping_panels", "message": f"Paneles mallados solapados: {overlaps}", "objects": overlaps})

    if (nodes or bars or meshed_panels) and not _has_any_support(s, nodes, bars, meshed_panels):
        errors.append({"check": "no_supports", "message": "El modelo no tiene ningún apoyo nodal, lineal ni losa elástica.", "objects": []})

    # Casos, modales sin masas y claddings cargados sin barras de apoyo
    empty_cases, modal_cases, loaded_claddings = [], [], set()
    col_c = s.structure.Cases.GetAll()
    for i in range(1, int(col_c.Count) + 1):
        rc = as_iface(col_c.Get(i), "IRobotCase", om)
        cnum = int(rc.Number)
        if enum_name(rc.Type) != "SIMPLE":
            continue
        an = enum_name(rc.AnalizeType)
        if an == "DYNAMIC_MODAL":
            modal_cases.append(cnum)
            continue
        if an in ("STATIC_LINEAR", "STATIC_NONLINEAR"):
            recs = as_iface(rc, "IRobotSimpleCase", om).Records
            gen = generated_records(om, recs)
            if int(recs.Count) - len(gen) == 0:
                empty_cases.append(cnum)
            for idx in range(1, int(recs.Count) + 1):
                if idx in gen:
                    continue
                rec = as_iface(recs.Get(idx), "IRobotLoadRecord", om)
                try:
                    for j in range(1, int(rec.Objects.Count) + 1):
                        oid = int(rec.Objects.Get(j))
                        if oid in claddings:
                            loaded_claddings.add(oid)
                except Exception:
                    pass
    if empty_cases:
        warnings.append({"check": "empty_cases", "message": f"Casos estáticos sin cargas: {empty_cases}", "objects": empty_cases})
    mass_info = read_mass_case_summary(s)
    if modal_cases and not (mass_info.get("conversions") or mass_info.get("direct_masses")):
        errors.append({"check": "modal_without_masses", "message": f"Casos modales {modal_cases} sin masas convertidas ni directas.", "objects": modal_cases})
    unsupported_clads = sorted(cid for cid in loaded_claddings if not detect_supporting_bars(verts_by_id.get(cid, []), bars_3d))
    if unsupported_clads:
        errors.append(
            {"check": "claddings_without_supporting_bars", "message": f"Revestimientos cargados sin barras de apoyo coplanares: {unsupported_clads}", "objects": unsupported_clads}
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "nodes": len(nodes),
            "bars": len(bars),
            "panels": len(meshed_panels),
            "claddings": len(claddings),
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "robot_verification": _probe_robot_check(s),
    }


async def robot_check_model() -> dict[str, Any]:
    """Verifica el modelo antes de calcular: nudos sueltos, secciones/materiales, duplicados, apoyos, masas y cargas."""
    return await on_robot(_work_check_model)


def register_read(mcp: MCPServer) -> None:
    """Registra la herramienta de verificación de modelo."""
    mcp.tool(name="robot_check_model", title="Verificar coherencia del modelo", annotations=READ_ONLY)(robot_check_model)
