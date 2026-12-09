"""Conexión COM con Autodesk Robot Structural Analysis (RobotOM) en un solo hilo."""

from __future__ import annotations

import asyncio
import ctypes
import glob
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from typing import Any, Callable, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

from .errors import STARTING_MESSAGE, _translate
from .interactive import _repair_interactive
from .session import Session

log = logging.getLogger("robot_mcp")
T = TypeVar("T")

INTEROP_GLOB = r"C:\Program Files\Autodesk\Robot Structural Analysis Professional *\Exe\Interop.RobotOM.dll"
AUTOSTART = os.environ.get("ROBOT_MCP_AUTOSTART", "").strip().lower() in ("1", "true", "yes", "si", "sí")
READ_ONLY = os.environ.get("ROBOT_MCP_READ_ONLY", "").strip().lower() in ("1", "true", "yes", "si", "sí")
CALL_TIMEOUT_S = float(os.environ.get("ROBOT_MCP_TIMEOUT", "120"))
STARTUP_GRACE_S = float(os.environ.get("ROBOT_MCP_STARTUP_GRACE", "40"))  # ver robot_starting()

_com_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="robot-com")
_om: Any = None  # módulo RobotOM (pythonnet)
_app: Any = None  # RobotApplication
_overdue: Any = None  # llamada que superó su tiempo y sigue ocupando el hilo COM


def interop_path() -> str:
    """Ruta de Interop.RobotOM.dll: ROBOT_INTEROP_DLL o la versión instalada más reciente."""
    explicit = os.environ.get("ROBOT_INTEROP_DLL")
    if explicit:
        if not os.path.isfile(explicit):
            raise ToolError(f"ROBOT_INTEROP_DLL apunta a un archivo que no existe: {explicit}")
        return explicit
    found = sorted(glob.glob(INTEROP_GLOB))
    if not found:
        raise ToolError(
            "No se encontró Interop.RobotOM.dll. Instala Robot Structural Analysis o define la variable "
            "de entorno ROBOT_INTEROP_DLL con la ruta completa de la DLL."
        )
    return found[-1]


def _load_om() -> Any:
    global _om
    if _om is None:
        path = interop_path()
        import clr  # pythonnet

        clr.AddReference(path)
        import RobotOM  # type: ignore[import-not-found]

        _om = RobotOM
        log.info("RobotOM cargado desde %s", path)
    return _om


def _win_robot_pids() -> set[int]:
    """Enumera PIDs de `robot.exe` vía Win32 Toolhelp sin inicializar pythonnet/CLR."""

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if snap in (0, ctypes.c_void_p(-1).value, -1):
        return set()
    pids: set[int] = set()
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() in ("robot.exe", "robot"):
                    pids.add(int(entry.th32ProcessID))
                if not k32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(snap)
    return pids


def robot_pids() -> set[int]:
    if os.name == "nt":
        return _win_robot_pids()
    import clr  # noqa: F401
    from System.Diagnostics import Process  # type: ignore[import-not-found]

    return {int(process.Id) for process in Process.GetProcessesByName("robot")}


def robot_process_count() -> int:
    return len(robot_pids())


def robot_starting() -> bool:
    """True si algún Robot lleva abierto menos de STARTUP_GRACE_S.

    Mientras arranca, Robot aún no ha registrado su servidor COM: pedir Robot.Application en
    ese momento hace que Windows abra OTRA instancia, oculta, que se queda viva (medido: ocurre
    a los 2, 5 y ~15 s del arranque; a los 45 s ya no). No hay forma de consultar ese registro
    sin provocar el arranque, así que se usa la edad del proceso.
    """
    import clr  # noqa: F401
    from System import DateTime  # type: ignore[import-not-found]
    from System.Diagnostics import Process  # type: ignore[import-not-found]

    for process in Process.GetProcessesByName("robot"):
        try:
            if (DateTime.Now - process.StartTime).TotalSeconds < STARTUP_GRACE_S:
                return True
        except Exception:  # el proceso terminó entre la lista y la consulta
            continue
    return False


