"""Herramientas de solo lectura sobre conexión, proyecto activo y copias de seguridad."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.backups import backup_root, list_backup_entries, project_folder_name
from ...core.connection import AUTOSTART, interop_path, on_robot, robot_process_count
from ...core.formatting import enum_name, page
from ...core.schema import READ_ONLY, Limit, Offset
from ...core.session import Session


def _counts(s: Session) -> dict[str, int]:
    """Conteo de entidades principales del modelo activo."""
    ot = s.om.IRobotObjectType
    full = s.structure.Selections.CreateFull
    return {
        "nodes": full(ot.I_OT_NODE).Count,
        "bars": full(ot.I_OT_BAR).Count,
        "panels": full(ot.I_OT_PANEL).Count,
        "load_cases": s.structure.Cases.GetAll().Count,  # la selección completa de casos cuenta uno de más
        "storeys": s.structure.Storeys.Count,
    }


def _health_work(s: Session, processes: int, dll: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "robot_running": True,
        "robot_version": str(s.app.ProgramVersion),
        "interop_dll": dll,
        "project_active": bool(s.project.IsActive),
    }
    if processes > 1:
        out["hint"] = f"Hay {processes} instancias de Robot abiertas; el servidor habla solo con una. Deja una sola."
    if out["project_active"]:
        out["project_name"] = str(s.project.Name)
        out["file"] = str(s.project.FileName) or None
        out["results_status"] = enum_name(s.structure.Results.Status)
    else:
        out["hint"] = "Robot está abierto sin proyecto activo. Abre o crea un modelo (robot_open_project, robot_new_project)."
    return out


async def robot_health() -> dict[str, Any]:
    """Comprueba si Robot está abierto y si hay un proyecto activo. Llámala primero.

    Nunca falla: si Robot está cerrado devuelve robot_running=false, y si aún está
    arrancando o no responde, ready=false; en ambos casos 'hint' dice qué hacer.
    Devuelve: robot_running, robot_version, project_active, project_name, file,
    results_status (NONE | AVAILABLE | OUT_OF_DATE) y, si aplica, 'hint'.
    """
    try:
        processes = robot_process_count()
        dll = interop_path()
    except Exception as exc:
        return {"robot_running": False, "hint": str(exc)}
    if processes == 0 and not AUTOSTART:
        return {
            "robot_running": False,
            "interop_dll": dll,
            "hint": "Abre Robot Structural Analysis, carga un modelo y vuelve a llamar a robot_health.",
        }
    try:
        return await on_robot(lambda s: _health_work(s, processes, dll), need_project=False)
    except ToolError as exc:  # p. ej. Robot todavía arrancando: health informa, no falla
        return {"robot_running": True, "ready": False, "interop_dll": dll, "hint": str(exc)}


_PROJECT_API_LIMITS = (
    "IRobotProject solo expone en modo lectura: Name, FileName, Type, UniqueId e IsActive. "
    "RobotOM no expone ni permite editar autor, dirección, comentarios ni renombrar Project.Name "
    "directamente por COM (para cambiar el archivo en disco usa robot_save_project)."
)


def _project_info_work(s: Session) -> dict[str, Any]:
    results = s.structure.Results
    return {
        "project_name": str(s.project.Name),
        "file": str(s.project.FileName) or None,
        "structure_type": enum_name(s.project.Type),
        "counts": _counts(s),
        "results_status": enum_name(results.Status),
        "results_available": bool(results.Available),
        "api_limitations": _PROJECT_API_LIMITS,
    }


async def robot_get_project_info() -> dict[str, Any]:
    """Resumen del modelo activo: nombre, archivo, tipo de estructura, conteos y estado de resultados.

    Devuelve: project_name, file, structure_type (p. ej. FRAME_3D, SHELL, BUILDING),
    counts {nodes, bars, panels, load_cases, storeys}, results_status, results_available y api_limitations.
    Úsala para dimensionar el modelo antes de listar elementos.
    """
    return await on_robot(_project_info_work)


async def robot_list_backups(
    project: Annotated[
        str | None,
        Field(description="Nombre del proyecto o carpeta de respaldo. Omitir = proyecto activo en Robot (o todos si Robot está cerrado)."),
    ] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista las copias de seguridad automáticas (.rtd), de la más reciente a la más antigua.

    Devuelve {backup_dir, project?, total, count, offset, has_more, next_offset?, items:[{project,
    file, path, time, tool, size_kb, size_bytes, original_file?}]}. Pasa 'path' a
    robot_restore_backup para restaurar una copia.
    """
    from ...core.backups import _safe_name

    root = backup_root()
    target_folder: str | None = _safe_name(project) if project and project.strip() else None
    if target_folder is None:
        try:
            target_folder = await on_robot(
                lambda s: project_folder_name(s.project) if s.project.IsActive else None,
                need_project=False,
            )
        except ToolError:
            target_folder = None
    entries = list_backup_entries(target_folder)
    out: dict[str, Any] = {"backup_dir": str(root)}
    if target_folder:
        out["project"] = target_folder
    return {**out, **page(len(entries), offset, limit, entries[offset : offset + limit])}


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura del dominio de proyecto."""
    mcp.tool(name="robot_health", title="Estado de la conexión con Robot", annotations=READ_ONLY)(robot_health)
    mcp.tool(name="robot_get_project_info", title="Resumen del proyecto activo", annotations=READ_ONLY)(robot_get_project_info)
    mcp.tool(name="robot_list_backups", title="Listar copias de seguridad", annotations=READ_ONLY)(robot_list_backups)
