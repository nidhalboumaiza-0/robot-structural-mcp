"""Pruebas offline del arnés tests/_harness.py: firmas AST de tests/robot/*.py, wait_ready y call().

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_robot_harness_test.py
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import inspect
import sys
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tests import _harness as h  # noqa: E402


class _FakeCallResult:
    def __init__(self, text: str, *, is_error: bool = False) -> None:
        self.is_error = is_error
        self.content = [types.SimpleNamespace(text=text)]


class _FakeClient:
    def __init__(self, responses: list[_FakeCallResult]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, args: dict[str, Any]) -> _FakeCallResult:
        self.calls.append((name, args))
        return self._responses.pop(0)


def _check_all_robot_imports_and_signatures() -> int:
    robot_dir = ROOT / "tests" / "robot"
    scripts = sorted(p for p in robot_dir.glob("*.py") if p.name != "__init__.py")
    harness_api = {
        "DialogWatch": h.DialogWatch,
        "open_robot": h.open_robot,
        "quit_robot": h.quit_robot,
        "wait_ready": h.wait_ready,
        "call": h.call,
        "server_params": h.server_params,
        "CheckRecorder": h.CheckRecorder,
    }

    # Stub clr & RobotOM so every tests/robot/*.py can actually be imported without Robot installed
    orig_clr = sys.modules.get("clr")
    orig_rom = sys.modules.get("RobotOM")
    fake_clr = types.ModuleType("clr")
    fake_clr.AddReference = lambda _p: None  # type: ignore[attr-defined]
    fake_rom = types.ModuleType("RobotOM")
    sys.modules["clr"] = fake_clr
    sys.modules["RobotOM"] = fake_rom

    orig_interop = h.rc.interop_path
    h.rc.interop_path = lambda: "C:/fake/Interop.RobotOM.dll"
    checked = 0
    try:
        for script in scripts:
            tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
            # Check no direct DialogWatch import bypassing _harness (except dialog_watch.py itself)
            for node in ast.walk(tree):
                if script.name != "dialog_watch.py" and isinstance(node, ast.ImportFrom) and node.module == "tests.robot.dialog_watch":
                    raise AssertionError(f"{script.name} importa DialogWatch fuera de tests._harness")
                if script.name not in ("dialog_watch.py", "make_fixture.py") and isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in harness_api:
                    target = harness_api[node.func.id]
                    sig = inspect.signature(target)
                    args = ["arg"] * len(node.args)
                    kwargs = {kw.arg: "kw" for kw in node.keywords if kw.arg is not None}
                    try:
                        sig.bind(*args, **kwargs)
                    except TypeError as exc:
                        raise AssertionError(f"{script.name}:{node.lineno} firma inválida en {node.func.id}: {exc}") from exc

            if script.name not in ("dialog_watch.py", "make_fixture.py"):
                if "wait_ready(" not in script.read_text(encoding="utf-8"):
                    raise AssertionError(f"{script.name} no llama a wait_ready(client)")
            # Actually import the module offline (no COM call, main is only under __main__)
            mod_name = f"tests.robot.{script.stem}"
            try:
                importlib.import_module(mod_name)
            except SystemExit:
                if script.name != "make_fixture.py":
                    raise
            checked += 1
    finally:
        h.rc.interop_path = orig_interop
        if orig_clr is None:
            sys.modules.pop("clr", None)
        else:
            sys.modules["clr"] = orig_clr
        if orig_rom is None:
            sys.modules.pop("RobotOM", None)
        else:
            sys.modules["RobotOM"] = orig_rom
    return checked


def _test_call_and_wait_ready() -> None:
    rec = h.CheckRecorder()
    c_err = _FakeClient([_FakeCallResult("Error executing tool robot_list_nodes: Robot cerrado", is_error=True)])
    ok, payload = asyncio.run(h.call(c_err, "robot_list_nodes", {}, check_fn=rec.check))
    assert not ok
    assert isinstance(payload, h.ToolErrorDict)
    assert "Robot cerrado" in str(payload)
    assert len(rec.items) == 1 and rec.items[0][0] is False and "Robot cerrado" in rec.items[0][1]
    # Must never crash with "string indices must be integers"
    assert not payload["items"] and not payload["totals"][0]["fx_kn"]

    orig_sleep = h.asyncio.sleep

    async def _fast_sleep(_s: float) -> None:
        return None

    h.asyncio.sleep = _fast_sleep  # type: ignore[assignment]
    try:
        c_wait = _FakeClient(
            [
                _FakeCallResult('{"robot_running": true, "ready": false, "hint": "Robot todavía está arrancando"}'),
                _FakeCallResult('{"robot_running": true, "robot_version": "2024", "project_active": true}'),
            ]
        )
        health = asyncio.run(h.wait_ready(c_wait, timeout_s=10.0))
        assert health["robot_version"] == "2024" and len(c_wait.calls) == 2

        c_timeout = _FakeClient([_FakeCallResult('{"robot_running": true, "ready": false, "hint": "Robot todavía está arrancando"}')])
        try:
            asyncio.run(h.wait_ready(c_timeout, timeout_s=0.0))
            raise AssertionError("Esperado TimeoutError en wait_ready")
        except TimeoutError as exc:
            assert "no quedó listo" in str(exc)
    finally:
        h.asyncio.sleep = orig_sleep  # type: ignore[assignment]


def run() -> int:
    n_scripts = _check_all_robot_imports_and_signatures()
    print(f"  [OK] {n_scripts} scripts tests/robot/*.py importados y validados contra inspect.signature")
    _test_call_and_wait_ready()
    print("  [OK] wait_ready() espera arranque y call() convierte error en check fallido sin TypeError")
    print("offline_robot_harness_test: 2/2 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
