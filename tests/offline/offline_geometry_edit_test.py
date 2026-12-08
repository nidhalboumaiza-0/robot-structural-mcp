"""Pruebas sin Robot para Fase 2A: mover nudos, propiedades de barra, uniones rígidas y compatibilidades.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_geometry_edit_test.py
"""

from __future__ import annotations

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
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_SUPPORT": "I_LT_SUPPORT",
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_BAR_MATERIAL": "I_LT_BAR_MATERIAL",
            "I_LT_BAR_RELEASE": "I_LT_BAR_RELEASE",
            "I_LT_BAR_OFFSET": "I_LT_BAR_OFFSET",
            "I_LT_BAR_CABLE": "I_LT_BAR_CABLE",
            "I_LT_NODE_RIGID_LINK": "I_LT_NODE_RIGID_LINK",
            "I_LT_NODE_COMPATIBILITY": "I_LT_NODE_COMPATIBILITY",
        }
    )
    IRobotBarEndReleaseValue = FakeEnumType({"I_BERV_NONE": "I_BERV_NONE", "I_BERV_STD": "I_BERV_STD", "I_BERV_ELASTIC": "I_BERV_ELASTIC"})
    IRobotGeoCoordinateSystem = FakeEnumType({"I_GCS_LOCAL": "I_GCS_LOCAL", "I_GCS_GLOBAL": "I_GCS_GLOBAL"})
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotBarTensionCompression = FakeEnumType({"I_BTC_NONE": "I_BTC_NONE", "I_BTC_TENSION": "I_BTC_TENSION", "I_BTC_COMPRESSION": "I_BTC_COMPRESSION"})
    IRobotBarCableAssemblingParamType = FakeEnumType(
        {
            "I_BCAPT_STRESSES_SIGMA": "I_BCAPT_STRESSES_SIGMA",
            "I_BCAPT_FORCE_FO": "I_BCAPT_FORCE_FO",
            "I_BCAPT_LENGTH_L": "I_BCAPT_LENGTH_L",
            "I_BCAPT_ELONGATION_DL_RELATIVE": "I_BCAPT_ELONGATION_DL_RELATIVE",
            "I_BCAPT_ELONGATION_DL": "I_BCAPT_ELONGATION_DL",
        }
    )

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
    def IRobotGeoContour(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotSimpleCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarReleaseData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarOffsetData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarCableData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotNodeRigidLinkData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotNodeCompatibilityData(obj: Any) -> Any:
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
    def __init__(self, nums: list[int] | None = None, text: str = "") -> None:
        self._nums = list(nums or [])
        self._text = text or " ".join(str(n) for n in self._nums)

    @property
    def Count(self) -> int:
        return len(self._nums)

    def Get(self, idx: int) -> int:
        return self._nums[idx - 1]

    def ToText(self) -> str:
        return self._text


class FakeNode:
    def __init__(self, num: int, x: float, y: float, z: float, support: str | None = None, fail_x: bool = False) -> None:
        self.Number = num
        self._x, self._y, self._z = float(x), float(y), float(z)
        self._labels: dict[str, str] = {"I_LT_SUPPORT": support} if support else {}
        self.fail_x = fail_x

    @property
    def X(self) -> float:
        return self._x

    @X.setter
    def X(self, val: float) -> None:
        if self.fail_x:
            raise RuntimeError("fallo simulado al mover nudo")
        self._x = float(val)

    @property
    def Y(self) -> float:
        return self._y

    @Y.setter
    def Y(self, val: float) -> None:
        self._y = float(val)

    @property
    def Z(self) -> float:
        return self._z

    @Z.setter
    def Z(self, val: float) -> None:
        self._z = float(val)

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]


class FakeBar:
    def __init__(self, num: int, a: int, b: int, section: str = "IPE200") -> None:
        self.Number = num
        self.Name = f"B{num}"
        self.StartNode = a
        self.EndNode = b
        self.Length = 6.0
        self.StructuralType = FakeEnumVal("I_OST_BEAM")
        self.Gamma = 0.0
        self.TensionCompression = FakeEnumVal("I_BTC_NONE")
        self.TrussBar = False
        self.ReversedRelease = False
        self.ReversedOffset = False
        self._labels: dict[str, str] = {"I_LT_BAR_SECTION": section}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)

    def SetOffset(self, name: str, reverse: bool) -> None:
        self._labels["I_LT_BAR_OFFSET"] = name
        self.ReversedOffset = reverse


