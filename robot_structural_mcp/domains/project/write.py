"""Herramientas de escritura del dominio de proyecto: nuevo, abrir, guardar, calcular y restaurar."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.backups import _read_entry, _resolve_backup, backup_fields, create_backup_with_meta
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _execute
from ...core.interactive import non_interactive
from ...core.schema import OVERWRITE, WRITE, DryRun
from ...core.session import Session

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


def _check_discard(head: dict[str, Any], plan: dict[str, Any], active: bool, discard_current: bool, dry_run: bool) -> dict[str, Any] | None:
    if active and not discard_current:
        if dry_run:
            return {
                **head,
                **plan,
                "next_step": "Hay un proyecto abierto: para aplicar, repite con dry_run=false y discard_current=true "
                "(se cierra sin guardar; guárdalo antes si hace falta).",
            }
        raise ToolError(
            "Hay un proyecto abierto y se perdería lo no guardado. No se ha hecho nada. "
            "Guárdalo antes (robot_save_project) o, si el usuario está de acuerdo, repite con discard_current=true."
        )
    if dry_run:
        return {
            **head,
            **plan,
            "next_step": "No se ha modificado nada. Para aplicar, repite con dry_run=false"
            + (" y discard_current=true." if active else "."),
        }
    return None


def _work_new_project(
    s: Session, structure_type: ProjectType, target: str | None, missing_folder: bool, discard_current: bool, dry_run: bool
) -> dict[str, Any]:
    current = _current(s)
    plan = {"current": current, "new": {"structure_type": structure_type, "file": target, "creates_folder": missing_folder}}
    head = {"dry_run": dry_run, "applied": False}
    early = _check_discard(head, plan, bool(current["active"]), discard_current, dry_run)
    if early is not None:
        return early
    kind = getattr(s.om.IRobotProjectType, f"I_PT_{structure_type}", None)
    if kind is None:
        raise ToolError(f"Esta versión de Robot no tiene el tipo de proyecto {structure_type}.")
    with non_interactive(s.app):
        bk_info = create_backup_with_meta(s, "robot_new_project") if current["active"] else None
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
    if bk_info is not None:
        out.update(backup_fields(bk_info))
    return out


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
    return await on_robot(lambda s: _work_new_project(s, structure_type, target, missing_folder, discard_current, dry_run), need_project=False)


def _work_open_project(s: Session, target: str, discard_current: bool, dry_run: bool) -> dict[str, Any]:
    current = _current(s)
    plan = {"current": current, "open": {"file": target, "size_kb": round(os.path.getsize(target) / 1024)}}
    head = {"dry_run": dry_run, "applied": False}
    same = current.get("file") and os.path.normcase(os.path.abspath(current["file"])) == os.path.normcase(target)
    if same:
        return {**head, **plan, "note": "Ese archivo ya es el proyecto activo; no se ha hecho nada."}
    early = _check_discard(head, plan, bool(current["active"]), discard_current, dry_run)
    if early is not None:
        return early
    with non_interactive(s.app):
        bk_info = create_backup_with_meta(s, "robot_open_project") if current["active"] else None
        s.project.Open(target)
    after = _current(s)
    if not after["active"] or os.path.normcase(os.path.abspath(after.get("file") or "")) != os.path.normcase(target):
        raise ToolError(f"Robot no abrió {target}; revisa la ventana de Robot.")
    out = {**head, "applied": True, **plan, "project_after": after, "results_status": enum_name(s.structure.Results.Status)}
    if bk_info is not None:
        out.update(backup_fields(bk_info))
    return out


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
    return await on_robot(lambda s: _work_open_project(s, target, discard_current, dry_run), need_project=False, timeout=600)


def _work_save_project(s: Session, path: str | None, overwrite: bool, create_folder: bool, dry_run: bool) -> dict[str, Any]:
    current = str(s.project.FileName or "")
    if path is None:
        if not current:
            raise ToolError("El proyecto no se ha guardado nunca. Indica 'path' con la ruta .rtd de destino.")
        target, action = current, "save"
    else:
        target, action = os.path.abspath(path), "save_as"
        if not target.lower().endswith(".rtd"):
            raise ToolError("La ruta debe terminar en .rtd.")
        if not os.path.isdir(os.path.dirname(target)) and not create_folder:
            raise ToolError(f"No existe la carpeta {os.path.dirname(target)}. Repite con create_folder=true para crearla.")
        same = os.path.normcase(target) == os.path.normcase(current)
        if os.path.exists(target) and not overwrite and not same:
            raise ToolError(f"Ya existe {target}. Usa otra ruta, o overwrite=true si el usuario quiere reemplazarlo.")
        if same:
            action = "save"
    plan = {"action": action, "file": target, "file_exists": os.path.exists(target), "creates_folder": not os.path.isdir(os.path.dirname(target))}

    def apply() -> dict[str, Any]:
        started = time.time()
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if action == "save":
            s.project.Save()
        else:
            s.project.SaveAs(target)
        if not os.path.isfile(target) or os.path.getmtime(target) < started - 2:
            raise ToolError(f"Robot no escribió el archivo {target}.")
        return {"size_kb": round(os.path.getsize(target) / 1024)}

    out = _execute(s, tool="robot_save_project", dry_run=dry_run, discard_results=False, plan=plan, apply=apply, affects_results=False)
    out.pop("invalidates_results", None)
    return out


async def robot_save_project(
    path: Annotated[
        str | None,
        Field(description="Ruta .rtd para 'guardar como'. Omitir = guardar sobre el archivo actual del proyecto."),
    ] = None,
    overwrite: Annotated[bool, Field(description="true = permitir que 'guardar como' reemplace un archivo existente.")] = False,
    create_folder: Annotated[bool, Field(description="true = crear la carpeta de 'path' si no existe.")] = False,
    dry_run: DryRun = True,
) -> dict[str, Any]:
    """Guarda el proyecto en disco: sobre su archivo actual o, con path, como archivo nuevo.

    Devuelve {dry_run, applied, action (save | save_as), file, file_exists, next_step? |
    size_kb, results_status_after}. Guardar sobre el archivo actual reemplaza la versión en
    disco: hazlo solo si el usuario lo pidió. 'Guardar como' deja el proyecto de Robot
    apuntando al archivo nuevo.
    """
    return await on_robot(lambda s: _work_save_project(s, path, overwrite, create_folder, dry_run))


def _calc_messages(ce: Any) -> list[dict[str, Any]]:
    msgs: list[dict[str, Any]] = []
    for attr in ("GetMessages", "Messages"):
        obj = getattr(ce, attr, None)
        if obj is None:
            continue
        try:
            col = obj() if callable(obj) else obj
            cnt = int(getattr(col, "Count", 0))
            for idx in range(1, cnt + 1):
                m = col.Get(idx)
                msgs.append({"text": str(getattr(m, "Text", m)), "severity": str(getattr(m, "Severity", ""))})
            return msgs
        except Exception:
            pass
    return msgs


def _work_run_calculation(s: Session) -> dict[str, Any]:
    from ..analysis.model_check import _work_check_model

    started = time.time()
    ce = s.project.CalcEngine
    with non_interactive(s.app):
        bk_info = create_backup_with_meta(s, "robot_run_calculation")
        outcome = enum_name(ce.CalculateEx(s.om.IRobotCalculationMode.I_CM_LOCAL))
    msgs = _calc_messages(ce)
    out: dict[str, Any] = {
        "calculation": outcome,
        "duration_s": num(time.time() - started, 1),
        "results_status": enum_name(s.structure.Results.Status),
        "calculation_messages": msgs,
    }
    if not msgs:
        out["calculation_messages_note"] = "IRobotCalcEngine solo emite mensajes durante el cálculo mediante eventos COM; usa robot_check_model o la ventana de Robot."
    out.update(backup_fields(bk_info))
    if outcome != "COMPLETED":
        check_res = _work_check_model(s)
        out["model_check"] = check_res
        err_texts = "; ".join(e["message"] for e in check_res["errors"][:5])
        extra = f" Posibles causas detectadas: {err_texts}" if err_texts else ""
        out["hint"] = f"El cálculo no terminó bien ({outcome}). Revisa «Mensajes de cálculo» en Robot.{extra}"
    return out


async def robot_run_calculation(
    timeout_s: Annotated[int, Field(ge=30, le=3600, description="Segundos máximos de espera al cálculo.")] = 600,
) -> dict[str, Any]:
    """Lanza el cálculo completo del modelo en Robot y espera a que termine.

    Devuelve {calculation (COMPLETED | FAILED_VERIFICATION | FAILED_CALCULATION | FAILED_GENERATION |
    CANCELLED_BY_USER…), duration_s, results_status, hint?}. Sustituye los resultados que hubiera.
    Mientras calcula, Robot no responde a otras herramientas. Si no termina en COMPLETED, la
    causa está en la ventana «Mensajes de cálculo» de Robot (inestabilidades, barras sin sección,
    nudos sueltos…). Pide confirmación al usuario antes de lanzarlo en modelos grandes.
    """
    return await on_robot(_work_run_calculation, timeout=timeout_s)


def _work_restore_backup(
    s: Session,
    src: Path,
    work_dir: Path,
    working_copy: Path,
    save_over_original: bool,
    original_file: str | None,
    discard_current: bool,
    dry_run: bool,
) -> dict[str, Any]:
    proj = s.project
    current = {"active": True, "name": str(proj.Name), "file": str(proj.FileName) or None} if proj.IsActive else {"active": False}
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
                "next_step": "Hay un proyecto abierto: para aplicar, repite con dry_run=false y discard_current=true (se cierra sin guardar).",
            }
        raise ToolError(
            "Hay un proyecto abierto y se perdería lo no guardado. No se ha hecho nada. "
            "Si el usuario está de acuerdo, repite con discard_current=true."
        )
    if dry_run:
        return {
            **head,
            **plan,
            "next_step": "No se ha modificado nada. Para aplicar, repite con dry_run=false" + (" y discard_current=true." if current["active"] else "."),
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
        "project_after": {"active": True, "name": str(proj.Name), "file": after_file or None, "type": enum_name(proj.Type)},
        "results_status": enum_name(s.structure.Results.Status),
    }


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
        Field(description="Obligatorio true si ya hay un proyecto abierto en Robot: se cierra SIN GUARDAR para abrir la copia."),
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
            "Esta copia proviene de un proyecto sin ruta en disco (no guardado antes); no tiene ruta original para save_over_original=true."
        )
    work_dir = Path(tempfile.gettempdir()) / "robot_mcp_restored"
    working_copy = work_dir / f"{src.stem}_{uuid.uuid4().hex[:6]}.rtd"
    return await on_robot(
        lambda s: _work_restore_backup(s, src, work_dir, working_copy, save_over_original, original_file, discard_current, dry_run),
        need_project=False,
        timeout=600,
    )


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura del dominio de proyecto."""
    mcp.tool(name="robot_new_project", title="Crear un proyecto nuevo", annotations=OVERWRITE)(robot_new_project)
    mcp.tool(name="robot_open_project", title="Abrir un proyecto", annotations=OVERWRITE)(robot_open_project)
    mcp.tool(name="robot_save_project", title="Guardar el proyecto", annotations=OVERWRITE)(robot_save_project)
    mcp.tool(name="robot_run_calculation", title="Calcular el modelo", annotations=WRITE)(robot_run_calculation)
    mcp.tool(name="robot_restore_backup", title="Restaurar una copia de seguridad", annotations=OVERWRITE)(robot_restore_backup)
