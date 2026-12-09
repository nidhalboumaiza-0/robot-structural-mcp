"""Pruebas sin Robot para Fase 6B: casos sísmicos, combinaciones por norma y espectros EC8.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_seismic_combos_test.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from robot_structural_mcp.engineering.seismic import (  # noqa: E402
    ec8_design_spectrum,
    ec8_elastic_spectrum,
    ec8_lateral_base_shear,
)
from robot_structural_mcp.registry import register_all  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for k, v in mapping.items():
            setattr(self, k, FakeEnumVal(k) if isinstance(v, str) else v)


class FakeObj:
    def __init__(self, **kw: Any) -> None:
        self.__dict__.update(kw)


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeSelection:
    def __init__(self, items: list[int] | None = None) -> None:
        self.items = list(items or [])

    @property
    def Count(self) -> int:
        return len(self.items)

    def AddOne(self, n: int) -> None:
        if n not in self.items:
            self.items.append(n)

    def Get(self, idx: int) -> int:
        return self.items[idx - 1]


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType({"I_OT_CASE": "I_OT_CASE", "I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL"})
    IRobotCodeType = FakeEnumType({"I_CT_SEISMIC_LOADS": 8, "I_CT_CODE_COMBINATIONS": 10})
    IRobotCaseNature = FakeEnumType({"I_CN_PERMANENT": "PERMANENT", "I_CN_EXPLOATATION": "LIVE", "I_CN_SEISMIC": "SEISMIC", "I_CN_WIND": "WIND", "I_CN_ACCIDENTAL": "ACCIDENTAL"})
    IRobotCaseAnalizeType = FakeEnumType({"I_CAT_STATIC_LINEAR": "STATIC_LINEAR", "I_CAT_DYNAMIC_MODAL": "DYNAMIC_MODAL", "I_CAT_DYNAMIC_SEISMIC": "DYNAMIC_SEISMIC", "I_CAT_DYNAMIC_SPECTRAL": "DYNAMIC_SPECTRAL", "I_CAT_COMB": "COMB"})
    IRobotCombinationType = FakeEnumType({"I_CBT_ULS": "ULS", "I_CBT_SLS": "SLS", "I_CBT_ACC": "ACC", "I_CBT_SEISMIC": "SEISMIC"})
    IRobotCodeCmbGenerationType = FakeEnumType({"I_CCGT_FULL": 0, "I_CCGT_SIMPLIFIED": 1})
    IRobotSeismicAnalysis_EC8_GroundType = FakeEnumType({"I_EC8_GT_A": 0, "I_EC8_GT_B": 1, "I_EC8_GT_C": 2, "I_EC8_GT_D": 3, "I_EC8_GT_E": 4})
    IRobotSeismicAnalysis_EC8_SpectrumType = FakeEnumType({"I_EC8_ST_TYPE_1": 1, "I_EC8_ST_TYPE_2": 2})
    IRobotSeismicAnalysisDirectionType = FakeEnumType({"I_SADT_HORIZONTAL": 0, "I_SADT_VERTICAL": 1})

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
    def IRobotSeismicAnalysis_EC8_Params(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotSpectralAnalysisParams(o: Any) -> Any:
        return o


class _Factors:
    def __init__(self) -> None:
        self._f: list[Any] = []

    @property
    def Count(self) -> int:
        return len(self._f)

    def New(self, case_num: int, factor: float) -> None:
        self._f.append(FakeObj(CaseNumber=int(case_num), Factor=float(factor)))

    def Get(self, idx: int) -> Any:
        return self._f[idx - 1]


def _make_pt() -> Any:
    pt = FakeObj(X=0.0, Y=0.0, Z=0.0)
    pt.Set = lambda x, y, z: (setattr(pt, "X", x), setattr(pt, "Y", y), setattr(pt, "Z", z))
    return pt


def _make_seismic_params() -> Any:
    ex = FakeObj(ModeCombination="CQC", DirectionCombination="NONE")
    return FakeObj(Direction=_make_pt(), GroundType=None, SpectrumType=None, Ag=0.0, BehaviorFactor=1.0, DirectionType=None, ExcitationDir=ex)


def _build_mock(tmpdir: Path, *, with_cmb_api: bool = True, fail_generate: bool = False, missing_nature: bool = False) -> tuple[FakeOM, Any, dict[int, Any]]:
    om = FakeOM()
    ecc_state = {"on": False, "ex": 0.0, "ey": 0.0}
    ecc = FakeObj(Set=lambda on, ex, ey: ecc_state.update(on=on, ex=ex, ey=ey))
    modal_params = FakeObj(MassEccentricities=ecc, ModesCount=6, MassParticipation=90.0, Method=FakeEnumVal("LANCZOS"), MassMatrix=FakeEnumVal("LUMPED"), DisregardDensity=False, SturmVerification=True, Tolerance=1e-4, IterationsCount=40, Damping=0.05)

    def _new_case(num: int, name: str, ctype: str, nat: Any, at: Any) -> Any:
        ap = modal_params if str(at) == "DYNAMIC_MODAL" else _make_seismic_params()
        c = FakeObj(Number=num, Name=name, Type=FakeEnumVal(ctype), Nature=nat, AnalizeType=at, Records=FakeCol([]), CaseFactors=_Factors(), CombinationType=FakeEnumVal("ULS"), _ap=ap)
        c.GetAnalysisParams = lambda _c=c: _c._ap
        c.SetAnalysisParams = lambda v, _c=c: setattr(_c, "_ap", v)
        return c

    cases: dict[int, Any] = {
        1: _new_case(1, "G", "SIMPLE", FakeEnumVal("UNDEFINED" if missing_nature else "PERMANENT"), FakeEnumVal("STATIC_LINEAR")),
        2: _new_case(2, "Q", "SIMPLE", FakeEnumVal("LIVE"), FakeEnumVal("STATIC_LINEAR")),
        3: _new_case(3, "Modal", "SIMPLE", FakeEnumVal("-1"), FakeEnumVal("DYNAMIC_MODAL")),
    }
    manual_cmb = _new_case(101, "Manual_ULS", "COMBINATION", FakeEnumVal("PERMANENT"), FakeEnumVal("COMB"))
    manual_cmb.CaseFactors.New(1, 1.35)
    manual_cmb.CaseFactors.New(2, 1.50)
    cases[101] = manual_cmb

    selected_types: set[str] = set()

    class _CodeCmb:
        def __init__(self) -> None:
            def _sel(t: Any, sel: bool) -> None:
                if sel:
                    selected_types.add(str(t))
                else:
                    selected_types.discard(str(t))

            self.GenerationParams = FakeObj(
                Simplified=False,
                GenType=0,
                SelectCombinationType=_sel,
            )

        def Generate(self) -> None:
            if fail_generate:
                raise RuntimeError("boom during Generate")
            nxt = max(cases) + 1
            if any("ULS" in x for x in selected_types):
                c = _new_case(nxt, "1.35G+1.5Q", "CODE_COMBINATION", FakeEnumVal("PERMANENT"), FakeEnumVal("COMB"))
                c.CombinationType = FakeEnumVal("ULS")
                c.CaseFactors.New(1, 1.35)
                c.CaseFactors.New(2, 1.50)
                cases[nxt] = c
                nxt += 1
            if any("SLS" in x for x in selected_types):
                c = _new_case(nxt, "G+Q", "CODE_COMBINATION", FakeEnumVal("PERMANENT"), FakeEnumVal("COMB"))
                c.CombinationType = FakeEnumVal("SLS")
                c.CaseFactors.New(1, 1.00)
                c.CaseFactors.New(2, 1.00)
                cases[nxt] = c

    class _CasesSrv:
        FreeNumber = 4

        @staticmethod
        def Exist(n: int) -> bool:
            return n in cases

        @staticmethod
        def Get(n: int) -> Any:
            return cases[n]

        @staticmethod
        def GetAll() -> FakeCol:
            return FakeCol([cases[k] for k in sorted(cases)])

        @staticmethod
        def CreateSimple(n: int, name: str, nat: Any, at: Any) -> Any:
            cases[n] = _new_case(n, name, "SIMPLE", nat, at)
            return cases[n]

        @staticmethod
        def CreateCombination(n: int, name: str, cbt: Any, nat: Any, at: Any) -> Any:
            c = _new_case(n, name, "COMBINATION", nat, at)
            c.CombinationType = cbt
            cases[n] = c
            return c

        @staticmethod
        def DeleteMany(sel: FakeSelection) -> None:
            for i in sel.items:
                cases.pop(i, None)

    cases_srv = _CasesSrv()
    if with_cmb_api:
        cases_srv.CodeCombinations = _CodeCmb()  # type: ignore[attr-defined]

    class _Reactions:
        @staticmethod
        def Sum(cnum: int) -> Any:
            c = cases[cnum]
            d = c._ap.Direction
            if abs(d.X) > 0.5:
                return FakeObj(FX=595e3, FY=12e3, FZ=0.0)
            if abs(d.Y) > 0.5:
                return FakeObj(FX=8e3, FY=580e3, FZ=0.0)
            return FakeObj(FX=0.0, FY=0.0, FZ=4905e3)

    results = FakeObj(Status=FakeEnumVal("AVAILABLE"), Available=True, Nodes=FakeObj(Reactions=_Reactions()))
    selections = FakeObj(Create=lambda _ot: FakeSelection([]), CreateFull=lambda _ot: FakeSelection([]), Get=lambda _ot: FakeSelection([]))
    prefs = FakeObj(GetActiveCode=lambda ct: "EN 1998-1:2004" if int(ct) == 8 else "EN 1990:2002")
    structure = FakeObj(Cases=cases_srv, Results=results, Selections=selections, Nodes=FakeObj(GetAll=lambda: FakeCol([])), Bars=FakeObj(GetAll=lambda: FakeCol([])), Storeys=FakeCol([]))
    project = FakeObj(Name="SeismicTest", FileName=str(tmpdir / "seis.rtd"), IsActive=True, Type=FakeEnumVal("FRAME_3D"), SaveToFormat=lambda _f, p: Path(p).write_bytes(b"RTD") or True, Structure=structure, Preferences=prefs)
    app = FakeObj(Visible=1, Interactive=1, Project=project)
    return om, app, cases


def _call(srv: MCPServer, om: FakeOM, app: Any, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    box: dict[str, Any] = {}
    _with_mock(om, app, lambda: box.setdefault("res", _call_tool(srv, tool, args)))
    return box["res"]


def run() -> int:
    passed = 0

    def ok(cond: bool, msg: str) -> None:
        nonlocal passed
        assert cond, msg
        passed += 1
        print(f"  [OK] {msg}")

    print("== Calculo puro EC8 (espectro y cortante basal)")
    sd_05 = ec8_design_spectrum(0.5, ground_type="C", spectrum_type=1, ag_g=0.15, q=3.0)
    # Sd(0.5) = 0.15*9.81 * 1.15 * (2.5/3.0) = 1.4101875 m/s^2
    ok(abs(sd_05["sd_ms2"] - 1.4101875) < 1e-9 and sd_05["branch"] == "plateau_TB_TC", f"EC8 Sd(0.5s)={sd_05['sd_ms2']:.6f} m/s^2")
    fb = ec8_lateral_base_shear(0.5, 500.0, ground_type="C", spectrum_type=1, ag_g=0.15, q=3.0, lam=0.85)
    # Fb = 1.4101875 * 500 * 0.85 = 599.3296875 kN
    ok(abs(fb["base_shear_kn"] - 599.3296875) < 1e-6, f"Fb lateral={fb['base_shear_kn']:.4f} kN")
    sd_10 = ec8_design_spectrum(1.0, ground_type="C", spectrum_type=1, ag_g=0.15, q=3.0)
    ok(abs(sd_10["sd_ms2"] - 0.8461125) < 1e-9 and sd_10["branch"] == "descending_TC_TD", f"rama descendente T=1.0s: {sd_10['sd_ms2']:.6f}")
    sd_25 = ec8_design_spectrum(2.5, ground_type="C", spectrum_type=1, ag_g=0.15, q=3.0)
    ok(abs(sd_25["sd_ms2"] - 0.2943) < 1e-9 and sd_25["branch"] == "lower_bound", "cota inferior beta*ag para T=2.5s")
    se_05 = ec8_elastic_spectrum(0.5, ground_type="C", spectrum_type=1, ag_g=0.15)
    ok(abs(se_05["se_ms2"] - 4.2305625) < 1e-9 and se_05["branch"] == "plateau_TB_TC", "espectro elástico Se(0.5s)")
    sd_t2 = ec8_design_spectrum(0.2, ground_type="B", spectrum_type=2, ag_g=0.25, q=2.5)
    ok(abs(sd_t2["sd_ms2"] - 0.25 * 9.81 * 1.35) < 1e-9, "EC8 Tipo 2 suelo B en meseta")

    srv = MCPServer("test")
    register_all(srv, read_only=False)
    srv_ro = MCPServer("test_ro")
    register_all(srv_ro, read_only=True)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        om, app, cases = _build_mock(tmp)

        print("== 6.2 robot_create_seismic_cases")
        dry = _call(srv, om, app, "robot_create_seismic_cases", {"code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0}})
        ok(dry["dry_run"] and not dry["applied"] and len(dry["cases_to_create"]) == 2 and len(cases) == 4, "dry_run planifica X/Y sin crear casos")

        try:
            _call(srv, om, app, "robot_create_seismic_cases", {"code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0, "bad_key": 123}})
            raise AssertionError("Esperado error de clave inválida")
        except Exception as exc:
            ok("bad_key" in str(exc) and "ground_type" in str(exc) and "ag_g" in str(exc), "rechaza clave desconocida listando claves válidas")

        applied = _call(
            srv, om, app, "robot_create_seismic_cases",
            {"code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0, "spectrum_type": 1}, "accidental_eccentricity_pct": 5.0, "direction_combination": "NEWMARK_100_30", "dry_run": False, "discard_results": True},
        )
        ok(applied["applied"] and len(applied["cases_after"]) == 2 and applied["cases_after"][0]["base_shear_kn"]["fx_kn"] == 595.0, "crea sismos EC8 X/Y, Newmark y lee cortante basal")
        ok(len(applied["direction_combinations"]) == 4 and len(cases) == 10, "crea 4 combinaciones Newmark (100/30)")

        print("== 6.4 robot_generate_code_combinations")
        om_nn, app_nn, _ = _build_mock(tmp, missing_nature=True)
        try:
            _call(srv, om_nn, app_nn, "robot_generate_code_combinations", {"dry_run": False})
            raise AssertionError("Esperado rechazo por falta de naturaleza")
        except Exception as exc:
            ok("naturaleza" in str(exc), "rechaza generar combinaciones si falta naturaleza en caso estático")

        om_c, app_c, cases_c = _build_mock(tmp)
        cmb_keep = _call(srv, om_c, app_c, "robot_generate_code_combinations", {"sets": ["ULS", "SLS"], "replace_existing": False, "dry_run": False})
        ok(cmb_keep["existing_manual_kept"] == 1 and cmb_keep["generated_count"] == 2 and cmb_keep["total_combinations_after"] == 3, "replace_existing=false conserva manual y añade ULS/SLS")
        names = {c["name"] for c in cmb_keep["combinations"]}
        ok({"Manual_ULS", "1.35G+1.5Q", "G+Q"} <= names, "lectura completa de nombres y factores")

        cmb_rep = _call(srv, om_c, app_c, "robot_generate_code_combinations", {"sets": ["ULS"], "replace_existing": True, "dry_run": False, "discard_results": True})
        ok(cmb_rep["existing_manual_kept"] == 0 and cmb_rep["generated_count"] == 1 and 101 not in cases_c, "replace_existing=true sustituye combinaciones previas")

        om_fail, app_fail, cases_fail = _build_mock(tmp, fail_generate=True)
        try:
            _call(srv, om_fail, app_fail, "robot_generate_code_combinations", {"replace_existing": True, "dry_run": False, "discard_results": True})
            raise AssertionError("Esperado fallo de Generate con rollback")
        except Exception:
            ok(101 in cases_fail, "rollback restaura combinación manual 101 si falla Generate()")

        om_no, app_no, _ = _build_mock(tmp, with_cmb_api=False)
        try:
            _call(srv, om_no, app_no, "robot_generate_code_combinations", {"dry_run": False})
            raise AssertionError("Esperado ToolError de API unverified")
        except Exception as exc:
            ok("IRobotCaseServer.CodeCombinations" in str(exc) and "robot_create_combinations" in str(exc), "core.api.unverified da mensaje claro y apunta a robot_create_combinations")

        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        rw_names = {t.name for t in srv._tool_manager.list_tools()}
        ok("robot_create_seismic_cases" in rw_names and "robot_generate_code_combinations" in rw_names and len(rw_names) == 113 and len(ro_names) == 43, f"herramientas registradas: normal={len(rw_names)}, read_only={len(ro_names)}")

    print(f"offline_seismic_combos_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
