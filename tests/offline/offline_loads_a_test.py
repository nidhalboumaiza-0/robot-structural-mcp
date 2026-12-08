"""Pruebas sin Robot para Fase 5A: revestimientos/claddings y cargas avanzadas en barras, paneles y nudos.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_loads_a_test.py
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
from robot_structural_mcp.domains.loads._tributary import compute_tributary_widths, detect_supporting_bars  # noqa: E402
from robot_structural_mcp.engineering.hydrostatic import hydrostatic_resultant  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType(
        {
            "I_OT_NODE": "I_OT_NODE",
            "I_OT_BAR": "I_OT_BAR",
            "I_OT_PANEL": "I_OT_PANEL",
            "I_OT_OBJECT": "I_OT_OBJECT",
            "I_OT_CASE": "I_OT_CASE",
        }
    )
    IRobotLabelType = FakeEnumType({"I_LT_CLADDING": 21, "I_LT_PANEL_THICKNESS": 9})
    IRobotComponentType = FakeEnumType({"I_CT_POINTS_ARRAY": 1})
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotCladdingType = FakeEnumType({"I_CT_X": "I_CT_X", "I_CT_Y": "I_CT_Y", "I_CT_XY": "I_CT_XY"})
    IRobotCladdingMethod = FakeEnumType({"I_CM_TRAPEZOIDAL": "I_CM_TRAPEZOIDAL", "I_CM_GRILLAGE": "I_CM_GRILLAGE", "I_CM_SLAB_ANALYSIS": "I_CM_SLAB_ANALYSIS"})
    IRobotCaseType = FakeEnumType({"SIMPLE": "SIMPLE", "COMBINATION": "COMBINATION"})
    IRobotLoadRecordType = FakeEnumType(
        {
            "I_LRT_NODE_FORCE": 0,
            "I_LRT_NODE_DISPLACEMENT": 1,
            "I_LRT_BAR_FORCE_CONCENTRATED": 3,
            "I_LRT_BAR_MOMENT_DISTRIBUTED": 4,
            "I_LRT_BAR_UNIFORM": 5,
            "I_LRT_BAR_TRAPEZOIDALE": 6,
            "I_LRT_DEAD": 7,
            "I_LRT_BAR_THERMAL": 8,
            "I_LRT_LINEAR_3D": 19,
            "I_LRT_IN_3_POINTS": 22,
            "I_LRT_NODE_FORCE_IN_POINT": 23,
            "I_LRT_PRESSURE": 24,
            "I_LRT_UNIFORM": 26,
            "I_LRT_IN_CONTOUR": 28,
            "I_LRT_LINEAR_ON_EDGES": 69,
        }
    )
    IRobotDeadRecordValues = FakeEnumType({"I_DRV_ENTIRE_STRUCTURE": 0, "I_DRV_Z": 3})
    IRobotNodeForceRecordValues = FakeEnumType({"I_NFRV_FX": 0, "I_NFRV_FY": 1, "I_NFRV_FZ": 2, "I_NFRV_CX": 3, "I_NFRV_CY": 4, "I_NFRV_CZ": 5})
    IRobotBarUniformRecordValues = FakeEnumType({"I_BURV_PX": 0, "I_BURV_PY": 1, "I_BURV_PZ": 2, "I_BURV_LOCAL": 7})
    IRobotUniformRecordValues = FakeEnumType({"I_URV_PX": 0, "I_URV_PY": 1, "I_URV_PZ": 2, "I_URV_LOCAL_SYSTEM": 3})
    IRobotBarForceConcentrateRecordValues = FakeEnumType(
        {"I_BFCRV_FX": 0, "I_BFCRV_FY": 1, "I_BFCRV_FZ": 2, "I_BFCRV_CX": 3, "I_BFCRV_CY": 4, "I_BFCRV_CZ": 5, "I_BFCRV_X": 6, "I_BFCRV_LOCAL": 7, "I_BFCRV_REL": 11}
    )
    IRobotBarTrapezoidaleRecordValues = FakeEnumType({"I_BTRV_RELATIVE": 10, "I_BTRV_LOCAL": 11, "I_BTRV_PROJECTION": 12})
    IRobotBarMomentDistributedRecordValues = FakeEnumType({"I_BMDRV_MX": 0, "I_BMDRV_MY": 1, "I_BMDRV_MZ": 2, "I_BMDRV_LOCAL": 7})
    IRobotBarThermalRecordValues = FakeEnumType({"I_BTRV_TX": 0, "I_BTRV_TY": 1, "I_BTRV_TZ": 2})
    IRobotInContourRecordValues = FakeEnumType(
        {
            "I_ICRV_PX1": 0, "I_ICRV_PY1": 1, "I_ICRV_PZ1": 2,
            "I_ICRV_PX2": 3, "I_ICRV_PY2": 4, "I_ICRV_PZ2": 5,
            "I_ICRV_PX3": 6, "I_ICRV_PY3": 7, "I_ICRV_PZ3": 8,
            "I_ICRV_PROJECTION": 9, "I_ICRV_NPOINTS": 10, "I_ICRV_LOCAL": 11,
        }
    )
    IRobotIn3PointsRecordValues = FakeEnumType(
        {
            "I_3PRV_PX1": 0, "I_3PRV_PY1": 1, "I_3PRV_PZ1": 2,
            "I_3PRV_PX2": 3, "I_3PRV_PY2": 4, "I_3PRV_PZ2": 5,
            "I_3PRV_PX3": 6, "I_3PRV_PY3": 7, "I_3PRV_PZ3": 8,
            "I_3PRV_LOCAL_SYSTEM": 13,
        }
    )
    IRobotLinearOnEdgesRecordValues = FakeEnumType(
        {"I_LOERV_PX": 0, "I_LOERV_PY": 1, "I_LOERV_PZ": 2, "I_LOERV_MX": 3, "I_LOERV_MY": 4, "I_LOERV_MZ": 5, "I_LOERV_LOCAL_SYSTEM": 7}
    )
    IRobotLinear3DRecordValues = FakeEnumType(
        {"I_L3DRV_PX": 0, "I_L3DRV_PY": 1, "I_L3DRV_PZ": 2, "I_L3DRV_MX": 3, "I_L3DRV_MY": 4, "I_L3DRV_MZ": 5, "I_L3DRV_LOCAL_SYSTEM": 7}
    )
    IRobotNodeForceInPointRecordValues = FakeEnumType(
        {"I_NFIPRV_FX": 0, "I_NFIPRV_FY": 1, "I_NFIPRV_FZ": 2, "I_NFIPRV_MX": 3, "I_NFIPRV_MY": 4, "I_NFIPRV_MZ": 5}
    )
    IRobotPressureRecordValues = FakeEnumType({"I_PRV_P": 0, "I_PRV_RO": 1, "I_PRV_H": 2, "I_PRV_DIRECTION": 6})
    IRobotNodeDisplacementRecordValues = FakeEnumType(
        {"I_NDRV_UX": 0, "I_NDRV_UY": 1, "I_NDRV_UZ": 2, "I_NDRV_RX": 3, "I_NDRV_RY": 4, "I_NDRV_RZ": 5}
    )

    @staticmethod
    def IRobotCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotSimpleCase(obj: Any) -> Any:
        return obj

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
    def IRobotLoadRecordCommon(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordBarTrapezoidal(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordInContour(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordIn3Points(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLoadRecordLinear3D(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCladdingData(obj: Any) -> Any:
        return obj


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, i: int) -> Any:
        return self._items[i - 1]


class FakeSelection:
    def __init__(self, obj_type: Any, ids: list[int] | None = None) -> None:
        self.obj_type = obj_type
        self.ids = list(ids or [])

    @property
    def Count(self) -> int:
        return len(self.ids)

    def AddOne(self, num_id: int) -> None:
        if num_id not in self.ids:
            self.ids.append(int(num_id))

    def Add(self, other: Any) -> None:
        for num_id in other.ids:
            self.AddOne(num_id)

    def Get(self, i: int) -> int:
        return self.ids[i - 1]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.ids)

    def FromText(self, text: str) -> None:
        from robot_structural_mcp.core.session import parse_selection

        self.ids = [n for a, b, s in parse_selection(text) for n in range(a, b + 1, s)]


class FakePointsArray:
    def __init__(self) -> None:
        self.pts: list[tuple[float, float, float]] = []

    def SetSize(self, n: int) -> None:
        self.pts = [(0.0, 0.0, 0.0)] * n

    def Set(self, idx: int, x: float, y: float, z: float) -> None:
        self.pts[idx - 1] = (float(x), float(y), float(z))


class FakePt:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.X, self.Y, self.Z = x, y, z


class FakeSeg:
    def __init__(self, p1: FakePt) -> None:
        self.P1 = p1


class FakeGeo:
    Type = FakeEnumVal("I_GOT_CONTOUR")

    def __init__(self, verts: list[tuple[float, float, float]]) -> None:
        self.Segments = FakeCol([FakeSeg(FakePt(*v)) for v in verts])


class FakeAttribs:
    def __init__(self, meshed: int) -> None:
        self.Meshed = meshed


class FakeMain:
    def __init__(self, verts: list[tuple[float, float, float]], meshed: int) -> None:
        self._verts = verts
        self.Attribs = FakeAttribs(meshed)

    def GetGeometry(self) -> FakeGeo:
        return FakeGeo(self._verts)


class FakeObjObject:
    def __init__(self, number: int, verts: list[tuple[float, float, float]], *, meshed: int = 1, cladding_label: str | None = None, name: str = "") -> None:
        self.Number = number
        self.Name = name
        self._verts = verts
        self.Main = FakeMain(verts, meshed)
        self._labels: dict[int, str] = {}
        if cladding_label:
            self._labels[21] = cladding_label
        if meshed:
            self._labels[9] = "Losa20"
        self._labels_srv: Any = None

    def HasLabel(self, ltype: int) -> bool:
        return int(ltype) in self._labels

    def SetLabel(self, ltype: int, name: str) -> None:
        self._labels[int(ltype)] = name

    def GetLabel(self, ltype: int) -> Any:
        return self._labels_srv.Get(ltype, self._labels[int(ltype)])

    def Initialize(self) -> None:
        pass

    def Update(self) -> None:
        pass


class FakeCladdingData:
    def __init__(self, direction: str = "I_CT_XY", method: str = "I_CM_TRAPEZOIDAL") -> None:
        self.Type = FakeEnumVal(direction)
        self.Method = FakeEnumVal(method)


class FakeLabel:
    def __init__(self, name: str, data: Any) -> None:
        self.Name = name
        self.Data = data


class FakeLabelServer:
    def __init__(self) -> None:
        self._store: dict[tuple[int, str], FakeLabel] = {
            (21, "CLAD_X"): FakeLabel("CLAD_X", FakeCladdingData("I_CT_X", "I_CM_TRAPEZOIDAL")),
            (9, "Losa20"): FakeLabel("Losa20", None),
        }

    def Exist(self, ltype: int, name: str) -> bool:
        return (int(ltype), name) in self._store

    def Create(self, ltype: int, name: str) -> FakeLabel:
        return FakeLabel(name, FakeCladdingData())

    def Store(self, label: FakeLabel) -> None:
        self._store[(21, label.Name)] = label

    def Get(self, ltype: int, name: str) -> FakeLabel:
        return self._store[(int(ltype), name)]

    def Delete(self, ltype: int, name: str) -> None:
        self._store.pop((int(ltype), name), None)


class FakeNode:
    def __init__(self, n: int, x: float, y: float, z: float) -> None:
        self.Number, self.X, self.Y, self.Z = n, x, y, z


class FakeBar:
    def __init__(self, n: int, n1: FakeNode, n2: FakeNode) -> None:
        self.Number, self.StartNode, self.EndNode = n, n1.Number, n2.Number
        import math

        self.Length = math.hypot(n2.X - n1.X, n2.Y - n1.Y, n2.Z - n1.Z)


class FakeServer:
    def __init__(self, items: dict[int, Any]) -> None:
        self.items = items

    def Exist(self, n: int) -> bool:
        return n in self.items

    def Get(self, n: int) -> Any:
        return self.items[n]

    @property
    def FreeNumber(self) -> int:
        return max(self.items, default=0) + 1

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        if not sel.ids:
            return FakeCol(list(self.items.values()))
        return FakeCol([self.items[i] for i in sel.ids if i in self.items])

    def GetAll(self) -> FakeCol:
        return FakeCol(list(self.items.values()))

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in sel.ids:
            self.items.pop(i, None)


class FakeObjectsServer(FakeServer):
    def __init__(self, items: dict[int, FakeObjObject], labels: FakeLabelServer) -> None:
        super().__init__(items)
        self._labels = labels
        for o in items.values():
            o._labels_srv = labels

    def CreateContour(self, number: int, arr: FakePointsArray) -> None:
        obj = FakeObjObject(number, list(arr.pts), meshed=0)
        obj._labels_srv = self._labels
        self.items[number] = obj


class FakeRecordObjects(FakeSelection):
    def __init__(self, fail_on_cladding: bool, cladding_ids: set[int]) -> None:
        super().__init__(None, [])
        self._fail = fail_on_cladding
        self._clad_ids = cladding_ids

    def Add(self, other: Any) -> None:
        if self._fail and any(i in self._clad_ids for i in other.ids):
            raise RuntimeError("Cladding object not accepted on this mock record")
        super().Add(other)


class FakeLoadRecord:
    def __init__(self, kind_val: int, fail_cladding_add: bool, cladding_ids: set[int]) -> None:
        self._kind_val = kind_val
        self.Description = ""
        self.IsAutoGenerated = False
        self.values: dict[int, float] = {}
        self._trap_points: list[tuple[float, float, float, float]] = []
        self._pts_3d: dict[int, tuple[float, float, float]] = {}
        self._contour_pts: dict[int, tuple[float, float, float]] = {}
        self.Objects = FakeRecordObjects(fail_cladding_add, cladding_ids)

    @property
    def Type(self) -> Any:
        rev = {
            0: "NODE_FORCE", 1: "NODE_DISPLACEMENT", 3: "BAR_FORCE_CONCENTRATED",
            4: "BAR_MOMENT_DISTRIBUTED", 5: "BAR_UNIFORM", 6: "BAR_TRAPEZOIDALE",
            8: "BAR_THERMAL", 19: "LINEAR_3D", 22: "IN_3_POINTS",
            23: "NODE_FORCE_IN_POINT", 24: "PRESSURE", 26: "UNIFORM", 28: "IN_CONTOUR", 69: "LINEAR_ON_EDGES",
        }
        return FakeEnumVal(rev[int(self._kind_val)])

    @property
    def ObjectType(self) -> Any:
        if int(self._kind_val) in (0, 1):
            return FakeEnumVal("NODE")
        if int(self._kind_val) in (3, 4, 5, 6, 8):
            return FakeEnumVal("BAR")
        return FakeEnumVal("PANEL")

    def SetValue(self, key: int, val: float) -> None:
        self.values[int(key)] = float(val)

    def GetValue(self, key: int) -> float:
        return self.values.get(int(key), 0.0)

    def SetPoint(self, idx: int, *args: float) -> None:
        if len(args) == 4:
            px, py, pz, x = args
            while len(self._trap_points) < idx:
                self._trap_points.append((0.0, 0.0, 0.0, 0.0))
            self._trap_points[idx - 1] = (float(px), float(py), float(pz), float(x))
        else:
            x, y, z = args
            self._pts_3d[int(idx)] = (float(x), float(y), float(z))

    @property
    def PointCount(self) -> int:
        return len(self._trap_points)

    def GetPoint(self, idx: int, *_: float) -> tuple[float, ...]:
        if self._trap_points:
            return self._trap_points[idx - 1]
        return self._pts_3d[int(idx)]

    def SetContourPoint(self, idx: int, x: float, y: float, z: float) -> None:
        self._contour_pts[int(idx)] = (float(x), float(y), float(z))

    def GetContourPoint(self, idx: int, *_: float) -> tuple[float, float, float]:
        return self._contour_pts[int(idx)]


class FakeRecordMngr:
    def __init__(self, fail_cladding_add: bool, cladding_ids: set[int]) -> None:
        self.records: list[FakeLoadRecord] = []
        self._fail = fail_cladding_add
        self._clad_ids = cladding_ids

    @property
    def Count(self) -> int:
        return len(self.records)

    def New(self, kind: int) -> int:
        self.records.append(FakeLoadRecord(int(kind), self._fail, self._clad_ids))
        return len(self.records)

    def Get(self, idx: int) -> FakeLoadRecord:
        return self.records[idx - 1]

    def Delete(self, idx: int) -> None:
        self.records.pop(idx - 1)


class FakeCase:
    def __init__(self, number: int, name: str, ctype: str, fail_cladding_add: bool, cladding_ids: set[int]) -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal(ctype)
        self.Nature = FakeEnumVal("PERMANENT")
        self.AnalizeType = FakeEnumVal("STATIC_LINEAR")
        self.Records = FakeRecordMngr(fail_cladding_add, cladding_ids)


class FakeSession:
    def __init__(self, tmp_dir: str, *, fail_cladding_add: bool = False) -> None:
        self.om = FakeOM
        nodes = {
            1: FakeNode(1, 0.0, 0.0, 0.0),
            2: FakeNode(2, 0.0, 4.0, 0.0),
            3: FakeNode(3, 2.0, 0.0, 0.0),
            4: FakeNode(4, 2.0, 4.0, 0.0),
            5: FakeNode(5, 5.0, 0.0, 0.0),
            6: FakeNode(6, 5.0, 4.0, 0.0),
            7: FakeNode(7, 0.0, 0.0, 4.0),
            8: FakeNode(8, 5.0, 0.0, 4.0),
        }
        bars = {
            1: FakeBar(1, nodes[1], nodes[2]),  # x=0, L=4 m // Y
            2: FakeBar(2, nodes[3], nodes[4]),  # x=2, L=4 m // Y
            3: FakeBar(3, nodes[5], nodes[6]),  # x=5, L=4 m // Y
            4: FakeBar(4, nodes[1], nodes[5]),  # y=0, L=5 m // X
        }
        labels = FakeLabelServer()
        objs = {
            10: FakeObjObject(10, [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 4.0, 0.0), (0.0, 4.0, 0.0)], meshed=1),
            11: FakeObjObject(11, [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 0.0, 4.0), (0.0, 0.0, 4.0)], meshed=1),  # muro vertical 5x4
            12: FakeObjObject(12, [(1.0, 1.0, 0.0), (2.0, 1.0, 0.0), (2.0, 2.0, 0.0), (1.0, 2.0, 0.0)], meshed=0),  # hueco sin cladding
            19: FakeObjObject(19, [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 4.0, 0.0), (0.0, 4.0, 0.0)], meshed=0, cladding_label="CLAD_X"),
        }
        clad_ids = {19}
        self._cases = {
            1: FakeCase(1, "Carga Muerta", "SIMPLE", fail_cladding_add, clad_ids),
            2: FakeCase(2, "1.4D", "COMBINATION", fail_cladding_add, clad_ids),
        }
        rtd_path = str(Path(tmp_dir) / "modelo.rtd")
        Path(rtd_path).write_text("rtd", encoding="utf-8")

        class _Results:
            Status = FakeEnumVal("NOT_AVAILABLE")

        class _Sel:
            def __init__(self, st_ref: Any) -> None:
                self._st = st_ref

            def _filter(self, otype: Any, ids: list[int]) -> list[int]:
                if str(otype) == "I_OT_PANEL":
                    return [i for i in ids if i in self._st.Objects.items and self._st.Objects.items[i].Main.Attribs.Meshed]
                return ids

            def Create(self, otype: Any) -> FakeSelection:
                outer = self

                class _FilteredSel(FakeSelection):
                    def FromText(self, text: str) -> None:
                        super().FromText(text)
                        self.ids = outer._filter(otype, self.ids)

                return _FilteredSel(otype, [])

            def CreateFull(self, otype: Any) -> FakeSelection:
                if str(otype) == "I_OT_PANEL":
                    return FakeSelection(otype, [k for k, o in self._st.Objects.items.items() if o.Main.Attribs.Meshed])
                if str(otype) == "I_OT_OBJECT":
                    return FakeSelection(otype, sorted(self._st.Objects.items))
                if str(otype) == "I_OT_BAR":
                    return FakeSelection(otype, sorted(self._st.Bars.items))
                if str(otype) == "I_OT_NODE":
                    return FakeSelection(otype, sorted(self._st.Nodes.items))
                return FakeSelection(otype, [])

            def CreateByLabel(self, otype: Any, ltype: Any, name: str) -> FakeSelection:
                pool = self._st.Objects.items if str(otype) in ("I_OT_PANEL", "I_OT_OBJECT") else {}
                return FakeSelection(otype, [k for k, o in pool.items() if o.HasLabel(ltype) and o._labels.get(int(ltype)) == name])

        class _Struct:
            pass

        st = _Struct()
        st.Nodes = FakeServer(nodes)
        st.Bars = FakeServer(bars)
        st.Objects = FakeObjectsServer(objs, labels)
        st.Labels = labels
        st.Cases = FakeServer(self._cases)
        st.Results = _Results()
        st.Selections = _Sel(st)
        self.structure = st

        class _Project:
            IsActive = 1
            Name = "LoadsATest"
            FileName = rtd_path
            Structure = st

            @staticmethod
            def SaveToFormat(_fmt: int, path: str) -> bool:
                Path(path).write_text("bak", encoding="utf-8")
                return True

        class _Factory:
            @staticmethod
            def Create(_ctype: int) -> FakePointsArray:
                return FakePointsArray()

        class _App:
            Project = _Project()
            ProgramVersion = "2024"
            Visible = 1
            Interactive = 1
            CmpntFactory = _Factory()

        self.app = _App()


def _expect_err(fn: Any, token: str, msg: str) -> None:
    try:
        fn()
    except ToolError as exc:
        assert any(part in str(exc).lower() for part in token.lower().split("|")), f"{msg}: recibido '{exc}'"
        return
    raise AssertionError(f"{msg}: no lanzó ToolError")


def _tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def _run_cladding_suite(tmp: str) -> None:
    s1 = FakeSession(tmp, fail_cladding_add=False)

    def step1() -> None:
        clads = _tool("robot_list_claddings", {})
        assert clads["total"] == 1 and clads["items"][0]["number"] == 19
        assert clads["items"][0]["direction"] == "one_way_x"
        assert clads["items"][0]["area_m2"] == 20.0
        assert clads["items"][0]["supporting_bars"] == [1, 2, 3, 4]

        # panel_uniform targeting ONLY unmeshed cladding 19 now works!
        res_clad = _tool("robot_add_loads", {"case": 1, "loads": [{"type": "panel_uniform", "panels": "19", "pz_kn_m2": -5.0}], "dry_run": False})
        assert res_clad["applied"] and res_clad["loads"][0]["method"] == "robot_cladding"

        # cladding_uniform with tributary mode produces exact BAR_UNIFORM q*width on [1, 2, 3]
        res_trib = _tool(
            "robot_add_loads",
            {"case": 1, "loads": [{"type": "cladding_uniform", "claddings": "19", "pz_kn_m2": -4.0, "method": "tributary"}], "dry_run": False},
        )
        assert res_trib["loads"][0]["method"] == "tributary"
        tb = {item["bar"]: item["pz_kn_m"] for item in res_trib["loads"][0]["tributary_bars"]}
        assert tb == {1: -4.0, 2: -10.0, 3: -6.0}, f"tributario esperado {{1:-4, 2:-10, 3:-6}}, got {tb}"

        # Confusion checks (opening & panel passed to cladding_uniform)
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "panel_uniform", "panels": "12", "pz_kn_m2": -1.0}]}), "huecos", "hueco rechazado")
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "cladding_uniform", "claddings": "10", "pz_kn_m2": -1.0}]}), "paneles mallados", "panel en cladding_uniform")

        # Create new cladding from nodes + read-back
        new_c = _tool("robot_create_cladding", {"nodes": [1, 5, 6, 2], "direction": "two_way", "dry_run": False})
        assert new_c["applied"] and new_c["cladding_after"]["number"] == 20 and new_c["cladding_after"]["area_m2"] == 20.0

    _with_mock(FakeOM, s1.app, step1)

    # Automatic fallback when cladding record raises on Robot
    s_fb = FakeSession(tmp, fail_cladding_add=True)

    def step_fb() -> None:
        auto_fb = _tool("robot_add_loads", {"case": 1, "loads": [{"type": "panel_uniform", "panels": "19", "pz_kn_m2": -2.0}], "dry_run": False})
        assert auto_fb["loads"][0]["method"] == "tributary" and auto_fb["records_after"] == 3

    _with_mock(FakeOM, s_fb.app, step_fb)


def _run_loads_suite(tmp: str) -> None:
    s2 = FakeSession(tmp, fail_cladding_add=False)

    def step2() -> None:
        _expect_err(lambda: _tool("robot_add_loads", {"case": 2, "loads": [{"type": "bar_point", "bars": "1", "x": 0.5, "fz_kn": -5.0}]}), "combinación|simple", "caso combinación rechazado")
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "bar_point", "bars": "1", "x": 1.2, "relative": True, "fz_kn": -5.0}]}), "entre 0 y 1", "x relativo > 1")
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "bar_point", "bars": "1", "x": 4.5, "relative": False, "fz_kn": -5.0}]}), "fuera de la barra", "x absoluto > L")
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "panel_contour", "panels": "10", "points": [{"x": 1, "y": 1, "z": 0}, {"x": 6, "y": 1, "z": 0}, {"x": 6, "y": 2, "z": 0}], "pz_kn_m2": -2.0}]}), "fuera del objeto", "contorno fuera de panel")
        _expect_err(lambda: _tool("robot_add_loads", {"case": 1, "loads": [{"type": "panel_hydrostatic", "panels": "10", "fluid_level_z_m": 0.0, "gamma_kn_m3": 10.0}]}), "sobre la cota", "sobre fluido")

        batch = [
            {"type": "bar_point", "bars": "1", "x": 2.0, "relative": False, "fz_kn": -12.0, "mx_knm": 3.0},
            {"type": "bar_trapezoid", "bars": "1", "x1": 0.0, "x2": 1.0, "relative": True, "pz1_kn_m": -2.0, "pz2_kn_m": -6.0},
            {"type": "bar_moment", "bars": "1", "my_knm_m": 4.5, "local": True},
            {"type": "bar_thermal", "bars": "1", "dt_c": 25.0, "dtz_c": 10.0},
            {"type": "panel_contour", "panels": "10", "points": [{"x": 1, "y": 1, "z": 0}, {"x": 4, "y": 1, "z": 0}, {"x": 4, "y": 3, "z": 0}, {"x": 1, "y": 3, "z": 0}], "pz_kn_m2": -3.0},
            {"type": "panel_linear", "panels": "10", "p1": {"x": 1, "y": 1, "z": 0}, "p2": {"x": 4, "y": 1, "z": 0}, "pz_kn_m": -8.0},
            {"type": "panel_point", "panels": "10", "point": {"x": 2.5, "y": 2.0, "z": 0.0}, "fz_kn": -15.0},
            {"type": "panel_hydrostatic", "panels": "11", "fluid_level_z_m": 4.0, "gamma_kn_m3": 10.0},
            {"type": "node_displacement", "nodes": "2", "uz_mm": -10.0, "ry_mrad": 2.5},
        ]
        applied = _tool("robot_add_loads", {"case": 1, "loads": batch, "dry_run": False})
        assert applied["applied"] and applied["records_after"] == len(batch)

        listed = _tool("robot_list_loads", {"case": 1, "limit": 50})
        by_type = {it["type"]: it for it in listed["items"]}
        assert by_type["BAR_FORCE_CONCENTRATED"]["values"]["FZ"] == -12.0
        assert by_type["BAR_MOMENT_DISTRIBUTED"]["values"]["MY"] == 4.5
        assert by_type["BAR_THERMAL"]["values"]["TX"] == 25.0 and by_type["BAR_THERMAL"]["values"]["TZ"] == 10.0
        assert len(by_type["IN_CONTOUR"]["contour"]) == 4 and by_type["IN_CONTOUR"]["values"]["PZ1"] == -3.0
        assert len(by_type["LINEAR_3D"]["points"]) == 2 and by_type["LINEAR_3D"]["values"]["PZ"] == -8.0
        assert by_type["NODE_FORCE_IN_POINT"]["values"]["FZ"] == -15.0
        assert by_type["PRESSURE"]["values"]["RO"] == 10.0 and by_type["PRESSURE"]["values"]["H"] == 4.0
        assert by_type["NODE_DISPLACEMENT"]["values"]["UZ"] == -10.0 and by_type["NODE_DISPLACEMENT"]["values"]["RY"] == 2.5

        # Partial submersion hydrostatic check + fallback to clipped contour when IRobotPressureRecordValues absent
        delattr(FakeOM, "IRobotPressureRecordValues")
        partial_res = _tool(
            "robot_add_loads",
            {"case": 1, "loads": [{"type": "panel_hydrostatic", "panels": "11", "fluid_level_z_m": 2.0, "gamma_kn_m3": 10.0}], "dry_run": False},
        )
        assert partial_res["loads"][0]["method"] == "clipped_contour"
        FakeOM.IRobotPressureRecordValues = FakeEnumType({"I_PRV_P": 0, "I_PRV_RO": 1, "I_PRV_H": 2, "I_PRV_DIRECTION": 6})

        # Rollback test: missing enum attribute mid-batch rolls back partially added records
        delattr(FakeOM, "IRobotBarThermalRecordValues")
        before_err = s2.structure.Cases.Get(1).Records.Count
        _expect_err(
            lambda: _tool(
                "robot_add_loads",
                {"case": 1, "loads": [{"type": "bar_point", "bars": "1", "x": 0.5, "fz_kn": -1.0}, {"type": "bar_thermal", "bars": "1", "dt_c": 10.0}], "dry_run": False},
            ),
            "no expone",
            "enum faltante con rollback",
        )
        assert s2.structure.Cases.Get(1).Records.Count == before_err, "el rollback debe borrar registros parciales"

    _with_mock(FakeOM, s2.app, step2)


def main() -> int:
    verts = [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 4.0, 0.0), (0.0, 4.0, 0.0)]
    bars_1way = [
        (1, (0.0, 0.0, 0.0), (0.0, 4.0, 0.0)),
        (2, (2.0, 0.0, 0.0), (2.0, 4.0, 0.0)),
        (3, (5.0, 0.0, 0.0), (5.0, 4.0, 0.0)),
        (99, (0.0, 0.0, 3.0), (5.0, 0.0, 3.0)),
    ]
    assert detect_supporting_bars(verts, bars_1way) == [1, 2, 3]
    by_bar = {w["bar"]: w["width_m"] for w in compute_tributary_widths(verts, "one_way_x", bars_1way)}
    assert by_bar == {1: 1.0, 2: 2.5, 3: 1.5}, f"anchos esperados {{1:1.0, 2:2.5, 3:1.5}}, obtenido {by_bar}"

    verts_2w = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 6.0, 0.0), (0.0, 6.0, 0.0)]
    bars_2w = [
        (10, (0.0, 0.0, 0.0), (4.0, 0.0, 0.0)),
        (11, (4.0, 0.0, 0.0), (4.0, 6.0, 0.0)),
        (12, (4.0, 6.0, 0.0), (0.0, 6.0, 0.0)),
        (13, (0.0, 6.0, 0.0), (0.0, 0.0, 0.0)),
    ]
    w2 = compute_tributary_widths(verts_2w, "two_way", bars_2w)
    lengths = {10: 4.0, 11: 6.0, 12: 4.0, 13: 6.0}
    total_area = sum(item["width_m"] * lengths[item["bar"]] for item in w2)
    assert abs(total_area - 24.0) < 0.25, f"equilibrio 2-way esperado ~24 m², obtenido {total_area}"

    # Pure hydrostatic checks: full & partial submersion vs gamma*h^2/2 and h/3
    wall_3m = [(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 0.0, 3.0), (0.0, 0.0, 3.0)]
    full_h = hydrostatic_resultant(wall_3m, fluid_level_z=3.0, gamma_kn_m3=10.0)
    assert abs(full_h["force_per_m_kn"] - 45.0) < 1e-3 and abs(full_h["height_above_base_m"] - 1.0) < 1e-3
    part_h = hydrostatic_resultant(wall_3m, fluid_level_z=2.0, gamma_kn_m3=10.0)
    assert part_h["partial"] is True
    assert abs(part_h["force_per_m_kn"] - 20.0) < 1e-3, f"parcial esperado 20.0 kN/m, {part_h}"
    assert abs(part_h["height_above_base_m"] - (2.0 / 3.0)) < 1e-3
    print("offline_loads_a_test [puro]: 5/5 correctas")

    tmp = tempfile.mkdtemp(prefix="robot_loads_a_")
    try:
        _run_cladding_suite(tmp)
        _run_loads_suite(tmp)
        print("offline_loads_a_test [mock]: 12/12 correctas")
        return 0
    finally:
        FakeOM.IRobotBarThermalRecordValues = FakeEnumType({"I_BTRV_TX": 0, "I_BTRV_TY": 1, "I_BTRV_TZ": 2})
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
