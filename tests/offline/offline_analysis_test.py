"""Pruebas sin Robot para Fase 6A: modal, P-Delta/no lineal, pandeo, verificación y fórmulas dinámicas.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_analysis_test.py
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
from robot_structural_mcp.engineering.dynamics import cantilever_first_frequency, euler_critical_load  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotCalculationMode = FakeEnumType({"I_CM_LOCAL": 0})
    IRobotObjectType = FakeEnumType(
        {"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_OBJECT": "I_OT_OBJECT", "I_OT_CASE": "I_OT_CASE"}
    )
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_SUPPORT": 1,
            "I_LT_BAR_SECTION": 2,
            "I_LT_BAR_MATERIAL": 3,
            "I_LT_PANEL_THICKNESS": 9,
            "I_LT_EDGE_SUPPORT": 10,
            "I_LT_BAR_ELASTIC_GROUND": 11,
            "I_LT_CLADDING": 21,
        }
    )
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotCaseType = FakeEnumType({"SIMPLE": "SIMPLE", "COMBINATION": "COMBINATION"})
    IRobotCaseNature = FakeEnumType({"I_CN_PERMANENT": "PERMANENT", "I_CN_EXPLOATATION": "LIVE", "I_CN_ACCIDENTAL": "ACCIDENTAL"})
    IRobotCaseAnalizeType = FakeEnumType(
        {
            "I_CAT_STATIC_LINEAR": "STATIC_LINEAR",
            "I_CAT_STATIC_NONLINEAR": "STATIC_NONLINEAR",
            "I_CAT_STATIC_BUCKLING": "STATIC_BUCKLING",
            "I_CAT_DYNAMIC_MODAL": "DYNAMIC_MODAL",
            "I_CAT_COMB": "COMB",
            "I_CAT_COMB_NONLINEAR": "COMB_NONLINEAR",
        }
    )
    IRobotModalAnalysisAlgorithm = FakeEnumType(
        {
            "I_MAA_BLOCK_SUBSPACE_ITERATION": "BLOCK_SUBSPACE_ITERATION",
            "I_MAA_SUBSPACE_ITERATION": "SUBSPACE_ITERATION",
            "I_MAA_LANCZOS": "LANCZOS",
            "I_MAA_BASE_REDUCTION": "BASE_REDUCTION",
            "I_MAA_PCG_RITZ": "PCG_RITZ",
            "I_MAA_PCG": "PCG",
        }
    )
    IRobotModalAnalysisMassMatrixType = FakeEnumType(
        {"I_MAMMT_CONSISTENT": "CONSISTENT", "I_MAMMT_LUMPED_WITH_ROTATIONS": "LUMPED_WITH_ROTATIONS", "I_MAMMT_LUMPED": "LUMPED"}
    )
    IRobotModalAnalysisMode = FakeEnumType({"I_MAM_MODAL": "MODAL"})
    IRobotNonlinearAnalysisAlgorithmType = FakeEnumType(
        {
            "I_NAAT_INCREMENTAL_METHOD": "INCREMENTAL_METHOD",
            "I_NAAT_DIRECT_ITERATION_METHOD": "DIRECT_ITERATION_METHOD",
            "I_NAAT_ARC_LENGTH_METHOD": "ARC_LENGTH_METHOD",
            "I_NAAT_PREDICTOR_CORRECTOR_METHOD": "PREDICTOR_CORRECTOR_METHOD",
        }
    )
    IRobotBucklingAnalysisMethod = FakeEnumType(
        {"I_BAM_SUBSPACE_ITERATION": "SUBSPACE_ITERATION", "I_BAM_BLOCK_SUBSPACE_ITERATION": "BLOCK_SUBSPACE_ITERATION"}
    )
    IRobotLoadRecordType = FakeEnumType({"I_LRT_BAR_UNIFORM": 5, "I_LRT_UNIFORM": 26, "I_LRT_MASS_ACTIVATION": 39})
    IRobotBarUniformRecordValues = FakeEnumType({"I_BURV_PX": 0, "I_BURV_PY": 1, "I_BURV_PZ": 2, "I_BURV_LOCAL": 7})
    IRobotUniformRecordValues = FakeEnumType({"I_URV_PX": 0, "I_URV_PY": 1, "I_URV_PZ": 2, "I_URV_LOCAL_SYSTEM": 3})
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
    def IRobotCaseCombination(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotModalAnalysisParams(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotNonlinearAnalysisParams(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBucklingAnalysisParams(o: Any) -> Any:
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
    def IRobotThicknessData(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBarSectionData(o: Any) -> Any:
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
    def __init__(self, otype: Any, ids: list[int] | None = None) -> None:
        self.otype = otype
        self.ids = list(ids or [])

    @property
    def Count(self) -> int:
        return len(self.ids)

    def AddOne(self, n: int) -> None:
        if int(n) not in self.ids:
            self.ids.append(int(n))

    def Add(self, other: Any) -> None:
        for i in other.ids:
            self.AddOne(i)

    def Get(self, i: int) -> int:
        return self.ids[i - 1]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.ids)


class FakeModalParams:
    ModesCount = 12
    MassParticipation = 90.0
    Method = FakeEnumVal("LANCZOS")
    MassMatrix = FakeEnumVal("LUMPED")
    Mode = FakeEnumVal("MODAL")
    DisregardDensity = False
    SturmVerification = True
    Tolerance = 1e-5
    IterationsCount = 40
    IncludeDampingInCalculations = False
    Damping = 0.0


class FakeNonlinearParams:
    PDelta = False
    Stiff = False
    Algorithm = FakeEnumVal("INCREMENTAL_METHOD")
    LoadIncrementNumber = 5
    MaximumIterationNumberForOneIncrement = 40
    DisplacementsRelativeCodeTolerance = 1e-4
    ResidualForcesRelativeCodeTolerance = 1e-4
    MatrixUpdateAfterEachIteration = True


class FakeBucklingParams:
    ModesCount = 4
    Method = FakeEnumVal("SUBSPACE_ITERATION")
    IterationsCount = 40
    Tolerance = 1e-5
    SturmVerification = True


class FakeLoadRecord:
    def __init__(self, kind_val: int) -> None:
        self._kind_val = int(kind_val)
        self.Description = ""
        self.IsAutoGenerated = False
        self.values: dict[int, float] = {}
        self.Objects = FakeSelection(None, [])

    @property
    def Type(self) -> Any:
        return FakeEnumVal({5: "BAR_UNIFORM", 26: "UNIFORM", 39: "MASS_ACTIVATION"}[self._kind_val])

    @property
    def ObjectType(self) -> Any:
        return FakeEnumVal("BAR" if self._kind_val == 5 else "PANEL")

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


class FakeCase:
    def __init__(self, number: int, name: str, ctype: str = "SIMPLE", analysis: str = "STATIC_LINEAR") -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal(ctype)
        self.Nature = FakeEnumVal("PERMANENT")
        self.AnalizeType = FakeEnumVal(analysis)
        self.Records = FakeRecordMngr()
        self.ModesCount = 4
        self._params: Any = (
            FakeModalParams()
            if "MODAL" in analysis
            else (FakeBucklingParams() if "BUCKLING" in analysis else FakeNonlinearParams())
        )

    def GetAnalysisParams(self) -> Any:
        return self._params

    def SetAnalysisParams(self, params: Any) -> None:
        self._params = params


class FakeCasesServer:
    def __init__(self, cases: dict[int, FakeCase], mass_case: FakeCase) -> None:
        self.items = cases
        self._mass = mass_case

    def Exist(self, n: int) -> bool:
        return int(n) in self.items

    def Get(self, n: int) -> FakeCase:
        return self._mass if int(n) == -1 else self.items[int(n)]

    @property
    def FreeNumber(self) -> int:
        return max(self.items, default=0) + 1

    def GetAll(self) -> FakeCol:
        return FakeCol([self.items[k] for k in sorted(self.items)])

    def CreateSimple(self, number: int, name: str, _nature: Any, analysis: Any) -> FakeCase:
        c = FakeCase(number, name, "SIMPLE", str(analysis))
        self.items[number] = c
        return c

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in sel.ids:
            self.items.pop(i, None)


class FakeNode:
    def __init__(self, n: int, x: float, y: float, z: float, *, supported: bool = False) -> None:
        self.Number, self.X, self.Y, self.Z = n, x, y, z
        self._sup = supported

    def HasLabel(self, lt: int) -> bool:
        return self._sup and int(lt) == 1


class FakeBar:
    def __init__(self, n: int, n1: int, n2: int, length: float, *, section: str | None = "HEA 200", material: str | None = "STEEL") -> None:
        self.Number, self.StartNode, self.EndNode, self.Length = n, n1, n2, length
        self._sec, self._mat = section, material

    def HasLabel(self, lt: int) -> bool:
        return (int(lt) == 2 and self._sec is not None) or (int(lt) == 3 and self._mat is not None)

    def GetLabel(self, lt: int) -> Any:
        return type("L", (), {"Data": type("D", (), {"MaterialName": self._mat or ""})()})()


class FakeObj:
    def __init__(self, n: int, verts: list[tuple[float, float, float]], *, meshed: int = 1, thick: bool = True, cladding: bool = False) -> None:
        self.Number = n
        self._thick, self._cladding = thick, cladding
        pts = [type("P", (), {"X": x, "Y": y, "Z": z})() for x, y, z in verts]
        segs = FakeCol([type("S", (), {"P1": p})() for p in pts])
        geo = type("G", (), {"Type": FakeEnumVal("I_GOT_CONTOUR"), "Segments": segs})()
        self.Main = type(
            "M",
            (),
            {
                "Attribs": type("A", (), {"Meshed": meshed})(),
                "GetGeometry": lambda _s=self: geo,
                "Edges": FakeCol([]),
            },
        )()

    def HasLabel(self, lt: int) -> bool:
        if int(lt) == 9:
            return self._thick
        if int(lt) == 21:
            return self._cladding
        return False

    def GetLabel(self, _lt: int) -> Any:
        return type("L", (), {"Data": type("T", (), {"ElasticFoundation": 0.0})()})()


class FakeDictServer:
    def __init__(self, items: dict[int, Any]) -> None:
        self.items = items

    def Exist(self, n: int) -> bool:
        return n in self.items

    def Get(self, n: int) -> Any:
        return self.items[n]

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        if not sel.ids:
            return FakeCol([self.items[k] for k in sorted(self.items)])
        return FakeCol([self.items[i] for i in sel.ids if i in self.items])


def _make_app(tmp: str, *, clean: bool = True, calc_outcome: str = "COMPLETED") -> Any:
    nodes = {1: FakeNode(1, 0, 0, 0, supported=True), 2: FakeNode(2, 0, 0, 5)}
    bars = {1: FakeBar(1, 1, 2, 5.0)}
    objs: dict[int, FakeObj] = {
        10: FakeObj(10, [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)], meshed=1, thick=True),
    }
    cases = {1: FakeCase(1, "G")}
    rec = cases[1].Records.Get(cases[1].Records.New(5))
    rec.SetValue(2, -10000.0)
    rec.Objects.AddOne(1)
    mass_case = FakeCase(-1, "Mass")
    if not clean:
        nodes[3] = FakeNode(3, 10, 10, 0)  # free node
        nodes[4] = FakeNode(4, 0.0002, 0, 5)  # coincident with node 2
        bars[2] = FakeBar(2, 1, 2, 5.0, section=None, material=None)  # no section & duplicate of bar 1
        bars[3] = FakeBar(3, 2, 4, 0.0, section="HEA 200", material=None)  # zero length + no material
        objs[11] = FakeObj(11, [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)], meshed=1, thick=False)  # overlap & no thickness
        objs[19] = FakeObj(19, [(20, 0, 5), (24, 0, 5), (24, 4, 5), (20, 4, 5)], meshed=0, thick=False, cladding=True)
        crec = cases[1].Records.Get(cases[1].Records.New(26))
        crec.SetValue(2, -2000.0)
        crec.Objects.AddOne(19)  # cladding load without supporting bars
        cases[2] = FakeCase(2, "Empty")
        cases[5] = FakeCase(5, "ModalNoMass", analysis="DYNAMIC_MODAL")
    else:
        nodes[1]._sup = True
    rtd = str(Path(tmp) / "a6.rtd")
    Path(rtd).write_text("rtd", encoding="utf-8")

    class _Sel:
        def Create(self, ot: Any) -> FakeSelection:
            return FakeSelection(ot, [])

        def CreateFull(self, ot: Any) -> FakeSelection:
            s = str(ot)
            if s == "I_OT_NODE":
                return FakeSelection(ot, sorted(nodes))
            if s == "I_OT_BAR":
                return FakeSelection(ot, sorted(bars))
            if s == "I_OT_PANEL":
                return FakeSelection(ot, [k for k, o in objs.items() if o.Main.Attribs.Meshed])
            if s == "I_OT_OBJECT":
                return FakeSelection(ot, sorted(objs))
            return FakeSelection(ot, [])

    buck_srv = type(
        "Buck",
        (),
        {
            "CriticalCoef": staticmethod(lambda _c, m: 11.08 * m),
            "EigenValue": staticmethod(lambda _b, _c, _m: type("BD", (), {"BuckLengthY": 5.0, "BuckLengthZ": 5.0, "SlendY": 59.0, "SlendZ": 100.0})()),
        },
    )()
    res = type(
        "Res",
        (),
        {
            "Status": FakeEnumVal("AVAILABLE"),
            "Available": 1,
            "Bars": type("BR", (), {"Buckling": buck_srv})(),
            "Advanced": type("Adv", (), {"Eigenvalues": type("Ev", (), {"Value": staticmethod(lambda _c, m: type("V", (), {"Period": 0.067 / m, "Frequence": 14.96 * m})())})()})(),
        },
    )()
    nodes_srv = FakeDictServer(nodes)
    nodes_srv.RigidLinks = FakeCol([])
    nodes_srv.CompatibleNodes = FakeCol([])
    st = type(
        "St",
        (),
        {
            "Nodes": nodes_srv,
            "Bars": FakeDictServer(bars),
            "Objects": FakeDictServer(objs),
            "Cases": FakeCasesServer(cases, mass_case),
            "Results": res,
            "Selections": _Sel(),
            "IsCalcModelGenerated": True,
        },
    )()
    ce = type("CE", (), {"CalculateEx": staticmethod(lambda _m: FakeEnumVal(calc_outcome))})()
    proj = type(
        "Proj",
        (),
        {"IsActive": 1, "Name": "A6", "FileName": rtd, "Structure": st, "CalcEngine": ce, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_text("bk") or True)},
    )()
    return type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()


def _tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def _expect_err(fn: Any, token: str, msg: str) -> None:
    try:
        fn()
    except ToolError as exc:
        assert token.lower() in str(exc).lower(), f"{msg}: recibido '{exc}'"
        return
    raise AssertionError(f"{msg}: no lanzó ToolError")


def main() -> int:
    # 1. Pure dynamic & Euler hand checks
    weak = cantilever_first_frequency(e_gpa=210.0, i_cm4=1336.0, mass_kg_m=42.3, length_m=4.0)
    strong = cantilever_first_frequency(e_gpa=210.0, i_cm4=3692.0, mass_kg_m=42.3, length_m=4.0)
    assert abs(weak["period_s"] - 0.1110) < 0.001, f"voladizo eje débil: {weak}"
    assert abs(strong["period_s"] - 0.0668) < 0.001, f"voladizo eje fuerte: {strong}"

    expected_euler = {2.0: 276.902, 1.0: 1107.607, 0.7: 2260.422, 0.5: 4430.427}
    for k_fac, p_exp in expected_euler.items():
        res_e = euler_critical_load(e_gpa=210.0, i_cm4=1336.0, length_m=5.0, k_factor=k_fac)
        assert abs(res_e["p_cr_kn"] - p_exp) < 0.2, f"Euler K={k_fac}: esperado {p_exp}, {res_e}"
    print("offline_analysis_test [puro]: 6/6 correctas")

    tmp = tempfile.mkdtemp(prefix="robot_a6_")
    try:
        # 2. Modal, nonlinear/P-Delta, buckling & clean model check
        app = _make_app(tmp, clean=True)

        def step1() -> None:
            # Missing masses refused when allow_density_only=False
            _expect_err(lambda: _tool("robot_create_modal_case", {"modes": 6}), "masas", "modal sin masas rechazado")
            # Invalid modes (<1) rejected by schema
            _expect_err(lambda: _tool("robot_create_modal_case", {"modes": 0, "allow_density_only": True}), "greater than or equal to 1", "modes=0 rechazado")

            # Dry run & apply modal case with mass conversions
            dry_m = _tool("robot_create_modal_case", {"modes": 10, "target_mass_participation_pct": 90.0, "mass_conversions": [{"case": 1, "factor": 1.0}]})
            assert not dry_m["applied"] and dry_m["modes"] == 10
            m_res = _tool(
                "robot_create_modal_case",
                {
                    "modes": 10,
                    "target_mass_participation_pct": 90.0,
                    "method": "lanczos",
                    "mass_matrix": "lumped",
                    "mass_conversions": [{"case": 1, "factor": 1.0}],
                    "dry_run": False,
                    "discard_results": True,
                },
            )
            assert m_res["applied"] and m_res["modal_after"]["modes"] == 10 and m_res["modal_after"]["method"] == "LANCZOS"

            # Edit existing modal case
            m_ed = _tool("robot_create_modal_case", {"number": 2, "modes": 15, "dry_run": False, "discard_results": True})
            assert m_ed["action"] == "edit" and m_ed["modal_after"]["modes"] == 15

            # P-Delta / nonlinear
            nl = _tool(
                "robot_set_case_analysis",
                {"case": 1, "analysis": "p_delta", "load_steps": 10, "max_iterations": 50, "large_displacements": True, "dry_run": False, "discard_results": True},
            )
            assert nl["after"]["p_delta"] is True and nl["after"]["large_displacements"] is True and nl["after"]["load_steps"] == 10
            lin = _tool("robot_set_case_analysis", {"case": 1, "analysis": "linear", "dry_run": False, "discard_results": True})
            assert lin["after"]["analysis_type"] == "STATIC_LINEAR"

            # Buckling creation + results read
            buck = _tool("robot_create_buckling_case", {"source_case": 1, "modes": 4, "dry_run": False, "discard_results": True})
            assert buck["applied"] and buck["buckling_after"]["modes"] == 4 and buck["copied_records"] == 1
            bres = _tool("robot_get_buckling_results", {"case": buck["buckling_case"]["number"]})
            assert bres["modes"][0]["critical_factor"] == 11.08 and bres["bars_mode_1"][0]["buck_length_y_m"] == 5.0

            # Clean model check
            chk_clean = _tool("robot_check_model", {})
            assert chk_clean["ok"] is True and chk_clean["errors"] == []

        _with_mock(FakeOM, app, step1)

        # 3. Planted problems detected by model_check & robot_run_calculation failure hint
        dirty_app = _make_app(tmp, clean=False, calc_outcome="FAILED_VERIFICATION")

        def step2() -> None:
            chk = _tool("robot_check_model", {})
            assert chk["ok"] is False
            err_keys = {e["check"] for e in chk["errors"]}
            warn_keys = {w["check"] for w in chk["warnings"]}
            for expected_err in (
                "free_nodes",
                "bars_without_section",
                "zero_length_bars",
                "duplicated_bars",
                "panels_without_thickness",
                "modal_without_masses",
                "claddings_without_supporting_bars",
            ):
                assert expected_err in err_keys, f"Falta error '{expected_err}' en {err_keys}"
            for expected_warn in ("bars_without_material", "coincident_nodes", "overlapping_panels", "empty_cases"):
                assert expected_warn in warn_keys, f"Falta aviso '{expected_warn}' en {warn_keys}"

            # Failed calculation invokes robot_check_model automatically and puts causes in hint
            calc = _tool("robot_run_calculation", {})
            assert calc["calculation"] == "FAILED_VERIFICATION"
            assert "model_check" in calc and "nudos sueltos" in calc["hint"].lower()

        _with_mock(FakeOM, dirty_app, step2)
        print("offline_analysis_test [mock]: 11/11 correctas")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