def _kill_spawned(pids: set[int]) -> None:
    """Cierra instancias ocultas de Robot que nuestra propia petición COM acaba de provocar.

    Solo procesos nacidos durante la llamada y sin título de ventana: no pueden tener un modelo.
    """
    from System.Diagnostics import Process  # type: ignore[import-not-found]

    for pid in pids:
        try:
            process = Process.GetProcessById(pid)
            if not process.MainWindowTitle:
                process.Kill()
                log.warning("Cerrada la instancia oculta de Robot %d abierta por la activación COM", pid)
        except Exception:
            log.exception("No se pudo cerrar la instancia oculta %d", pid)


def create_application(om: Any) -> Any:
    """Instancia Robot.Application por ProgID (se engancha al Robot abierto).

    No usar om.RobotApplicationClass(): pythonnet 3 no puede activar coclases COM
    y el fallo es una excepción .NET no controlada que mata el proceso.
    """
    from System import Activator, Type  # type: ignore[import-not-found]

    com_type = Type.GetTypeFromProgID("Robot.Application")
    if com_type is None:
        raise ToolError("La API COM de Robot (Robot.Application) no está registrada. Reinstala o repara Robot.")
    return om.IRobotApplication(Activator.CreateInstance(com_type))


def _connect() -> Any:
    """Devuelve RobotApplication enganchado al Robot abierto (o lo arranca si AUTOSTART)."""
    global _app
    before = robot_pids()
    running = bool(before)
    if not running:
        _app = None
        if not AUTOSTART:
            interop_path()
            raise ToolError(
                "Robot Structural Analysis no está abierto. Ábrelo, carga un modelo y vuelve a llamar. "
                "(Con ROBOT_MCP_AUTOSTART=1 el servidor lo arranca solo.)"
            )
    om = _load_om()
    if _app is not None:
        try:
            _ = _app.Visible  # ping: falla si Robot se cerró y se volvió a abrir
            _repair_interactive(_app)
            return _app
        except Exception:
            log.info("Conexión COM caducada; reconectando")
            _app = None
    if running and robot_starting():
        raise ToolError(STARTING_MESSAGE)
    app = create_application(om)
    if not running:
        app.Visible = 1
        app.Interactive = 1
    else:
        # Red de seguridad por si el margen de arranque no bastó: si la petición COM abrió
        # una instancia nueva, se cierra y se pide reintentar en vez de quedarse con ella.
        time.sleep(0.5)
        spawned = robot_pids() - before
        if spawned:
            del app
            _kill_spawned(spawned)
            raise ToolError(STARTING_MESSAGE)
        _repair_interactive(app)
    _app = app
    return _app


def _run(fn: Callable[[Session], T], need_project: bool) -> T:
    try:
        app = _connect()
        session = Session(_load_om(), app)
        if need_project:
            session.require_project()
        return fn(session)
    except ToolError:
        raise
    except Exception as exc:  # COMException y demás errores .NET llegan como excepciones Python
        log.exception("Fallo en llamada a Robot")
        raise _translate(exc) from exc


async def on_robot(fn: Callable[[Session], T], *, need_project: bool = True, timeout: float | None = None) -> T:
    """Ejecuta `fn(session)` en el hilo COM y espera el resultado."""
    global _overdue
    if _overdue is not None and not _overdue.done():
        raise ToolError(
            "Robot sigue ocupado con una llamada anterior que superó el tiempo de espera (p. ej. un cálculo largo "
            "o un diálogo abierto en Robot). Espera a que termine y reintenta."
        )
    limit = timeout or CALL_TIMEOUT_S
    future = asyncio.get_running_loop().run_in_executor(_com_thread, _run, fn, need_project)
    try:
        # shield: al vencer el plazo el hilo sigue trabajando; el futuro debe reflejarlo, no quedar cancelado
        return await asyncio.wait_for(asyncio.shield(future), limit)
    except asyncio.TimeoutError:
        _overdue = future
        raise ToolError(
            f"Robot no respondió en {limit:.0f} s y la llamada sigue en curso. Suele ser un cálculo largo o un "
            "diálogo modal abierto en Robot: deja que termine o ciérralo, y reintenta."
        ) from None
