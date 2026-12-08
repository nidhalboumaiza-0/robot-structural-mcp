"""Pruebas sin Robot para Fase 2C (generadores puros y robot_generate_structure).

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_generators_test.py
"""

from __future__ import annotations

import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from robot_structural_mcp import server  # noqa: E402
from robot_structural_mcp.engineering import generators as gen  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotComponentType = FakeEnumType({"I_CT_POINTS_ARRAY": 1})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotObjectStructuralType = FakeEnumType(
        {"I_OST_BEAM": "I_OST_BEAM", "I_OST_COLUMN": "I_OST_COLUMN", "I_OST_SLAB": "I_OST_SLAB", "I_OST_WALL": "I_OST_WALL"}
    )
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_SUPPORT": "I_LT_SUPPORT",
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_BAR_MATERIAL": "I_LT_BAR_MATERIAL",
            "I_LT_BAR_RELEASE": "I_LT_BAR_RELEASE",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
        }
    )
    IRobotBarEndReleaseValue = FakeEnumType({"I_BERV_NONE": "I_BERV_NONE", "I_BERV_STD": "I_BERV_STD", "I_BERV_ELASTIC": "I_BERV_ELASTIC"})
    IRobotBarSectionDataValue = FakeEnumType({"I_BSDV_AX": 1})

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
    def IRobotBarSectionData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotMaterialData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarReleaseData(obj: Any) -> Any:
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


class FakePointsArray:
    def __init__(self) -> None:
        self.pts: list[tuple[float, float, float]] = []

    def SetSize(self, n: int) -> None:
        self.pts = [(0.0, 0.0, 0.0)] * n

    def Set(self, idx: int, x: float, y: float, z: float) -> None:
        self.pts[idx - 1] = (float(x), float(y), float(z))


class FakeSelection:
    def __init__(self, nums: list[int] | None = None) -> None:
        self._nums = list(nums or [])

    @property
    def Count(self) -> int:
        return len(self._nums)

    def Get(self, idx: int) -> int:
        return self._nums[idx - 1]

    def AddOne(self, n: int) -> None:
        if n not in self._nums:
            self._nums.append(n)


class FakeNode:
    def __init__(self, num: int, x: float, y: float, z: float) -> None:
        self.Number = num
        self.X, self.Y, self.Z = float(x), float(y), float(z)
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)


class FakeBar:
    def __init__(self, num: int, a: int, b: int, nodes: dict[int, FakeNode]) -> None:
        self.Number = num
        self.StartNode, self.EndNode = a, b
        self._nodes = nodes
        self.Gamma = 0.0
        self.StructuralType = FakeEnumVal("I_OST_BEAM")
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name


class FakePanel:
    def __init__(self, num: int, pts: list[tuple[float, float, float]]) -> None:
        self.Number = num
        self._pts = list(pts)
        self.StructuralType = FakeEnumVal("I_OST_SLAB")
        self.Main = type("Main", (), {"Attribs": type("Attribs", (), {"Meshed": 1})()})()
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def Initialize(self) -> None:
        pass

    def Update(self) -> None:
        pass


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


class FakeLabel:
    def __init__(self, lt: str, name: str, data: Any) -> None:
        self.Type, self.Name, self.Data = lt, name, data


class FakeLabels:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], FakeLabel] = {}

    def Exist(self, lt: Any, name: str) -> int:
        return 1 if (str(lt), name) in self._items else 0

    def IsAvailable(self, lt: Any, name: str) -> int:
        return self.Exist(lt, name)

    def Get(self, lt: Any, name: str) -> FakeLabel:
        return self._items[(str(lt), name)]

    def Create(self, lt: Any, name: str) -> FakeLabel:
        data = FakeReleaseData() if str(lt) == "I_LT_BAR_RELEASE" else type("D", (), {})()
        return FakeLabel(str(lt), name, data)

    def Store(self, lbl: FakeLabel) -> None:
        self._items[(lbl.Type, lbl.Name)] = lbl

    def Delete(self, lt: Any, name: str) -> None:
        self._items.pop((str(lt), name), None)


