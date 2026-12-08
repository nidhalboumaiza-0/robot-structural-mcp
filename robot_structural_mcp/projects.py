"""Proyectos: crear uno nuevo (con su archivo y nombre) y abrir uno existente.

Ambas herramientas REEMPLAZAN el proyecto activo de Robot. Como el servidor trabaja con Robot
en modo no interactivo (si no, Robot pregunta y bloquea la llamada), Robot no ofrece guardar
el proyecto anterior: lo que no esté guardado se pierde. Por eso, si hay un proyecto activo,
hace falta discard_current=true, que solo se pone con el acuerdo expreso del usuario.

API: Project.New(IRobotProjectType), Project.Open(ruta), Project.SaveAs(ruta), Project.IsActive,
Project.FileName, Project.Type.
"""

from __future__ import annotations

import os
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .core.backups import create_backup
from .core.connection import on_robot
from .core.formatting import enum_name
from .core.interactive import non_interactive
from .core.schema import OVERWRITE, DryRun
from .core.session import Session

ProjectType = Literal["FRAME_3D", "SHELL", "BUILDING", "FRAME_2D", "TRUSS_2D", "TRUSS_3D", "GRILLAGE", "PLATE"]

DiscardCurrent = Annotated[
    bool,
    Field(
        description="Obligatorio true si ya hay un proyecto abierto: se cierra SIN GUARDAR (guárdalo antes con "
        "robot_save_project si hace falta). Ponlo solo con el acuerdo expreso del usuario."
    ),
]


def _current(s: Session) -> dict[str, Any]:
    project = s.project
    if not project.IsActive:
        return {"active": False}
    return {"active": True, "name": str(project.Name), "file": str(project.FileName) or None, "type": enum_name(project.Type)}


