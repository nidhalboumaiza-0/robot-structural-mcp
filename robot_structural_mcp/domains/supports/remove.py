"""Retirada segura de apoyos nodales, lineales de borde, terreno elástico en barras y losas."""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from .read import _collect_edge_supports, _collect_elastic_grounds
from .write import _ALL_SPRINGS, _snapshot_node_support, _write_node_support_data

_REM_HINT = "Retira los apoyos manualmente en Robot."


def _total_supported_nodes(s: Session) -> set[int]:
    om, lt = s.om, s.om.IRobotLabelType.I_LT_SUPPORT
    nodes_col = s.structure.Nodes.GetAll()
    supported: set[int] = set()
    for i in range(1, int(nodes_col.Count) + 1):
        nd = om.IRobotNode(nodes_col.Get(i))
        if nd.HasLabel(lt):
            supported.add(int(nd.Number))
    return supported


def _ground_free_thickness(s: Session, src_name: str) -> str:
    om, labels = s.om, s.structure.Labels
    lt_thk = om.IRobotLabelType.I_LT_PANEL_THICKNESS
    dst_name = f"{src_name}_NO_ELAST"[:40]
    if labels.Exist(lt_thk, dst_name):
        return dst_name
    src_td = om.IRobotThicknessData(labels.Get(lt_thk, src_name).Data)
    lbl = labels.Create(lt_thk, dst_name)
    dst_td = om.IRobotThicknessData(lbl.Data)
    dst_td.ThicknessType = src_td.ThicknessType
    dst_td.MaterialName = str(src_td.MaterialName)
    om.IRobotThicknessHomoData(dst_td.Data).ThickConst = om.IRobotThicknessHomoData(src_td.Data).ThickConst
    unverified("IRobotThicknessData.ElasticFoundation", lambda: setattr(dst_td, "ElasticFoundation", 0.0), _REM_HINT)  # API: unverified
    labels.Store(lbl)
    return dst_name


