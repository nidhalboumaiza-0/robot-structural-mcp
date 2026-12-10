"""Pruebas sin Robot para copias de seguridad automáticas y restauración (tarea 0.4).

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_backup_test.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from robot_structural_mcp import server  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0, "I_PSF_RTD_NORESULTS": 1})
    IRobotProjectType = FakeEnumType({"I_PT_FRAME_3D": "I_PT_FRAME_3D", "I_PT_SHELL": "I_PT_SHELL"})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType({"I_LT_BAR_SECTION": "I_LT_BAR_SECTION", "I_LT_MATERIAL": "I_LT_MATERIAL"})
    IRobotCalculationMode = FakeEnumType({"I_CM_LOCAL": 0})
    IRobotCaseNature = FakeEnumType({"I_CN_PERMANENT": 0})
    IRobotCaseAnalizeType = FakeEnumType({"I_CAT_STATIC_LINEAR": 0, "I_CAT_COMB": 1})
    IRobotCombinationType = FakeEnumType({"I_CBT_ULS": 0})

    @staticmethod
    def IRobotNode(obj: Any) -> Any:
        return obj


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeSelection:
    def __init__(self, numbers: list[int] | None = None) -> None:
        self._numbers = list(numbers or [])

    @property
    def Count(self) -> int:
        return len(self._numbers)

    def Get(self, idx: int) -> int:
        return self._numbers[idx - 1]

    def AddOne(self, num_id: int) -> None:
        if num_id not in self._numbers:
            self._numbers.append(num_id)

    def FromText(self, text: str) -> None:
        self._numbers = [int(t) for t in text.split() if t.isdigit()]

    def ToText(self) -> str:
        return " ".join(str(n) for n in self._numbers)


class FakeNode:
    def __init__(self, number: int, x: float, y: float, z: float) -> None:
        self.Number = number
        self.X, self.Y, self.Z = float(x), float(y), float(z)


class FakeNodeServer:
    def __init__(self) -> None:
        self._nodes: dict[int, FakeNode] = {}
        self.FreeNumber = 1

    def Exist(self, n: int) -> bool:
        return n in self._nodes

    def Get(self, n: int) -> FakeNode:
        return self._nodes[n]

    def FindXYZ(self, x: float, y: float, z: float) -> int:
        for n, node in self._nodes.items():
            if abs(node.X - x) < 1e-6 and abs(node.Y - y) < 1e-6 and abs(node.Z - z) < 1e-6:
                return n
        return 0

    def Create(self, n: int, x: float, y: float, z: float) -> None:
        self._nodes[n] = FakeNode(n, x, y, z)
        self.FreeNumber = max(self._nodes) + 1


class FakeResults:
    Status = FakeEnumVal("I_RS_NONE")
    Available = False


class FakeStructure:
    def __init__(self) -> None:
        self.Nodes = FakeNodeServer()
        self.Bars = type("Bars", (), {"Exist": lambda self, n: False, "GetAll": lambda self: FakeCol([])})()
        self.Cases = type("Cases", (), {"Exist": lambda self, n: False, "GetAll": lambda self: FakeCol([])})()
        self.Objects = type("Objs", (), {"Exist": lambda self, n: False})()
        self.Labels = type("Labels", (), {"Exist": lambda self, lt, name: False})()
        self.Results = FakeResults()
        self.Storeys = FakeCol([])
        self.Selections = type(
            "Sels",
            (),
            {
                "Create": lambda self, _t: FakeSelection(),
                "CreateFull": lambda self, _t: FakeSelection(),
            },
        )()


class FakeProject:
    def __init__(self, file_name: str, name: str = "MockProj") -> None:
        self.IsActive = True
        self.Name = name
        self.FileName = file_name
        self.Type = FakeEnumVal("I_PT_FRAME_3D")
        self.Structure = FakeStructure()
        self.save_to_format_calls: list[tuple[Any, str]] = []
        self.open_calls: list[str] = []
        self.save_as_calls: list[str] = []
        self.CalcEngine = type("Calc", (), {"CalculateEx": lambda self, _m: FakeEnumVal("I_CR_COMPLETED")})()

    def SaveToFormat(self, fmt: Any, path: str) -> bool:
        self.save_to_format_calls.append((fmt, path))
        Path(path).write_bytes(b"FAKE_RTD:" + str(len(self.Structure.Nodes._nodes)).encode("ascii"))
        return True

    def New(self, kind: Any) -> None:
        self.IsActive = True
        self.FileName = ""
        self.Type = kind
        self.Structure = FakeStructure()

    def Open(self, path: str) -> None:
        self.open_calls.append(path)
        self.IsActive = True
        self.FileName = path

    def SaveAs(self, path: str) -> None:
        self.save_as_calls.append(path)
        Path(path).write_bytes(b"SAVED_AS")
        self.FileName = path


class FakeApp:
    def __init__(self, project: FakeProject) -> None:
        self.Visible = 1
        self.Interactive = 1
        self.Project = project


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def with_mock(app: FakeApp, local_app_data: Path, fn: Any) -> None:
    _with_mock(FakeOM, app, lambda: fn(app), local_app_data=local_app_data)


def test_backup_creation_limit_and_disable() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_bk_test_"))
    try:
        orig_file = str(tmp / "Edificio_Test.rtd")
        Path(orig_file).write_bytes(b"ORIG")
        proj = FakeProject(orig_file, "Edificio Test")
        app = FakeApp(proj)

        def run(a: FakeApp) -> None:
            # dry_run=true no llama SaveToFormat
            dry = call_tool("robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}]})
            assert dry["applied"] is False and "backup" not in dry
            assert len(a.Project.save_to_format_calls) == 0

            # 23 escrituras seguidas: SaveToFormat usa I_PSF_RTD (0), FileName no cambia, solo quedan 20 copias
            created_paths: list[str] = []
            for idx in range(23):
                out = call_tool("robot_create_nodes", {"nodes": [{"x": float(idx), "y": 0, "z": 0}], "dry_run": False})
                assert out["applied"] is True and out.get("backup"), out
                created_paths.append(out["backup"])
                assert a.Project.FileName == orig_file
                fmt, saved_path = a.Project.save_to_format_calls[-1]
                assert fmt == FakeOM.IRobotProjectSaveFormat.I_PSF_RTD_NORESULTS
                assert saved_path == out["backup"]
                assert "_robot_create_nodes" in Path(saved_path).name

            listed = call_tool("robot_list_backups", {"limit": 50})
            assert listed["total"] == 20 and listed["count"] == 20, listed
            assert listed["items"][0]["path"] == created_paths[-1], "la más reciente primero"
            assert listed["items"][0]["tool"] == "robot_create_nodes"
            assert listed["items"][0]["size_bytes"] > 0

            # ROBOT_MCP_BACKUP=0 desactiva las copias
            os.environ["ROBOT_MCP_BACKUP"] = "0"
            try:
                before_calls = len(a.Project.save_to_format_calls)
                no_bk = call_tool("robot_create_nodes", {"nodes": [{"x": 99.0, "y": 0, "z": 0}], "dry_run": False})
                assert no_bk["applied"] is True and "backup" not in no_bk
                assert len(a.Project.save_to_format_calls) == before_calls
            finally:
                os.environ.pop("ROBOT_MCP_BACKUP", None)

        with_mock(app, tmp / "local", run)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_backup_restores_filename_and_handles_unsaved() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_bk_r2024_"))
    try:
        orig_file = str(tmp / "Seguro.rtd")
        Path(orig_file).write_bytes(b"ORIG")

        class Robot2024Project(FakeProject):
            def SaveToFormat(self, fmt: Any, path: str) -> bool:
                super().SaveToFormat(fmt, path)
                self.FileName = path  # Robot 2024 apunta al archivo guardado
                return True

        proj = Robot2024Project(orig_file, "Seguro")
        app = FakeApp(proj)

        def run_r2024(a: FakeApp) -> None:
            out = call_tool("robot_create_nodes", {"nodes": [{"x": 1.0, "y": 0, "z": 0}], "dry_run": False})
            assert out["applied"] is True and Path(out["backup"]).is_file(), out
            assert out.get("original_saved") is True, out
            assert a.Project.FileName == orig_file, a.Project.FileName
            assert a.Project.save_as_calls[-1] == orig_file
            assert len(a.Project.Structure.Nodes._nodes) == 1

        with_mock(app, tmp / "local", run_r2024)

        # Fallback a I_PSF_RTD si I_PSF_RTD_NORESULTS falla
        class FallbackProject(FakeProject):
            def SaveToFormat(self, fmt: Any, path: str) -> bool:
                self.save_to_format_calls.append((fmt, path))
                if fmt == FakeOM.IRobotProjectSaveFormat.I_PSF_RTD_NORESULTS:
                    return False
                Path(path).write_bytes(b"FULL")
                return True

        app_fb = FakeApp(FallbackProject(orig_file, "FB"))

        def run_fb(a: FakeApp) -> None:
            out = call_tool("robot_create_nodes", {"nodes": [{"x": 2.0, "y": 0, "z": 0}], "dry_run": False})
            assert out["applied"] and a.Project.save_to_format_calls[-1][0] == FakeOM.IRobotProjectSaveFormat.I_PSF_RTD

        with_mock(app_fb, tmp / "local_fb", run_fb)

        # Proyecto nunca guardado (FileName == ""): no guarda backup, sigue la escritura con aviso
        unsaved_app = FakeApp(FakeProject("", "SinGuardar"))

        def run_unsaved(a: FakeApp) -> None:
            out = call_tool("robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}], "dry_run": False})
            assert out["applied"] is True and out["backup"] is None
            assert out["backup_note"] == "proyecto sin guardar: guárdalo (robot_save_project) para tener copias"
            assert len(a.Project.save_to_format_calls) == 0

        with_mock(unsaved_app, tmp / "local_u", run_unsaved)

        # Si SaveAs no logra restaurar FileName, aborta sin alterar el modelo
        class BrokenRestoreProject(Robot2024Project):
            def SaveAs(self, path: str) -> None:
                self.save_as_calls.append(path)
                self.FileName = str(tmp / "otro.rtd")

        broken_app = FakeApp(BrokenRestoreProject(orig_file, "Roto"))

        def run_broken(a: FakeApp) -> None:
            try:
                call_tool("robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}], "dry_run": False})
                raise AssertionError("debía abortar si SaveAs no restaura FileName")
            except ToolError as exc:
                assert "cambió la ruta activa" in str(exc), exc
            assert len(a.Project.Structure.Nodes._nodes) == 0

        with_mock(broken_app, tmp / "local_b", run_broken)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_backup_before_calc_new_open_and_restore() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_restore_"))
    try:
        orig_file = str(tmp / "Modelo.rtd")
        other_file = str(tmp / "Otro.rtd")
        Path(orig_file).write_bytes(b"ORIG")
        Path(other_file).write_bytes(b"OTRO")
        proj = FakeProject(orig_file, "Modelo")
        app = FakeApp(proj)

        def run(a: FakeApp) -> None:
            calc = call_tool("robot_run_calculation", {})
            assert calc["calculation"] == "COMPLETED" and Path(calc["backup"]).is_file(), calc
            assert "_robot_run_calculation" in Path(calc["backup"]).name

            opened = call_tool("robot_open_project", {"path": other_file, "dry_run": False, "discard_current": True})
            assert Path(opened["backup"]).is_file() and "_robot_open_project" in Path(opened["backup"]).name, opened

            newp = call_tool("robot_new_project", {"structure_type": "SHELL", "dry_run": False, "discard_current": True})
            assert Path(newp["backup"]).is_file() and "_robot_new_project" in Path(newp["backup"]).name, newp

            # Restaurar exige discard_current=true si hay proyecto abierto
            bk = calc["backup"]
            dry_need = call_tool("robot_restore_backup", {"backup": bk, "save_over_original": True})
            assert dry_need["applied"] is False and dry_need["original_file"] == orig_file
            assert "discard_current=true" in dry_need["next_step"], dry_need

            try:
                call_tool("robot_restore_backup", {"backup": bk, "dry_run": False, "discard_current": False})
                raise AssertionError("debía exigir discard_current=true")
            except ToolError as exc:
                assert "discard_current=true" in str(exc), exc

            # Restaurar en copia de trabajo deja intacta la copia de respaldo
            bk_bytes = Path(bk).read_bytes()
            restored = call_tool("robot_restore_backup", {"backup": bk, "dry_run": False, "discard_current": True})
            assert restored["applied"] is True
            assert restored["project_after"]["file"] == restored["working_copy"]
            assert restored["working_copy"] != bk and Path(bk).read_bytes() == bk_bytes

            # save_over_original=true guarda sobre la ruta original
            over = call_tool(
                "robot_restore_backup",
                {"backup": bk, "save_over_original": True, "dry_run": False, "discard_current": True},
            )
            assert over["applied"] is True and over["project_after"]["file"] == orig_file, over
            assert a.Project.save_as_calls[-1] == orig_file

        with_mock(app, tmp / "local", run)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


test_backup_creation_limit_and_disable()
test_backup_restores_filename_and_handles_unsaved()
test_backup_before_calc_new_open_and_restore()
print("offline_backup_test: 3/3 correctas")