def make_env() -> dict[str, Any]:
    nodes: dict[int, FakeNode] = {}
    bars: dict[int, FakeBar] = {}
    panels: dict[int, FakePanel] = {}
    labels = FakeLabels()
    labels.Store(FakeLabel("I_LT_MATERIAL", "S275", type("Mat", (), {"RO": 7850.0 * 9.81})()))
    labels.Store(FakeLabel("I_LT_SUPPORT", "EMPOTRADO", type("Sup", (), {})()))
    labels.Store(FakeLabel("I_LT_PANEL_THICKNESS", "LOSA20", type("Thk", (), {})()))
    labels.Store(FakeLabel("I_LT_PANEL_THICKNESS", "MURO25", type("Thk", (), {})()))
    for name, ax in (("HEA 200", 53.8e-4), ("IPE 300", 53.8e-4), ("IPE 200", 28.5e-4), ("UPN 120", 17.0e-4)):
        sec_data = type("Sec", (), {"IsConcrete": False, "MaterialName": "S275", "GetValue": staticmethod(lambda _k, a=ax: a)})()
        labels.Store(FakeLabel("I_LT_BAR_SECTION", name, sec_data))

    node_srv = type(
        "NodeSrv", (),
        {
            "FreeNumber": property(lambda _s: max(nodes, default=0) + 1),
            "Exist": staticmethod(lambda n: 1 if n in nodes else 0),
            "Create": staticmethod(lambda n, x, y, z: nodes.__setitem__(n, FakeNode(n, x, y, z))),
            "Get": staticmethod(lambda n: nodes[n]),
            "GetAll": staticmethod(lambda: FakeCol(list(nodes.values()))),
            "DeleteMany": staticmethod(lambda sel: [nodes.pop(sel.Get(i), None) for i in range(1, sel.Count + 1)]),
        },
    )()
    bar_srv = type(
        "BarSrv", (),
        {
            "FreeNumber": property(lambda _s: max(bars, default=0) + 1),
            "Exist": staticmethod(lambda n: 1 if n in bars else 0),
            "Create": staticmethod(lambda n, a, b: bars.__setitem__(n, FakeBar(n, a, b, nodes))),
            "Get": staticmethod(lambda n: bars[n]),
            "GetAll": staticmethod(lambda: FakeCol(list(bars.values()))),
            "DeleteMany": staticmethod(lambda sel: [bars.pop(sel.Get(i), None) for i in range(1, sel.Count + 1)]),
        },
    )()
    obj_srv = type(
        "ObjSrv", (),
        {
            "FreeNumber": property(lambda _s: max(panels, default=0) + 1),
            "Exist": staticmethod(lambda n: 1 if n in panels else 0),
            "CreateContour": staticmethod(lambda n, arr: panels.__setitem__(n, FakePanel(n, arr.pts))),
            "Get": staticmethod(lambda n: panels[n]),
            "DeleteMany": staticmethod(lambda sel: [panels.pop(sel.Get(i), None) for i in range(1, sel.Count + 1)]),
        },
    )()
    st = type(
        "St", (),
        {
            "Nodes": node_srv, "Bars": bar_srv, "Objects": obj_srv, "Labels": labels,
            "Selections": type("Sels", (), {"Create": staticmethod(lambda _ot: FakeSelection())})(),
            "Results": type("Res", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
        },
    )()
    proj = type("Proj", (), {"IsActive": 1, "Name": "GenMock", "FileName": r"C:\Temp\GenMock.rtd", "Structure": st, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_bytes(b"BK") or True)})()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj, "CmpntFactory": type("Fac", (), {"Create": staticmethod(lambda _t: FakePointsArray())})()})()
    return {"app": app, "nodes": nodes, "bars": bars, "panels": panels, "labels": labels}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_pure_generators() -> None:
    # 1. Frame 3D 2x1x3 -> exact 24 nudos, 18 pilares, 21 vigas
    f3 = gen.generate_frame_3d([5.0, 6.0], [4.0], [3.0, 3.0, 3.0])
    assert len(f3["nodes"]) == 24 and len(f3["supports"]) == 6
    assert sum(b["role"] == "column" for b in f3["bars"]) == 18
    assert sum(b["role"] == "beam" for b in f3["bars"]) == 21

    # 2. Nave a dos aguas de 4 vanos -> 5 pórticos (5*2 = 10 apoyos, 5*2*(cols por cartela/carril))
    pf = gen.generate_portal_frame(span=20.0, eaves_height=6.0, ridge_height=8.0, bay_spacing=5.0, n_bays=4, purlin_spacing=2.5, wall_rail_spacing=3.0, haunch_length=2.0)
    assert len(pf["supports"]) == 10  # 5 pórticos x 2 bases
    assert any(b["role"] == "purlin" for b in pf["bars"])
    assert any(b["role"] == "wall_rail" for b in pf["bars"])
    # Con pendiente en grados en lugar de ridge_height: tan(11.3099°)*10 = 2 -> ridge=8
    pf_deg = gen.generate_portal_frame(span=20.0, eaves_height=6.0, roof_pitch_deg=math.degrees(math.atan(0.2)), bay_spacing=5.0, n_bays=4)
    assert max(pt[2] for pt in pf_deg["nodes"]) == 8.0

    # 3. Cerchas: Pratt n=6 -> 4n-3 = 21 barras, 12 nudos; Howe=21; Warren=23; Warren_vertical=35
    pratt = gen.generate_truss("pratt", 18.0, 2.0, 6)
    assert len(pratt["bars"]) == 4 * 6 - 3 and len(pratt["nodes"]) == 12
    assert len(gen.generate_truss("howe", 18.0, 2.0, 6)["bars"]) == 21
    assert len(gen.generate_truss("warren", 18.0, 2.0, 6)["bars"]) == 4 * 6 - 1
    assert len(gen.generate_truss("warren_vertical", 18.0, 2.0, 6)["bars"]) == 6 * 6 - 1
    pratt_pitched = gen.generate_truss("pratt", 12.0, 1.5, 4, roof_slope=15.0)
    assert max(pt[2] for pt in pratt_pitched["nodes"]) > 1.5

    # 4. Edificio 2x1x2 con losas y muros X:0 + Y:1 -> 4 losas + (1*2 + 2*2) = 6 muros
    bld = gen.generate_building([5.0, 5.0], [4.0], [3.0, 3.0], slab_thickness="LOSA20", wall_grid_lines=["X:0", "Y:1"], wall_thickness="MURO25")
    assert len(bld["panels"]) == 10
    assert sum(p["role"] == "slab" for p in bld["panels"]) == 4
    assert sum(p["role"] == "wall" for p in bld["panels"]) == 6


