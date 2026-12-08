"""Herramientas de solo lectura del dominio de apoyos."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ...core.connection import on_robot
from ...core.labels import project_labels as _labels
from ...core.schema import READ_ONLY
from ...core.session import Session, canonical_selection


def _work_list_supports(s: Session, only_used: bool) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType.I_LT_SUPPORT
    items = []
    for label in _labels(s, lt, only_used=False):
        name = str(label.Name)
        sel = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_NODE, lt, name)
        if only_used and sel.Count == 0:
            continue
        data = om.IRobotNodeSupportData(label.Data)
        items.append(
            {
                "name": name,
                "fixed": {dof: bool(getattr(data, dof)) for dof in ("UX", "UY", "UZ", "RX", "RY", "RZ")},
                "nodes_count": sel.Count,
                "nodes": canonical_selection(str(sel.ToText())),
            }
        )
    return {"total": len(items), "items": items}


async def robot_list_supports(
    only_used: Annotated[bool, Field(description="true = solo los tipos de apoyo asignados a algún nudo.")] = True,
) -> dict[str, Any]:
    """Lista los tipos de apoyo y a qué nudos están asignados.

    Devuelve {total, items:[{name, fixed:{UX,UY,UZ,RX,RY,RZ}, nodes_count, nodes}]}.
    'fixed' indica los grados de libertad restringidos; 'nodes' es una selección de Robot
    (p. ej. '1to12') reutilizable en robot_list_nodes.
    """
    return await on_robot(lambda s: _work_list_supports(s, only_used))


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de apoyos."""
    mcp.tool(name="robot_list_supports", title="Listar apoyos", annotations=READ_ONLY)(robot_list_supports)