class FakeEndReleaseData:
    def __init__(self) -> None:
        for d in ("UX", "UY", "UZ", "RX", "RY", "RZ"):
            setattr(self, d, FakeEnumVal("I_BERV_NONE"))
        for k in ("KX", "KY", "KZ", "HX", "HY", "HZ"):
            setattr(self, k, 0.0)


class FakeReleaseData:
    def __init__(self) -> None:
        self.StartNode = FakeEndReleaseData()
        self.EndNode = FakeEndReleaseData()


class FakeEndOffsetData:
    def __init__(self) -> None:
        self.UX = self.UY = self.UZ = 0.0


class FakeOffsetData:
    def __init__(self) -> None:
        self.CoordinateSystem = FakeEnumVal("I_GCS_LOCAL")
        self.Start = FakeEndOffsetData()
        self.End = FakeEndOffsetData()


class FakeCableData:
    def __init__(self) -> None:
        self.AssemblingParam = FakeEnumVal("I_BCAPT_STRESSES_SIGMA")
        self.AssemblingParamValue = 0.0


class FakeDofData:
    def __init__(self) -> None:
        self.UX = self.UY = self.UZ = self.RX = self.RY = self.RZ = False


class FakeLabel:
    def __init__(self, lt: str, name: str, data: Any) -> None:
        self.Type = lt
        self.Name = name
        self.Data = data


class FakeLabels:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], FakeLabel] = {}

    def Exist(self, lt: Any, name: str) -> int:
        return 1 if (str(lt), name) in self._items else 0

    def Get(self, lt: Any, name: str) -> FakeLabel:
        return self._items[(str(lt), name)]

    def Create(self, lt: Any, name: str) -> FakeLabel:
        key = str(lt)
        factory = {
            "I_LT_BAR_RELEASE": FakeReleaseData,
            "I_LT_BAR_OFFSET": FakeOffsetData,
            "I_LT_BAR_CABLE": FakeCableData,
            "I_LT_NODE_RIGID_LINK": FakeDofData,
            "I_LT_NODE_COMPATIBILITY": FakeDofData,
        }[key]
        return FakeLabel(key, name, factory())

    def Store(self, label: FakeLabel) -> None:
        self._items[(label.Type, label.Name)] = label

    def Delete(self, lt: Any, name: str) -> None:
        self._items.pop((str(lt), name), None)


class FakeRigidLinks:
    def __init__(self) -> None:
        self._items: dict[int, tuple[str, str]] = {}

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        master, (slaves, lbl) = list(self._items.items())[idx - 1]
        return type("RLDef", (), {"Master": master, "Slaves": slaves, "LabelName": lbl})()

    def Set(self, master: int, slaves: str, label_name: str) -> None:
        self._items[master] = (slaves, label_name)

    def Delete(self, master: int) -> None:
        self._items.pop(master, None)


class FakeCompatibilities:
    def __init__(self) -> None:
        self._items: dict[tuple[int, int], str] = {}

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        (m, c), lbl = list(self._items.items())[idx - 1]
        return type("CpDef", (), {"Main": m, "Compatible": c, "LabelName": lbl})()

    def Set(self, main_n: int, comp_n: int, label_name: str) -> None:
        self._items[(main_n, comp_n)] = label_name

    def Delete(self, main_n: int, comp_n: int) -> None:
        self._items.pop((main_n, comp_n), None)


class FakeNodeServer:
    def __init__(self, nodes: dict[int, FakeNode]) -> None:
        self._nodes = nodes
        self.RigidLinks = FakeRigidLinks()
        self.CompatibleNodes = FakeCompatibilities()

    def Exist(self, n: int) -> int:
        return 1 if n in self._nodes else 0

    def Get(self, n: int) -> FakeNode:
        return self._nodes[n]

    def GetAll(self) -> FakeCol:
        return FakeCol(list(self._nodes.values()))

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._nodes[int(sel.Get(i))] for i in range(1, sel.Count + 1)])


class FakeBarServer:
    def __init__(self, bars: dict[int, FakeBar]) -> None:
        self._bars = bars

    def Exist(self, n: int) -> int:
        return 1 if n in self._bars else 0

    def Get(self, n: int) -> FakeBar:
        return self._bars[n]

    def GetAll(self) -> FakeCol:
        return FakeCol(list(self._bars.values()))

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._bars[int(sel.Get(i))] for i in range(1, sel.Count + 1)])


class FakePanel:
    def __init__(self, num: int, points: list[tuple[float, float, float]]) -> None:
        self.Number = num
        segs = [type("Seg", (), {"P1": type("P", (), {"X": x, "Y": y, "Z": z})()})() for x, y, z in points]
        geo = type("Geo", (), {"Type": FakeEnumVal("I_GOT_CONTOUR"), "Segments": FakeCol(segs)})()
        self.Main = type("Main", (), {"GetGeometry": staticmethod(lambda g=geo: g)})()