def test_tool_generate_and_weights() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_gen_"))
    try:
        env = make_env()

        def run() -> None:
            # Dry run frame_3d con peso metálico calculado (18 pilares * 3 m * 53.8e-4 * 7850 = 2280.58 kg)
            dry = call_tool(
                "robot_generate_structure",
                {
                    "type": "frame_3d",
                    "parameters": {"spans_x": [5.0, 6.0], "spans_y": [4.0], "storey_heights": [3.0, 3.0, 3.0]},
                    "sections": {"column": "HEA 200", "beam": "IPE 300"},
                    "support": "EMPOTRADO",
                    "releases": {"beam": "pinned-pinned"},
                },
            )
            assert dry["dry_run"] and dry["total_nodes"] == 24 and dry["total_bars"] == 39
            assert abs(dry["length_by_role_m"]["column"] - 54.0) < 1e-6
            assert abs(dry["length_by_role_m"]["beam"] - 102.0) < 1e-6
            expected_col_wt = round(54.0 * 53.8e-4 * 7850.0, 2)
            assert abs(dry["estimated_steel_weight_kg"]["column"] - expected_col_wt) < 0.1

            # Sección inexistente -> rechazo con hint
            try:
                call_tool("robot_generate_structure", {"type": "truss", "parameters": {"type": "pratt", "span": 12, "height": 1.5, "n_panels": 4}, "sections": {"chord_top": "NO_EXISTE"}})
                raise AssertionError("Debió rechazar sección inexistente")
            except ToolError as exc:
                assert "robot_add_steel_sections" in str(exc)

            # Aplicar frame_3d + edificio desplazado con paneles
            res = call_tool(
                "robot_generate_structure",
                {
                    "type": "frame_3d",
                    "parameters": {"spans_x": [5.0, 6.0], "spans_y": [4.0], "storey_heights": [3.0, 3.0, 3.0]},
                    "sections": {"column": "HEA 200", "beam": "IPE 300"},
                    "support": "EMPOTRADO",
                    "releases": {"beam": "pinned-pinned"},
                    "dry_run": False,
                },
            )
            assert res["created_nodes"] == 24 and res["created_bars"] == 39 and res["assigned_supports"] == 6
            assert env["nodes"][1].GetLabelName("I_LT_SUPPORT") == "EMPOTRADO"
            rel_beam = next(b for b in env["bars"].values() if str(b.StructuralType) == "I_OST_BEAM")
            assert rel_beam.GetLabelName("I_LT_BAR_RELEASE") == "GEN_PINNED_PINNED"

            # Solape sin merge_existing -> rechazo; con merge_existing=true -> reutiliza nudos y barras
            try:
                call_tool("robot_generate_structure", {"type": "frame_3d", "parameters": {"spans_x": [5.0, 6.0], "spans_y": [4.0], "storey_heights": [3.0, 3.0, 3.0]}})
                raise AssertionError("Debió rechazar barras solapadas")
            except ToolError:
                pass
            merged = call_tool(
                "robot_generate_structure",
                {"type": "frame_3d", "parameters": {"spans_x": [5.0, 6.0], "spans_y": [4.0], "storey_heights": [3.0, 3.0, 3.0]}, "merge_existing": True},
            )
            assert merged["total_nodes"] == 0 and merged["total_bars"] == 0 and merged["reused_nodes"] == 24 and merged["reused_bars"] == 39

            # Edificio en origin=(20,0,0) con losas y muros + rollback al fallar creación de panel
            orig_create_contour = env["app"].Project.Structure.Objects.CreateContour
            env["app"].Project.Structure.Objects.CreateContour = lambda _n, _a: (_ for _ in ()).throw(RuntimeError("panel fail"))
            try:
                call_tool(
                    "robot_generate_structure",
                    {
                        "type": "building",
                        "parameters": {"spans_x": [5.0], "spans_y": [4.0], "storey_heights": [3.0], "slab_thickness": "LOSA20", "wall_grid_lines": ["X:0"], "wall_thickness": "MURO25"},
                        "origin": {"x": 20.0, "y": 0.0, "z": 0.0},
                        "dry_run": False,
                    },
                )
                raise AssertionError("Debió fallar al crear paneles")
            except ToolError:
                pass
            finally:
                env["app"].Project.Structure.Objects.CreateContour = orig_create_contour
            assert len(env["nodes"]) == 24 and len(env["bars"]) == 39 and len(env["panels"]) == 0

            ok_bld = call_tool(
                "robot_generate_structure",
                {
                    "type": "building",
                    "parameters": {"spans_x": [5.0], "spans_y": [4.0], "storey_heights": [3.0], "slab_thickness": "LOSA20", "wall_grid_lines": ["X:0"], "wall_thickness": "MURO25"},
                    "origin": {"x": 20.0, "y": 0.0, "z": 0.0},
                    "dry_run": False,
                },
            )
            assert ok_bld["created_panels"] == 2
            assert any(str(p.StructuralType) == "I_OST_WALL" for p in env["panels"].values())
            assert any(str(p.StructuralType) == "I_OST_SLAB" for p in env["panels"].values())

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    test_pure_generators()
    test_tool_generate_and_weights()
    print("offline_generators_test: 2/2 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
