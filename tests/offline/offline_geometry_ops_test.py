"""Pruebas sin Robot para Fase 2B: copia, transformación, división/intersección de barras y paneles.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_geometry_ops_test.py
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
    IRobotObjectStructuralType = FakeEnumType({"I_OST_BEAM": "I_OST_BEAM", "I_OST_SLAB": "I_OST_SLAB", "I_OST_WALL": "I_OST_WALL"})
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_SUPPORT": "I_LT_SUPPORT",
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_BAR_MATERIAL": "I_LT_BAR_MATERIAL",
            "I_LT_BAR_RELEASE": "I_LT_BAR_RELEASE",
            "I_LT_BAR_OFFSET": "I_LT_BAR_OFFSET",
            "I_LT_BAR_CABLE": "I_LT_BAR_CABLE",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
            "I_LT_PANEL_CALC_MODEL": "I_LT_PANEL_CALC_MODEL",
        }
    )
    IRobotBarEndReleaseValue = FakeEnumType({"I_BERV_NONE": "I_BERV_NONE", "I_BERV_STD": "I_BERV_STD", "I_BERV_ELASTIC": "I_BERV_ELASTIC"})
    IRobotBarTensionCompression = FakeEnumType({"I_BTC_NONE": "I_BTC_NONE"})
    IRobotBarForceConcentrateRecordValues = FakeEnumType({"I_BFCRV_FX": 0, "I_BFCRV_FZ": 2, "I_BFCRV_X": 6, "I_BFCRV_REL": 13})
    IRobotBarTrapezoidaleRecordValues = FakeEnumType({"I_BTRV_RELATIVE": 13})
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotThicknessType = FakeEnumType({"I_TT_HOMOGENEOUS": "I_TT_HOMOGENEOUS", "I_TT_ORTHOTROPIC": "I_TT_ORTHOTROPIC"})
    IRobotThicknessOrthoType = FakeEnumType({"I_TOT_ONE_SIDED_UNIDIR_RIBS": "I_TOT_ONE_SIDED_UNIDIR_RIBS"})
    IRobotThicknessOrthoDirType = FakeEnumType({"I_TODT_DIR_X": "I_TODT_DIR_X", "I_TODT_DIR_Y": "I_TODT_DIR_Y"})
    IRobotPanelCalcModelFinElemType = FakeEnumType({"I_PCMFET_SHELL": "I_PCMFET_SHELL", "I_PCMFET_PLATE": "I_PCMFET_PLATE", "I_PCMFET_MEMBRANE": "I_PCMFET_MEMBRANE", "I_PCMFET_NONE": "I_PCMFET_NONE"})
    IRobotPanelCalcModelLoadTransfer = FakeEnumType({"I_PCMLT_FEM": "I_PCMLT_FEM", "I_PCMLT_SIMPLIFIED_ONE_WAY": "I_PCMLT_SIMPLIFIED_ONE_WAY", "I_PCMLT_SIMPLIFIED_TWO_WAY": "I_PCMLT_SIMPLIFIED_TWO_WAY"})
    IRobotPanelCalcModelDiaphragm = FakeEnumType({"I_PCMD_NONE": "I_PCMD_NONE", "I_PCMD_RIGID": "I_PCMD_RIGID", "I_PCMD_FLEXIBLE": "I_PCMD_FLEXIBLE"})
    IRobotMeshGenerationType = FakeEnumType({"I_MGT_ELEMENT_SIZE": "I_MGT_ELEMENT_SIZE", "I_MGT_AUTOMATIC": "I_MGT_AUTOMATIC"})
    IRobotMeshMethodType = FakeEnumType({"I_MMT_DELAUNAY": "I_MMT_DELAUNAY", "I_MMT_COONS": "I_MMT_COONS"})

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
    def IRobotPointsArray(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotSimpleCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordCommon(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarReleaseData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessHomoData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessOrthoData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotPanelCalcModelData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordBarTrapezoidal(obj: Any) -> Any:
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
        nums = []
        for tok in txt.split():
            if "A" in tok:
                a, b = tok.split("A", 1)
                nums.extend([n for n in range(int(a), int(b) + 1) if n in pool])
            elif tok.isdigit() and (not pool or int(tok) in pool):
                nums.append(int(tok))
        self._nums = nums

    def AddOne(self, n: int) -> None:
        if n not in self._nums:
            self._nums.append(n)

    def Clear(self) -> None:
        self._nums = []


class FakeNode:
    def __init__(self, num: int, x: float, y: float, z: float, support: str | None = None) -> None:
        self.Number = num
        self.X, self.Y, self.Z = float(x), float(y), float(z)
        self._labels: dict[str, str] = {"I_LT_SUPPORT": support} if support else {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name


class FakeBar:
    def __init__(self, num: int, a: int, b: int, nodes: dict[int, FakeNode]) -> None:
        self.Number = num
        self.Name = ""
        self.StartNode, self.EndNode = a, b
        self._nodes = nodes
        self.StructuralType = FakeEnumVal("I_OST_BEAM")
        self.Gamma = 0.0
        self.TrussBar = False
        self.TensionCompression = FakeEnumVal("I_BTC_NONE")
        self.ReversedRelease = False
        self.ReversedOffset = False
        self._labels: dict[str, str] = {}

    @property
    def Length(self) -> float:
        pa, pb = self._nodes[self.StartNode], self._nodes[self.EndNode]
        return math.dist((pa.X, pa.Y, pa.Z), (pb.X, pb.Y, pb.Z))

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


class FakePanel:
    def __init__(self, num: int, pts: list[tuple[float, float, float]], meshed: int = 1) -> None:
        self.Number = num
        self.Name = ""
        self.StructuralType = FakeEnumVal("I_OST_SLAB")
        self._labels: dict[str, str] = {}
        self._pts = list(pts)
        segs = [type("Seg", (), {"P1": type("P", (), {"X": x, "Y": y, "Z": z})()})() for x, y, z in pts]
        geo = type("Geo", (), {"Type": FakeEnumVal("I_GOT_CONTOUR"), "Segments": FakeCol(segs)})()
        attribs = type("Attribs", (), {"Meshed": meshed})()
        self.Main = type("Main", (), {"Attribs": attribs, "GetGeometry": staticmethod(lambda g=geo: g)})()
        gen = type("Gen", (), {"Type": FakeEnumVal("I_MGT_AUTOMATIC"), "ElementSize": 0.0})()
        meth = type("Meth", (), {"Method": FakeEnumVal("I_MMT_DELAUNAY")})()
        surf = type("Surf", (), {"Generation": gen, "Method": meth})()
        self.Mesh = type("Mesh", (), {"Params": type("MP", (), {"SurfaceParams": surf})()})()

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def GetLabel(self, lt: Any) -> Any:
        return self._labels_srv.Get(lt, self._labels[str(lt)])

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name

    def RemoveLabel(self, lt: Any) -> None:
        self._labels.pop(str(lt), None)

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


class FakeThicknessData:
    def __init__(self) -> None:
        self.ThicknessType = FakeEnumVal("I_TT_HOMOGENEOUS")
        self.MaterialName = ""
        self.Data = type(
            "ThkInner",
            (),
            {
                "ThickConst": 0.2,
                "Type": FakeEnumVal("I_TOT_ONE_SIDED_UNIDIR_RIBS"),
                "DirType": FakeEnumVal("I_TODT_DIR_X"),
                "H": 0.0, "HA": 0.0, "HB": 0.0, "HC": 0.0, "A": 0.0, "A1": 0.0, "A2": 0.0, "B": 0.0, "B1": 0.0,
            },
        )()


class FakeCalcModelData:
    def __init__(self) -> None:
        self.FinElemType = FakeEnumVal("I_PCMFET_SHELL")
        self.LoadTransfer = FakeEnumVal("I_PCMLT_FEM")
        self.Diaphragm = FakeEnumVal("I_PCMD_NONE")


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

    def IsUsed(self, lt: Any, name: str) -> int:
        return 0

    def Get(self, lt: Any, name: str) -> FakeLabel:
        return self._items[(str(lt), name)]

    def Create(self, lt: Any, name: str) -> FakeLabel:
        key = str(lt)
        factory = {
            "I_LT_BAR_RELEASE": FakeReleaseData,
            "I_LT_PANEL_THICKNESS": FakeThicknessData,
            "I_LT_PANEL_CALC_MODEL": FakeCalcModelData,
        }.get(key, lambda: type("D", (), {"MaterialName": ""})())
        return FakeLabel(key, name, factory())

    def Store(self, lbl: FakeLabel) -> None:
        self._items[(lbl.Type, lbl.Name)] = lbl

    def Delete(self, lt: Any, name: str) -> None:
        self._items.pop((str(lt), name), None)


class FakeLoadRecord:
    def __init__(
        self,
        ltype: str,
        obj_type: str,
        objs: list[int],
        vals: dict[int, float],
        points: list[tuple[float, float, float, float]] | None = None,
    ) -> None:
        self.Type = FakeEnumVal(ltype)
        self.ObjectType = FakeEnumVal(obj_type)
        self.IsAutoGenerated = False
        self.Description = ""
        self.Objects = FakeSelection(objs)
        self._vals = dict(vals)
        self._pts: list[tuple[float, float, float, float]] = list(points or [])

    @property
    def PointCount(self) -> int:
        return len(self._pts)

    @PointCount.setter
    def PointCount(self, count: int) -> None:
        self._pts = [(0.0, 0.0, 0.0, 0.0)] * int(count)

    def GetPoint(self, idx: int, px: float, py: float, pz: float, x: float) -> tuple[float, float, float, float]:
        _ = px, py, pz, x
        return self._pts[idx - 1]

    def SetPoint(self, idx: int, px: float, py: float, pz: float, x: float) -> None:
        self._pts[idx - 1] = (float(px), float(py), float(pz), float(x))

    def GetValue(self, k: int) -> float:
        return self._vals.get(k, 0.0)

    def SetValue(self, k: int, v: float) -> None:
        self._vals[k] = float(v)


class FakeRecordMngr:
    def __init__(self, recs: list[FakeLoadRecord] | None = None) -> None:
        self._recs = list(recs or [])

    @property
    def Count(self) -> int:
        return len(self._recs)

    def Get(self, idx: int) -> FakeLoadRecord:
        return self._recs[idx - 1]

    def New(self, ltype: Any) -> int:
        lt_s = str(ltype)
        ot_s = "I_OT_NODE" if "NODE" in lt_s else "I_OT_BAR"
        self._recs.append(FakeLoadRecord(lt_s, ot_s, [], {}))
        return len(self._recs)

    def Delete(self, idx: int) -> None:
        self._recs.pop(idx - 1)


class FakeSimpleCase:
    def __init__(self, num: int, name: str, recs: list[FakeLoadRecord] | None = None) -> None:
        self.Number = num
        self.Name = name
        self.Type = FakeEnumVal("I_CT_SIMPLE")
        self.Records = FakeRecordMngr(recs)


class FakeNodeServer:
    def __init__(self, nodes: dict[int, FakeNode]) -> None:
        self._nodes = nodes

    @property
    def FreeNumber(self) -> int:
        return max(self._nodes, default=0) + 1

    def Exist(self, n: int) -> int:
        return 1 if n in self._nodes else 0

    def Create(self, n: int, x: float, y: float, z: float) -> None:
        self._nodes[n] = FakeNode(n, x, y, z)

    def Get(self, n: int) -> FakeNode:
        return self._nodes[n]

    def GetAll(self) -> FakeCol:
        return FakeCol(list(self._nodes.values()))

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._nodes[int(sel.Get(i))] for i in range(1, sel.Count + 1)])

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._nodes.pop(int(sel.Get(i)), None)


class FakeBarServer:
    def __init__(self, bars: dict[int, FakeBar], nodes: dict[int, FakeNode]) -> None:
        self._bars = bars
        self._nodes = nodes

    @property
    def FreeNumber(self) -> int:
        return max(self._bars, default=0) + 1

    def Exist(self, n: int) -> int:
        return 1 if n in self._bars else 0

    def Create(self, n: int, a: int, b: int) -> None:
        self._bars[n] = FakeBar(n, a, b, self._nodes)

    def Get(self, n: int) -> FakeBar:
        return self._bars[n]

    def GetAll(self) -> FakeCol:
        return FakeCol(list(self._bars.values()))

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._bars[int(sel.Get(i))] for i in range(1, sel.Count + 1)])

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._bars.pop(int(sel.Get(i)), None)


class FakeObjServer:
    def __init__(self, panels: dict[int, FakePanel], labels: FakeLabels) -> None:
        self._panels = panels
        self._labels = labels

    @property
    def FreeNumber(self) -> int:
        return max(self._panels, default=99) + 1

    def Exist(self, n: int) -> int:
        return 1 if n in self._panels else 0

    def CreateContour(self, n: int, arr: FakePointsArray) -> None:
        p = FakePanel(n, arr.pts)
        p._labels_srv = self._labels
        self._panels[n] = p

    def Get(self, n: int) -> FakePanel:
        p = self._panels[n]
        p._labels_srv = self._labels
        return p

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self.Get(int(sel.Get(i))) for i in range(1, sel.Count + 1)])

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._panels.pop(int(sel.Get(i)), None)


def make_env(results_status: str = "I_RS_NONE") -> dict[str, Any]:
    nodes = {
        1: FakeNode(1, 0.0, 0.0, 0.0, support="PINNED"),
        2: FakeNode(2, 6.0, 0.0, 0.0, support="PINNED"),
        3: FakeNode(3, 0.0, 4.0, 0.0),
        4: FakeNode(4, 6.0, 4.0, 0.0),
    }
    bars = {
        1: FakeBar(1, 1, 2, nodes),
        2: FakeBar(2, 1, 4, nodes),
        3: FakeBar(3, 2, 3, nodes),
    }
    labels = FakeLabels()
    labels.Store(FakeLabel("I_LT_MATERIAL", "H25", type("MD", (), {})()))
    thk = FakeLabel("I_LT_PANEL_THICKNESS", "LOSA20", FakeThicknessData())
    thk.Data.MaterialName = "H25"
    labels.Store(thk)

    rel_lbl = FakeLabel("I_LT_BAR_RELEASE", "ART-ART", FakeReleaseData())
    rel_lbl.Data.StartNode.RY = FakeEnumVal("I_BERV_STD")
    rel_lbl.Data.EndNode.RZ = FakeEnumVal("I_BERV_STD")
    labels.Store(rel_lbl)
    bars[1].SetLabel("I_LT_BAR_RELEASE", "ART-ART")
    bars[1].SetLabel("I_LT_BAR_SECTION", "IPE200")
    bars[1].Gamma = 15.0

    recs = [
        FakeLoadRecord("I_LRT_BAR_UNIFORM", "I_OT_BAR", [1], {2: -10000.0}),
        FakeLoadRecord("I_LRT_BAR_FORCE_CONCENTRATED", "I_OT_BAR", [1], {2: -5000.0, 6: 0.5, 13: 1.0}),
        FakeLoadRecord("I_LRT_NODE_FORCE", "I_OT_NODE", [2], {2: -8000.0}),
    ]
    cases = [FakeSimpleCase(1, "C1", recs)]
    panels = {100: FakePanel(100, [(0.0, 0.0, 0.0), (6.0, 0.0, 0.0), (6.0, 4.0, 0.0), (0.0, 4.0, 0.0)])}
    storeys = [
        type("St1", (), {"Name": "P1", "Level": 0.0, "Height": 3.0, "TopLevel": 3.0})(),
        type("St2", (), {"Name": "P2", "Level": 3.0, "Height": 3.0, "TopLevel": 6.0})(),
    ]
    node_srv = FakeNodeServer(nodes)
    bar_srv = FakeBarServer(bars, nodes)
    obj_srv = FakeObjServer(panels, labels)

    def create_sel(ot: Any) -> FakeSelection:
        pool = nodes if str(ot) == "I_OT_NODE" else (bars if str(ot) == "I_OT_BAR" else panels)
        return FakeSelection([], pool)

    def create_full(ot: Any) -> FakeSelection:
        pool = nodes if str(ot) == "I_OT_NODE" else (bars if str(ot) == "I_OT_BAR" else panels)
        return FakeSelection(list(pool), pool)

    def by_label(ot: Any, lt: Any, name: str) -> FakeSelection:
        _ = ot
        matched = [pn for pn, p in panels.items() if p.HasLabel(lt) and p.GetLabelName(lt) == name]
        return FakeSelection(matched, panels)

    st = type(
        "St",
        (),
        {
            "Nodes": node_srv,
            "Bars": bar_srv,
            "Objects": obj_srv,
            "Cases": type("Cases", (), {"GetAll": staticmethod(lambda: FakeCol(cases))})(),
            "Storeys": FakeCol(storeys),
            "Labels": labels,
            "Selections": type("Sels", (), {"Create": staticmethod(create_sel), "CreateFull": staticmethod(create_full), "CreateByLabel": staticmethod(by_label)})(),
            "Results": type("Res", (), {"Status": FakeEnumVal(results_status)})(),
        },
    )()
    proj = type("Proj", (), {"IsActive": 1, "Name": "OpsMock", "FileName": r"C:\Temp\OpsMock.rtd", "Structure": st, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_bytes(b"BK") or True)})()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj, "CmpntFactory": type("Fac", (), {"Create": staticmethod(lambda _t: FakePointsArray())})()})()
    return {"app": app, "nodes": nodes, "bars": bars, "panels": panels, "cases": cases, "labels": labels}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_copy_and_transform() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_copy_"))
    try:
        env = make_env()

        def run() -> None:
            # 1. Copy 1-bar frame up 3 m x 2 copies with coincident merge check
            plan = call_tool("robot_copy_elements", {"bars_selection": "1", "dz": 3.0, "n_copies": 2, "copy_supports": True, "copy_loads": True})
            assert plan["method"] == "python" and len(plan["nodes_to_create"]) == 4 and len(plan["bars_to_create"]) == 2
            res = call_tool("robot_copy_elements", {"bars_selection": "1", "dz": 3.0, "n_copies": 2, "copy_supports": True, "copy_loads": True, "dry_run": False})
            assert res["created_nodes"] == 4 and res["created_bars"] == 2 and res["copied_load_records"] == 6
            assert env["nodes"][5].HasLabel("I_LT_SUPPORT")  # apoyo copiado

            # Copiar otra barra hacia coordenadas ya existentes en nudos 5,6 reutiliza sin duplicar
            reuse = call_tool("robot_copy_elements", {"bars_selection": "1", "dz": 3.0, "dry_run": False})
            assert reuse["created_nodes"] == 0 and reuse["reused_nodes"] == 2

            # 2. Rotar 90° Z respecto a (0,0,0) el nudo 2 (6,0,0) -> (0,6,0) como copia y en el sitio
            rot = call_tool(
                "robot_transform_elements",
                {"mode": "rotate", "copy": True, "nodes_selection": "2", "origin": {"x": 0, "y": 0, "z": 0}, "axis": {"x": 0, "y": 0, "z": 1}, "angle_deg": 90.0, "dry_run": False},
            )
            assert rot["created_nodes"] == 1
            new_n = max(env["nodes"])
            assert abs(env["nodes"][new_n].X) < 1e-6 and abs(env["nodes"][new_n].Y - 6.0) < 1e-6

            # Mirror respecto al plano X=3: nudo 1 (0,0,0) -> (6,0,0), coincide con nudo 2 existente -> reusa
            mir = call_tool(
                "robot_transform_elements",
                {"mode": "mirror", "copy": True, "nodes_selection": "1", "plane_point": {"x": 3, "y": 0, "z": 0}, "plane_normal": {"x": 1, "y": 0, "z": 0}, "dry_run": False},
            )
            assert mir["created_nodes"] == 0 and mir["reused_nodes"] == 1

            # Transform in place con nudo apoyado exige allow_supported=true
            try:
                call_tool("robot_transform_elements", {"mode": "translate", "copy": False, "nodes_selection": "1", "dz": -1.0, "dry_run": False})
                raise AssertionError("Debió exigir allow_supported=true")
            except ToolError:
                pass

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_divide_and_intersect_bars() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_div_"))
    try:
        env = make_env()

        def run() -> None:
            # Divide barra 1 (L=6m, release ART-ART con StartNode RY libre y EndNode RZ libre; uniforme + puntual en rel=0.5)
            plan = call_tool("robot_divide_bars", {"selection": "1", "parts": 3})
            assert plan["method"] == "python" and len(plan["nodes_to_create"]) == 2 and len(plan["bars_to_create"]) == 3
            res = call_tool("robot_divide_bars", {"selection": "1", "parts": 3, "dry_run": False})
            assert res["created_nodes"] == 2 and res["created_bars"] == 3 and 1 not in env["bars"]

            # Comprobar relajaciones extremas: solo 1a pieza conserva _S y última _E; sección conservada
            new_bars = sorted(b["number"] for b in plan["bars_to_create"])
            assert env["bars"][new_bars[0]].GetLabelName("I_LT_BAR_RELEASE") == "ART-ART_S"
            assert not env["bars"][new_bars[1]].HasLabel("I_LT_BAR_RELEASE")
            assert env["bars"][new_bars[2]].GetLabelName("I_LT_BAR_RELEASE") == "ART-ART_E"
            assert all(env["bars"][bn].GetLabelName("I_LT_BAR_SECTION") == "IPE200" for bn in new_bars)

            # Comprobar carga puntual en rel=0.5 quedó en pieza central en local_rel=0.5 y sin registros vacíos
            recs_all = env["cases"][0].Records._recs
            assert all(r.Objects.Count > 0 for r in recs_all), "Los registros originales vacíos deben borrarse"
            conc_recs = [r for r in recs_all if str(r.Type) == "I_LRT_BAR_FORCE_CONCENTRATED"]
            assert len(conc_recs) == 1 and conc_recs[0].Objects.Get(1) == new_bars[1]
            assert abs(conc_recs[0].GetValue(6) - 0.5) < 1e-6

            # BAR_TRAPEZOIDALE completo 0 -> 6 kN/m sobre barra L=6 m dividida en 3 -> 0->2, 2->4, 4->6 kN/m
            b_full = new_bars[0]  # sustituimos en barra 1 nueva? Mejor crear barra 10 de 6 m entre nudos 3 y 4
            env["bars"][10] = FakeBar(10, 3, 4, env["nodes"])
            env["cases"][0].Records._recs.append(
                FakeLoadRecord("I_LRT_BAR_TRAPEZOIDALE", "I_OT_BAR", [10], {13: 0.0}, [(0.0, 0.0, 0.0, 0.0), (0.0, 0.0, -6000.0, 6.0)])
            )
            env["cases"][0].Records._recs.append(
                FakeLoadRecord("I_LRT_BAR_TRAPEZOIDALE", "I_OT_BAR", [10], {13: 0.0}, [(0.0, 0.0, -3000.0, 1.5), (0.0, 0.0, -9000.0, 4.5)])
            )
            trap_div = call_tool("robot_divide_bars", {"selection": "10", "parts": 3, "dry_run": False})
            assert trap_div["created_bars"] == 3 and 10 not in env["bars"]
            new_b10 = sorted(env["bars"])[-3:]
            # Full trapezoid: 3 registros, uno por tramo (0->-2, -2->-4, -4->-6 kN/m)
            t_full = [
                r
                for r in env["cases"][0].Records._recs
                if str(r.Type) == "I_LRT_BAR_TRAPEZOIDALE" and r.Objects.Get(1) in new_b10 and r.PointCount == 2
                and abs(r.GetPoint(1, 0, 0, 0, 0)[3] - 0.0) < 1e-6 and abs(r.GetPoint(2, 0, 0, 0, 0)[3] - 1.0) < 1e-6
                and abs(r.GetPoint(2, 0, 0, 0, 0)[2] - r.GetPoint(1, 0, 0, 0, 0)[2] + 2000.0) < 1e-3
            ]
            assert len(t_full) == 3
            expected_pz = [(0.0, -2000.0), (-2000.0, -4000.0), (-4000.0, -6000.0)]
            for bn_t, (e0, e1) in zip(new_b10, expected_pz):
                rec_t = next(r for r in t_full if r.Objects.Get(1) == bn_t)
                assert abs(rec_t.GetPoint(1, 0, 0, 0, 0)[2] - e0) < 1e-3 and abs(rec_t.GetPoint(2, 0, 0, 0, 0)[2] - e1) < 1e-3
                assert rec_t.GetValue(13) == 1.0
            # Partial trapezoid [1.5 m, 4.5 m]: pieza 0 [0.75..1.0], pieza 1 [0..1], pieza 2 [0..0.25]
            t_part = [
                r
                for r in env["cases"][0].Records._recs
                if str(r.Type) == "I_LRT_BAR_TRAPEZOIDALE" and r.Objects.Get(1) in new_b10 and r not in t_full
            ]
            assert len(t_part) == 3
            p0, p1, p2 = (next(r for r in t_part if r.Objects.Get(1) == bn_t) for bn_t in new_b10)
            assert abs(p0.GetPoint(1, 0, 0, 0, 0)[3] - 0.75) < 1e-6 and abs(p0.GetPoint(1, 0, 0, 0, 0)[2] + 3000.0) < 1e-3
            assert abs(p0.GetPoint(2, 0, 0, 0, 0)[3] - 1.0) < 1e-6 and abs(p0.GetPoint(2, 0, 0, 0, 0)[2] + 4000.0) < 1e-3
            assert abs(p1.GetPoint(1, 0, 0, 0, 0)[3] - 0.0) < 1e-6 and abs(p1.GetPoint(1, 0, 0, 0, 0)[2] + 4000.0) < 1e-3
            assert abs(p1.GetPoint(2, 0, 0, 0, 0)[3] - 1.0) < 1e-6 and abs(p1.GetPoint(2, 0, 0, 0, 0)[2] + 8000.0) < 1e-3
            assert abs(p2.GetPoint(1, 0, 0, 0, 0)[3] - 0.0) < 1e-6 and abs(p2.GetPoint(1, 0, 0, 0, 0)[2] + 8000.0) < 1e-3
            assert abs(p2.GetPoint(2, 0, 0, 0, 0)[3] - 0.25) < 1e-6 and abs(p2.GetPoint(2, 0, 0, 0, 0)[2] + 9000.0) < 1e-3

            # Carga no divisible (BAR_MOMENT_DISTRIBUTED) rechazada
            env["cases"][0].Records._recs.append(FakeLoadRecord("I_LRT_BAR_MOMENT_DISTRIBUTED", "I_OT_BAR", [b_full], {}))
            try:
                call_tool("robot_divide_bars", {"selection": str(b_full), "parts": 2})
                raise AssertionError("Debió rechazar BAR_MOMENT_DISTRIBUTED")
            except ToolError as exc:
                assert "BAR_MOMENT_DISTRIBUTED" in str(exc)

            # Rollback si DeleteMany falla tras crear/borrar registros de carga: restaura registro trapezoidal original
            env["cases"][0].Records._recs.pop()  # quitar el BAR_MOMENT_DISTRIBUTED
            orig_del_many = env["app"].Project.Structure.Bars.DeleteMany
            cnt_before_rb = len(env["cases"][0].Records._recs)
            env["app"].Project.Structure.Bars.DeleteMany = lambda _sel: (_ for _ in ()).throw(RuntimeError("boom delete"))
            try:
                call_tool("robot_divide_bars", {"selection": str(b_full), "parts": 2, "dry_run": False})
                raise AssertionError("Debió fallar DeleteMany")
            except ToolError:
                pass
            finally:
                env["app"].Project.Structure.Bars.DeleteMany = orig_del_many
            assert b_full in env["bars"]
            assert len(env["cases"][0].Records._recs) == cnt_before_rb
            assert any(str(r.Type) == "I_LRT_BAR_UNIFORM" and list(r.Objects._nums) == [b_full] for r in env["cases"][0].Records._recs)

            # Intersección 3D entre diagonales 2 ((0,0)-(6,4)) y 3 ((6,0)-(0,4)) en (3,2,0)
            inter = call_tool("robot_intersect_bars", {"selection": "2 3", "dry_run": False})
            assert inter["created_nodes"] == 1 and inter["created_bars"] == 4
            mid = max(env["nodes"])
            assert abs(env["nodes"][mid].X - 3.0) < 1e-6 and abs(env["nodes"][mid].Y - 2.0) < 1e-6

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_panels_openings_thickness_model_walls() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_pan_"))
    try:
        env = make_env()

        def run() -> None:
            # 1. Hueco fuera o cruzando borde -> rechazo
            for bad_pts in (
                [{"x": 7, "y": 1, "z": 0}, {"x": 8, "y": 1, "z": 0}, {"x": 8, "y": 2, "z": 0}],
                [{"x": 5, "y": 1, "z": 0}, {"x": 7, "y": 1, "z": 0}, {"x": 7, "y": 2, "z": 0}, {"x": 5, "y": 2, "z": 0}],
                [{"x": 1, "y": 1, "z": 1}, {"x": 2, "y": 1, "z": 1}, {"x": 2, "y": 2, "z": 1}],
            ):
                try:
                    call_tool("robot_add_panel_opening", {"panel_number": 100, "points": bad_pts})
                    raise AssertionError("Debió rechazar hueco inválido")
                except ToolError:
                    pass

            op = call_tool(
                "robot_add_panel_opening",
                {"panel_number": 100, "points": [{"x": 1, "y": 1, "z": 0}, {"x": 2, "y": 1, "z": 0}, {"x": 2, "y": 2, "z": 0}, {"x": 1, "y": 2, "z": 0}], "dry_run": False},
            )
            assert op["opening_after"]["number"] in env["panels"]

            # Segundo hueco solapando al primero -> rechazo
            try:
                call_tool(
                    "robot_add_panel_opening",
                    {"panel_number": 100, "points": [{"x": 1.5, "y": 1.5, "z": 0}, {"x": 3, "y": 1.5, "z": 0}, {"x": 3, "y": 3, "z": 0}]},
                )
                raise AssertionError("Debió rechazar solape de huecos")
            except ToolError:
                pass

            # 2. Espesor uniforme y nervado
            t1 = call_tool("robot_define_thickness", {"name": "LOSA_25", "type": "homogeneous", "thickness_m": 0.25, "material": "H25", "dry_run": False})
            assert t1["thickness_after"]["thickness_cm"] == 25.0
            t2 = call_tool(
                "robot_define_thickness",
                {"name": "NERV_40", "type": "ribbed", "slab_thickness_m": 0.1, "rib_depth_m": 0.35, "rib_width_m": 0.15, "rib_spacing_m": 0.6, "direction": "x", "material": "H25", "dry_run": False},
            )
            assert t2["thickness_after"]["type"] == "ORTHOTROPIC" and t2["thickness_after"]["ortho"]["a_cm"] == 60.0

            # 3. Modelo de panel y malla + relectura en robot_list_panels
            pm = call_tool(
                "robot_set_panel_model",
                {"selection": "100", "model_kind": "shell", "diaphragm": "rigid", "element_size_m": 0.5, "mesh_type": "delaunay", "dry_run": False},
            )
            assert pm["updated_panels"] == 1
            listed = call_tool("robot_list_panels", {"selection": "100"})
            p100 = listed["items"][0]
            assert len(p100["openings"]) == 1 and p100["model"] == "MCP_SHELL_RIGID" and p100["mesh_size_m"] == 0.5
            assert "warnings" not in p100

            # 4. Muros por pisos (2 pisos x 2 segmentos = 4 muros)
            walls = call_tool(
                "robot_create_walls_from_storeys",
                {"polyline": [{"x": 0, "y": 0}, {"x": 6, "y": 0}, {"x": 6, "y": 4}], "storey_start": "P1", "storey_end": "P2", "thickness": "LOSA20", "dry_run": False},
            )
            assert walls["created_walls"] == 4

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_as_iface_and_panel_warnings() -> None:
    from robot_structural_mcp.core.api import as_iface
    from robot_structural_mcp.domains.geometry._poly import panel_contour_vertices

    class RawSeg:
        def __init__(self, pt: tuple[float, float, float]) -> None:
            self._pt = pt

    class CastSeg:
        def __init__(self, raw: RawSeg) -> None:
            self.P1 = type("Pt", (), {"X": raw._pt[0], "Y": raw._pt[1], "Z": raw._pt[2]})()

    class SegOM(FakeOM):
        @staticmethod
        def IRobotGeoSegment(o: Any) -> Any:
            return CastSeg(o) if isinstance(o, RawSeg) else o

    raw_segs = FakeCol([RawSeg((0, 0, 0)), RawSeg((4, 0, 0)), RawSeg((4, 3, 0))])
    casted = as_iface(raw_segs.Get(2), "IRobotGeoSegment", SegOM)
    assert (casted.P1.X, casted.P1.Y, casted.P1.Z) == (4.0, 0.0, 0.0)
    panel_mock = type(
        "P",
        (),
        {"Main": type("M", (), {"GetGeometry": staticmethod(lambda: type("C", (), {"Type": FakeEnumVal("I_GOT_CONTOUR"), "Segments": raw_segs})())})()},
    )()
    assert panel_contour_vertices(panel_mock, SegOM) == [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 3.0, 0.0)]

    # robot_list_panels con fallos parciales en openings, model y mesh -> no falla, emite warnings por campo
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_panel_warn_"))
    try:
        env = make_env(tmp)
        p100 = env["panels"][100]
        p100.Main.GetGeometry = lambda: (_ for _ in ()).throw(RuntimeError("geo ilegible"))
        p100.Mesh = type("BadMesh", (), {"Params": property(lambda _s: (_ for _ in ()).throw(RuntimeError("mesh ilegible")))})()
        orig_get_lbl = p100.GetLabel
        p100.GetLabel = lambda lt: (_ for _ in ()).throw(RuntimeError("modelo ilegible")) if str(lt) == "I_LT_PANEL_CALC_MODEL" else orig_get_lbl(lt)
        p100._labels["I_LT_PANEL_CALC_MODEL"] = "BROKEN_MODEL"

        def run_warn() -> None:
            res = call_tool("robot_list_panels", {"selection": "100"})
            item = res["items"][0]
            assert item["number"] == 100 and item["openings"] == [] and item["model"] is None
            assert {"openings", "model", "mesh"} <= set(item["warnings"])

        _with_mock(FakeOM, env["app"], run_warn, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    tests = (test_copy_and_transform, test_divide_and_intersect_bars, test_panels_openings_thickness_model_walls, test_as_iface_and_panel_warnings)
    for fn in tests:
        fn()
    print(f"offline_geometry_ops_test: {len(tests)}/{len(tests)} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
