"""Pruebas sin Robot para Fase 5B: copia/escalado/edición, masas, viento/nieve EN 1991 y auditoría.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_loads_b_test.py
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
from robot_structural_mcp.engineering.climatic import (  # noqa: E402
    duopitch_roof_cpe,
    en1991_snow_load,
    en1991_wind_qp,
    wall_cpe_zones,
)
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
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotCaseType = FakeEnumType({"SIMPLE": "SIMPLE", "COMBINATION": "COMBINATION"})
    IRobotCaseNature = FakeEnumType(
        {
            "I_CN_PERMANENT": "PERMANENT",
            "I_CN_EXPLOATATION": "LIVE",
            "I_CN_WIND": "WIND",
            "I_CN_SNOW": "SNOW",
            "I_CN_ACCIDENTAL": "ACCIDENTAL",
        }
    )
    IRobotCaseAnalizeType = FakeEnumType({"I_CAT_STATIC_LINEAR": "STATIC_LINEAR", "I_CAT_DYNAMIC_MODAL": "DYNAMIC_MODAL"})
    IRobotLoadRecordType = FakeEnumType(
        {
            "I_LRT_NODE_FORCE": 0,
            "I_LRT_BAR_FORCE_CONCENTRATED": 3,
            "I_LRT_BAR_UNIFORM": 5,
            "I_LRT_BAR_TRAPEZOIDALE": 6,
            "I_LRT_DEAD": 7,
            "I_LRT_UNIFORM": 26,
            "I_LRT_NODE_FORCE_MASS": 30,
            "I_LRT_BAR_UNIFORM_MASS": 35,
            "I_LRT_MASS_ACTIVATION": 39,
        }
    )
    IRobotDeadRecordValues = FakeEnumType({"I_DRV_ENTIRE_STRUCTURE": 0, "I_DRV_Z": 3})
    IRobotNodeForceRecordValues = FakeEnumType({"I_NFRV_FX": 0, "I_NFRV_FY": 1, "I_NFRV_FZ": 2, "I_NFRV_CX": 3, "I_NFRV_CY": 4, "I_NFRV_CZ": 5})
    IRobotBarUniformRecordValues = FakeEnumType({"I_BURV_PX": 0, "I_BURV_PY": 1, "I_BURV_PZ": 2, "I_BURV_LOCAL": 7})
    IRobotUniformRecordValues = FakeEnumType({"I_URV_PX": 0, "I_URV_PY": 1, "I_URV_PZ": 2, "I_URV_LOCAL_SYSTEM": 3})
    IRobotBarForceConcentrateRecordValues = FakeEnumType(
        {"I_BFCRV_FX": 0, "I_BFCRV_FY": 1, "I_BFCRV_FZ": 2, "I_BFCRV_CX": 3, "I_BFCRV_CY": 4, "I_BFCRV_CZ": 5, "I_BFCRV_X": 6, "I_BFCRV_LOCAL": 7, "I_BFCRV_REL": 11}
    )
    IRobotMassActivationRecordValues = FakeEnumType(
        {
            "I_MARV_INPUT_DIR_X": 0,
            "I_MARV_INPUT_DIR_Y": 1,
            "I_MARV_INPUT_DIR_Z": 2,
            "I_MARV_FACTOR": 3,
            "I_MARV_CASE_NUM": 4,
            "I_MARV_ACTIVATION_DIR": 6,
            "I_MARV_SIGN": 7,
        }
    )

    @staticmethod
    def IRobotCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotSimpleCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotNode(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBar(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotObjObject(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotGeoContour(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotLoadRecordCommon(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotModalAnalysisParams(o: Any) -> Any:
        return o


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
        if int(num_id) not in self.ids:
            self.ids.append(int(num_id))

    def Add(self, other: Any) -> None:
        for i in other.ids:
            self.AddOne(i)

    def Clear(self) -> None:
        self.ids.clear()

    def Get(self, i: int) -> int:
        return self.ids[i - 1]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.ids)

    def FromText(self, text: str) -> None:
        from robot_structural_mcp.core.session import parse_selection

        self.ids = [n for a, b, s in parse_selection(text) for n in range(a, b + 1, s)]


class FakeLoadRecord:
    def __init__(self, kind_val: int) -> None:
        self._kind_val = int(kind_val)
        self.Description = ""
        self.IsAutoGenerated = False
        self.values: dict[int, float] = {}
        self.Objects = FakeSelection(None, [])

    @property
    def Type(self) -> Any:
        rev = {
            0: "NODE_FORCE",
            3: "BAR_FORCE_CONCENTRATED",
            5: "BAR_UNIFORM",
            7: "DEAD",
            26: "UNIFORM",
            30: "NODE_FORCE_MASS",
            35: "BAR_UNIFORM_MASS",
            39: "MASS_ACTIVATION",
        }
        return FakeEnumVal(rev[self._kind_val])

    @property
    def ObjectType(self) -> Any:
        if self._kind_val in (0, 30):
            return FakeEnumVal("NODE")
        if self._kind_val in (3, 5, 35):
            return FakeEnumVal("BAR")
        return FakeEnumVal("PANEL")

    def SetValue(self, k: int, v: float) -> None:
        self.values[int(k)] = float(v)

    def GetValue(self, k: int) -> float:
        return self.values.get(int(k), 0.0)


class FakeRecordMngr:
    def __init__(self) -> None:
        self.records: list[FakeLoadRecord] = []

    @property
    def Count(self) -> int:
        return len(self.records)

    def New(self, kind: int) -> int:
        self.records.append(FakeLoadRecord(kind))
        return len(self.records)

    def Get(self, idx: int) -> FakeLoadRecord:
        return self.records[idx - 1]

    def Delete(self, idx: int) -> None:
        self.records.pop(idx - 1)


class FakeModalParams:
    ModesCount = 10


class FakeCase:
    def __init__(self, number: int, name: str, nature: str = "PERMANENT", analysis: str = "STATIC_LINEAR") -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal("SIMPLE")
        self.Nature = FakeEnumVal(nature)
        self.AnalizeType = FakeEnumVal(analysis)
        self.Records = FakeRecordMngr()
        self._params = FakeModalParams()

    def GetAnalysisParams(self) -> FakeModalParams:
        return self._params

    def SetAnalysisParams(self, params: FakeModalParams) -> None:
        self._params = params


class FakeCasesServer:
    def __init__(self, cases: dict[int, FakeCase], mass_case: FakeCase) -> None:
        self.items = cases
        self._mass = mass_case

    def Exist(self, n: int) -> bool:
        return int(n) in self.items

    def Get(self, n: int) -> FakeCase:
        if int(n) == -1:
            return self._mass
        return self.items[int(n)]

    @property
    def FreeNumber(self) -> int:
        return max(self.items, default=0) + 1

    def GetAll(self) -> FakeCol:
        return FakeCol([self.items[k] for k in sorted(self.items)])

    def CreateSimple(self, number: int, name: str, nature: Any, analysis: Any) -> FakeCase:
        c = FakeCase(number, name, str(nature), str(analysis))
        self.items[number] = c
        return c

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in sel.ids:
            self.items.pop(i, None)


class FakeNode:
    def __init__(self, n: int, x: float, y: float, z: float) -> None:
        self.Number, self.X, self.Y, self.Z = n, x, y, z


class FakeBar:
    def __init__(self, n: int, n1: FakeNode, n2: FakeNode) -> None:
        import math

        self.Number, self.StartNode, self.EndNode = n, n1.Number, n2.Number
        self.Length = math.hypot(n2.X - n1.X, n2.Y - n1.Y, n2.Z - n1.Z)


class FakePt:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.X, self.Y, self.Z = x, y, z


class FakeSeg:
    def __init__(self, pt: FakePt) -> None:
        self.P1 = pt


class FakeGeo:
    Type = FakeEnumVal("I_GOT_CONTOUR")

    def __init__(self, verts: list[tuple[float, float, float]]) -> None:
        self.Segments = FakeCol([FakeSeg(FakePt(*v)) for v in verts])


class FakeObj:
    def __init__(self, n: int, verts: list[tuple[float, float, float]], *, meshed: int = 1, cladding: bool = False) -> None:
        self.Number = n
        self.Name = ""
        self._cladding = cladding
        self.Main = type(
            "M",
            (),
            {"Attribs": type("A", (), {"Meshed": meshed})(), "GetGeometry": lambda _s=self: FakeGeo(verts)},
        )()

    def HasLabel(self, lt: int) -> bool:
        return (int(lt) == 21 and self._cladding) or (int(lt) == 9 and bool(self.Main.Attribs.Meshed))


class FakeServer:
    def __init__(self, items: dict[int, Any]) -> None:
        self.items = items

    def Exist(self, n: int) -> bool:
        return n in self.items

    def Get(self, n: int) -> Any:
        return self.items[n]

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        if not sel.ids:
            return FakeCol(list(self.items.values()))
        return FakeCol([self.items[i] for i in sel.ids if i in self.items])


def _make_app(tmp: str) -> Any:
    nodes = {1: FakeNode(1, 0.0, 0.0, 0.0), 2: FakeNode(2, 4.0, 0.0, 0.0)}
    bars = {1: FakeBar(1, nodes[1], nodes[2])}
    objs = {
        10: FakeObj(10, [(0, 0, 0), (5, 0, 0), (5, 0, 4), (0, 0, 4)], meshed=1),
        11: FakeObj(11, [(0, 5, 0), (5, 5, 0), (5, 5, 4), (0, 5, 4)], meshed=1),
        12: FakeObj(12, [(0, 0, 4), (5, 0, 4), (5, 5, 4), (0, 5, 4)], meshed=1),
        19: FakeObj(19, [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)], meshed=0, cladding=True),
    }
    cases = {
        1: FakeCase(1, "G", "PERMANENT"),
        2: FakeCase(2, "Q", "LIVE"),
        4: FakeCase(4, "EmptyCase", "LIVE"),
    }
    mass_case = FakeCase(-1, "Mass", "PERMANENT")
    rtd = str(Path(tmp) / "p5b.rtd")
    Path(rtd).write_text("rtd", encoding="utf-8")

    class _Sel:
        def Create(self, otype: Any) -> FakeSelection:
            return FakeSelection(otype, [])

        def CreateFull(self, otype: Any) -> FakeSelection:
            s = str(otype)
            if s == "I_OT_NODE":
                return FakeSelection(otype, sorted(nodes))
            if s == "I_OT_BAR":
                return FakeSelection(otype, sorted(bars))
            if s == "I_OT_PANEL":
                return FakeSelection(otype, [k for k, v in objs.items() if v.Main.Attribs.Meshed])
            if s == "I_OT_OBJECT":
                return FakeSelection(otype, sorted(objs))
            return FakeSelection(otype, [])

    st = type(
        "St",
        (),
        {
            "Type": FakeEnumVal("I_PT_SHELL"),
            "Nodes": FakeServer(nodes),
            "Bars": FakeServer(bars),
            "Objects": FakeServer(objs),
            "Cases": FakeCasesServer(cases, mass_case),
            "Results": type("Res", (), {"Status": FakeEnumVal("NOT_AVAILABLE")})(),
            "Selections": _Sel(),
        },
    )()
    proj = type(
        "Proj",
        (),
        {"IsActive": 1, "Name": "LoadsB", "FileName": rtd, "Structure": st, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_text("bk") or True)},
    )()
    return type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()


def _tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def main() -> int:
    # 1. Pure EN 1991-1-4 & EN 1991-1-3 hand checks
    qp = en1991_wind_qp(26.0, "II", 10.0)
    # kr=0.19, cr=0.19*ln(200)=1.0067, vm=26.174 m/s, Iv=0.18874, qp=(1+7*0.18874)*0.5*1.25*26.174^2/1000 = 0.9938 kN/m^2
    assert abs(qp["q_p_kn_m2"] - 0.9938) < 0.002, f"qp esperado ~0.9938, obtenido {qp}"
    walls = wall_cpe_zones(10.0, 10.0)
    assert walls["D"] == 0.8 and walls["E"] == -0.5 and walls["A"] == -1.2
    roof = duopitch_roof_cpe(15.0, theta_deg=0)
    assert roof["J_suction"] == -1.0 and roof["H_pressure"] == 0.2
    snow = en1991_snow_load(0.5, 15.0)
    assert snow["mu1"] == 0.8 and snow["s_kn_m2"] == 0.4
    assert en1991_snow_load(0.5, 45.0)["mu1"] == 0.4 and en1991_snow_load(0.5, 45.0)["s_kn_m2"] == 0.2
    print("offline_loads_b_test [puro]: 5/5 correctas")

    tmp = tempfile.mkdtemp(prefix="robot_loads_b_")
    try:
        app = _make_app(tmp)

        def run_suite() -> None:
            # 2. Seed case 1 with point load (rel=0.5 preserved under scaling!) + node force + edit
            _tool(
                "robot_add_loads",
                {
                    "case": 1,
                    "loads": [
                        {"type": "node_force", "nodes": "1", "fz_kn": -20.0},
                        {"type": "bar_point", "bars": "1", "x": 0.5, "relative": True, "fz_kn": -10.0},
                    ],
                    "dry_run": False,
                },
            )
            # Edit load 1
            ed = _tool("robot_edit_load", {"case": 1, "index": 1, "values": {"FZ": -25.0}, "objects": "2", "dry_run": False})
            assert ed["after"]["values"]["FZ"] == -25.0 and ed["after"]["objects"] == "2"

            # Copy case 1 -> new case 3 with factor = -1.0
            cp = _tool("robot_copy_loads", {"source_case": 1, "target_case": 3, "target_name": "G_neg", "factor": -1.0, "dry_run": False})
            assert cp["copied_count"] == 2
            c3_list = _tool("robot_list_loads", {"case": 3})
            assert c3_list["items"][0]["values"]["FZ"] == 25.0
            assert c3_list["items"][1]["values"]["FZ"] == 10.0 and c3_list["items"][1]["values"]["X"] == 0.5

            # Repeat copy without allow_duplicates -> skips both duplicates!
            cp_dup = _tool("robot_copy_loads", {"source_case": 1, "target_case": 3, "factor": -1.0, "dry_run": True})
            assert cp_dup["copied_count"] == 0 and cp_dup["skipped_duplicates"] == [1, 2]

            # Scale case 3 by 1.5 -> FZ=37.5 & 15.0 while X=0.5 & REL=1 stay untouched!
            sc = _tool("robot_scale_loads", {"case": 3, "factor": 1.5, "dry_run": False})
            assert sc["scaled_items"][0]["values"]["FZ"] == 37.5
            assert sc["scaled_items"][1]["values"]["FZ"] == 15.0 and sc["scaled_items"][1]["values"]["X"] == 0.5

            # 3. Masses (5.5): G*1.0 + Q*0.3 + nodal/bar masses + list_load_cases new field
            conv = _tool(
                "robot_convert_loads_to_masses",
                {
                    "conversions": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 0.3}],
                    "mass_directions": ["X", "Y"],
                    "create_modal_case": True,
                    "dry_run": False,
                },
            )
            assert conv["applied"] and len(conv["mass_case_summary"]["conversions"]) == 2
            add_m = _tool(
                "robot_add_masses",
                {"masses": [{"type": "node_mass", "nodes": "1", "mz_t": 2.5}, {"type": "bar_mass", "bars": "1", "pz_t_m": 0.8}], "dry_run": False},
            )
            assert add_m["records_after"] == 4
            cases_listed = _tool("robot_list_load_cases", {})
            assert "mass_case" in cases_listed and len(cases_listed["mass_case"]["conversions"]) == 2

            # 4. Wind & Snow (5.6): 2D Robot generator refused on 3D model; python_en1991 applies signed pressures
            try:
                _tool("robot_apply_wind_snow", {"method": "robot_generator", "dry_run": False})
                raise AssertionError("debe rechazar SnowWindEngine en modelo 3D")
            except ToolError as exc:
                assert "2d" in str(exc).lower()
            ws = _tool(
                "robot_apply_wind_snow",
                {
                    "v_b0_m_s": 26.0,
                    "terrain": "II",
                    "building_height_m": 10.0,
                    "building_depth_m": 10.0,
                    "roof_pitch_deg": 15.0,
                    "wind_zones": {"D": "10", "E": "11"},
                    "s_k_kn_m2": 0.5,
                    "snow_roof_panels": "12",
                    "dry_run": False,
                },
            )
            assert ws["method"] == "python_en1991" and len(ws["created_cases"]) == 2
            assert abs(ws["wind"]["q_p_kn_m2"] - 0.9938) < 0.002 and ws["snow"]["s_kn_m2"] == 0.4

            # 5. Audit loads (5.7): plant upward load in Q (+15 kN), duplicate record, deleted object, cladding load
            _tool("robot_add_loads", {"case": 2, "loads": [{"type": "node_force", "nodes": "1", "fz_kn": 15.0}], "dry_run": False})
            _tool("robot_copy_loads", {"source_case": 1, "target_case": 1, "indexes": [1], "allow_duplicates": True, "dry_run": False})
            # Plant deleted ref & unmeshed cladding load in case 2
            rec_del = app.Project.Structure.Cases.Get(2).Records.Get(app.Project.Structure.Cases.Get(2).Records.New(0))
            rec_del.SetValue(2, -5000.0)
            rec_del.Objects.AddOne(999)
            _tool("robot_add_loads", {"case": 2, "loads": [{"type": "panel_uniform", "panels": "19", "pz_kn_m2": -2.0}], "dry_run": False})

            audit = _tool("robot_audit_loads", {"expected": {"1": -60.0}})
            flags = audit["flags"]
            assert 4 in flags["empty_cases"], f"caso vacío 4 no detectado: {flags}"
            assert 2 in flags["cases_with_suspicious_sign"], f"signo sospechoso en caso 2 no detectado: {flags}"
            assert 1 in flags["cases_with_duplicates"], f"duplicado en caso 1 no detectado: {flags}"
            assert 2 in flags["cases_with_deleted_refs"], f"ref borrada en caso 2 no detectada: {flags}"
            assert 2 in flags["cases_with_unmeshed_claddings"], f"cladding no repartido en caso 2 no detectado: {flags}"
            c1 = next(c for c in audit["cases"] if c["case"] == 1)
            assert abs(c1["sum_fz_kn"] - (-60.0)) < 0.01 and c1["expected_comparison"]["diff_pct"] == 0.0
            print("offline_loads_b_test [mock]: 9/9 correctas")

        _with_mock(FakeOM, app, run_suite)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
