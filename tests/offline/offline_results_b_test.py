"""Pruebas sin Robot para Fase 7B y Step 0: tensiones de barra, FE paneles, cortes, formas modales y exportación.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_results_b_test.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from robot_structural_mcp.domains.results.export import sanitize_sheet_names  # noqa: E402
from robot_structural_mcp.engineering.stress_cut import (  # noqa: E402
    bar_analytic_stresses,
    bending_stress_mpa,
    integrate_panel_cut,
    point_on_polygon_3d,
    sample_segment_3d,
)
from robot_structural_mcp.registry import register_all  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for k, v in mapping.items():
            setattr(self, k, FakeEnumVal(k) if isinstance(v, str) else v)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType(
        {"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE", "I_OT_FINITE_ELEMENT": "I_OT_FE"}
    )
    IRobotLabelType = FakeEnumType({"I_LT_BAR_SECTION": 2, "I_LT_SUPPORT": 1})
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotComponentType = FakeEnumType({"I_CT_FE_RESULT_PARAMS": 201})
    IRobotFeLayerType = FakeEnumType({"I_FLT_MIDDLE": 1, "I_FLT_UPPER": 2, "I_FLT_LOWER": 3, "I_FLT_ABSOLUTE_MAXIMUM": 4})
    IRobotObjLocalXDirDefinitionType = FakeEnumType({"I_OLXDDT_CARTESIAN": 1})
    IRobotBarSectionDataValue = FakeEnumType(
        {"I_BSDV_AX": 1, "I_BSDV_IY": 2, "I_BSDV_IZ": 3, "I_BSDV_VZ": 4, "I_BSDV_VPZ": 5, "I_BSDV_VY": 6, "I_BSDV_VPY": 7, "I_BSDV_AVZ": 8}
    )
    IRobotBarSectionConcreteDataValue = FakeEnumType({"I_BSCDV_BEAM_B": 1, "I_BSCDV_BEAM_H": 2})

    @staticmethod
    def IRobotNode(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBar(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotSimpleCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotObjObject(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotGeoContour(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotBarSectionData(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotFiniteElement(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotFeResultParams(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotModalAnalysisParams(o: Any) -> Any:
        return o


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, i: int) -> Any:
        return self._items[i - 1]


class FakeSelection:
    def __init__(self, items: list[int] | None = None) -> None:
        self.items = list(items or [])

    @property
    def Count(self) -> int:
        return len(self.items)

    def Get(self, i: int) -> int:
        return self.items[i - 1]

    def AddOne(self, n: int) -> None:
        if int(n) not in self.items:
            self.items.append(int(n))

    def FromText(self, txt: str) -> None:
        self.items = [int(t) for t in txt.split() if t.isdigit()]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.items)


class FakeObj:
    def __init__(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


class FakeSectionData:
    IsConcrete = False

    def __init__(self, vals: dict[int, float]) -> None:
        self._vals = vals

    def GetValue(self, k: int) -> float:
        return self._vals[int(k)]


class FakePanel:
    def __init__(self, num_p: int, verts: list[tuple[float, float, float]]) -> None:
        self.Number = num_p
        segs = [FakeObj(P1=FakeObj(X=v[0], Y=v[1], Z=v[2])) for v in verts]
        contour = FakeObj(Type=FakeEnumVal("I_GOT_CONTOUR"), Segments=FakeCol(segs))
        self.Main = FakeObj(GetGeometry=lambda: contour, FiniteElems="")


class FakeBar:
    def __init__(self, num_b: int, sec: str) -> None:
        self.Number = num_b
        self._sec = sec

    def HasLabel(self, _lt: Any) -> bool:
        return bool(self._sec)

    def GetLabelName(self, _lt: Any) -> str:
        return self._sec


class FakeFeParams:
    Panel = 0
    Case = 0
    Element = 0
    Node = 0
    Layer = 1

    def SetDirX(self, _t: Any, _x: float, _y: float, _z: float) -> None:
        pass


class FakeResultServer:
    Available = True
    Status = FakeEnumVal("AVAILABLE")

    def __init__(self, nodes_map: dict[int, Any]) -> None:
        class _Bars:
            class Forces:
                @staticmethod
                def Value(_b: int, _c: int, pos: float) -> Any:
                    # Viga biapoyada 6 m, q=10 kN/m: M(x) = qL^2/2 * x(1-x) -> x=0.5 => M = 45 kN·m
                    my = 45.0 * 4.0 * pos * (1.0 - pos)
                    fz = 30.0 * (1.0 - 2.0 * pos)
                    return FakeObj(FX=0.0, FY=0.0, FZ=fz * 1e3, MX=0.0, MY=my * 1e3, MZ=0.0)

            class Stresses:
                @staticmethod
                def Value(_b: int, _c: int, pos: float) -> Any:
                    smax = 80.78 * 4.0 * pos * (1.0 - pos)
                    return FakeObj(
                        FXSX=0.0, Smax=smax * 1e6, Smin=-smax * 1e6,
                        SmaxMY=smax * 1e6, SminMY=-smax * 1e6, SmaxMZ=0.0, SminMZ=0.0,
                        ShearY=0.0, ShearZ=12.5e6 * abs(1.0 - 2.0 * pos), Torsion=0.0,
                    )

        class _FiniteElems:
            @staticmethod
            def Detailed(params: FakeFeParams) -> Any:
                n = nodes_map[params.Node]
                # Losa 2x2 m en XY con Mxx = 10 + 20*y (kN·m/m) y Nyy = 50 kN/m
                mxx = (10.0 + 20.0 * n.Y) * 1e3
                stress_scale = 25e6 if int(params.Layer) == 2 else (-25e6 if int(params.Layer) == 3 else 0.0)
                return FakeObj(
                    MXX=mxx, MYY=8e3, MXY=1e3, NXX=0.0, NYY=50e3, NXY=5e3, QXX=15e3, QYY=0.0,
                    UXX=0.0002, UYY=0.0001, WNorm=-0.004,
                    SXX=stress_scale, SYY=0.5 * stress_scale, SXY=0.0,
                )

            @staticmethod
            def Principal(_params: FakeFeParams) -> Any:
                return FakeObj(UGX=0.0002, UGY=0.0001, UGZ=-0.004)

            @staticmethod
            def Complex(params: FakeFeParams) -> Any:
                n = nodes_map[params.Node]
                mxx = (10.0 + 20.0 * n.Y) * 1e3
                return FakeObj(MXX_TOP=mxx + 1e3, MXX_BOTTOM=-mxx - 1e3, MYY_TOP=9e3, MYY_BOTTOM=-9e3)

            @staticmethod
            def Reinforcement(_e: int, _n: int) -> Any:
                return FakeObj(CalcError=False, AX_TOP=0.0004, AX_BOTTOM=0.0008, AY_TOP=0.0003, AY_BOTTOM=0.0006)

        class _Advanced:
            class Eigenvalues:
                @staticmethod
                def Value(_c: int, mode: int) -> Any:
                    return FakeObj(
                        Period=0.5 / mode, Frequence=2.0 * mode, EigenValue=(2 * 3.14159 * 2 * mode) ** 2,
                        Damping=5.0, Precision=1e-7 * mode, Energy=100.0,
                        AvPartCoeff=FakeObj(UX=1.25 / mode, UY=0.1, UZ=0.0),
                    )

            class MassSum:
                @staticmethod
                def Total(_c: int, _cnt: int) -> Any:
                    return FakeObj(UX=100_000.0, UY=100_000.0, UZ=100_000.0)

                @staticmethod
                def Current(_c: int, mode: int) -> Any:
                    return FakeObj(UX=75.0 if mode == 1 else 20.0, UY=5.0, UZ=0.0)

                @staticmethod
                def Relative(_c: int, mode: int) -> Any:
                    return FakeObj(UX=75.0 if mode == 1 else 95.0, UY=5.0 * mode, UZ=0.0)

            class Eigenvectors:
                @staticmethod
                def Value(nid: int, _c: int, _mode: int) -> Any:
                    # Coordenada Z crece con nid -> forma modal creciente hasta punta
                    n = nodes_map[nid]
                    return FakeObj(UX=0.25 * n.X + 0.5 * n.Y, UY=0.1, UZ=0.0, RX=0.0, RY=0.05, RZ=0.0)

        self.Bars = _Bars()
        self.FiniteElems = _FiniteElems()
        self.Advanced = _Advanced()


def _build_mock(tmpdir: Path) -> tuple[Any, Any]:
    nodes = {
        1: FakeObj(Number=1, X=0.0, Y=0.0, Z=0.0),
        2: FakeObj(Number=2, X=2.0, Y=0.0, Z=0.0),
        3: FakeObj(Number=3, X=2.0, Y=1.0, Z=0.0),
        4: FakeObj(Number=4, X=0.0, Y=1.0, Z=0.0),
    }
    bars = {1: FakeBar(1, "IPE 300")}
    panels = {1: FakePanel(1, [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0), (0.0, 1.0, 0.0)])}
    cases = {
        1: FakeObj(Number=1, Name="DL", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("STATIC_LINEAR"), ModesCount=0),
        2: FakeObj(
            Number=2, Name="MODAL", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("DYNAMIC_MODAL"), ModesCount=2,
            GetAnalysisParams=lambda: FakeObj(
                Method=FakeEnumVal("LANCZOS"), MassMatrix=FakeEnumVal("LUMPED"),
                Tolerance=1e-5, IterationsCount=40, ModesCount=2, MassParticipation=90.0, SturmVerification=True,
            ),
        ),
    }
    # IPE 300 exacto: A=53.81 cm2, Iy=8356 cm4, z=15 cm -> Wel,y=557.07 cm3
    ipe300 = FakeSectionData({1: 53.81e-4, 2: 8356e-8, 3: 604e-8, 4: 0.15, 5: 0.15, 6: 0.075, 7: 0.075, 8: 25.7e-4})

    class _Labels:
        @staticmethod
        def Exist(_lt: Any, name: str) -> bool:
            return name == "IPE 300"

        @staticmethod
        def Get(_lt: Any, _name: str) -> Any:
            return FakeObj(Data=ipe300)

    class _Selections:
        @staticmethod
        def Create(_ot: Any) -> FakeSelection:
            return FakeSelection([])

        @staticmethod
        def CreateFull(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else (panels if str(ot) == "I_OT_PANEL" else nodes)))

        @staticmethod
        def Get(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else (panels if str(ot) == "I_OT_PANEL" else nodes)))

    class _Nodes:
        @staticmethod
        def Get(n: int) -> Any:
            return nodes[n]

        @staticmethod
        def GetAll() -> FakeCol:
            return FakeCol(list(nodes.values()))

        @staticmethod
        def GetMany(sel: FakeSelection) -> FakeCol:
            return FakeCol([nodes[i] for i in sel.items if i in nodes])

    class _Bars:
        @staticmethod
        def GetMany(sel: FakeSelection) -> FakeCol:
            return FakeCol([bars[i] for i in sel.items if i in bars])

    class _Objects:
        @staticmethod
        def Exist(n: int) -> bool:
            return n in panels

        @staticmethod
        def Get(n: int) -> Any:
            return panels[n]

    class _Cases:
        @staticmethod
        def Exist(n: int) -> bool:
            return n in cases

        @staticmethod
        def Get(n: int) -> Any:
            return cases[n]

        @staticmethod
        def GetAll() -> FakeCol:
            return FakeCol(list(cases.values()))

    structure = FakeObj(
        Nodes=_Nodes(), Bars=_Bars(), Objects=_Objects(), Cases=_Cases(),
        Labels=_Labels(), Selections=_Selections(), Storeys=FakeCol([]), Results=FakeResultServer(nodes),
    )
    project = FakeObj(FileName=str(tmpdir / "b.rtd"), IsActive=True, Type=FakeEnumVal("FRAME_3D"), Structure=structure)
    app = FakeObj(Visible=1, Project=project, CmpntFactory=FakeObj(Create=lambda _ct: FakeFeParams()))
    return FakeOM, app


def _call(srv: Any, app: Any, tool: str, args: dict[str, Any]) -> Any:
    box: dict[str, Any] = {}
    _with_mock(FakeOM, app, lambda: box.setdefault("res", _call_tool(srv, tool, args)))
    return box["res"]


def run() -> int:
    passed = 0

    def ok(cond: bool, msg: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(msg)
        passed += 1
        print(f"  [OK] {msg}")

    print("== engineering puro (viga IPE 300 6m e integral en corte de losa)")
    sig = bending_stress_mpa(45.0, 8356.0, 15.0)
    ok(abs(sig - 80.7803) < 0.01, f"sigma = M*z/I = {sig:.4f} MPa (~80.78 MPa)")
    st_an = bar_analytic_stresses(0.0, 0.0, 30.0, 0.0, 45.0, 0.0, area_cm2=53.81, iy_cm4=8356.0, iz_cm4=604.0, cz_pos_cm=15.0, cz_neg_cm=15.0, cy_pos_cm=7.5, cy_neg_cm=7.5)
    ok(abs(st_an["sigma_max_mpa"] - 80.78) < 0.02 and abs(st_an["sigma_min_mpa"] + 80.78) < 0.02, f"envolvente fibras extremas ±{st_an['sigma_max_mpa']} MPa")

    # Corte de 1 m de ancho con distribución lineal Mxx(y) = 10 + 20*y => ∫0^1 (10+20y) dy = 20 kN·m
    _, s_vals, _ = sample_segment_3d((1.0, 0.0, 0.0), (1.0, 1.0, 0.0), 21)
    cut_fields = [{"MXX": 10.0 + 20.0 * s} for s in s_vals]
    res_cut = integrate_panel_cut(s_vals, cut_fields, (0.0, 1.0))
    ok(abs(res_cut["moment_out_plane_knm"] - 20.0) < 1e-6, f"integral trapecios Mxx lineal = {res_cut['moment_out_plane_knm']} kN·m (exacto 20.0)")
    in_p, _ = point_on_polygon_3d((1.0, 0.5, 0.0), [(0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0)])
    out_p, _ = point_on_polygon_3d((3.0, 0.5, 0.0), [(0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0)])
    ok(in_p and not out_p, "verificación geométrica de punto dentro/fuera de panel")

    print("== Step 0 (nombres de hoja XLSX y exportación directa)")
    sheets = sanitize_sheet_names(["ELU/ELS", "X" * 40, "X" * 40])
    ok(sheets == ["ELU_ELS", "X" * 31, f"{'X' * 27} (2)"], f"sanitize_sheet_names: {sheets}")

    srv = MCPServer("rw")
    register_all(srv, read_only=False)
    srv_ro = MCPServer("ro")
    register_all(srv_ro, read_only=True)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _, app = _build_mock(tmp)

        print("== 7.2 robot_get_bar_stresses")
        bs = _call(srv, app, "robot_get_bar_stresses", {"cases": "1", "points": 3})
        mid_st = bs["items"][0]["by_case"][0]["stations"][1]
        ok(abs(mid_st["analytic_stresses_mpa"]["sigma_max_mpa"] - 80.78) < 0.02 and abs(mid_st["robot_stresses_mpa"]["smax_mpa"] - 80.78) < 0.05, f"centro luz Smax={mid_st['analytic_stresses_mpa']['sigma_max_mpa']} MPa")

        print("== 7.2 robot_get_panel_results (extremos, top/bottom, diseño, punto y guarda)")
        pr = _call(srv, app, "robot_get_panel_results", {"cases": "1", "points": [[1.0, 0.5, 0.0]], "include_reinforcement": True})
        ext = pr["items"][0]["by_case"][0]["extremes"]
        pt_v = pr["at_points"][0]["by_case"][0]["values"]
        ok(ext["MXX"]["max"]["value"] == 30.0 and ext["MXX"]["min"]["value"] == 10.0, f"MXX panel min/max={ext['MXX']['min']['value']}/{ext['MXX']['max']['value']}")
        ok(ext["SXX_TOP"]["max"]["value"] == 25.0 and ext["SXX_BOTTOM"]["max"]["value"] == -25.0 and ext["MXX_TOP"]["max"]["value"] == 31.0 and ext["AX_BOTTOM"]["max"]["value"] == 8.0, "capas top/bottom, Complex y Reinforcement")
        ok(abs(pt_v["MXX"] - 20.0) < 0.5, f"interpolación en centro [1, 0.5, 0]: MXX={pt_v['MXX']}")
        try:
            _call(srv, app, "robot_get_panel_results", {"cases": "1", "points": [[5.0, 5.0, 0.0]]})
            raise AssertionError("Esperado ToolError por punto fuera del panel")
        except Exception as exc:
            ok("no pertenece" in str(exc), f"punto fuera del panel rechazado: {exc}")

        print("== 7.2 robot_get_cut_forces")
        cf = _call(srv, app, "robot_get_cut_forces", {"panel": 1, "start": [1.0, 0.0, 0.0], "end": [1.0, 1.0, 0.0], "cases": "1", "samples": 21})
        c0 = cf["by_case"][0]
        ok(cf["method"] == "python_fe_line_integration" and abs(c0["moment_out_plane_knm"] - 20.0) < 0.5, f"corte 1 m: M={c0['moment_out_plane_knm']} kN·m")
        try:
            _call(srv, app, "robot_get_cut_forces", {"panel": 1, "start": [0.0, 0.0, 0.0], "end": [5.0, 0.0, 0.0], "cases": "1"})
            raise AssertionError("Esperado ToolError por corte fuera del panel")
        except Exception as exc:
            ok("pertenecer al panel" in str(exc), "rechaza línea de corte fuera del panel")

        print("== 7.3 robot_get_mode_shapes y robot_get_modal_results extendido")
        ms = _call(srv, app, "robot_get_mode_shapes", {"case": 2, "modes": [1, 2], "limit": 2, "offset": 1})
        ok(ms["count"] == 2 and ms["has_more"] is True and ms["items"][0]["modes"]["1"]["ux"] <= 1.0, f"formas modales paginadas (count={ms['count']}, has_more={ms['has_more']})")
        mr = _call(srv, app, "robot_get_modal_results", {"case": 2})
        ok(
            mr["total_mass_kg"]["x"] == 100000.0
            and mr["convergence"]["method"] == "LANCZOS"
            and mr["modes"][0]["effective_mass_t"]["ux"] == 75.0
            and mr["modes"][0]["participation_factor"]["ux"] == 1.25,
            "tabla modal extendida con masas efectivas (t), total_mass_kg, participación y convergencia",
        )

        print("== exportación directa desde robot_export_results (Step 0)")
        exp = _call(srv, app, "robot_export_results", {"filename": "stresses", "query": {"object_type": "bars", "cases": "1"}, "output_dir": str(tmp)})
        ok(exp["exported"] and exp["rows_written"] == 3 and "rows" not in exp, f"exportación directa query: {exp['rows_written']} filas")

        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        ok(len(ro_names) >= 42 and all(n in ro_names for n in ("robot_get_bar_stresses", "robot_get_panel_results", "robot_get_cut_forces", "robot_get_mode_shapes")), f"read_only=True registra {len(ro_names)} herramientas (>=42)")

    print(f"offline_results_b_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
