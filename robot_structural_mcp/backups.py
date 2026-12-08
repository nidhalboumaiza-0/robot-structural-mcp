"""Copias de seguridad automáticas (.rtd) antes de modificar o reemplazar el modelo, y restauración.

Robot no tiene API de deshacer (undo). Por eso, salvo con ROBOT_MCP_BACKUP=0, antes de cada
escritura aplicada, cálculo o reemplazo de proyecto se guarda una copia en:
  %LOCALAPPDATA%\\robot_mcp\\backups\\<proyecto>\\<YYYYMMDD-HHMMSS>_<herramienta>.rtd
mediante Project.SaveToFormat(I_PSF_RTD, path), conservando las 20 más recientes por proyecto.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .robot_com import Session, enum_name, non_interactive, on_robot, page
from .schema import OVERWRITE, READ_ONLY, DryRun, Limit, Offset

MAX_BACKUPS = 20
_SAFE_CHAR = re.compile(r"[^A-Za-z0-9._-]+")
_STAMP_RE = re.compile(r"^(\d{8}-\d{6})_(.+?)(?:_(\d+))?$")


def backups_enabled() -> bool:
    """True salvo que ROBOT_MCP_BACKUP esté en 0 / false / no."""
    raw = os.environ.get("ROBOT_MCP_BACKUP", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def backup_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "robot_mcp" / "backups"


def _safe_name(text: str, fallback: str = "proyecto") -> str:
    cleaned = _SAFE_CHAR.sub("_", text.strip()).strip("._")
    return cleaned[:80] or fallback


def project_folder_name(project: Any) -> str:
    file_name = str(project.FileName or "").strip()
    if file_name:
        return _safe_name(Path(file_name).stem)
    return _safe_name(str(project.Name or ""), fallback="sin_nombre")


def _next_backup_path(folder: Path, tool: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_tool = _safe_name(tool, fallback="write")
    prefix = f"{stamp}_{safe_tool}"
    existing = list(folder.glob(f"{prefix}*.rtd"))
    if not existing:
        return folder / f"{prefix}.rtd"
    max_seq = 1
    for item in existing:
        match = _STAMP_RE.match(item.stem)
        if match and match.group(2) == safe_tool and match.group(3):
            max_seq = max(max_seq, int(match.group(3)))
    return folder / f"{prefix}_{max_seq + 1}.rtd"


def _sort_key(path: Path) -> tuple[str, int, int]:
    match = _STAMP_RE.match(path.stem)
    stamp = match.group(1) if match else ""
    seq = int(match.group(3) or 1) if match else 1
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (stamp, mtime, seq)


def _prune_old(folder: Path, keep: int = MAX_BACKUPS) -> None:
    files = sorted(folder.glob("*.rtd"), key=_sort_key, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass
        meta = old.with_suffix(".json")
        if meta.exists():
            try:
                meta.unlink()
            except OSError:
                pass


def create_backup(s: Session, tool: str) -> str | None:
    """Guarda una copia .rtd del proyecto activo sin alterar Project.FileName.

    Debe llamarse dentro de `non_interactive(s.app)`. Devuelve la ruta de la copia o None si
    ROBOT_MCP_BACKUP=0 o no hay proyecto activo.
    """
    if not backups_enabled() or not s.project.IsActive:
        return None
    before_file = str(s.project.FileName or "")
    folder = backup_root() / project_folder_name(s.project)
    folder.mkdir(parents=True, exist_ok=True)
    target = _next_backup_path(folder, tool)
    ok = s.project.SaveToFormat(s.om.IRobotProjectSaveFormat.I_PSF_RTD, str(target))
    after_file = str(s.project.FileName or "")
    if after_file != before_file:
        raise ToolError(
            f"La copia de seguridad cambió la ruta activa de '{before_file}' a '{after_file}'. "
            "Se aborta sin modificar el modelo."
        )
    if not ok or not target.is_file():
        raise ToolError(f"Robot no generó la copia de seguridad en {target}. Se aborta sin aplicar el cambio.")
    meta = {
        "original_file": before_file or None,
        "project_name": str(s.project.Name or ""),
        "tool": tool,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    target.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _prune_old(folder, MAX_BACKUPS)
    return str(target)


def _read_entry(rtd: Path) -> dict[str, Any]:
    meta_path = rtd.with_suffix(".json")
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    match = _STAMP_RE.match(rtd.stem)
    stamp = match.group(1) if match else ""
    tool_from_name = match.group(2) if match else rtd.stem
    stat = rtd.stat()
    created_at = meta.get("created_at")
    if not created_at and stamp:
        try:
            created_at = datetime.strptime(stamp, "%Y%m%d-%H%M%S").isoformat(timespec="seconds")
        except ValueError:
            created_at = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    return {
        "project": rtd.parent.name,
        "file": rtd.name,
        "path": str(rtd),
        "time": created_at or datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "tool": meta.get("tool") or tool_from_name,
        "size_bytes": stat.st_size,
        "size_kb": round(stat.st_size / 1024, 1),
        "original_file": meta.get("original_file"),
    }


def _resolve_backup(backup: str) -> Path:
    raw = backup.strip()
    if not raw:
        raise ToolError("Indica la ruta o el nombre del archivo .rtd de respaldo.")
    direct = Path(os.path.abspath(os.path.expanduser(raw)))
    if direct.is_file():
        if direct.suffix.lower() != ".rtd":
            raise ToolError("La copia de seguridad debe ser un archivo .rtd.")
        return direct
    root = backup_root()
    if root.is_dir():
        matches = sorted(root.rglob(Path(raw).name), key=_sort_key, reverse=True)
        matches = [m for m in matches if m.is_file() and m.suffix.lower() == ".rtd"]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ToolError(
                f"Hay {len(matches)} copias llamadas '{Path(raw).name}'. Indica la ruta completa: {[str(m) for m in matches[:5]]}."
            )
    raise ToolError(f"No existe la copia de seguridad '{backup}'. Consulta robot_list_backups.")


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
