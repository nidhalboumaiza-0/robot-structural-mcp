"""Propiedades generales del proyecto (lectura y reporte explícito de límites COM de RobotOM)."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import enum_name
from ...core.schema import OVERWRITE, READ_ONLY, DryRun
from ...core.session import Session

_LIMITATION_NOTE = (
    "La API COM de Autodesk Robot (IRobotProject) solo expone en modo lectura: Name, FileName, Type, "
    "UniqueId e IsActive. No expone ni permite editar el nombre del proyecto en memoria, el autor, "
    "la dirección ni los comentarios (el diálogo Archivo > Propiedades del proyecto no existe en RobotOM). "
    "Para cambiar el nombre de archivo en disco usa robot_save_project."
)


def _work_get_project_properties(s: Session) -> dict[str, Any]:
    proj = s.project
    return {
        "project_name": str(proj.Name or ""),
        "file": str(proj.FileName or "") or None,
        "structure_type": enum_name(proj.Type),
        "unique_id": str(proj.UniqueId or ""),
        "is_active": bool(proj.IsActive),
        "author": None,
        "address": None,
        "comments": None,
        "writable_fields": [],
        "api_limitations": _LIMITATION_NOTE,
    }


async def robot_get_project_properties() -> dict[str, Any]:
    """Lee las propiedades administrativas e identificadores del proyecto abierto en Robot.

    Devuelve {project_name, file, structure_type, unique_id, is_active, author, address, comments,
    writable_fields, api_limitations}. En RobotOM, author/address/comments siempre son null y todos
    los campos expuestos por IRobotProject son de solo lectura.
    """
    return await on_robot(_work_get_project_properties)


def _work_set_project_properties(
    s: Session,
    name: str | None,
    author: str | None,
    address: str | None,
    comments: str | None,
    dry_run: bool,
) -> dict[str, Any]:
    _ = (s, dry_run)
    requested = [
        key
        for key, val in (("name", name), ("author", author), ("address", address), ("comments", comments))
        if val is not None
    ]
    if not requested:
        raise ToolError(
            "No se indicó ninguna propiedad, y en cualquier caso RobotOM no permite editar propiedades "
            f"del proyecto por COM. {_LIMITATION_NOTE}"
        )
    raise ToolError(
        f"No es posible modificar {requested} mediante la API de Robot: {_LIMITATION_NOTE}"
    )


async def robot_set_project_properties(
    name: Annotated[str | None, Field(description="Nombre del proyecto (no editable vía COM en RobotOM).")] = None,
    author: Annotated[str | None, Field(description="Autor del proyecto (no expuesto en RobotOM).")] = None,
    address: Annotated[str | None, Field(description="Dirección / emplazamiento (no expuesto en RobotOM).")] = None,
    comments: Annotated[str | None, Field(description="Comentarios del proyecto (no expuestos en RobotOM).")] = None,
    dry_run: DryRun = True,
) -> dict[str, Any]:
    """Informa de que RobotOM no permite modificar propiedades administrativas del proyecto por COM.

    No modifica el modelo ni simula cambios inexistentes: RobotOM (IRobotProject) tiene Name, FileName,
    Type, UniqueId e IsActive como solo lectura y no expone autor, dirección ni comentarios.
    Si necesitas cambiar el nombre de archivo en disco, usa robot_save_project.
    """
    return await on_robot(lambda s: _work_set_project_properties(s, name, author, address, comments, dry_run))


def register_read(mcp: MCPServer) -> None:
    """Registra la lectura de propiedades del proyecto."""
    mcp.tool(name="robot_get_project_properties", title="Leer propiedades del proyecto", annotations=READ_ONLY)(
        robot_get_project_properties
    )


def register_write(mcp: MCPServer) -> None:
    """Registra el endpoint informativo de propiedades editables del proyecto."""
    mcp.tool(name="robot_set_project_properties", title="Editar propiedades del proyecto", annotations=OVERWRITE)(
        robot_set_project_properties
    )
