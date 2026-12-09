"""Pruebas sin Robot para Fase 8A: dimensionamiento acero (RDimServer) y hormigón (ConcrReinfEngine).

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_design_robot_test.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402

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
    IRobotObjectType = FakeEnumType({"I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_NODE": "I_OT_NODE", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType({"I_LT_MATERIAL": 1, "I_LT_BAR_SECTION": 2, "I_LT_MEMBER_TYPE": 25})
    IRobotCodeType = FakeEnumType({"I_CT_STEEL_STRUCTURES": 1, "I_CT_RC_THEORETICAL_REINF": 2})
    IRobotGeoObjectType = FakeEnumType({"I_GOT_CONTOUR": "I_GOT_CONTOUR"})
    IRobotReinforceCalcMethods = FakeEnumType({"I_RCM_WOOD_ARMER": 0, "I_RCM_ANALYTICAL": 1, "I_RCM_NEN": 2})
    IRDimServerMode = FakeEnumType({"I_DSM_STEEL": 1})
    IRDimMembDefLengthDataType = FakeEnumType({"I_DMDLDT_LENGTH_Y": 1, "I_DMDLDT_LENGTH_Z": 2})
    IRDimMembDefDeflDataType = FakeEnumType({"I_DMDDDT_DEFL_Y": 1, "I_DMDDDT_DEFL_Z": 2})
    IRDimCalcParamVerifType = FakeEnumType({"I_DCPVT_MEMBERS_VERIF": 1, "I_DCPVT_GROUPS_VERIF": 2})
    IRDimCalcParamLimitStateType = FakeEnumType({"I_DCPLST_ULTIMATE": 1, "I_DCPLST_SERVICEABILITY": 2})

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

    @staticmethod
    def IRobotObjObject(o: Any) -> Any:
        return o

    class IRobotBarSectionDataValue:
        I_BSDV_AX = 1
        I_BSDV_IX = 2
        I_BSDV_IY = 3
        I_BSDV_IZ = 4

    class IRobotBarSectionConcreteDataValue:
        I_BSCDV_BEAM_B = 1
        I_BSCDV_BEAM_H = 2

    @staticmethod
    def IRobotGeoContour(o: Any) -> Any:
        return o

    @staticmethod
    def IRDimServer(o: Any) -> Any:
        return o

    @staticmethod
    def IRDimMembDefData(o: Any) -> Any:
        return o

    @staticmethod
    def IRDimStream(o: Any) -> Any:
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
    def __init__(self, items: list[int] | None = None) -> None:
        self.items = list(items or [])

    @property
    def Count(self) -> int:
        return len(self.items)

    def Clear(self) -> None:
        self.items.clear()

    def AddOne(self, n: int) -> None:
        if int(n) not in self.items:
            self.items.append(int(n))

    def Add(self, other: FakeSelection) -> None:
        for x in other.items:
            self.AddOne(x)

    def FromText(self, txt: str) -> None:
        self.items = [int(t) for t in txt.split() if t.isdigit()]

    def Get(self, i: int) -> int:
        return self.items[i - 1]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.items)


class FakeObj:
    def __init__(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


class FakeMembDefData:
    def __init__(self) -> None:
        self.lengths: dict[int, float] = {}
        self.defls: dict[int, float] = {}
        self.CodeParams = FakeObj(BuckLengthCoeffY=1.0, BuckLengthCoeffZ=1.0, LateralBuckling=False, LatBuckCoeffUpper=1.0, LatBuckCoeffLower=1.0)

    def SetLengthYZUV(self, k: int, v: float) -> None:
        self.lengths[int(k)] = float(v)

    def SetDeflYZ(self, k: int, v: float) -> None:
        self.defls[int(k)] = float(v)


def _build_mock(tmpdir: Path, *, with_bar_reinf: bool = False) -> tuple[Any, Any, dict[int, Any], dict[int, Any]]:
    nodes = {
        1: FakeObj(Number=1, X=0.0, Y=0.0, Z=0.0),
        2: FakeObj(Number=2, X=6.0, Y=0.0, Z=0.0),
        3: FakeObj(Number=3, X=6.0, Y=6.0, Z=0.0),
        4: FakeObj(Number=4, X=0.0, Y=6.0, Z=0.0),
    }

    class _Bar:
        def __init__(self, num_b: int, sec: str) -> None:
            self.Number = num_b
            self.StartNode = 1
            self.EndNode = 2
            self.StructuralType = FakeEnumVal("BEAM")
            self._labels: dict[int, str] = {2: sec}

        def HasLabel(self, lt: int) -> bool:
            return int(lt) in self._labels

        def GetLabelName(self, lt: int) -> str:
            return self._labels[int(lt)]

        def SetLabel(self, lt: int, name: str) -> None:
            self._labels[int(lt)] = name

        def RemoveLabel(self, lt: int) -> None:
            self._labels.pop(int(lt), None)

    bars = {1: _Bar(1, "IPE 300"), 2: _Bar(2, "IPE 300")}
    verts = [(0.0, 0.0, 0.0), (6.0, 0.0, 0.0), (6.0, 6.0, 0.0), (0.0, 6.0, 0.0)]
    panels = {1: FakeObj(Number=1, Main=FakeObj(GetGeometry=lambda: FakeObj(Type=FakeEnumVal("I_GOT_CONTOUR"), Segments=FakeCol([FakeObj(P1=FakeObj(X=v[0], Y=v[1], Z=v[2])) for v in verts])), FiniteElems=""))}
    def sec_data(mat: str = "", conc: bool = False) -> Any:
        return FakeObj(
            ShapeType=FakeEnumVal("I_BSST_USER_I_BISYM"),
            MaterialName=mat,
            IsConcrete=conc,
            GetValue=lambda _k: 1e-4,
        )

    labels_store: dict[tuple[int, str], Any] = {
        (1, "S235"): FakeObj(Name="S235", Data=FakeObj(E=210e9, NU=0.3, RO=7850.0 * 9.81, RE=235e6, RT=360e6)),
        (2, "IPE 300"): FakeObj(Name="IPE 300", Data=sec_data("S235", False)),
        (2, "IPE 200"): FakeObj(Name="IPE 200", Data=sec_data("S235", False)),
    }
    groups_store: dict[int, Any] = {}

    class _Labels:
        @staticmethod
        def Exist(lt: int, name: str) -> bool:
            return (int(lt), name) in labels_store

        @staticmethod
        def Get(lt: int, name: str) -> Any:
            return labels_store[(int(lt), name)]

        @staticmethod
        def Create(lt: int, name: str) -> Any:
            lbl = FakeObj(Name=name, Data=FakeMembDefData())
            labels_store[(int(lt), name)] = lbl
            return lbl

        @staticmethod
        def Store(lbl: Any) -> None:
            labels_store[(25, lbl.Name)] = lbl

        @staticmethod
        def Delete(lt: int, name: str) -> None:
            labels_store.pop((int(lt), name), None)

    class _Stream:
        def __init__(self) -> None:
            self.text = ""

        def Clear(self) -> None:
            self.text = ""

        def WriteText(self, t: str) -> None:
            self.text = t

    class _GroupsService:
        @property
        def Count(self) -> int:
            return len(groups_store)

        @staticmethod
        def GetUserNo(idx: int) -> int:
            return sorted(groups_store)[idx - 1]

        @staticmethod
        def New(_like: int, new_no: int) -> Any:
            return FakeObj(No=new_no, Name="", Material="", memb="", profs="", SetMembList=lambda s: None, SetProfsList=lambda s: None)

        @staticmethod
        def Save(grp: Any) -> None:
            groups_store[int(grp.No)] = grp

        @staticmethod
        def Get(no: int) -> Any:
            return groups_store[int(no)]

        @staticmethod
        def Delete(no: int) -> None:
            groups_store.pop(int(no), None)

    calc_state = {"optim": False}

    class _CalcParam:
        @staticmethod
        def SetObjsList(_vt: Any, _st: Any) -> None:
            pass

        @staticmethod
        def SetUlsLoadsList(_st: Any) -> None:
            pass

        @staticmethod
        def SetSlsLoadsList(_st: Any) -> None:
            pass

        @staticmethod
        def SetLimitState(_ls: Any, _v: int) -> None:
            pass

        @staticmethod
        def GetOptimParam() -> Any:
            return FakeObj(Optimization=0)

        @staticmethod
        def SetOptimParam(opt: Any) -> None:
            calc_state["optim"] = bool(opt.Optimization)

    class _AllRes:
        @staticmethod
        def Get(oid: int) -> Any:
            if calc_state["optim"]:
                return FakeObj(Ratio=0.92, GovernCaseName="101 ULS", ProfileName="IPE 300", OptimProfileName="IPE 200", GovernCheck="EC3 6.2.5 bending")
            ratio = 0.305 if oid == 1 else 1.12
            return FakeObj(Ratio=ratio, GovernCaseName="101 ULS", ProfileName="IPE 300", GovernCheck="EC3 6.3.3 buckling")

    class _CalcEngine:
        @staticmethod
        def GetCalcParam() -> _CalcParam:
            return _CalcParam()

        @staticmethod
        def SetCalcParam(_cp: Any) -> None:
            pass

        @staticmethod
        def Solve(_obs: Any) -> None:
            pass

        @staticmethod
        def Results() -> _AllRes:
            return _AllRes()

    rdim = FakeObj(Mode=None, Connection=FakeObj(GetStream=_Stream), GroupsService=_GroupsService(), CalculEngine=_CalcEngine())
    slab_params = FakeObj(Panels=FakeSelection(), CasesULS=FakeSelection(), CasesSLS=FakeSelection(), Method=None)
    memb_params = FakeObj(Members=FakeSelection(), CasesULS=FakeSelection(), CasesSLS=FakeSelection(), CombULS=False, CombSLS=False)
    concr = FakeObj(
        SlabRequiredReinf=FakeObj(Params=slab_params, Calculate=lambda: True, GetCalculatedPanels=lambda: FakeSelection([1])),
        MemberRequiredReinf=FakeObj(Params=memb_params, Calculate=lambda: True, GetCalculatedMembers=lambda: FakeSelection([1, 2])),
    )

    class _FiniteElemsRes:
        @staticmethod
        def Reinforcement(_e: int, nid: int) -> Any:
            return FakeObj(CalcError=False, AX_TOP=1.2e-4, AX_BOTTOM=(2.42e-4 if nid == 1 else 1.8e-4), AY_TOP=1.1e-4, AY_BOTTOM=2.1e-4, A_MIN=1.3e-4)

    bars_res = FakeObj(Forces=FakeObj(Value=lambda _b, _c, _x: FakeObj(FX=0.0, FY=0.0, FZ=30e3, MX=0.0, MY=45e3, MZ=0.0)))
    if with_bar_reinf:
        bars_res.Reinforcement = FakeObj(Value=lambda _b, _c, _x: FakeObj(AsTop=2.5e-4, AsBottom=4.8e-4, AsShear=3.1e-4))
    results_srv = FakeObj(Status=FakeEnumVal("AVAILABLE"), Available=True, FiniteElems=_FiniteElemsRes(), Bars=bars_res)

    cases = {
        1: FakeObj(Number=1, Name="DL", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("STATIC_LINEAR")),
        101: FakeObj(
            Number=101,
            Name="ULS1",
            Type=FakeEnumVal("COMBINATION"),
            AnalizeType=FakeEnumVal("COMB"),
            CaseFactors=FakeCol([FakeObj(CaseNumber=1, Factor=1.35)]),
        ),
    }

    class _Selections:
        @staticmethod
        def Create(_ot: Any) -> FakeSelection:
            return FakeSelection([])

        @staticmethod
        def CreateFull(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else (panels if str(ot) == "I_OT_PANEL" else nodes)))

        @staticmethod
        def CreateByLabel(_ot: Any, lt: int, name: str) -> FakeSelection:
            return FakeSelection([b.Number for b in bars.values() if b.GetLabelName(lt) if b.HasLabel(lt) and b.GetLabelName(lt) == name])

        @staticmethod
        def Get(ot: Any) -> FakeSelection:
            return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else (panels if str(ot) == "I_OT_PANEL" else nodes)))

    prefs = FakeObj(GetActiveCode=lambda ct: "EN 1993-1-1:2005" if int(ct) == 1 else "EN 1992-1-1:2004")
    structure = FakeObj(
        Nodes=FakeObj(Get=lambda n: nodes[n], GetAll=lambda: FakeCol(list(nodes.values())), GetMany=lambda sel: FakeCol([nodes[i] for i in sel.items])),
        Bars=FakeObj(Get=lambda n: bars[n], GetAll=lambda: FakeCol(list(bars.values())), GetMany=lambda sel: FakeCol([bars[i] for i in sel.items])),
        Objects=FakeObj(Get=lambda n: panels[n]),
        Cases=FakeObj(Exist=lambda n: n in cases, Get=lambda n: cases[n], GetAll=lambda: FakeCol(list(cases.values()))),
        Selections=_Selections(),
        Labels=_Labels(),
        Storeys=FakeCol([]),
        Results=results_srv,
    )
    project = FakeObj(
        Name="Design Test",
        FileName=str(tmpdir / "design.rtd"),
        IsActive=True,
        Type=FakeEnumVal("FRAME_3D"),
        SaveToFormat=lambda _fmt, p: Path(p).write_bytes(b"RTD_BACKUP") or True,
        Structure=structure,
        Preferences=prefs,
        ConcrReinfEngine=concr,
    )
    app = FakeObj(Visible=1, Interactive=1, Project=project, Kernel=FakeObj(GetExtension=lambda _name: rdim))
    return FakeOM, app, bars, groups_store


def _call(srv: Any, om: Any, app: Any, tool: str, args: dict[str, Any]) -> Any:
    box: dict[str, Any] = {}
    _with_mock(om, app, lambda: box.setdefault("res", _call_tool(srv, tool, args)))
    return box["res"]


def run() -> int:
    passed = 0

    def ok(cond: bool, msg: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(msg)
        passed += 1
        print(f"  [OK] {msg}")

    srv = MCPServer("rw")
    register_all(srv, read_only=False)
    srv_ro = MCPServer("ro")
    register_all(srv_ro, read_only=True)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        om, app, bars, groups = _build_mock(tmp, with_bar_reinf=False)

        print("== 8.1 robot_define_steel_member_type (dry run, apply, read-back, overwrite guard)")
        mt_dry = _call(srv, om, app, "robot_define_steel_member_type", {"name": "VIGA_6M", "buckling_coef_y": 1.0, "buckling_coef_z": 0.7, "ltb_enabled": True, "deflection_limit_z_ratio": 300, "selection": "1 2"})
        ok(not mt_dry["applied"] and mt_dry["assign_bars_count"] == 2, "dry run sin tocar barras")
        mt_app = _call(srv, om, app, "robot_define_steel_member_type", {"name": "VIGA_6M", "buckling_coef_y": 1.0, "buckling_coef_z": 0.7, "ltb_enabled": True, "deflection_limit_z_ratio": 300, "selection": "1 2", "dry_run": False, "discard_results": True})
        ok(mt_app["applied"] and mt_app["readback"]["buckling_coef_z"] == 0.7 and mt_app["readback"]["assigned_bars"] == 2, f"read-back member type OK: {mt_app['readback']}")
        try:
            _call(srv, om, app, "robot_define_steel_member_type", {"name": "VIGA_6M", "dry_run": False, "discard_results": True})
            raise AssertionError("Esperado rechazo overwrite=False")
        except Exception as exc:
            ok("overwrite=true" in str(exc), "rechaza sobrescribir tipo de barra sin overwrite=True")

        print("== 8.1 robot_create_steel_design_group")
        grp = _call(srv, om, app, "robot_create_steel_design_group", {"group_no": 1, "bars": "1 2", "sections_family": "IPE", "dry_run": False})
        ok(grp["applied"] and 1 in groups and grp["readback"]["sections_family"] == ["IPE"], f"grupo de acero creado: {grp['readback']}")

        print("== 8.1 robot_run_steel_design (verify, size sin aplicar, apply_sizing con guard)")
        ver = _call(srv, om, app, "robot_run_steel_design", {"mode": "verify", "uls_cases": "101"})
        ok(ver["code"] == "EN 1993-1-1:2005" and ver["summary"]["passing"] == 1 and ver["summary"]["failing"] == 1 and ver["items"][1]["ratio"] == 1.12, f"verify: passing={ver['summary']['passing']}, failing={ver['summary']['failing']}")

        sz_no = _call(srv, om, app, "robot_run_steel_design", {"mode": "size", "uls_cases": "101", "apply_sizing": False})
        ok(sz_no["items"][0]["proposed_section"] == "IPE 200" and bars[1].GetLabelName(2) == "IPE 300", "size sin apply_sizing propone IPE 200 sin alterar el modelo")

        sz_dry = _call(srv, om, app, "robot_run_steel_design", {"mode": "size", "uls_cases": "101", "apply_sizing": True})
        ok(not sz_dry["sizing"]["applied"] and bars[1].GetLabelName(2) == "IPE 300", "apply_sizing=true respeta dry_run=true por defecto")

        try:
            _call(srv, om, app, "robot_run_steel_design", {"mode": "size", "uls_cases": "101", "apply_sizing": True, "dry_run": False, "discard_results": False})
            raise AssertionError("Esperado error discard_results=False")
        except Exception as exc:
            ok("discard_results" in str(exc), "apply_sizing=true exige discard_results=true si hay resultados")

        sz_ok = _call(srv, om, app, "robot_run_steel_design", {"mode": "size", "uls_cases": "101", "apply_sizing": True, "dry_run": False, "discard_results": True})
        ok(sz_ok["sizing"]["applied"] and bars[1].GetLabelName(2) == "IPE 200", "apply_sizing=true aplica IPE 200 a través del guarda")

        print("== 8.2 robot_run_rc_design y robot_get_rc_reinforcement")
        rc_pan = _call(srv, om, app, "robot_run_rc_design", {"targets": "both", "uls_cases": "101", "allow_aci_fallback": True})
        ok(rc_pan["code"] == "EN 1992-1-1:2004" and abs(rc_pan["panels"]["items"][0]["maxima"]["ax_bottom_cm2_m"]["value"] - 2.42) < 1e-6, f"losa RC: ax_bottom={rc_pan['panels']['items'][0]['maxima']['ax_bottom_cm2_m']}")
        ok("robot_note" in rc_pan["bars"] and "manual_hint_fr" in rc_pan["bars"], "barras sin lecturas escalares informa ruta manual FR y respaldo ACI")

        get_rc = _call(srv, om, app, "robot_get_rc_reinforcement", {"targets": "panels"})
        ok(get_rc["panels"]["items"][0]["points_count"] == 4 and abs(get_rc["panels"]["items"][0]["maxima"]["ay_bottom_cm2_m"]["value"] - 2.1) < 1e-6, "robot_get_rc_reinforcement lee máximos y mapa del panel")

        # Caso con lectura escalar directa de armadura en barras
        om2, app2, _, _ = _build_mock(tmp, with_bar_reinf=True)
        get_bar = _call(srv, om2, app2, "robot_get_rc_reinforcement", {"targets": "bars"})
        ok(get_bar["bars"]["items"][0]["as_bottom_cm2"] == 4.8 and get_bar["bars"]["items"][0]["as_shear_cm2_m"] == 3.1, "lectura As longitudinal/cortante en barras")

        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        rw_names = {t.name for t in srv._tool_manager.list_tools()}
        ok("robot_get_rc_reinforcement" in ro_names and len(ro_names) >= 43 and len(rw_names) >= 111, f"herramientas registradas: read_only={len(ro_names)} (>=43), normal={len(rw_names)} (>=111)")

    print(f"offline_design_robot_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