def _work_remove_support(
    s: Session,
    nodes_selection: str | None,
    panel_number: int | None,
    edge_index: int | None,
    panels_selection: str | None,
    bars_selection: str | None,
    allow_unsupported: bool,
    delete_unused_label: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    if not any((nodes_selection, panel_number, panels_selection, bars_selection)):
        raise ToolError("Indica al menos uno de: nodes_selection, panel_number, panels_selection o bars_selection.")
    om = s.om
    lt_sup = om.IRobotLabelType.I_LT_SUPPORT
    lt_edge = getattr(om.IRobotLabelType, "I_LT_EDGE_SUPPORT", None)
    lt_bar_ground = getattr(om.IRobotLabelType, "I_LT_BAR_ELASTIC_GROUND", None)
    lt_thk = getattr(om.IRobotLabelType, "I_LT_PANEL_THICKNESS", None)

    node_targets: list[tuple[int, str]] = []
    if nodes_selection:
        chosen, count, _ = _resolve(s, om.IRobotObjectType.I_OT_NODE, nodes_selection, "nudos")
        for i in range(1, count + 1):
            nid = int(chosen.Get(i))
            nd = om.IRobotNode(s.structure.Nodes.Get(nid))
            if nd.HasLabel(lt_sup):
                node_targets.append((nid, str(nd.GetLabelName(lt_sup))))

    edge_targets: list[tuple[int, int, str]] = []
    if panel_number is not None:
        if not s.structure.Objects.Exist(panel_number):
            raise ToolError(f"No existe el panel {panel_number}.")
        panel = om.IRobotObjObject(s.structure.Objects.Get(panel_number))
        edges = getattr(panel.Main, "Edges", None)
        if edges is None or lt_edge is None:
            raise ToolError("Esta versión de Robot no expone bordes con apoyo lineal en paneles.")
        indices = [edge_index] if edge_index is not None else list(range(1, int(edges.Count) + 1))
        for ei in indices:
            if ei < 1 or ei > int(edges.Count):
                raise ToolError(f"El borde {ei} no existe en el panel {panel_number} (1..{edges.Count}).")
            edge = om.IRobotObjEdge(edges.Get(ei))
            if edge.HasLabel(lt_edge):
                edge_targets.append((panel_number, ei, str(edge.GetLabelName(lt_edge))))

    panel_targets: list[tuple[int, str]] = []
    if panels_selection and lt_thk is not None:
        chosen_p, pcount, _ = _resolve(s, om.IRobotObjectType.I_OT_PANEL, panels_selection, "paneles")
        for i in range(1, pcount + 1):
            pn = int(chosen_p.Get(i))
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pn))
            if pobj.HasLabel(lt_thk):
                tname = str(pobj.GetLabelName(lt_thk))
                td = om.IRobotThicknessData(s.structure.Labels.Get(lt_thk, tname).Data)
                if float(getattr(td, "ElasticFoundation", 0.0) or 0.0) > 0.0:
                    panel_targets.append((pn, tname))

    bar_targets: list[tuple[int, str]] = []
    if bars_selection and lt_bar_ground is not None:
        chosen_b, bcount, _ = _resolve(s, om.IRobotObjectType.I_OT_BAR, bars_selection, "barras")
        for i in range(1, bcount + 1):
            bn = int(chosen_b.Get(i))
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            if bar.HasLabel(lt_bar_ground):
                bar_targets.append((bn, str(bar.GetLabelName(lt_bar_ground))))

    all_sup_nodes = _total_supported_nodes(s)
    rem_nodes = all_sup_nodes - {nid for nid, _ in node_targets}
    all_edges_count = sum(len(v) for v in _collect_edge_supports(s).values())
    rem_edges = max(0, all_edges_count - len(edge_targets))
    all_ground_panels = sum(g["panels_count"] for g in _collect_elastic_grounds(s))
    rem_grounds = max(0, all_ground_panels - len(panel_targets))
    leaves_unsupported = (len(rem_nodes) == 0 and rem_edges == 0 and rem_grounds == 0)

    plan: dict[str, Any] = {
        "nodes_losing_support": [{"node": n, "support": lbl} for n, lbl in node_targets],
        "edges_losing_support": [{"panel": p, "edge": e, "support": lbl} for p, e, lbl in edge_targets],
        "panels_losing_elastic_ground": [{"panel": p, "thickness": lbl} for p, lbl in panel_targets],
        "bars_losing_elastic_ground": [{"bar": b, "label": lbl} for b, lbl in bar_targets],
        "remaining_supported_nodes": len(rem_nodes),
        "leaves_structure_unsupported": leaves_unsupported,
        "delete_unused_label": delete_unused_label,
    }
    if leaves_unsupported:
        plan["warning"] = "La estructura quedaría completamente sin apoyos (sin nudos, bordes ni terreno elástico)."

    removed_nodes: list[tuple[int, str]] = []
    removed_edges: list[tuple[int, int, str]] = []
    removed_panels: list[tuple[int, str]] = []
    removed_bars: list[tuple[int, str]] = []
    deleted_labels: list[tuple[Any, str, Any]] = []

    def apply() -> dict[str, Any]:
        if leaves_unsupported and not allow_unsupported:
            raise ToolError(
                "La retirada dejaría la estructura completamente sin apoyos. Si es intencional, repite con allow_unsupported=true."
            )
        for nid, lbl in node_targets:
            nd = om.IRobotNode(s.structure.Nodes.Get(nid))
            nd.RemoveLabel(lt_sup)
            removed_nodes.append((nid, lbl))
            if nd.HasLabel(lt_sup):
                raise ToolError(f"El nudo {nid} conservó el apoyo '{lbl}' tras RemoveLabel.")
        for pnum, ei, lbl in edge_targets:
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pnum))
            om.IRobotObjEdge(pobj.Main.Edges.Get(ei)).RemoveLabel(lt_edge)
            removed_edges.append((pnum, ei, lbl))
            pobj.Update()
        for pnum, tname in panel_targets:
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pnum))
            clean_thk = _ground_free_thickness(s, tname)
            pobj.SetLabel(lt_thk, clean_thk)
            pobj.Initialize()
            pobj.Update()
            removed_panels.append((pnum, tname))
        for bn, lbl in bar_targets:
            om.IRobotBar(s.structure.Bars.Get(bn)).RemoveLabel(lt_bar_ground)
            removed_bars.append((bn, lbl))

        del_names: list[str] = []
        if delete_unused_label:
            for lt_kind, ot_kind, names_set in (
                (lt_sup, om.IRobotObjectType.I_OT_NODE, {lbl for _, lbl in removed_nodes}),
                (lt_bar_ground, om.IRobotObjectType.I_OT_BAR, {lbl for _, lbl in removed_bars}),
            ):
                if lt_kind is None:
                    continue
                for lname in sorted(names_set):
                    if s.structure.Labels.Exist(lt_kind, lname) and s.structure.Selections.CreateByLabel(ot_kind, lt_kind, lname).Count == 0:
                        snap = _snapshot_node_support(om, om.IRobotNodeSupportData(s.structure.Labels.Get(lt_kind, lname).Data)) if lt_kind == lt_sup else None
                        s.structure.Labels.Delete(lt_kind, lname)  # API: unverified
                        deleted_labels.append((lt_kind, lname, snap))
                        del_names.append(lname)
            if lt_edge is not None and removed_edges:
                live_edge_map = _collect_edge_supports(s)
                for lname in sorted({lbl for _, _, lbl in removed_edges}):
                    if not live_edge_map.get(lname) and s.structure.Labels.Exist(lt_edge, lname):
                        snap = _snapshot_node_support(om, om.IRobotNodeSupportData(s.structure.Labels.Get(lt_edge, lname).Data))
                        s.structure.Labels.Delete(lt_edge, lname)  # API: unverified
                        deleted_labels.append((lt_edge, lname, snap))
                        del_names.append(lname)
        return {
            "removed_nodes": len(removed_nodes),
            "removed_edges": len(removed_edges),
            "removed_panels": len(removed_panels),
            "removed_bars": len(removed_bars),
            "deleted_labels": del_names,
        }

    def rollback() -> list[Any]:
        reverted: list[Any] = []
        for ltype, lname, snap in reversed(deleted_labels):
            if snap is not None and not s.structure.Labels.Exist(ltype, lname):
                lbl_obj = s.structure.Labels.Create(ltype, lname)
                old_spr = {d: float(snap.get("springs", {}).get(a, 0.0)) for d, (a, _) in _ALL_SPRINGS.items() if snap.get("springs", {}).get(a, 0.0)}
                old_ang = {k: math.degrees(val) for k, val in zip(("alpha", "beta", "gamma"), snap["angles_rad"])}
                _write_node_support_data(om, om.IRobotNodeSupportData(lbl_obj.Data), snap["fixed"], old_spr, old_ang, snap.get("one_way", {}))
                s.structure.Labels.Store(lbl_obj)
                reverted.append(f"label:{lname}")
        for nid, lbl in reversed(removed_nodes):
            om.IRobotNode(s.structure.Nodes.Get(nid)).SetLabel(lt_sup, lbl)
            reverted.append(f"node:{nid}")
        for pnum, ei, lbl in reversed(removed_edges):
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pnum))
            om.IRobotObjEdge(pobj.Main.Edges.Get(ei)).SetLabel(lt_edge, lbl)
            reverted.append(f"edge:{pnum}:{ei}")
        for pnum, tname in reversed(removed_panels):
            pobj = om.IRobotObjObject(s.structure.Objects.Get(pnum))
            pobj.SetLabel(lt_thk, tname)
            pobj.Update()
            reverted.append(f"panel:{pnum}")
        for bn, lbl in reversed(removed_bars):
            om.IRobotBar(s.structure.Bars.Get(bn)).SetLabel(lt_bar_ground, lbl)
            reverted.append(f"bar:{bn}")
        return reverted

    changed = bool(node_targets or edge_targets or panel_targets or bar_targets)
    return _execute(
        s, tool="robot_remove_support", dry_run=dry_run, discard_results=discard_results,
        plan=plan, apply=apply, affects_results=changed, rollback=rollback,
    )