def make_env(results_status: str = "I_RS_AVAILABLE") -> tuple[Any, dict[int, FakeNode], dict[int, FakeBar]]:
    nodes = {
        1: FakeNode(1, 0.0, 0.0, 0.0, support="PINNED"),
        2: FakeNode(2, 6.0, 0.0, 0.0),
        3: FakeNode(3, 6.0, 4.0, 0.0),
        4: FakeNode(4, 0.0, 4.0, 0.0),
        5: FakeNode(5, 3.0, 2.0, 3.0),
    }
    bars = {
        1: FakeBar(1, 1, 2),
        2: FakeBar(2, 2, 3),
        3: FakeBar(3, 4, 5),
    }
    panels = {10: FakePanel(10, [(0.0, 4.0, 0.0), (6.0, 4.0, 0.0), (6.0, 0.0, 0.0)])}
    cases = [
        type(
            "Case1",
            (),
            {
                "Type": FakeEnumVal("I_CT_SIMPLE"),
                "Records": FakeCol(
                    [type("Rec", (), {"ObjectType": FakeEnumVal("I_OT_NODE"), "Objects": FakeSelection([2], "2")})()]
                ),
            },
        )()
    ]
    node_srv = FakeNodeServer(nodes)
    bar_srv = FakeBarServer(bars)
    labels = FakeLabels()

    def create_sel(ot: Any) -> FakeSelection:
        _ = ot
        return FakeSelection()

    def from_text(ot: Any, text: str | None) -> FakeSelection:
        s_ot = str(ot)
        if s_ot == "I_OT_PANEL":
            return FakeSelection(list(panels) if text is None else [int(x) for x in text.split() if int(x) in panels])
        pool = nodes if s_ot == "I_OT_NODE" else bars
        if not text:
            return FakeSelection(list(pool))
        out = []
        for tok in text.replace("A", " ").split():
            if tok.isdigit() and int(tok) in pool:
                out.append(int(tok))
        return FakeSelection(out, text)

    st_ref: dict[str, Any] = {}

    class Sels:
        @staticmethod
        def Create(ot: Any) -> Any:
            return create_sel(ot)

        @staticmethod
        def CreateByLabel(ot: Any, lt: Any, name: str) -> FakeSelection:
            _ = ot
            matched = [bn for bn, b in bars.items() if b.HasLabel(lt) and b.GetLabelName(lt) == name]
            return FakeSelection(matched)

    st = type(
        "St",
        (),
        {
            "Nodes": node_srv,
            "Bars": bar_srv,
            "Objects": type("Objs", (), {"GetMany": staticmethod(lambda sel: FakeCol([panels[int(sel.Get(i))] for i in range(1, sel.Count + 1)]))})(),
            "Cases": type("Cases", (), {"GetAll": staticmethod(lambda: FakeCol(cases))})(),
            "Labels": labels,
            "Selections": Sels(),
            "Results": type("Res", (), {"Status": FakeEnumVal(results_status)})(),
        },
    )()
    st_ref["st"] = st
    st.Selections.GetFromText = from_text

    # Patch Session.select via FakeSelection in selections factory? Use fake Selections.Create with FromText:
    class TextSel(FakeSelection):
        def FromText(self, txt: str) -> None:
            pool = nodes if self._ot == "I_OT_NODE" else (bars if self._ot == "I_OT_BAR" else panels)
            nums = []
            for tok in txt.split():
                if "A" in tok:
                    a, b = tok.split("A", 1)
                    nums.extend([n for n in range(int(a), int(b) + 1) if n in pool])
                elif tok.isdigit() and int(tok) in pool:
                    nums.append(int(tok))
            self._nums = nums
            self._text = txt

        def AddOne(self, n: int) -> None:
            if n not in self._nums:
                self._nums.append(n)

    def create_with_ot(ot: Any) -> TextSel:
        sel = TextSel()
        sel._ot = str(ot)
        return sel

    st.Selections.Create = staticmethod(create_with_ot)
    st.Selections.CreateFull = staticmethod(lambda ot: FakeSelection(list(nodes if str(ot) == "I_OT_NODE" else (bars if str(ot) == "I_OT_BAR" else panels))))

    proj = type(
        "Proj",
        (),
        {
            "IsActive": 1,
            "Name": "GeoMock",
            "FileName": r"C:\Temp\GeoMock.rtd",
            "Structure": st,
            "SaveToFormat": staticmethod(lambda _fmt, path: Path(path).write_bytes(b"BK") or True),
        },
    )()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()
    return app, nodes, bars


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_move_nodes() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_move_"))
    try:
        app, nodes, _ = make_env("I_RS_AVAILABLE")

        def run() -> None:
            # Validaciones básicas
            for bad in (
                {"selection": "all", "dx": 1.0},
                {"selection": "5"},
                {"selection": "5", "dx": 1.0, "x": 2.0},
                {"selection": "5", "x": 0.0, "y": 4.0, "z": 0.0},  # coincide con nudo 4
                {"selection": "5", "x": 0.0, "y": 4.0, "z": 0.0002},  # dentro de GEO_TOL
            ):
                try:
                    call_tool("robot_move_nodes", bad)
                    raise AssertionError(f"Debió fallar con {bad}")
                except ToolError:
                    pass

            # Barra de longitud nula al mover nudo 5 al origen de barra 3 (nudo 4) ya lo detecta coincidencia;
            # Probemos longitud nula explícita moviendo 2 a posición de 1 sin coincidir? Nudo 1 y 2 coincidirían.

            # Dry run en nudo 2 (cargado y vértice de panel) y nudo 1 (apoyado): lista los afectados
            plan = call_tool("robot_move_nodes", {"selection": "1 2", "dz": 0.5})
            assert plan["dry_run"] is True
            assert plan["supported_nodes"] == [1]
            assert plan["loaded_nodes"] == [2]
            assert "2" in plan["panel_contour_nodes"]
            assert plan["affected_bars"] == [1, 2]

            # Guardas en dry_run=false
            for args in (
                {"selection": "1", "dz": 0.5, "dry_run": False, "discard_results": True},
                {"selection": "2", "dz": 0.5, "allow_supported": True, "dry_run": False, "discard_results": True},
                {"selection": "2", "dz": 0.5, "allow_loaded": True, "dry_run": False, "discard_results": True},
                {"selection": "5", "dz": 0.5, "dry_run": False, "discard_results": False},
            ):
                try:
                    call_tool("robot_move_nodes", args)
                    raise AssertionError(f"Debió exigir guarda para {args}")
                except ToolError:
                    pass

            # Aplicar con allow_* y discard_results=true -> relee coordenadas
            moved = call_tool("robot_move_nodes", {"selection": "5", "x": 3.5, "z": 3.2, "dry_run": False, "discard_results": True})
            assert moved["applied"] is True and moved["nodes_after"] == [{"number": 5, "x": 3.5, "y": 2.0, "z": 3.2}]

            # Rollback si falla a mitad de múltiples nudos
            nodes[5].fail_x = True
            try:
                call_tool("robot_move_nodes", {"selection": "3 5", "dx": 1.0, "allow_panel_nodes": True, "dry_run": False, "discard_results": True})
                raise AssertionError("Debió fallar en nudo 5")
            except ToolError:
                pass
            assert nodes[3].X == 6.0  # revertido

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_bar_properties_and_readback() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_barp_"))
    try:
        app, _, bars = make_env("I_RS_NONE")

        def run() -> None:
            # Validación de mecanismo: torsión RX libre en ambos extremos (con o sin RY/RZ) o traslación libre
            for bad_rel in (
                {
                    "name": "MEC_TORSION_ONLY",
                    "start": {"RX": {"mode": "free"}},
                    "end": {"RX": {"mode": "free"}},
                },
                {
                    "name": "MEC_ROT",
                    "start": {"RX": {"mode": "free"}, "RY": {"mode": "free"}},
                    "end": {"RX": {"mode": "free"}, "RY": {"mode": "free"}},
                },
                {
                    "name": "MEC_TR",
                    "start": {"UX": {"mode": "free"}},
                    "end": {"UX": {"mode": "free"}},
                },
                {"name": "BAD_EL", "start": {"RY": {"mode": "elastic"}}},
            ):
                try:
                    call_tool("robot_define_bar_release", bad_rel)
                    raise AssertionError(f"Debió rechazar {bad_rel['name']}")
                except ToolError as exc:
                    if bad_rel["name"] in ("MEC_TORSION_ONLY", "MEC_ROT"):
                        assert "mecanismo de torsión" in str(exc)

            # Preset pinned-pinned (mantiene RX fijo -> permitido) y asignación en barra 1
            rel = call_tool("robot_define_bar_release", {"name": "ART-ART", "preset": "pinned-pinned", "selection": "1", "dry_run": False})
            assert rel["applied"] is True and rel["assigned_bars"] == 1
            assert rel["release_after"]["start"]["RY"] == "free" and rel["release_after"]["start"]["RX"] == "fixed"

            # Relajación elástica con rigidez (kN·m/rad -> N·m/rad y readback)
            el = call_tool(
                "robot_define_bar_release",
                {"name": "SEMI", "start": {"RY": {"mode": "elastic", "stiffness": 2500.0}}, "dry_run": False},
            )
            assert el["release_after"]["start"]["RY"] == {"mode": "elastic", "stiffness": 2500.0}

            # Offset local y asignación a barra 1
            off = call_tool(
                "robot_define_bar_offset",
                {"name": "OFF_5CM", "coordinate_system": "local", "start_uz": -0.05, "end_uz": -0.05, "selection": "1", "dry_run": False},
            )
            assert off["offset_after"]["coordinate_system"] == "LOCAL" and off["offset_after"]["start"] == [0.0, 0.0, -0.05]

            # Gamma + tension_only + cable
            p1 = call_tool("robot_set_bar_properties", {"selection": "1", "gamma_deg": 90.0, "behaviour": "tension_only", "dry_run": False})
            assert p1["bars_after_sample"][0]["gamma_deg"] == 90.0 and p1["bars_after_sample"][0]["tension_compression"] == "TENSION"

            try:
                call_tool("robot_set_bar_properties", {"selection": "2", "behaviour": "cable"})
                raise AssertionError("cable sin parámetro de montaje debe fallar")
            except ToolError:
                pass
            cab = call_tool(
                "robot_set_bar_properties",
                {"selection": "2", "behaviour": "cable", "cable_param": "force_kn", "cable_value": 15.0, "dry_run": False},
            )
            assert cab["bars_after_sample"][0]["cable"] == "MCP_CABLE_force_kn_15.0"

            # robot_list_bars devuelve los campos extendidos nuevos
            listed = call_tool("robot_list_bars", {"selection": "1 2"})
            b1, b2 = listed["items"][0], listed["items"][1]
            assert b1["gamma_deg"] == 90.0 and b1["release"] == "ART-ART" and b1["offset"] == "OFF_5CM"
            assert b1["tension_compression"] == "TENSION" and b2["cable"] == "MCP_CABLE_force_kn_15.0"

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_rigid_links_and_compatibilities() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_links_"))
    try:
        app, _, _ = make_env("I_RS_NONE")

        def run() -> None:
            # Validaciones de rigid_link
            for bad in (
                {"master_node": 1, "slave_nodes": [1, 2]},
                {"master_node": 1, "slave_nodes": [999]},
            ):
                try:
                    call_tool("robot_create_rigid_link", bad)
                    raise AssertionError(f"Debió fallar con {bad}")
                except ToolError:
                    pass

            rl = call_tool("robot_create_rigid_link", {"master_node": 1, "slave_nodes": [2, 3], "dry_run": False})
            assert rl["applied"] is True and rl["rigid_link_after"]["dofs"] == ["UX", "UY", "UZ", "RX", "RY", "RZ"]

            # Esclavo ya ligado a otro maestro -> rechazo
            try:
                call_tool("robot_create_rigid_link", {"master_node": 4, "slave_nodes": [2]})
                raise AssertionError("No debió permitir reutilizar esclavo 2 con otro maestro")
            except ToolError as exc:
                assert "otro nudo maestro" in str(exc)

            all_links = call_tool("robot_list_rigid_links", {})
            assert all_links["total"] == 1 and all_links["items"][0]["slave_nodes"] == [2, 3]

            # Compatibilidad nodal (si existe en esta versión) y prueba de ausencia vía core.api.unverified
            cp = call_tool("robot_create_node_compatibility", {"main_node": 4, "compatible_node": 5, "dofs": ["UX", "UY"], "dry_run": False})
            assert cp["compatibility_after"]["dofs"] == ["UX", "UY"]
            cp_list = call_tool("robot_list_node_compatibilities", {})
            assert cp_list["total"] == 1

            delattr(app.Project.Structure.Nodes, "CompatibleNodes")
            try:
                call_tool("robot_list_node_compatibilities", {})
                raise AssertionError("Debió traducir falta de CompatibleNodes")
            except ToolError as exc:
                assert "Esta versión de Robot no expone IRobotNodeServer.CompatibleNodes en la API." in str(exc)

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    tests = (test_move_nodes, test_bar_properties_and_readback, test_rigid_links_and_compatibilities)
    for fn in tests:
        fn()
    print(f"offline_geometry_edit_test: {len(tests)}/{len(tests)} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
