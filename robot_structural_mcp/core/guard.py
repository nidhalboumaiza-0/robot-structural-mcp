"""Guardas de escritura: ensayo previo, resultados vigentes, copia de seguridad y rollback."""

from __future__ import annotations

import json
from typing import Any, Callable

from mcp.server.mcpserver.exceptions import ToolError

from .backups import backup_fields, create_backup_with_meta
from .formatting import enum_name
from .interactive import non_interactive
from .labels import project_labels
from .session import Session, parse_selection


def _delete_created(s: Session, obj_type: Any, numbers: list[int]) -> list[int]:
    """Borra elementos recién creados si un apply() falla a medias y devuelve los eliminados."""
    if not numbers:
        return []
    ot = s.om.IRobotObjectType
    attr = {
        ot.I_OT_NODE: "Nodes",
        ot.I_OT_BAR: "Bars",
        ot.I_OT_PANEL: "Objects",
        ot.I_OT_CASE: "Cases",
    }[obj_type]
    server = getattr(s.structure, attr)
    sel = s.structure.Selections.Create(obj_type)
    for number in numbers:
        sel.AddOne(number)
    server.DeleteMany(sel)
    return [number for number in numbers if not server.Exist(number)]


def _execute(
    s: Session,
    *,
    tool: str,
    dry_run: bool,
    discard_results: bool,
    plan: dict[str, Any],
    apply: Callable[[], dict[str, Any]],
    affects_results: bool = True,
    rollback: Callable[[], list[Any]] | None = None,
) -> dict[str, Any]:
    """Devuelve el plan (ensayo) o aplica el cambio con copia de seguridad y rollback."""
    status = enum_name(s.structure.Results.Status)
    invalidates = affects_results and status == "AVAILABLE"
    head = {"dry_run": dry_run, "applied": False, "results_status_before": status, "invalidates_results": invalidates}
    if dry_run:
        extra = " y discard_results=true (los resultados actuales se pierden y habrá que recalcular)" if invalidates else ""
        return {**head, **plan, "next_step": f"No se ha modificado nada. Para aplicar, repite con dry_run=false{extra}."}
    if invalidates and not discard_results:
        raise ToolError(
            "El modelo tiene resultados vigentes y este cambio los invalida: habrá que recalcular. "
            "No se ha modificado nada. Si el usuario está de acuerdo, repite con discard_results=true."
        )
    with non_interactive(s.app):
        bk_info = create_backup_with_meta(s, tool)
        backup_path = bk_info.get("backup")
        try:
            outcome = apply()
        except Exception as exc:
            rolled_back: list[Any] = []
            rollback_err = ""
            if rollback is not None:
                try:
                    rolled_back = rollback()
                except Exception as rb_exc:
                    rollback_err = f" Error al revertir: {rb_exc}."
            msg = str(getattr(exc, "Message", None) or exc)
            rb_note = f' "rolled_back": {json.dumps(rolled_back, ensure_ascii=False)}.' if rolled_back else ""
            if backup_path is not None:
                raise ToolError(
                    f"No se completó el cambio; el modelo puede haber quedado a medias. "
                    f"Para volver atrás: robot_restore_backup con {backup_path}. "
                    f"({msg}.{rb_note}{rollback_err})"
                ) from exc
            raise ToolError(f"No se completó el cambio ({msg}.{rb_note}{rollback_err})") from exc
    out: dict[str, Any] = {**head, "applied": True, **plan, **outcome, "results_status_after": enum_name(s.structure.Results.Status)}
    out.update(backup_fields(bk_info))
    return out


def _resolve(s: Session, obj_type: Any, text: str, what: str) -> tuple[Any, int, int]:
    """Selección explícita -> (selección de Robot, cuántos existen, cuántos pedidos no existen)."""
    if not text or not text.strip():
        raise ToolError(f"Indica explícitamente qué {what} modificar (p. ej. '1to8'); aquí no se admite 'todos'.")
    selection = s.select(obj_type, text)
    count = selection.Count
    if count == 0:
        raise ToolError(f"Ninguno de los {what} '{text}' existe en el modelo.")
    requested = sum((last - first) // step + 1 for first, last, step in parse_selection(text))
    return selection, count, max(0, requested - count)


def _free_numbers(server: Any, reserved: set[int]) -> Callable[[], int]:
    """Generador de números libres consecutivos a partir de FreeNumber."""
    state = {"next": int(server.FreeNumber)}

    def take() -> int:
        while state["next"] in reserved or server.Exist(state["next"]):
            state["next"] += 1
        reserved.add(state["next"])
        return state["next"]

    return take


def _explicit_numbers(items: list[Any], server: Any, what: str, why: str) -> set[int]:
    """Valida que los números explícitos no estén repetidos ni existan ya en Robot."""
    numbers = [item.number for item in items if item.number is not None]
    repeated = sorted({n for n in numbers if numbers.count(n) > 1})
    if repeated:
        raise ToolError(f"Números de {what} repetidos en la petición: {repeated}.")
    taken = [n for n in numbers if server.Exist(n)]
    if taken:
        raise ToolError(f"Ya existen los {what} {taken}. {why} Usa otros números u omítelos.")
    return set(numbers)


def _usage(s: Session, obj_type: Any, label_type: Any, text: str) -> dict[str, int]:
    """Cuántos elementos de la selección tienen hoy cada etiqueta de ese tipo."""
    usage = {}
    for label in project_labels(s, label_type, only_used=True):
        name = str(label.Name)
        count = s.select(obj_type, text, label=(label_type, name)).Count
        if count:
            usage[name] = count
    return usage