async def robot_remove_support(
    nodes_selection: Annotated[str | None, Field(description="Nudos explícitos a los que quitar el apoyo nodal.")] = None,
    panel_number: Annotated[int | None, Field(ge=1, description="Panel al que quitar apoyos lineales de borde.")] = None,
    edge_index: Annotated[int | None, Field(ge=1, description="Índice 1-based del borde en panel_number. Omitir = todos los bordes con apoyo.")] = None,
    panels_selection: Annotated[str | None, Field(description="Paneles a los que retirar terreno elástico superficial (clona espesor sin balasto).")] = None,
    bars_selection: Annotated[str | None, Field(description="Barras explícitas a las que quitar el terreno elástico (I_LT_BAR_ELASTIC_GROUND).")] = None,
    allow_unsupported: Annotated[bool, Field(description="true = permite dejar la estructura sin ningún apoyo.")] = False,
    delete_unused_label: Annotated[bool, Field(description="true = elimina del proyecto las etiquetas de apoyo que queden sin uso.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Retira apoyos de nudos, bordes de panel, losas con terreno elástico o barras protegiendo frente a mecanismos."""
    return await on_robot(
        lambda s: _work_remove_support(
            s, nodes_selection, panel_number, edge_index, panels_selection, bars_selection, allow_unsupported, delete_unused_label, dry_run, discard_results
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de retirada segura de apoyos."""
    mcp.tool(name="robot_remove_support", title="Quitar apoyos de elementos", annotations=OVERWRITE)(robot_remove_support)
