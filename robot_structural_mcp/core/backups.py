"""Infraestructura de copias de seguridad automáticas (.rtd) antes de modificar el modelo."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from .session import Session

MAX_BACKUPS = 20
_SAFE_CHAR = re.compile(r"[^A-Za-z0-9._-]+")
_STAMP_RE = re.compile(r"^(\d{8}-\d{6})_(.+?)(?:_(\d+))?$")


def backups_enabled() -> bool:
    """True salvo que ROBOT_MCP_BACKUP esté en 0 / false / no."""
    raw = os.environ.get("ROBOT_MCP_BACKUP", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def backup_root() -> Path:
    """Carpeta raíz de copias de seguridad en %LOCALAPPDATA%\\robot_mcp\\backups."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "robot_mcp" / "backups"


def _safe_name(text: str, fallback: str = "proyecto") -> str:
    cleaned = _SAFE_CHAR.sub("_", text.strip()).strip("._")
    return cleaned[:80] or fallback


def project_folder_name(project: Any) -> str:
    """Nombre seguro de carpeta para las copias del proyecto."""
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


_UNSAVED_NOTE = "proyecto sin guardar: guárdalo (robot_save_project) para tener copias"


def _same_path(a: str, b: str) -> bool:
    if not a or not b:
        return a == b
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _restore_project_path(s: Session, original: str) -> bool:
    """Restaura Project.FileName con SaveAs(original) si SaveToFormat cambió la asociación activa."""
    after = str(s.project.FileName or "")
    if _same_path(after, original):
        return False
    try:
        s.project.SaveAs(original)
    except Exception as exc:
        raise ToolError(
            f"La copia de seguridad cambió la ruta activa de '{original}' a '{after}' y falló SaveAs: {exc}. Se aborta."
        ) from exc
    restored = str(s.project.FileName or "")
    if not _same_path(restored, original):
        raise ToolError(
            f"La copia de seguridad cambió la ruta activa de '{original}' a '{after}' y SaveAs dejó '{restored}'. "
            "Se aborta sin modificar el modelo. (Puedes desactivar las copias con ROBOT_MCP_BACKUP=0.)"
        )
    return True


def create_backup_with_meta(s: Session, tool: str) -> dict[str, Any]:
    """Guarda copia .rtd intentando I_PSF_RTD_NORESULTS y luego I_PSF_RTD, sin dejar FileName apuntando al backup."""
    if not backups_enabled() or not s.project.IsActive:
        return {"enabled": False, "backup": None}
    before_file = str(s.project.FileName or "").strip()
    if not before_file:
        return {"enabled": True, "backup": None, "backup_note": _UNSAVED_NOTE}
    folder = backup_root() / project_folder_name(s.project)
    folder.mkdir(parents=True, exist_ok=True)
    target = _next_backup_path(folder, tool)
    psf = s.om.IRobotProjectSaveFormat
    formats = [f for f in (getattr(psf, "I_PSF_RTD_NORESULTS", None), psf.I_PSF_RTD) if f is not None]
    original_saved = False
    saved_ok = False
    for fmt in formats:
        try:
            ok = bool(s.project.SaveToFormat(fmt, str(target)))
        except Exception as exc:
            _restore_project_path(s, before_file)
            raise ToolError(f"Error al crear la copia de seguridad en {target}: {exc}") from exc
        if _restore_project_path(s, before_file):
            original_saved = True
        if ok and target.is_file():
            saved_ok = True
            break
    if not saved_ok:
        raise ToolError(
            f"Robot no generó la copia de seguridad en {target}. Se aborta sin aplicar el cambio. "
            "(Si necesitas continuar sin copias, desactívalas con ROBOT_MCP_BACKUP=0.)"
        )
    meta = {
        "original_file": before_file,
        "project_name": str(s.project.Name or ""),
        "tool": tool,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    target.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _prune_old(folder, MAX_BACKUPS)
    out: dict[str, Any] = {"enabled": True, "backup": str(target)}
    if original_saved:
        out["original_saved"] = True
    return out


def create_backup(s: Session, tool: str) -> str | None:
    """Compatibilidad: devuelve la ruta de copia creada o None."""
    return create_backup_with_meta(s, tool)["backup"]


def backup_fields(info: dict[str, Any]) -> dict[str, Any]:
    """Campos públicos de respaldo para respuestas de escritura."""
    if not info.get("enabled"):
        return {}
    out: dict[str, Any] = {"backup": info.get("backup")}
    if "backup_note" in info:
        out["backup_note"] = info["backup_note"]
    if info.get("original_saved"):
        out["original_saved"] = True
    return out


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


def list_backup_entries(target_folder: str | None) -> list[dict[str, Any]]:
    """Lista entradas de copia de seguridad ordenadas de más reciente a más antigua."""
    root = backup_root()
    files: list[Path] = []
    if root.is_dir():
        if target_folder:
            folder = root / _safe_name(target_folder)
            if folder.is_dir():
                files = list(folder.glob("*.rtd"))
        else:
            files = list(root.glob("*/*.rtd"))
    files.sort(key=_sort_key, reverse=True)
    return [_read_entry(f) for f in files]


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