def _target(path: str, *, create_folder: bool, overwrite: bool) -> tuple[str, bool]:
    """Ruta .rtd absoluta validada y si hay que crear su carpeta."""
    target = os.path.abspath(os.path.expanduser(path.strip()))
    if not target.lower().endswith(".rtd"):
        target += ".rtd"
    folder = os.path.dirname(target)
    missing_folder = not os.path.isdir(folder)
    if missing_folder and not create_folder:
        raise ToolError(f"No existe la carpeta {folder}. Repite con create_folder=true para crearla.")
    if os.path.exists(target) and not overwrite:
        raise ToolError(f"Ya existe {target}. Usa otro nombre, o overwrite=true si el usuario quiere reemplazarlo.")
    return target, missing_folder


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_new_project", title="Crear un proyecto nuevo", annotations=OVERWRITE)
    async def robot_new_project(
        structure_type: Annotated[
            ProjectType,
            Field(
                description="Tipo de estructura: SHELL (barras y paneles, el más general), BUILDING (edificio), FRAME_3D "
                "(pórtico espacial, solo barras), FRAME_2D, TRUSS_2D/3D (celosías), GRILLAGE (emparrillado), PLATE (placa)."
            ),
        ] = "SHELL",
        path: Annotated[
            str | None,
            Field(description="Ruta del archivo a crear, p. ej. 'C:/Proyectos/Nave/nave_industrial.rtd' (.rtd se añade si falta). Omitir = proyecto sin guardar."),
        ] = None,
        create_folder: Annotated[bool, Field(description="true = crear la carpeta de 'path' si no existe.")] = False,
        overwrite: Annotated[bool, Field(description="true = reemplazar un archivo .rtd que ya exista en 'path'.")] = False,
        discard_current: DiscardCurrent = False,
        dry_run: DryRun = True,
    ) -> dict[str, Any]:
        """Crea un proyecto nuevo y vacío en Robot y, si se da 'path', lo guarda con ese nombre de archivo.

        Reemplaza el proyecto activo (ver discard_current). Devuelve {dry_run, applied, current:{active,
        name?, file?, type?}, new:{structure_type, file?, creates_folder}, next_step? | project_after}.
        Después del ensayo, aplica con dry_run=false. Unidades, normas y bases de perfiles quedan con
        las preferencias por defecto de Robot.
        """
        target, missing_folder = _target(path, create_folder=create_folder, overwrite=overwrite) if path else (None, False)

        def work(s: Session) -> dict[str, Any]:
            current = _current(s)
            plan = {"current": current, "new": {"structure_type": structure_type, "file": target, "creates_folder": missing_folder}}
            head = {"dry_run": dry_run, "applied": False}
            if current["active"] and not discard_current:
                if dry_run:
                    return {**head, **plan, "next_step": "Hay un proyecto abierto: para aplicar, repite con dry_run=false y discard_current=true "
                            "(se cierra sin guardar; guárdalo antes si hace falta)."}
                raise ToolError("Hay un proyecto abierto y se perdería lo no guardado. No se ha hecho nada. "
                                "Guárdalo antes (robot_save_project) o, si el usuario está de acuerdo, repite con discard_current=true.")
            if dry_run:
                return {**head, **plan, "next_step": "No se ha modificado nada. Para aplicar, repite con dry_run=false"
                        + (" y discard_current=true." if current["active"] else ".")}
            kind = getattr(s.om.IRobotProjectType, f"I_PT_{structure_type}", None)
            if kind is None:
                raise ToolError(f"Esta versión de Robot no tiene el tipo de proyecto {structure_type}.")
            with non_interactive(s.app):
                backup_path = create_backup(s, "robot_new_project") if current["active"] else None
                s.project.New(kind)
                if not s.project.IsActive:
                    raise ToolError("Robot no creó el proyecto.")
                if target:
                    if missing_folder:
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                    s.project.SaveAs(target)
            if target and not os.path.isfile(target):
                raise ToolError(f"El proyecto se creó, pero Robot no escribió el archivo {target}. Guárdalo con robot_save_project.")
            out = {**head, "applied": True, **plan, "project_after": _current(s)}
            if backup_path is not None:
                out["backup"] = backup_path
            return out

        return await on_robot(work, need_project=False)

    @mcp.tool(name="robot_open_project", title="Abrir un proyecto", annotations=OVERWRITE)
    async def robot_open_project(
        path: Annotated[str, Field(description="Ruta del archivo .rtd a abrir, p. ej. 'C:/Proyectos/Nave/nave_industrial.rtd'.")],
        discard_current: DiscardCurrent = False,
        dry_run: DryRun = True,
    ) -> dict[str, Any]:
        """Abre un proyecto .rtd existente en Robot, en lugar del activo.

        Devuelve {dry_run, applied, current, open:{file, size_kb}, next_step? | project_after:{active,
        name, file, type}, results_status}. Si el archivo pedido ya es el proyecto activo, no hace nada.
        """
        target = os.path.abspath(os.path.expanduser(path.strip()))
        if not target.lower().endswith(".rtd"):
            raise ToolError("La ruta debe ser un archivo .rtd de Robot.")
        if not os.path.isfile(target):
            folder = os.path.dirname(target)
            nearby = sorted(f for f in os.listdir(folder) if f.lower().endswith(".rtd"))[:20] if os.path.isdir(folder) else []
            raise ToolError(f"No existe {target}." + (f" Archivos .rtd en esa carpeta: {nearby}." if nearby else ""))

        def work(s: Session) -> dict[str, Any]:
            current = _current(s)
            plan = {"current": current, "open": {"file": target, "size_kb": round(os.path.getsize(target) / 1024)}}
            head = {"dry_run": dry_run, "applied": False}
            same = current.get("file") and os.path.normcase(os.path.abspath(current["file"])) == os.path.normcase(target)
            if same:
                return {**head, **plan, "note": "Ese archivo ya es el proyecto activo; no se ha hecho nada."}
            if current["active"] and not discard_current:
                if dry_run:
                    return {**head, **plan, "next_step": "Hay un proyecto abierto: para aplicar, repite con dry_run=false y discard_current=true "
                            "(se cierra sin guardar; guárdalo antes si hace falta)."}
                raise ToolError("Hay un proyecto abierto y se perdería lo no guardado. No se ha hecho nada. "
                                "Guárdalo antes (robot_save_project) o, si el usuario está de acuerdo, repite con discard_current=true.")
            if dry_run:
                return {**head, **plan, "next_step": "No se ha modificado nada. Para aplicar, repite con dry_run=false"
                        + (" y discard_current=true." if current["active"] else ".")}
            with non_interactive(s.app):
                backup_path = create_backup(s, "robot_open_project") if current["active"] else None
                s.project.Open(target)
            after = _current(s)
            if not after["active"] or os.path.normcase(os.path.abspath(after.get("file") or "")) != os.path.normcase(target):
                raise ToolError(f"Robot no abrió {target}; revisa la ventana de Robot.")
            out = {**head, "applied": True, **plan, "project_after": after, "results_status": enum_name(s.structure.Results.Status)}
            if backup_path is not None:
                out["backup"] = backup_path
            return out

        return await on_robot(work, need_project=False, timeout=600)
