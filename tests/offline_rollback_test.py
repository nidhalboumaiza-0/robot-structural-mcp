"""Pruebas sin Robot para rollback automático cuando una escritura falla a medias (tarea 0.5).

Uso:  .venv\\Scripts\\python.exe tests\\offline_rollback_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from robot_structural_mcp import server  # noqa: E402
from robot_structural_mcp.core import connection as rc  # noqa: E402


class FakeEnumVal:
    def __init__(self, name: str) -> None:
        self._name = name

    def ToString(self) -> str:
        return self._name

    def __str__(self) -> str:
        return self._name


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
            "I_LT_PANEL_CALC_MODEL": "I_LT_PANEL_CALC_MODEL",
        }
    )
    IRobotComponentType = FakeEnumType({"I_CT_POINTS_ARRAY": 1})
    IRobotDatabaseType = FakeEnumType({"I_DT_SECTIONS": 1})
    IRobotBarSectionDataValue = FakeEnumType({"I_BSDV_AX": 1, "I_BSDV_IX": 2, "I_BSDV_IY": 3, "I_BSDV_IZ": 4})
    IRobotBarSectionConcreteDataValue = FakeEnumType({"I_BSCDV_BEAM_B": 1, "I_BSCDV_BEAM_H": 2})
    IRobotCaseNature = FakeEnumType({"I_CN_PERMANENT": 0, "I_CN_EXPLOATATION": 1, "I_CN_SEISMIC": 2, "I_CN_WIND": 3, "I_CN_SNOW": 4})
    IRobotCaseAnalizeType = FakeEnumType({"I_CAT_STATIC_LINEAR": 0, "I_CAT_COMB": 1})
    IRobotCombinationType = FakeEnumType({"I_CBT_ULS": 0, "I_CBT_SLS": 1, "I_CBT_ALS": 2})

    @staticmethod
    def IRobotNode(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBar(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotObjObject(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarSectionData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotPointsArray(obj: Any) -> Any:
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

    def ToText(self) -> str:
        return " ".join(str(n) for n in self._numbers)


class FakeNode:
    def __init__(self, number: int, x: float, y: float, z: float) -> None:
        self.Number = number
        self.X, self.Y, self.Z = float(x), float(y), float(z)


class FakeBar:
    def __init__(self, number: int, start: int, end: int, fail_set_label_on: int | None = None) -> None:
        self.Number = number
        self.StartNode = start
        self.EndNode = end
        self._fail_on = fail_set_label_on
        self.labels: dict[str, str] = {}

    def SetLabel(self, lt: Any, name: str) -> None:
        if self._fail_on == self.Number:
            raise RuntimeError("Fallo simulado al asignar sección en barra 3")
        self.labels[str(lt)] = name

    def GetLabelName(self, lt: Any) -> str:
        return self.labels.get(str(lt), "")


class FakeNodeServer:
    def __init__(self, nodes: dict[int, FakeNode], fail_on_nth: int | None = None) -> None:
        self._nodes = nodes
        self.FreeNumber = max(nodes, default=0) + 1
        self._fail_on = fail_on_nth
        self._calls = 0

    def Exist(self, n: int) -> bool:
        return n in self._nodes

    def Get(self, n: int) -> FakeNode:
        return self._nodes[n]

    def FindXYZ(self, x: float, y: float, z: float) -> int:
        for n, node in self._nodes.items():
            if (node.X, node.Y, node.Z) == (x, y, z):
                return n
        return 0

    def Create(self, n: int, x: float, y: float, z: float) -> None:
        self._calls += 1
        if self._fail_on == self._calls:
            raise RuntimeError("Fallo simulado creando nudo")
        self._nodes[n] = FakeNode(n, x, y, z)
        self.FreeNumber = max(self._nodes) + 1

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._nodes.pop(sel.Get(i), None)


class FakeBarServer:
    def __init__(self, fail_bar_num: int | None = None) -> None:
        self._bars: dict[int, FakeBar] = {}
        self.FreeNumber = 1
        self._fail_bar = fail_bar_num

    def Exist(self, n: int) -> bool:
        return n in self._bars

    def Get(self, n: int) -> FakeBar:
        return self._bars[n]

    def GetAll(self) -> FakeCol:
        return FakeCol([self._bars[k] for k in sorted(self._bars)])

    def Create(self, n: int, a: int, b: int) -> None:
        if self._fail_bar == n:
            raise RuntimeError(f"Fallo simulado al crear barra {n}")
        self._bars[n] = FakeBar(n, a, b)
        self.FreeNumber = max(self._bars) + 1

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._bars.pop(sel.Get(i), None)


class FakePanel:
    def __init__(self, number: int) -> None:
        self.Number = number
        self.Main = type("Main", (), {"Attribs": type("Attribs", (), {"Meshed": 0})()})()

    def SetLabel(self, _lt: Any, _name: str) -> None:
        raise RuntimeError("Fallo simulado al etiquetar panel")

    def Initialize(self) -> None:
        pass

    def Update(self) -> None:
        pass

    def GetLabelName(self, _lt: Any) -> str:
        return ""


class FakeObjectServer:
    def __init__(self) -> None:
        self._panels: dict[int, FakePanel] = {}
        self.FreeNumber = 1

    def Exist(self, n: int) -> bool:
        return n in self._panels

    def Get(self, n: int) -> FakePanel:
        return self._panels[n]

    def CreateContour(self, n: int, _contour: Any) -> None:
        self._panels[n] = FakePanel(n)

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._panels.pop(sel.Get(i), None)


class FakeCase:
    def __init__(self, number: int, name: str, kind: str = "SIMPLE", fail_factor: bool = False) -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal(f"I_CT_{kind}")
        self._fail_factor = fail_factor

        class _Factors:
            def __init__(self, fail: bool) -> None:
                self._count = 0
                self._fail = fail

            @property
            def Count(self) -> int:
                return self._count

            def New(self, _c: int, _f: float) -> None:
                if self._fail:
                    raise RuntimeError("Fallo simulado en CaseFactors.New")
                self._count += 1

        self.CaseFactors = _Factors(fail_factor)


class FakeCaseServer:
    def __init__(self, existing: dict[int, FakeCase], fail_combo_num: int | None = None, fail_simple: bool = False) -> None:
        self._cases = dict(existing)
        self.FreeNumber = max(self._cases, default=0) + 1
        self._fail_combo = fail_combo_num
        self._fail_simple = fail_simple

    def Exist(self, n: int) -> bool:
        return n in self._cases

    def Get(self, n: int) -> FakeCase:
        return self._cases[n]

    def GetAll(self) -> FakeCol:
        return FakeCol([self._cases[k] for k in sorted(self._cases)])

    def CreateSimple(self, n: int, name: str, _nat: Any, _an: Any) -> FakeCase:
        c = FakeCase(n, name)
        self._cases[n] = c
        if self._fail_simple:
            # Simula confirmación fallida después de crearlo
            self.Exist = lambda _id: True  # type: ignore[method-assign]
        return c

    def CreateCombination(self, n: int, name: str, _cbt: Any, _nat: Any, _an: Any) -> FakeCase:
        c = FakeCase(n, name, "COMBINATION", fail_factor=(n == self._fail_combo))
        self._cases[n] = c
        self.FreeNumber = max(self._cases) + 1
        return c

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._cases.pop(sel.Get(i), None)


class FakeSteelLabel:
    def __init__(self, name: str, fail_read: bool = False) -> None:
        self.Name = name
        self._fail = fail_read
        self.MaterialName = "S275"
        self.ShapeType = FakeEnumVal("I_BSST_IPE")
        self.IsConcrete = False
        parent = self

        class _Data:
            ShapeType = parent.ShapeType
            MaterialName = "S275"
            IsConcrete = False

            def LoadFromDBase(self, _n: str) -> bool:
                return not parent._fail

            def GetValue(self, k: int) -> float:
                return 0.0028 if k == 1 else 1e-5

        self.Data = _Data()


class FakeLabels:
    def __init__(self, initial: dict[tuple[str, str], Any] | None = None) -> None:
        self._items = dict(initial or {})

    def Exist(self, lt: Any, name: str) -> bool:
        return (str(lt), name) in self._items

    def IsAvailable(self, _lt: Any, _name: str) -> bool:
        return False

    def Get(self, lt: Any, name: str) -> Any:
        return self._items[(str(lt), name)]

    def Create(self, _lt: Any, name: str) -> FakeSteelLabel:
        return FakeSteelLabel(name, fail_read=(name == "IPE 300"))

    def Store(self, label: FakeSteelLabel) -> None:
        self._items[("I_LT_BAR_SECTION", label.Name)] = label

    def Delete(self, lt: Any, name: str) -> None:
        self._items.pop((str(lt), name), None)


class FakePointsArray:
    def SetSize(self, _n: int) -> None:
        pass

    def Set(self, _i: int, _x: float, _y: float, _z: float) -> None:
        pass


class FakeDatabase:
    def __init__(self, name: str, profiles: list[str]) -> None:
        self.Name = name
        self._profiles = profiles

    def GetAll(self) -> FakeCol:
        return FakeCol(self._profiles)


class FakePreferences:
    def __init__(self, dbs: list[FakeDatabase]) -> None:
        self._dbs = dbs
        self.SectionsActive = type(
            "SecAct",
            (),
            {"Count": len(dbs), "GetDatabase": lambda _s, i: dbs[i - 1]},
        )()

    def SetCurrentDatabase(self, _dt: Any, _name: str) -> None:
        pass


class FakeProject:
    def __init__(self, file_name: str, structure: Any, dbs: list[FakeDatabase] | None = None) -> None:
        self.IsActive = True
        self.Name = "RollbackMock"
        self.FileName = file_name
        self.Structure = structure
        self.Preferences = FakePreferences(dbs or [])

    def SaveToFormat(self, _fmt: Any, path: str) -> bool:
        Path(path).write_bytes(b"BK")
        return True


class FakeApp:
    def __init__(self, project: FakeProject) -> None:
        self.Visible = 1
        self.Interactive = 1
        self.Project = project
        self.CmpntFactory = type("Fac", (), {"Create": staticmethod(lambda _t: FakePointsArray())})()


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    async def _run() -> dict[str, Any]:
        res = await server.mcp.call_tool(name, args)
        if hasattr(res, "structured_content") and res.structured_content is not None:
            return res.structured_content
        content = res.content if hasattr(res, "content") else res
        return json.loads("".join(getattr(b, "text", "") for b in content))

    return asyncio.run(_run())


def with_mock(app: FakeApp, tmp_local: Path, fn: Any) -> None:
    old_load, old_conn = rc._load_om, rc._connect
    old_env = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(tmp_local)
    rc._load_om = lambda: FakeOM  # type: ignore[assignment]
    rc._connect = lambda: app  # type: ignore[assignment]
    try:
        fn(app)
    finally:
        rc._load_om = old_load
        rc._connect = old_conn
        if old_env is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = old_env


def test_rollback_bars_partial_failure() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_rb_bars_"))
    try:
        nodes = {i: FakeNode(i, float(i), 0, 0) for i in range(1, 6)}
        bars = FakeBarServer(fail_bar_num=3)  # falla en la barra 3 de 4
        sec = FakeSteelLabel("IPE 200")
        labels = FakeLabels({("I_LT_BAR_SECTION", "IPE 200"): sec})
        st = type(
            "St",
            (),
            {
                "Nodes": FakeNodeServer(nodes),
                "Bars": bars,
                "Labels": labels,
                "Results": type("R", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
                "Selections": type("Sels", (), {"Create": staticmethod(lambda _t: FakeSelection())})(),
            },
        )()
        app = FakeApp(FakeProject(str(tmp / "rb_bars.rtd"), st))

        def run(_a: FakeApp) -> None:
            try:
                call_tool(
                    "robot_create_bars",
                    {
                        "bars": [
                            {"start_node": 1, "end_node": 2, "section": "IPE 200"},
                            {"start_node": 2, "end_node": 3, "section": "IPE 200"},
                            {"start_node": 3, "end_node": 4, "section": "IPE 200"},
                            {"start_node": 4, "end_node": 5, "section": "IPE 200"},
                        ],
                        "dry_run": False,
                    },
                )
                raise AssertionError("debía fallar en la barra 3")
            except ToolError as exc:
                msg = str(exc)
                assert "No se completó el cambio; el modelo puede haber quedado a medias. Para volver atrás: robot_restore_backup con " in msg, msg
                assert "rolled_back" in msg and "[1, 2]" in msg, msg
            assert not bars.Exist(1) and not bars.Exist(2) and len(bars._bars) == 0, bars._bars

        with_mock(app, tmp / "local", run)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_rollback_nodes_panel_combos_and_steel() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_rb_other_"))
    try:
        # 1) Nudos: falla en el 3º -> borra 1 y 2
        nodes_srv = FakeNodeServer({}, fail_on_nth=3)
        st_nodes = type(
            "St",
            (),
            {
                "Nodes": nodes_srv,
                "Results": type("R", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
                "Selections": type("Sels", (), {"Create": staticmethod(lambda _t: FakeSelection())})(),
            },
        )()
        with_mock(
            FakeApp(FakeProject(str(tmp / "n.rtd"), st_nodes)),
            tmp / "local",
            lambda _a: (
                expect_rollback(
                    lambda: call_tool("robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 1, "y": 0, "z": 0}, {"x": 2, "y": 0, "z": 0}], "dry_run": False}),
                    "[1, 2]",
                ),
                assert_empty(nodes_srv._nodes),
            ),
        )

        # 2) Panel: falla SetLabel tras CreateContour -> borra panel 1
        objs = FakeObjectServer()
        thick = type("Thick", (), {"Data": type("TD", (), {"MaterialName": "H25"})()})()
        st_panel = type(
            "St",
            (),
            {
                "Objects": objs,
                "Labels": FakeLabels({("I_LT_PANEL_THICKNESS", "L20"): thick}),
                "Results": type("R", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
                "Selections": type("Sels", (), {"Create": staticmethod(lambda _t: FakeSelection())})(),
            },
        )()
        with_mock(
            FakeApp(FakeProject(str(tmp / "p.rtd"), st_panel)),
            tmp / "local",
            lambda _a: (
                expect_rollback(
                    lambda: call_tool(
                        "robot_create_panel",
                        {"points": [{"x": 0, "y": 0, "z": 0}, {"x": 4, "y": 0, "z": 0}, {"x": 4, "y": 4, "z": 0}], "thickness": "L20", "dry_run": False},
                    ),
                    "[1]",
                ),
                assert_empty(objs._panels),
            ),
        )

        # 3) Combinaciones (cubre robot_create_combinations y robot_create_nec_combinations): falla en la 2ª -> borra la 1ª
        cases_srv = FakeCaseServer({1: FakeCase(1, "D")}, fail_combo_num=3)
        st_combo = type(
            "St",
            (),
            {
                "Cases": cases_srv,
                "Results": type("R", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
                "Selections": type("Sels", (), {"Create": staticmethod(lambda _t: FakeSelection())})(),
            },
        )()
        with_mock(
            FakeApp(FakeProject(str(tmp / "c.rtd"), st_combo)),
            tmp / "local",
            lambda _a: (
                expect_rollback(
                    lambda: call_tool(
                        "robot_create_combinations",
                        {
                            "combinations": [
                                {"name": "C1", "factors": [{"case": 1, "factor": 1.4}]},
                                {"name": "C2", "factors": [{"case": 1, "factor": 1.2}]},
                            ],
                            "dry_run": False,
                        },
                    ),
                    "[2, 3]",
                ),
                assert_true(not cases_srv.Exist(2) and not cases_srv.Exist(3)),
            ),
        )

        # 4) Perfiles laminados: carga IPE 200 y falla en IPE 300 -> borra IPE 200
        labels_sec = FakeLabels()
        db = FakeDatabase("EURO", ["IPE 200", "IPE 300"])
        st_sec = type(
            "St",
            (),
            {
                "Labels": labels_sec,
                "Results": type("R", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
                "Selections": type("Sels", (), {"Create": staticmethod(lambda _t: FakeSelection()), "CreateByLabel": staticmethod(lambda _o, _l, _n: FakeSelection())})(),
            },
        )()
        with_mock(
            FakeApp(FakeProject(str(tmp / "s.rtd"), st_sec, dbs=[db])),
            tmp / "local",
            lambda _a: (
                expect_rollback(
                    lambda: call_tool("robot_add_steel_sections", {"sections": ["IPE 200", "IPE 300"], "dry_run": False}),
                    '["IPE 200"]',
                ),
                assert_true(not labels_sec.Exist("I_LT_BAR_SECTION", "IPE 200")),
            ),
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def expect_rollback(fn: Any, expected_fragment: str) -> None:
    try:
        fn()
    except ToolError as exc:
        msg = str(exc)
        assert "Para volver atrás: robot_restore_backup con " in msg, msg
        assert "rolled_back" in msg and expected_fragment in msg, msg
        return
    raise AssertionError("debía fallar y revertir")


def assert_empty(d: dict[Any, Any]) -> None:
    assert len(d) == 0, d


def assert_true(cond: bool) -> None:
    assert cond


test_rollback_bars_partial_failure()
test_rollback_nodes_panel_combos_and_steel()
print("offline_rollback_test: 2/2 correctas")
