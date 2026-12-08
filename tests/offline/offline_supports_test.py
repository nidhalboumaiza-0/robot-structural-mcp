"""Pruebas sin Robot para Fase 4: apoyos elásticos/inclinados/unidireccionales, lineales, terreno elástico y retirada.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_supports_test.py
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
            "I_LT_EDGE_SUPPORT": "I_LT_EDGE_SUPPORT",
            "I_LT_BAR_ELASTIC_GROUND": "I_LT_BAR_ELASTIC_GROUND",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
        }
    )
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotThicknessType = FakeEnumType({"I_TT_HOMOGENEOUS": "I_TT_HOMOGENEOUS"})
    IRobotThicknessUpliftType = FakeEnumType({"I_TUT_NONE": "I_TUT_NONE", "I_TUT_PLUS": "I_TUT_PLUS", "I_TUT_MINUS": "I_TUT_MINUS"})
    IRobotNodeSupportFixingDirection = FakeEnumType(
        {"I_NSFD_UX": 0, "I_NSFD_UY": 1, "I_NSFD_UZ": 2, "I_NSFD_RX": 3, "I_NSFD_RY": 4, "I_NSFD_RZ": 5}
    )
    IRobotNodeSupportOneDirectionFixingType = FakeEnumType(
        {"I_NSODFT_NONE": "I_NSODFT_NONE", "I_NSODFT_PLUS": "I_NSODFT_PLUS", "I_NSODFT_MINUS": "I_NSODFT_MINUS"}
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
    def IRobotObjEdge(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotGeoContour(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotNodeSupportData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarElasticGroundData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessHomoData(obj: Any) -> Any:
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
    def __init__(self, nums: list[int] | None = None, pool: dict[int, Any] | None = None) -> None:
        self._nums = list(nums or [])
        self._pool = pool

    @property
    def Count(self) -> int:
        return len(self._nums)

    def Get(self, idx: int) -> int:
        return self._nums[idx - 1]

    def ToText(self) -> str:
        return " ".join(str(n) for n in self._nums)

    def FromText(self, txt: str) -> None:
        pool = self._pool or {}
        nums = [int(t) for t in txt.split() if t.isdigit() and (not pool or int(t) in pool)]
        self._nums = nums

    def And(self, other: FakeSelection) -> None:
        allowed = set(other._nums)
        self._nums = [n for n in self._nums if n in allowed]


class FakeNode:
    def __init__(self, num: int, x: float, y: float, z: float) -> None:
        self.Number, self.X, self.Y, self.Z = num, float(x), float(y), float(z)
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
    def __init__(self, num: int, a: int, b: int) -> None:
        self.Number, self.StartNode, self.EndNode = num, a, b
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)


class FakeEdge:
    def __init__(self) -> None:
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)


class FakePanel:
    def __init__(self, num: int, pts: list[tuple[float, float, float]]) -> None:
        self.Number = num
        self._labels: dict[str, str] = {}
        segs = [type("Seg", (), {"P1": type("P", (), {"X": x, "Y": y, "Z": z})()})() for x, y, z in pts]
        geo = type("Geo", (), {"Type": FakeEnumVal("I_GOT_CONTOUR"), "Segments": FakeCol(segs)})()
        edges = [FakeEdge() for _ in pts]
        self.Main = type("Main", (), {"Edges": FakeCol(edges), "GetGeometry": staticmethod(lambda g=geo: g)})()

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)

    def Initialize(self) -> None:
        pass

    def Update(self) -> None:
        pass


class FakeNodeSupportData:
    def __init__(self) -> None:
        self.UX = self.UY = self.UZ = self.RX = self.RY = self.RZ = 0
        self.KX = self.KY = self.KZ = self.HX = self.HY = self.HZ = 0.0
        self.Alpha = self.Beta = self.Gamma = 0.0
        self._one_dir: dict[int, Any] = {}

    def SetOneDir(self, fd: int, sense: Any) -> None:
        self._one_dir[int(fd)] = sense

    def GetOneDir(self, fd: int) -> Any:
        return self._one_dir.get(int(fd), FakeEnumVal("I_NSODFT_NONE"))


class FakeBarGroundData:
    def __init__(self) -> None:
        self.KY = self.KZ = self.HX = 0.0


class FakeThicknessData:
    def __init__(self) -> None:
        self.ThicknessType = FakeEnumVal("I_TT_HOMOGENEOUS")
        self.MaterialName = ""
        self.ElasticFoundation = 0.0
        self.Uplift = FakeEnumVal("I_TUT_NONE")
        self.Data = type("H", (), {"ThickConst": 0.2})()


class FakeLabel:
    def __init__(self, lt: str, name: str, data: Any) -> None:
        self.Type, self.Name, self.Data = lt, name, data


def make_env(results_status: str = "I_RS_NONE") -> dict[str, Any]:
    nodes = {
        1: FakeNode(1, 0.0, 0.0, 0.0),
        2: FakeNode(2, 6.0, 0.0, 0.0),
        3: FakeNode(3, 6.0, 6.0, 0.0),
        4: FakeNode(4, 0.0, 6.0, 0.0),
    }
    bars = {1: FakeBar(1, 1, 2)}
    panels = {100: FakePanel(100, [(0.0, 0.0, 0.0), (6.0, 0.0, 0.0), (6.0, 6.0, 0.0), (0.0, 6.0, 0.0)])}
    labels_map: dict[tuple[str, str], FakeLabel] = {
        ("I_LT_MATERIAL", "H25"): FakeLabel("I_LT_MATERIAL", "H25", type("M", (), {"RO": 25000.0})()),
    }

    class FakeLabels:
        def Exist(self, lt: Any, name: str) -> int:
            return 1 if (str(lt), name) in labels_map else 0

        def IsAvailable(self, lt: Any, name: str) -> int:
            return self.Exist(lt, name)

        def IsUsed(self, lt: Any, name: str) -> int:
            return 1 if any(o.HasLabel(lt) and o.GetLabelName(lt) == name for o in [*nodes.values(), *bars.values(), *panels.values()]) else 0

        def Get(self, lt: Any, name: str) -> FakeLabel:
            return labels_map[(str(lt), name)]

        def Create(self, lt: Any, name: str) -> FakeLabel:
            key = str(lt)
            if key in ("I_LT_SUPPORT", "I_LT_EDGE_SUPPORT"):
                return FakeLabel(key, name, FakeNodeSupportData())
            if key == "I_LT_BAR_ELASTIC_GROUND":
                return FakeLabel(key, name, FakeBarGroundData())
            if key == "I_LT_PANEL_THICKNESS":
                return FakeLabel(key, name, FakeThicknessData())
            return FakeLabel(key, name, type("D", (), {})())

        def Store(self, lbl: FakeLabel) -> None:
            labels_map[(lbl.Type, lbl.Name)] = lbl

        def Delete(self, lt: Any, name: str) -> None:
            labels_map.pop((str(lt), name), None)

        def GetMany(self, lt: Any) -> FakeCol:
            return FakeCol([v for (t, _), v in labels_map.items() if t == str(lt)])

        def GetAvailableNames(self, lt: Any) -> FakeCol:
            return FakeCol([n for (t, n) in labels_map if t == str(lt)])

    def pool_for(ot: Any) -> dict[int, Any]:
        s = str(ot)
        return nodes if s == "I_OT_NODE" else (bars if s == "I_OT_BAR" else panels)

    def by_label(ot: Any, lt: Any, name: str) -> FakeSelection:
        pool = pool_for(ot)
        return FakeSelection([n for n, o in pool.items() if o.HasLabel(lt) and o.GetLabelName(lt) == name], pool)

    def create_full(ot: Any) -> FakeSelection:
        pool = pool_for(ot)
        return FakeSelection(list(pool), pool)

    st = type(
        "St", (),
        {
            "Nodes": type("N", (), {
                "Get": staticmethod(lambda n: nodes[n]),
                "Exist": staticmethod(lambda n: 1 if n in nodes else 0),
                "GetAll": staticmethod(lambda: FakeCol(list(nodes.values()))),
                "SetLabel": staticmethod(lambda sel, lt, name: [nodes[sel.Get(i)].SetLabel(lt, name) for i in range(1, sel.Count + 1)]),
            })(),
            "Bars": type("B", (), {"Get": staticmethod(lambda n: bars[n]), "Exist": staticmethod(lambda n: 1 if n in bars else 0)})(),
            "Objects": type("O", (), {"Get": staticmethod(lambda n: panels[n]), "Exist": staticmethod(lambda n: 1 if n in panels else 0)})(),
            "Labels": FakeLabels(),
            "Selections": type("S", (), {
                "Create": staticmethod(lambda ot: FakeSelection([], pool_for(ot))),
                "CreateFull": staticmethod(create_full),
                "CreateByLabel": staticmethod(by_label),
            })(),
            "Results": type("Res", (), {"Status": FakeEnumVal(results_status)})(),
        },
    )()
    proj = type("Proj", (), {"IsActive": 1, "Name": "SupMock", "FileName": r"C:\Temp\SupMock.rtd", "Structure": st, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_bytes(b"BK") or True)})()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()
    return {"app": app, "nodes": nodes, "bars": bars, "panels": panels, "labels": labels_map}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_nodal_linear_planar_and_remove() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_sup4_"))
    try:
        env = make_env()

        def run() -> None:
            # 1. Validaciones en robot_define_support
            try:
                call_tool("robot_define_support", {"name": "BAD", "uz": True, "kz_kn_m": 10000})
                raise AssertionError("Debió rechazar dirección fija y elástica a la vez")
            except ToolError:
                pass
            all_free = call_tool("robot_define_support", {"name": "LIBRE", "ux": False, "uy": False, "uz": False, "rx": False, "ry": False, "rz": False})
            assert "warning" in all_free

            # Resorte + unidireccional + inclinado 30 grados
            sp = call_tool(
                "robot_define_support",
                {"name": "RES_Z", "ux": True, "uy": True, "uz": False, "rx": False, "ry": False, "rz": False, "kz_kn_m": 10000.0, "one_way": {"UZ": "minus"}, "beta_deg": 30.0, "dry_run": False},
            )
            assert sp["applied"] and sp["support_after"]["springs"]["KZ"] == 10000.0
            assert abs(sp["support_after"]["angles_deg"]["beta"] - 30.0) < 1e-3
            assert sp["support_after"]["one_way"] == {"UZ": "minus"}

            call_tool("robot_assign_support", {"selection": "1 2", "support": "RES_Z", "dry_run": False})
            listed = call_tool("robot_list_supports", {"only_used": True})
            assert listed["items"][0]["springs"]["KZ"] == 10000.0 and listed["items"][0]["angles_deg"]["beta"] == 30.0

            # 2. Apoyo lineal en borde de panel + lecho en barra + listado de bordes en dry_run
            edges_dry = call_tool("robot_assign_line_support", {"panel_number": 100})
            assert len(edges_dry["panel_edges"]) == 4 and edges_dry["panel_edges"][0]["length_m"] == 6.0
            call_tool("robot_assign_line_support", {"support": "RES_Z", "panel_number": 100, "edge_nodes": [1, 2], "bars_selection": "1", "bar_kz_kn_m2": 25000.0, "dry_run": False})
            listed2 = call_tool("robot_list_supports", {"only_used": True})
            assert listed2["items"][0]["edges"] == [{"panel": 100, "edge": 1}]

            # 3. Terreno elástico Winkler en losa (rechaza KX/KY explícitamente; acepta Kz + uplift)
            try:
                call_tool("robot_define_elastic_ground", {"name": "BAD_G", "kz_kn_m3": 30000, "kx_kn_m3": 5000, "thickness_cm": 20})
                raise AssertionError("Debió rechazar Kx en espesor")
            except ToolError:
                pass
            call_tool("robot_define_elastic_ground", {"name": "BAL30", "kz_kn_m3": 30000.0, "thickness_cm": 20.0, "material": "H25", "uplift": "minus", "dry_run": False})
            call_tool("robot_assign_planar_support", {"selection": "100", "support": "BAL30", "dry_run": False})
            listed3 = call_tool("robot_list_supports", {"only_used": True})
            assert listed3["elastic_grounds"][0]["kz_kn_m3"] == 30000.0 and listed3["elastic_grounds"][0]["panels"] == "100"

            # 4. Retirar apoyo de un nudo -> ok; intentar dejar sin apoyos -> rechazo salvo allow_unsupported=true; delete_unused_label
            call_tool("robot_remove_support", {"nodes_selection": "2", "dry_run": False})
            assert not env["nodes"][2].HasLabel("I_LT_SUPPORT")
            rem_dry = call_tool("robot_remove_support", {"nodes_selection": "1", "panel_number": 100, "panels_selection": "100", "bars_selection": "1"})
            assert rem_dry["leaves_structure_unsupported"] and "warning" in rem_dry
            try:
                call_tool("robot_remove_support", {"nodes_selection": "1", "panel_number": 100, "panels_selection": "100", "bars_selection": "1", "dry_run": False})
                raise AssertionError("Debió rechazar dejar la estructura sin ningún apoyo")
            except ToolError:
                pass

            # Rollback si falla a mitad de retirada
            orig_remove = FakeNode.RemoveLabel
            FakeNode.RemoveLabel = lambda self, _lt: (_ for _ in ()).throw(RuntimeError("boom remove"))
            try:
                call_tool("robot_remove_support", {"nodes_selection": "1", "panel_number": 100, "panels_selection": "100", "allow_unsupported": True, "dry_run": False})
                raise AssertionError("Debió fallar RemoveLabel")
            except ToolError:
                pass
            finally:
                FakeNode.RemoveLabel = orig_remove
            assert env["nodes"][1].HasLabel("I_LT_SUPPORT")

            # Retirada definitiva con allow_unsupported=true y delete_unused_label=true
            rem_ok = call_tool(
                "robot_remove_support",
                {"nodes_selection": "1", "panel_number": 100, "panels_selection": "100", "bars_selection": "1", "allow_unsupported": True, "delete_unused_label": True, "dry_run": False},
            )
            assert rem_ok["removed_nodes"] == 1 and rem_ok["removed_edges"] == 1 and rem_ok["removed_panels"] == 1
            assert "RES_Z" in rem_ok["deleted_labels"] and ("I_LT_SUPPORT", "RES_Z") not in env["labels"]

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    test_nodal_linear_planar_and_remove()
    print("offline_supports_test: 1/1 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
