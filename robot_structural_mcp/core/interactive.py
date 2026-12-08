"""Control del modo no interactivo de Robot y marcador entre procesos."""

from __future__ import annotations

import logging
import os
import tempfile
from contextlib import contextmanager
from typing import Any, Iterator

from mcp.server.mcpserver.exceptions import ToolError

log = logging.getLogger("robot_mcp")

_INTERACTIVE_MARKER = os.path.join(tempfile.gettempdir(), "robot_mcp_non_interactive.marker")


@contextmanager
def non_interactive(app: Any) -> Iterator[None]:
    """Mientras dura el bloque, Robot no abre diálogos de pregunta.

    Con Interactive = 1, modificar por API un modelo calculado abre «Los resultados de cálculos
    pueden desactualizarse. ¿Desea continuar?» y la llamada COM queda bloqueada hasta que alguien
    responde. Con Interactive = 0 el usuario tampoco puede usar la ventana, así que se restaura
    siempre al salir. El archivo marcador permite repararlo si el servidor muere a mitad, y
    también avisa de que otro servidor (otro chat) está escribiendo: entonces se rechaza.
    """
    if _busy_owner():
        raise ToolError("Otro chat está escribiendo o calculando en Robot ahora mismo. Espera a que termine y reintenta.")
    previous = app.Interactive
    if previous:
        with open(_INTERACTIVE_MARKER, "w", encoding="utf-8") as marker:
            marker.write(str(os.getpid()))
        app.Interactive = 0
    try:
        yield
    finally:
        if previous:
            app.Interactive = previous
            _remove_marker()


def _remove_marker() -> None:
    try:
        os.remove(_INTERACTIVE_MARKER)
    except OSError:
        pass


def _alive(pid: int) -> bool:
    import clr  # noqa: F401
    from System.Diagnostics import Process  # type: ignore[import-not-found]

    try:
        return not Process.GetProcessById(pid).HasExited
    except Exception:  # ArgumentException: no hay proceso con ese número
        return False


def _busy_owner() -> int:
    """PID de OTRO servidor vivo que tiene el marcador (está escribiendo ahora), o 0."""
    try:
        with open(_INTERACTIVE_MARKER, encoding="utf-8") as marker:
            owner = int(marker.read().strip() or 0)
    except (OSError, ValueError):
        return 0
    return owner if owner and owner != os.getpid() and _alive(owner) else 0


def _repair_interactive(app: Any) -> None:
    """Si un servidor anterior murió dejando Robot sin interacción, se la devuelve."""
    if os.path.exists(_INTERACTIVE_MARKER):
        if _busy_owner():
            return  # otro servidor (otro chat) está escribiendo ahora mismo: no tocar
        if not app.Interactive:
            app.Interactive = 1
            log.warning("Robot había quedado no interactivo tras un fallo anterior; restaurado")
        _remove_marker()
