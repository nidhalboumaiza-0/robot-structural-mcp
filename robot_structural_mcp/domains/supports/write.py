"""Herramientas de escritura del dominio de apoyos: definición y asignación a nudos."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.guard import _execute, _resolve, _usage
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def _work_define_support(
    s: Session,
    name: str,
    fixed: dict[str, bool],
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    labels = s.structure.Labels
    lt = om.IRobotLabelType.I_LT_SUPPORT
    exists = bool(labels.Exist(lt, name))
    affected = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_NODE, lt, name).Count if exists else 0
    if exists and not overwrite:
        raise ToolError(
            f"El apoyo '{name}' ya existe y lo usan {affected} nudos. Usa otro nombre, o overwrite=true para redefinirlo."
        )
    plan = {"action": "redefine" if exists else "create", "support": {"name": name, "fixed": fixed}, "nodes_affected": affected}

    def apply() -> dict[str, Any]:
        label = labels.Get(lt, name) if exists else labels.Create(lt, name)
        data = om.IRobotNodeSupportData(label.Data)
        for dof, value in fixed.items():
            setattr(data, dof, 1 if value else 0)
        labels.Store(label)
        stored = om.IRobotNodeSupportData(labels.Get(lt, name).Data)
        if {dof: bool(getattr(stored, dof)) for dof in DOFS} != fixed:
            raise ToolError("Robot no guardó el apoyo con las restricciones pedidas; revísalo en Robot.")
        return {}

    return _execute(
        s, tool="robot_define_support", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=affected > 0
    )


async def robot_define_support(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre del apoyo, p. ej. 'Empotrado'.")],
    ux: Annotated[bool, Field(description="Desplazamiento X restringido.")] = True,
    uy: Annotated[bool, Field(description="Desplazamiento Y restringido.")] = True,
    uz: Annotated[bool, Field(description="Desplazamiento Z restringido.")] = True,
    rx: Annotated[bool, Field(description="Giro X restringido.")] = True,
    ry: Annotated[bool, Field(description="Giro Y restringido.")] = True,
    rz: Annotated[bool, Field(description="Giro Z restringido.")] = True,
    overwrite: Annotated[bool, Field(description="true = redefinir un apoyo existente (afecta a los nudos que lo usan).")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea (o redefine, con overwrite) un tipo de apoyo rígido indicando qué grados de libertad restringe.

    Por defecto, empotramiento (los seis restringidos); articulado = rx, ry, rz en false.
    Devuelve {dry_run, applied, results_status_before, invalidates_results, action, support:{name,
    fixed}, nodes_affected, next_step? | results_status_after}. Definirlo no lo coloca en
    ningún nudo: usa robot_assign_support.
    """
    fixed = dict(zip(DOFS, (ux, uy, uz, rx, ry, rz)))
    return await on_robot(lambda s: _work_define_support(s, name, fixed, overwrite, dry_run, discard_results))


def _work_assign_support(s: Session, selection: str, support: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om = s.om
    node_type, lt = om.IRobotObjectType.I_OT_NODE, om.IRobotLabelType.I_LT_SUPPORT
    chosen, count, not_found = _resolve(s, node_type, selection, "nudos")
    if not s.structure.Labels.Exist(lt, support):
        raise ToolError(f"No existe el apoyo '{support}'. Consulta robot_list_supports con only_used=false o defínelo.")
    current = _usage(s, node_type, lt, selection)
    plan = {
        "support": support,
        "nodes_count": count,
        "not_found": not_found,
        "current_supports": current,
        "nodes_changing": count - current.get(support, 0),
    }

    def apply() -> dict[str, Any]:
        s.structure.Nodes.SetLabel(chosen, lt, support)
        assigned = s.select(node_type, selection, label=(lt, support)).Count
        if assigned != count:
            raise ToolError(f"Robot asignó el apoyo a {assigned} de {count} nudos; revisa el modelo.")
        return {"assigned": assigned}

    return _execute(
        s, tool="robot_assign_support", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=plan["nodes_changing"] > 0
    )


async def robot_assign_support(
    selection: Annotated[str, Field(description="Nudos a apoyar: '1to4', '1 3 5'. Obligatorio.")],
    support: Annotated[str, Field(description="Apoyo existente (ver robot_list_supports con only_used=false).")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna un tipo de apoyo existente a los nudos indicados, reemplazando el que tuvieran.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, support, nodes_count,
    not_found, current_supports:{nombre: nº de nudos}, nodes_changing, next_step? | assigned,
    results_status_after}.
    """
    return await on_robot(lambda s: _work_assign_support(s, selection, support, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura de apoyos."""
    mcp.tool(name="robot_define_support", title="Definir tipo de apoyo", annotations=OVERWRITE)(robot_define_support)
    mcp.tool(name="robot_assign_support", title="Asignar apoyo a nudos", annotations=OVERWRITE)(robot_assign_support)
