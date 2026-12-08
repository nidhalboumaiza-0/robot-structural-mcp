"""Herramientas de solo lectura del dominio de apoyos (nodales, lineales y terreno elástico)."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import N_TO_KN, NM_TO_KNM, enum_name, num
from ...core.labels import project_labels as _labels
from ...core.schema import READ_ONLY
from ...core.session import Session, canonical_selection

_DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")
_SPRING_ATTRS = (("KX", N_TO_KN), ("KY", N_TO_KN), ("KZ", N_TO_KN), ("HX", NM_TO_KNM), ("HY", NM_TO_KNM), ("HZ", NM_TO_KNM))
_ONE_DIR_DOFS = (("UX", "I_NSFD_UX"), ("UY", "I_NSFD_UY"), ("UZ", "I_NSFD_UZ"), ("RX", "I_NSFD_RX"), ("RY", "I_NSFD_RY"), ("RZ", "I_NSFD_RZ"))


def read_support_data(om: Any, data: Any) -> dict[str, Any]:
    """Serializa fixidades, resortes, ángulos locales y comportamiento unidireccional de IRobotNodeSupportData."""
    out: dict[str, Any] = {"fixed": {dof: bool(getattr(data, dof)) for dof in _DOFS}}
    springs = {}
    for attr, scale in _SPRING_ATTRS:
        val = getattr(data, attr, 0.0)
        if val and float(val) > 0.0:
            springs[attr] = num(float(val) * scale, 3)
    if springs:
        out["springs"] = springs
    angles = {k: num(math.degrees(float(getattr(data, k.capitalize(), 0.0) or 0.0)), 3) for k in ("alpha", "beta", "gamma")}
    if any(abs(v) > 1e-6 for v in angles.values()):
        out["angles_deg"] = angles
    fd_enum = getattr(om, "IRobotNodeSupportFixingDirection", None)
    get_one = getattr(data, "GetOneDir", None)
    if fd_enum is not None and callable(get_one):
        one_way: dict[str, str] = {}
        for dof, fd_name in _ONE_DIR_DOFS:
            fd = getattr(fd_enum, fd_name, None)
            if fd is None:
                continue
            try:
                sense = enum_name(get_one(fd))
                if sense in ("PLUS", "MINUS"):
                    one_way[dof] = sense.lower()
            except Exception:
                pass
        if one_way:
            out["one_way"] = one_way
    return out


def _collect_edge_supports(s: Session) -> dict[str, list[dict[str, int]]]:
    om = s.om
    lt_edge = getattr(om.IRobotLabelType, "I_LT_EDGE_SUPPORT", None)
    objs = getattr(s.structure, "Objects", None)
    sels = getattr(s.structure, "Selections", None)
    ot_panel = getattr(om.IRobotObjectType, "I_OT_PANEL", None)
    if lt_edge is None or objs is None or sels is None or ot_panel is None or not hasattr(sels, "CreateFull"):
        return {}
    by_label: dict[str, list[dict[str, int]]] = {}
    try:
        full = sels.CreateFull(ot_panel)
        for i in range(1, int(full.Count) + 1):
            pnum = int(full.Get(i))
            panel = om.IRobotObjObject(objs.Get(pnum))
            main = getattr(panel, "Main", None)
            edges = getattr(main, "Edges", None)
            if edges is None:
                continue
            for e_idx in range(1, int(edges.Count) + 1):
                edge = om.IRobotObjEdge(edges.Get(e_idx))
                if edge.HasLabel(lt_edge):
                    lname = str(edge.GetLabelName(lt_edge))
                    by_label.setdefault(lname, []).append({"panel": pnum, "edge": e_idx})
    except Exception:
        return {}
    return by_label


def _collect_elastic_grounds(s: Session) -> list[dict[str, Any]]:
    om = s.om
    lt_thk = getattr(om.IRobotLabelType, "I_LT_PANEL_THICKNESS", None)
    ot_panel = getattr(om.IRobotObjectType, "I_OT_PANEL", None)
    if lt_thk is None or ot_panel is None:
        return []
    grounds: list[dict[str, Any]] = []
    for label in _labels(s, lt_thk, only_used=False):
        try:
            td = om.IRobotThicknessData(label.Data)
            ef = float(getattr(td, "ElasticFoundation", 0.0) or 0.0)
            if ef <= 0.0:
                continue
            sel = s.structure.Selections.CreateByLabel(ot_panel, lt_thk, str(label.Name))
            entry: dict[str, Any] = {
                "thickness": str(label.Name),
                "kz_kn_m3": num(ef * N_TO_KN, 2),
                "panels_count": int(sel.Count),
                "panels": canonical_selection(str(sel.ToText())),
            }
            uplift = getattr(td, "Uplift", None)
            if uplift is not None:
                uname = enum_name(uplift)
                if uname not in ("NONE", ""):
                    entry["uplift"] = uname.lower()
            grounds.append(entry)
        except Exception:
            continue
    return grounds


def _work_list_supports(s: Session, only_used: bool) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType.I_LT_SUPPORT
    edge_map = _collect_edge_supports(s)
    items: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for label in _labels(s, lt, only_used=False):
        name = str(label.Name)
        seen_names.add(name)
        sel = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_NODE, lt, name)
        edges = edge_map.get(name, [])
        if only_used and sel.Count == 0 and not edges:
            continue
        data = om.IRobotNodeSupportData(label.Data)
        entry: dict[str, Any] = {
            "name": name,
            **read_support_data(om, data),
            "nodes_count": int(sel.Count),
            "nodes": canonical_selection(str(sel.ToText())),
        }
        if edges:
            entry["edges"] = edges
        items.append(entry)

    lt_edge = getattr(om.IRobotLabelType, "I_LT_EDGE_SUPPORT", None)
    if lt_edge is not None:
        for label in _labels(s, lt_edge, only_used=False):
            name = str(label.Name)
            if name in seen_names:
                continue
            edges = edge_map.get(name, [])
            if only_used and not edges:
                continue
            data = om.IRobotNodeSupportData(label.Data)
            items.append(
                {
                    "name": name,
                    "label_type": "edge_support",
                    **read_support_data(om, data),
                    "nodes_count": 0,
                    "nodes": "",
                    "edges": edges,
                }
            )
    out: dict[str, Any] = {"total": len(items), "items": items}
    grounds = _collect_elastic_grounds(s)
    if grounds:
        out["elastic_grounds"] = grounds
    return out


async def robot_list_supports(
    only_used: Annotated[bool, Field(description="true = solo los tipos de apoyo asignados a algún nudo o borde.")] = True,
) -> dict[str, Any]:
    """Lista los apoyos nodales/lineales (con resortes, ángulos y unidireccionales) y losas sobre terreno elástico.

    Devuelve {total, items:[{name, fixed:{UX..RZ}, springs?, angles_deg?, one_way?, nodes_count, nodes, edges?}],
    elastic_grounds?:[{thickness, kz_kn_m3, uplift?, panels_count, panels}]}.
    """
    return await on_robot(lambda s: _work_list_supports(s, only_used))


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de apoyos."""
    mcp.tool(name="robot_list_supports", title="Listar apoyos", annotations=READ_ONLY)(robot_list_supports)
