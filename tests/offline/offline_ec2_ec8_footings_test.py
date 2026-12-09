"""Pruebas sin Robot para Fase 8B: Eurocódigo 2, Eurocódigo 8 derivas/P-Δ y zapatas aisladas.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_ec2_ec8_footings_test.py
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from robot_structural_mcp.engineering.ec2 import (  # noqa: E402
    ec2_beam_bending,
    ec2_column_interaction,
    ec2_column_slenderness,
    ec2_shear,
)
from robot_structural_mcp.engineering.ec8_checks import ec8_interstorey_drift, ec8_p_delta_theta  # noqa: E402
from robot_structural_mcp.engineering.footings import (  # noqa: E402
    footing_bearing_check,
    footing_structural_design,
    size_footing,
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

    def FromText(self, text: str) -> None:
        self.items = [int(x) for x in text.split() if x.isdigit()]

    def ToText(self) -> str:
        return " ".join(str(i) for i in self.items)

    def Get(self, idx: int) -> int:
        return self.items[idx - 1]


class FakeOM:
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType({"I_LT_BAR_SECTION": 2, "I_LT_SUPPORT": 3, "I_LT_MATERIAL": 1})
    IRobotPredefinedSelection = FakeEnumType({"I_PS_NODE_SUPPORTED": 23})
    IRobotBarSectionDataValue = FakeEnumType({"I_BSDV_AX": 1, "I_BSDV_IX": 2, "I_BSDV_IY": 3, "I_BSDV_IZ": 4})
    IRobotBarSectionConcreteDataValue = FakeEnumType(
        {"I_BSCDV_BEAM_B": 1, "I_BSCDV_BEAM_H": 2, "I_BSCDV_COL_B": 1, "I_BSCDV_COL_H": 2, "I_BSCDV_T_BF": 3, "I_BSCDV_T_HF": 4}
    )

    @staticmethod
    def IRobotBar(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotNode(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotCaseCombination(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBarSectionData(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotLabel(o: Any) -> Any:
        return o


def _build_mock(tmpdir: Path) -> tuple[FakeOM, Any]:
    om = FakeOM()
    nodes = {
        1: FakeObj(Number=1, X=0.0, Y=0.0, Z=0.0, HasLabel=lambda lt: int(lt) == 3),
        2: FakeObj(Number=2, X=0.0, Y=0.0, Z=3.0, HasLabel=lambda _lt: False),
        3: FakeObj(Number=3, X=6.0, Y=0.0, Z=3.0, HasLabel=lambda _lt: False),
        4: FakeObj(Number=4, X=6.0, Y=0.0, Z=0.0, HasLabel=lambda lt: int(lt) == 3),
    }
    bars = {
        1: FakeObj(Number=1, StartNode=2, EndNode=3, StructuralType=FakeEnumVal("BEAM"), HasLabel=lambda lt: int(lt) == 2, GetLabelName=lambda _lt: "V30x50"),
        2: FakeObj(Number=2, StartNode=1, EndNode=2, StructuralType=FakeEnumVal("COLUMN"), HasLabel=lambda lt: int(lt) == 2, GetLabelName=lambda _lt: "P40x40"),
    }

    def _sec(b: float, h: float, shape: str) -> Any:
        def _cgv(k: int) -> float:
            return b if int(k) == 1 else h

        def _gv(k: int) -> float:
            if int(k) == 1:
                return b * h
            if int(k) == 3:
                return b * h**3 / 12.0
            if int(k) == 4:
                return h * b**3 / 12.0
            return 1e-4

        concr = FakeObj(GetValue=_cgv, GetReduction=lambda *_: (False, 1.0, 1.0, 1.0))
        return FakeObj(
            Name="S",
            Data=FakeObj(ShapeType=FakeEnumVal(shape), IsConcrete=True, MaterialName="C25/30", Concrete=concr, GetValue=_gv),
        )

    labels = {
        (2, "V30x50"): _sec(0.30, 0.50, "I_BSST_CONCR_BEAM_RECT"),
        (2, "P40x40"): _sec(0.40, 0.40, "I_BSST_CONCR_COL_R"),
        (1, "C25/30"): FakeObj(Name="C25/30", Data=FakeObj(E=31e9, NU=0.2, RO=25e3, RE=25e6, RT=2.6e6)),
    }

    cases = {
        1: FakeObj(Number=1, Name="G+Q", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("STATIC_LINEAR")),
        2: FakeObj(Number=2, Name="SX", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("DYNAMIC_SPECTRAL")),
        101: FakeObj(Number=101, Name="ULS_SEIS", Type=FakeEnumVal("COMBINATION"), AnalizeType=FakeEnumVal("COMB"), CaseFactors=FakeCol([FakeObj(CaseNumber=1, Factor=1.0), FakeObj(CaseNumber=2, Factor=1.0)])),
        201: FakeObj(Number=201, Name="SLS", Type=FakeEnumVal("COMBINATION"), AnalizeType=FakeEnumVal("COMB"), CaseFactors=FakeCol([FakeObj(CaseNumber=1, Factor=1.0)])),
    }

    class _Forces:
        @staticmethod
        def Value(bid: int, cid: int, x: float) -> Any:
            if bid == 1:  # viga 6 m: MEd = 150 kNm a mitad de vano
                my = 150e3 if abs(x - 0.5) < 0.05 else -60e3
                fz = 120e3 if x in (0.0, 1.0) else 30e3
                return FakeObj(FX=0.0, FY=0.0, FZ=fz, MX=0.0, MY=(my if cid == 1 else 20e3), MZ=0.0)
            # pilar: estatico N=1400 kN, MY=60 kNm; espectral +-100 kN, +-40 kNm, +-30 kNm
            if cid == 1:
                return FakeObj(FX=1400e3, FY=15e3, FZ=25e3, MX=0.0, MY=60e3, MZ=10e3)
            return FakeObj(FX=100e3, FY=12e3, FZ=20e3, MX=0.0, MY=40e3, MZ=30e3)

    class _Reactions:
        @staticmethod
        def Value(nid: int, cid: int) -> Any:
            f = 1.35 if cid == 101 else 1.0
            if nid == 1:
                return FakeObj(FX=20e3 * f, FY=10e3 * f, FZ=800e3 * f, MX=0.0, MY=80e3 * f, MZ=0.0)
            return FakeObj(FX=10e3 * f, FY=5e3 * f, FZ=500e3 * f, MX=0.0, MY=20e3 * f, MZ=0.0)

    storeys = FakeCol(
        [
            FakeObj(Number=1, Name="P1", Level=0.0, Height=3.0),
            FakeObj(Number=2, Name="P2", Level=3.0, Height=3.0),
            FakeObj(Number=3, Name="P3", Level=6.0, Height=3.0),
        ]
    )

    class _StoreyRes:
        @staticmethod
        def Displacements(st_num: int, cid: int) -> Any:
            if cid == 1:
                return FakeObj(DrUX=0.0, DrUY=0.0)
            dr = {1: 0.006, 2: 0.008, 3: 0.005}[st_num]  # * q=3 -> 18, 24, 15 mm (P2 > 15 mm)
            return FakeObj(DrUX=dr, DrUY=0.002)

        @staticmethod
        def ReducedForces(st_num: int, cid: int) -> Any:
            if cid == 1:
                return FakeObj(FX=0.0, FY=0.0, FZ=(4 - st_num) * 1500e3)
            return FakeObj(FX=(4 - st_num) * 120e3, FY=30e3, FZ=0.0)

        @staticmethod
        def Values(_st_num: int, _cid: int) -> Any:
            return FakeObj(Mass=50000.0)

    results = FakeObj(Status=FakeEnumVal("AVAILABLE"), Available=True, Bars=FakeObj(Forces=_Forces()), Nodes=FakeObj(Reactions=_Reactions(), Displacements=FakeObj(Value=lambda _n, _c: FakeObj(UX=0.0))), Storeys=_StoreyRes())

    class _Sel:
        @staticmethod
        def Create(_ot: Any) -> FakeSelection:
            return FakeSelection([])

        @staticmethod
        def CreateFull(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if "BAR" in str(ot) else nodes))

        @staticmethod
        def CreatePredefined(_p: Any) -> FakeSelection:
            return FakeSelection([1, 4])

        @staticmethod
        def CreateByLabel(_ot: Any, lt: int, name: str) -> FakeSelection:
            return FakeSelection([b.Number for b in bars.values() if b.HasLabel(lt) and b.GetLabelName(lt) == name])

        @staticmethod
        def Get(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if "BAR" in str(ot) else nodes))

    structure = FakeObj(
        Nodes=FakeObj(Exist=lambda n: n in nodes, Get=lambda n: nodes[n], GetMany=lambda sel: FakeCol([nodes[i] for i in sel.items])),
        Bars=FakeObj(Exist=lambda n: n in bars, Get=lambda n: bars[n], GetAll=lambda: FakeCol(list(bars.values())), GetMany=lambda sel: FakeCol([bars[i] for i in sel.items])),
        Labels=FakeObj(Exist=lambda lt, n: (int(lt), n) in labels, Get=lambda lt, n: labels[(int(lt), n)]),
        Cases=FakeObj(Exist=lambda n: n in cases, Get=lambda n: cases[n], GetAll=lambda: FakeCol(list(cases.values()))),
        Selections=_Sel(),
        Storeys=storeys,
        Results=results,
    )
    app = FakeObj(Visible=1, Interactive=1, Project=FakeObj(Name="EC_Foot", FileName=str(tmpdir / "ec.rtd"), IsActive=True, Structure=structure))
    return om, app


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

    print("== Calculo puro EC2")
    # Viga 300x500, d=450, C25/30, B500, MEd=150 kNm:
    # fcd = 25/1.5 = 16.6667 MPa, fyd = 500/1.15 = 434.7826 MPa
    # mu = 150e6 / (300*450^2*16.6667) = 0.148148 -> z = 450*(1 - 0.5*(1 - sqrt(1-2*mu))) = 413.676 mm -> As = 8.340 cm2
    b_res = ec2_beam_bending(150.0, 300.0, 500.0, 450.0, fck_mpa=25.0, fyk_mpa=500.0)
    ok(abs(b_res["as_req_cm2"] - 8.3404) < 0.02 and abs(b_res["as_min_cm2"] - 1.80) < 0.05, f"viga rect EC2 As={b_res['as_req_cm2']:.2f} cm2, As,min={b_res['as_min_cm2']:.2f}")
    tb = ec2_beam_bending(300.0, 300.0, 600.0, 550.0, bf_mm=800.0, hf_mm=120.0)
    ok(tb["section_mode"] == "T_na_in_flange" and tb["as_req_cm2"] > 12.0, f"viga T EC2 As={tb['as_req_cm2']:.2f} cm2 ({tb['section_mode']})")
    sh = ec2_shear(120.0, 300.0, 450.0, b_res["as_req_cm2"] * 100.0)
    ok(abs(sh["v_rd_c_kn"] - 67.23) < 0.5 and abs(sh["asw_s_req_cm2_m"] - 2.726) < 0.05, f"cortante EC2 VRd,c={sh['v_rd_c_kn']:.2f} kN, Asw/s={sh['asw_s_req_cm2_m']:.2f} cm2/m")

    # Pilar 400x400, NEd=1500 kN, MEd=100 kNm (interaccion biaxial EC2 5.8.9 con As=16.08 cm2)
    col_u = ec2_column_interaction(1500.0, 100.0, 0.0, 400.0, 400.0, 50.0, 1608.0)
    ok(0.5 < col_u["utilization"] < 1.0 and col_u["passes"], f"pilar 400x400 contorno EC2 u={col_u['utilization']:.3f}")
    col_bi = ec2_column_interaction(1500.0, 80.0, 80.0, 400.0, 400.0, 50.0, 1608.0)
    ok(col_bi["utilization"] > col_u["utilization"] * 0.9, f"interacción biaxial exp={col_bi['exponent_a']:.2f} u={col_bi['utilization']:.3f}")
    slend = ec2_column_slenderness(6.0, 400.0, 1500.0, 400.0, effective_length_factor=1.0)
    ok(abs(slend["lambda"] - 6000.0 / (400.0 / math.sqrt(12.0))) < 0.1 and slend["second_order_required"], f"esbeltez λ={slend['lambda']:.1f} > λlim={slend['lambda_lim']:.1f}")

    print("== Calculo puro EC8 derivas y P-Delta")
    dr_ok = ec8_interstorey_drift(0.008, 3.0, q_d=3.0, nu=0.5, damage_class="brittle")
    # dr = 3*8 = 24 mm, dr*0.5/3000 = 0.004 <= 0.005
    ok(abs(dr_ok["dr_mm"] - 24.0) < 1e-6 and dr_ok["passes"], f"deriva EC8 dr={dr_ok['dr_mm']} mm (ratio={dr_ok['drift_ratio']:.4f} <= 0.005)")
    dr_fail = ec8_interstorey_drift(0.012, 3.0, q_d=3.0, nu=0.5, damage_class="brittle")
    ok(not dr_fail["passes"], "deriva EC8 18 mm (> 15 mm) falla")
    pd15 = ec8_p_delta_theta(4500.0, 0.01, 100.0, 3.0)
    ok(abs(pd15["theta"] - 0.15) < 1e-9 and abs(pd15["amplification"] - 1.0 / 0.85) < 1e-6, f"θ=0.15 -> amp={pd15['amplification']:.3f}")

    print("== Calculo puro zapatas aisladas (EC7/EC2)")
    # N=800 kN, M=80 kNm, q_adm=200 kPa -> B=2.5, L=2.5, h=0.5 (W=78.125 kN -> Ntot=878.125, e=0.0911 <= 2.5/6 -> trapezoidal)
    f_trap = footing_bearing_check(800.0, 0.0, 80.0, 0.0, 0.0, 2.5, 2.5, 0.5, q_adm_kpa=200.0)
    ok(f_trap["pressure_shape"] == "trapezoidal" and abs(f_trap["sigma_max_kpa"] - 171.2) < 0.2 and f_trap["passes"], f"zapata 2.5x2.5 trapezoidal σmax={f_trap['sigma_max_kpa']:.2f} kPa, σmin={f_trap['sigma_min_kpa']:.2f} kPa")
    f_tri = footing_bearing_check(800.0, 0.0, 500.0, 0.0, 0.0, 2.5, 2.5, 0.5, q_adm_kpa=200.0)
    ok(f_tri["pressure_shape"] == "triangular" and f_tri["sigma_min_kpa"] == 0.0, f"zapata triangular σmax={f_tri['sigma_max_kpa']:.1f} kPa")
    sf = footing_structural_design(1.35 * 800.0, 0.0, 1.35 * 80.0, 0.0, 0.0, 2.5, 2.5, 0.55)
    ok(sf["punching_passes"] and sf["v_ed_mpa"] < sf["v_rd_c_mpa"] and sf["as_x_cm2"] > 0, f"punzonamiento vEd={sf['v_ed_mpa']:.3f} < vRd,c={sf['v_rd_c_mpa']:.3f} MPa")
    ec7_d = footing_bearing_check(800.0, 0.0, 80.0, 30.0, 0.0, 2.5, 2.5, 0.5, bearing_mode="ec7_drained", soil={"phi_deg": 32.0, "c_kpa": 5.0, "df_m": 1.0})
    ok(ec7_d["q_limit_kpa"] > 200.0 and ec7_d["bearing_passes"], f"EC7 drenado q_Rd={ec7_d['q_limit_kpa']:.1f} kPa")
    sz = size_footing((800.0, 0.0, 80.0, 0.0, 0.0), (1080.0, 0.0, 108.0, 0.0, 0.0), q_adm_kpa=200.0)
    ok(sz["passes"] and sz["B_m"] >= 2.25 and sz["L_m"] >= 2.25, f"búsqueda mínimo B={sz['B_m']}xL={sz['L_m']}xh={sz['h_m']}")

    srv = MCPServer("test")
    register_all(srv, read_only=False)
    srv_ro = MCPServer("test_ro")
    register_all(srv_ro, read_only=True)

    with tempfile.TemporaryDirectory() as td:
        om, app = _build_mock(Path(td))
        print("== Herramientas MCP EC2, EC8 y Zapatas")
        ec2_out = _call(
            srv_ro, om, app, "robot_check_ec2_members",
            {"cases": "101", "provided_steel": {"V30x50": {"as_bottom_cm2": 10.0, "as_top_cm2": 6.0, "asw_s_cm2_m": 4.0}, "P40x40": {"as_total_cm2": 20.0}}},
        )
        ok(ec2_out["summary"]["checked"] == 2 and len(ec2_out["items"]) == 2, "robot_check_ec2_members evalúa viga y pilar por ruta bulk")
        col_item = next(x for x in ec2_out["items"] if x["kind"] == "COLUMN")
        ok("signs" in col_item["governing"] and col_item["utilization"] is not None, f"pilar usa combinación espectral de 8 signos: {col_item['governing']['signs']}")

        ec8_out = _call(srv_ro, om, app, "robot_check_ec8_drifts", {"cases": "2", "q_d": 3.0, "nu": 0.5, "gravity_case": 1})
        ok(len(ec8_out["storeys"]) == 3 and not ec8_out["summary"]["passes"], "robot_check_ec8_drifts evalúa 3 pisos y detecta deriva P2 > límite 15 mm")
        ok(ec8_out["storeys"][0]["checks"][0]["theta"] is not None, "robot_check_ec8_drifts calcula θ P-Δ con caso gravitatorio")

        ft_out = _call(srv_ro, om, app, "robot_design_footings", {"sls_cases": "201", "uls_cases": "101", "q_adm_kpa": 200.0})
        ok(ft_out["summary"]["total_nodes"] == 2 and ft_out["summary"]["passing"] == 2 and len(ft_out["rows"]) == 2, f"robot_design_footings dimensiona 2 zapatas: {ft_out['rows'][0]}")

        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        rw_names = {t.name for t in srv._tool_manager.list_tools()}
        ok({"robot_check_ec2_members", "robot_check_ec8_drifts", "robot_design_footings"} <= ro_names and len(ro_names) == 46 and len(rw_names) == 116, f"herramientas registradas: normal={len(rw_names)}, read_only={len(ro_names)}")

    print(f"offline_ec2_ec8_footings_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
