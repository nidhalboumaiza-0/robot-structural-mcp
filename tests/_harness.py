"""Utilidades compartidas para pruebas offline (con mocks) y reales contra Robot."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from robot_structural_mcp.core import connection as rc
from tests.robot.dialog_watch import DialogWatch

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_SCRIPT = ROOT / "tests" / "robot" / "make_fixture.py"

__all__ = [
    "CheckRecorder",
    "DialogWatch",
    "FIXTURE_SCRIPT",
    "FakeEnumVal",
    "ToolErrorDict",
    "call",
    "call_tool",
    "open_robot",
    "quit_robot",
    "server_params",
    "wait_ready",
    "with_mock",
]


class ToolErrorDict(dict):
    """Error de herramienta serializado como dict seguro: str() da el mensaje y [] no lanza TypeError."""

    def __init__(self, message: str = "") -> None:
        super().__init__({"error": message} if message else {})
        self._message = message

    def __str__(self) -> str:
        return self._message

    def __bool__(self) -> bool:
        return False

    def __missing__(self, _key: object) -> Any:
        return ToolErrorDict()


class FakeEnumVal:
    """Imita un valor enum .NET con método ToString()."""

    def __init__(self, name: str) -> None:
        self._name = name

    def ToString(self) -> str:
        return self._name

    def __str__(self) -> str:
        return self._name


def call_tool(mcp_server: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Ejecuta una herramienta MCP directamente en memoria y decodifica su respuesta JSON."""

    async def _run() -> dict[str, Any]:
        res = await mcp_server.call_tool(name, args)
        if hasattr(res, "structured_content") and res.structured_content is not None:
            return res.structured_content
        content = res.content if hasattr(res, "content") else res
        return json.loads("".join(getattr(b, "text", "") for b in content))

    return asyncio.run(_run())


def with_mock(fake_om: Any, app: Any, fn: Any, *, local_app_data: Path | None = None) -> None:
    """Parchea `_load_om` y `_connect` (y opcionalmente LOCALAPPDATA) mientras dura `fn()`."""
    old_load, old_conn = rc._load_om, rc._connect
    old_env = os.environ.get("LOCALAPPDATA")
    if local_app_data is not None:
        os.environ["LOCALAPPDATA"] = str(local_app_data)
    rc._load_om = lambda: fake_om  # type: ignore[assignment]
    rc._connect = lambda: app  # type: ignore[assignment]
    try:
        fn()
    finally:
        rc._load_om = old_load
        rc._connect = old_conn
        if local_app_data is not None:
            if old_env is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = old_env


async def call(
    client: Client, name: str, args: dict[str, Any] | None = None, *, check_fn: Any = None
) -> tuple[bool, Any]:
    """Invoca una herramienta vía cliente MCP stdio y devuelve `(ok, datos_o_ToolErrorDict)`."""
    result = await client.call_tool(name, args or {})
    text = "".join(getattr(block, "text", "") for block in result.content)
    if result.is_error:
        err = ToolErrorDict(text)
        if check_fn is not None:
            check_fn(False, f"{name}: {text}")
        return False, err
    try:
        return True, json.loads(text)
    except ValueError:
        err = ToolErrorDict(text)
        if check_fn is not None:
            check_fn(False, f"{name}: {text}")
        return False, err


async def wait_ready(client: Client, *, timeout_s: float = 120.0, require_project: bool = False) -> dict[str, Any]:
    """Espera sondeando `robot_health` hasta que Robot responda y no esté arrancando (máx. 120 s)."""
    deadline = time.monotonic() + timeout_s
    last: Any = None
    while True:
        ok, data = await call(client, "robot_health")
        last = data
        hint = str(data.get("hint", "")).lower() if isinstance(data, dict) else str(data).lower()
        starting = "todavía está arrancando" in hint or "todavia esta arrancando" in hint
        ready_flag = data.get("ready") is not False if isinstance(data, dict) else False
        has_ver = isinstance(data, dict) and bool(data.get("robot_running")) and "robot_version" in data
        proj_ok = (not require_project) or (isinstance(data, dict) and bool(data.get("project_active")))
        if ok and has_ver and ready_flag and not starting and proj_ok:
            return data
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Robot no quedó listo en {timeout_s:.0f} s (último estado: {last})")
        await asyncio.sleep(2.0)


def server_params(env: dict[str, str] | None = None) -> StdioServerParameters:
    """Parámetros estándar para arrancar `python -m robot_structural_mcp.server` en `ROOT`."""
    return StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT), env=env)


def open_robot(om: Any, *, interactive: int = 1, wait_ready: bool = True) -> Any:
    """Verifica que no haya otro Robot abierto, abre una instancia y espera al periodo de arranque."""
    if rc.robot_process_count() != 0:
        sys.exit("Hay un Robot abierto. Ciérralo: esta prueba abre el suyo y lo cierra sin guardar.")
    app = rc.create_application(om)
    app.Visible = 1
    app.Interactive = interactive
    if wait_ready:
        while rc.robot_starting():
            time.sleep(2)
    return app


def quit_robot(app: Any, om: Any, *, wait_s: float = 6.0) -> None:
    """Cierra la instancia de Robot descartando cambios."""
    if app is not None:
        app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
        time.sleep(wait_s)


class CheckRecorder:
    """Acumula comprobaciones, imprime resultados en tiempo real y resume fallos al final."""

    def __init__(self) -> None:
        self.items: list[tuple[bool, str]] = []

    def check(self, ok: bool, text: str) -> bool:
        self.items.append((bool(ok), text))
        print(("   [OK] " if ok else "   [FALLO] ") + text)
        return bool(ok)

    def finish(self, suffix: str = "") -> int:
        failed = [text for ok, text in self.items if not ok]
        print(f"\n{len(self.items) - len(failed)}/{len(self.items)} comprobaciones correctas{suffix}")
        for text in failed:
            print("   FALLO:", text)
        return 1 if failed else 0
