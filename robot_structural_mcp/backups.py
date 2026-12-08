"""Copias de seguridad automáticas (.rtd) antes de modificar o reemplazar el modelo, y restauración.

Robot no tiene API de deshacer (undo). Por eso, salvo con ROBOT_MCP_BACKUP=0, antes de cada
escritura aplicada, cálculo o reemplazo de proyecto se guarda una copia en:
  %LOCALAPPDATA%\\robot_mcp\\backups\\<proyecto>\\<YYYYMMDD-HHMMSS>_<herramienta>.rtd
mediante Project.SaveToFormat(I_PSF_RTD, path), conservando las 20 más recientes por proyecto.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .core.backups import (
    MAX_BACKUPS,
    _next_backup_path,
    _prune_old,
    _read_entry,
    _resolve_backup,
    _safe_name,
    _sort_key,
    backup_root,
    backups_enabled,
    create_backup,
    list_backup_entries,
    project_folder_name,
)
from .core.connection import on_robot
from .core.formatting import enum_name, page
from .core.interactive import non_interactive
from .core.schema import OVERWRITE, READ_ONLY, DryRun, Limit, Offset
from .core.session import Session

__all__ = [
    "MAX_BACKUPS",
    "backup_root",
    "backups_enabled",
    "create_backup",
    "list_backup_entries",
    "project_folder_name",
    "register_read",
    "register_write",
]


def register_read(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_list_backups", title="Listar copias de seguridad", annotations=READ_ONLY)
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

        files: list[Path] = []
        if root.is_dir():
            if target_folder:
                folder = root / target_folder
                if folder.is_dir():
                    files = list(folder.glob("*.rtd"))
            else:
                files = list(root.glob("*/*.rtd"))
        files.sort(key=_sort_key, reverse=True)
        items = [_read_entry(f) for f in files[offset : offset + limit]]
        out: dict[str, Any] = {"backup_dir": str(root)}
        if target_folder:
            out["project"] = target_folder
        return {**out, **page(len(files), offset, limit, items)}


def register_write(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_restore_backup", title="Restaurar una copia de seguridad", annotations=OVERWRITE)
    async def robot_restore_backup(
        backup: Annotated[
            str,
            Field(description="Ruta completa o nombre de archivo de la copia .rtd (ver robot_list_backups)."),
        ],
        save_over_original: Annotated[
            bool,
            Field(description="true = después de abrir la copia de trabajo, guardarla con SaveAs sobre la ruta original del proyecto."),
        ] = False,
        discard_current: Annotated[
            bool,
            Field(
                description="Obligatorio true si ya hay un proyecto abierto en Robot: se cierra SIN GUARDAR para abrir la copia."
            ),
        ] = False,
        dry_run: DryRun = True,
    ) -> dict[str, Any]:
        """Restaura una copia de seguridad abriendo una copia de trabajo (el respaldo queda intacto).

        Si save_over_original=true, tras abrir la copia de trabajo ejecuta SaveAs sobre la ruta
        original guardada en los metadatos del respaldo (mostrada en el ensayo). Exige
        discard_current=true cuando ya hay un proyecto abierto en Robot.
        Devuelve {dry_run, applied, backup, working_copy, save_over_original, original_file?,
        current:{active, name?, file?}, next_step? | project_after:{active, name, file, type},
        results_status}.
        """
        src = _resolve_backup(backup)
        info = _read_entry(src)
        original_file = info.get("original_file")
        if save_over_original and not original_file:
            raise ToolError(
                "Esta copia proviene de un proyecto sin ruta en disco (no guardado antes); "
                "no tiene ruta original para save_over_original=true."
            )
        work_dir = Path(tempfile.gettempdir()) / "robot_mcp_restored"
        working_copy = work_dir / f"{src.stem}_{uuid.uuid4().hex[:6]}.rtd"

        def work(s: Session) -> dict[str, Any]:
            proj = s.project
            current = (
                {"active": True, "name": str(proj.Name), "file": str(proj.FileName) or None}
                if proj.IsActive
                else {"active": False}
            )
            plan: dict[str, Any] = {
                "backup": str(src),
                "working_copy": str(working_copy),
                "save_over_original": save_over_original,
                "original_file": original_file,
                "current": current,
            }
            head = {"dry_run": dry_run, "applied": False}
            if current["active"] and not discard_current:
                if dry_run:
                    return {
                        **head,
                        **plan,
                        "next_step": "Hay un proyecto abierto: para aplicar, repite con dry_run=false y discard_current=true "
                        "(se cierra sin guardar).",
                    }
                raise ToolError(
                    "Hay un proyecto abierto y se perdería lo no guardado. No se ha hecho nada. "
                    "Si el usuario está de acuerdo, repite con discard_current=true."
                )
            if dry_run:
                return {
                    **head,
                    **plan,
                    "next_step": "No se ha modificado nada. Para aplicar, repite con dry_run=false"
                    + (" y discard_current=true." if current["active"] else "."),
                }
            work_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, working_copy)
            with non_interactive(s.app):
                proj.Open(str(working_copy))
                if save_over_original and original_file:
                    Path(original_file).parent.mkdir(parents=True, exist_ok=True)
                    proj.SaveAs(original_file)
            after_file = str(proj.FileName or "")
            expected_file = original_file if (save_over_original and original_file) else str(working_copy)
            if not proj.IsActive or os.path.normcase(os.path.abspath(after_file)) != os.path.normcase(os.path.abspath(expected_file)):
                raise ToolError(f"Robot no dejó abierto el archivo esperado ({expected_file}); revisa Robot.")
            return {
                **head,
                "applied": True,
                **plan,
                "project_after": {
                    "active": True,
                    "name": str(proj.Name),
                    "file": after_file or None,
                    "type": enum_name(proj.Type),
                },
                "results_status": enum_name(s.structure.Results.Status),
            }

        return await on_robot(work, need_project=False, timeout=600)
