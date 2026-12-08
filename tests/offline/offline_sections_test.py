"""Pruebas sin Robot para Fase 3: secciones personalizadas, hormigón T/L/circular, madera, variable y rangos.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_sections_test.py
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
    IRobotDatabaseType = FakeEnumType({"I_DT_SECTIONS": 1})
    IRobotObjectType = FakeEnumType({"I_OT_BAR": "I_OT_BAR"})
    IRobotLabelType = FakeEnumType({"I_LT_BAR_SECTION": "I_LT_BAR_SECTION", "I_LT_MATERIAL": "I_LT_MATERIAL"})
    IRobotBarSectionType = FakeEnumType(
        {
            "I_BST_STANDARD": 0, "I_BST_NS_I": 1, "I_BST_NS_BOX": 2, "I_BST_NS_TUBE": 3,
            "I_BST_NS_L": 4, "I_BST_NS_C": 5, "I_BST_NS_RECT": 6,
        }
    )
    IRobotBarSectionShapeType = FakeEnumType(
        {
            "I_BSST_UNKNOWN": "I_BSST_UNKNOWN",
            "I_BSST_USER_I_BISYM": "I_BSST_USER_I_BISYM",
            "I_BSST_USER_BOX": "I_BSST_USER_BOX",
            "I_BSST_USER_TUBE": "I_BSST_USER_TUBE",
            "I_BSST_USER_L": "I_BSST_USER_L",
            "I_BSST_USER_C_SHAPE": "I_BSST_USER_C_SHAPE",
            "I_BSST_RECT_FILLED": "I_BSST_RECT_FILLED",
            "I_BSST_CONCR_COL_R": "I_BSST_CONCR_COL_R",
            "I_BSST_CONCR_BEAM_RECT": "I_BSST_CONCR_BEAM_RECT",
            "I_BSST_CONCR_BEAM_T": "I_BSST_CONCR_BEAM_T",
            "I_BSST_CONCR_BEAM_L": "I_BSST_CONCR_BEAM_L",
            "I_BSST_CONCR_COL_C": "I_BSST_CONCR_COL_C",
            "I_BSST_WOOD_RECT": "I_BSST_WOOD_RECT",
        }
    )
    IRobotBarSectionDataValue = FakeEnumType(
        {
            "I_BSDV_AX": 0, "I_BSDV_IX": 3, "I_BSDV_IY": 4, "I_BSDV_IZ": 5,
            "I_BSDV_VY": 6, "I_BSDV_VPY": 7, "I_BSDV_VZ": 8, "I_BSDV_VPZ": 9,
            "I_BSDV_WEIGHT": 11, "I_BSDV_D": 12, "I_BSDV_BF": 13, "I_BSDV_TW": 14, "I_BSDV_TF": 15,
            "I_BSDV_WPLY": 16, "I_BSDV_WPLZ": 17,
        }
    )
    IRobotBarSectionNonstdDataValue = FakeEnumType(
        {
            "I_BSNDV_I_H": 100, "I_BSNDV_I_B": 101, "I_BSNDV_I_TW": 102, "I_BSNDV_I_TF": 103,
            "I_BSNDV_BOX_H": 110, "I_BSNDV_BOX_B": 111, "I_BSNDV_BOX_TW": 112, "I_BSNDV_BOX_TF": 113,
            "I_BSNDV_TUBE_D": 120, "I_BSNDV_TUBE_T": 121,
            "I_BSNDV_C_H": 130, "I_BSNDV_C_B": 131, "I_BSNDV_C_TW": 132, "I_BSNDV_C_TF": 133,
            "I_BSNDV_L_H": 140, "I_BSNDV_L_B": 141, "I_BSNDV_L_TW": 142, "I_BSNDV_L_TF": 143,
            "I_BSNDV_RECT_B": 150, "I_BSNDV_RECT_H": 151,
        }
    )
    IRobotBarSectionConcreteDataValue = FakeEnumType(
        {"I_BSCDV_BEAM_B": 1, "I_BSCDV_BEAM_H": 2, "I_BSCDV_BEAM_BF": 3, "I_BSCDV_BEAM_HF": 4, "I_BSCDV_COL_DE": 6}
    )

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarSectionData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotMaterialData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotSectionDatabase(obj: Any) -> Any:
        return obj


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeConcreteData:
    def __init__(self) -> None:
        self._vals: dict[int, float] = {}
        self.reduced = False
        self.red = (1.0, 1.0, 1.0)

    def SetValue(self, k: int, v: float) -> None:
        self._vals[int(k)] = float(v)

    def GetValue(self, k: int) -> float:
        return self._vals.get(int(k), 0.0)

    def SetReduction(self, flag: bool, ix: float, iy: float, iz: float) -> None:
        self.reduced = bool(flag)
        self.red = (float(ix), float(iy), float(iz))

    def GetReduction(self, ix: float, iy: float, iz: float) -> tuple[bool, float, float, float]:
        _ = ix, iy, iz
        return self.reduced, *self.red


class FakeNonstdData:
    def __init__(self) -> None:
        self.vals: dict[int, float] = {}

    def SetValue(self, k: int, v: float) -> None:
        self.vals[int(k)] = float(v)


class FakeSectionData:
    def __init__(self) -> None:
        self.Type = 0
        self.ShapeType = FakeEnumVal("I_BSST_UNKNOWN")
        self.MaterialName = ""
        self.Concrete = FakeConcreteData()
        self._ns: dict[int, FakeNonstdData] = {}
        self._vals: dict[int, float] = {}
        self.it_multiplier = 1.0

    @property
    def IsConcrete(self) -> bool:
        return "CONCR" in str(self.ShapeType)

    def CreateNonstd(self, pos: int) -> FakeNonstdData:
        self._ns[int(pos)] = FakeNonstdData()
        return self._ns[int(pos)]

    def LoadFromDBase(self, name: str) -> int:
        if "HEA" in name or "IPE" in name:
            self.ShapeType = FakeEnumVal("I_BSST_HEA" if "HEA" in name else "I_BSST_IPE")
            self.MaterialName = "S275"
            self._vals[0] = 53.8e-4
            self._vals[3] = 20e-8
            self._vals[4] = 8356e-8
            self._vals[5] = 604e-8
            return 1
        return 0

    def CalcNonstdGeometry(self) -> None:
        st = str(self.ShapeType)
        if st in ("I_BSST_CONCR_COL_C",):
            d = self.Concrete.GetValue(6)
            a, i = math.pi * d**2 / 4, math.pi * d**4 / 64
            self._vals.update({0: a, 3: 2 * i, 4: i, 5: i})
        elif st in ("I_BSST_CONCR_BEAM_T", "I_BSST_CONCR_BEAM_L"):
            bw, h = self.Concrete.GetValue(1), self.Concrete.GetValue(2)
            bf, hf = self.Concrete.GetValue(3), self.Concrete.GetValue(4)
            from robot_structural_mcp.engineering.section_props import section_l, section_t
            p = section_t(bf, hf, bw, h) if "BEAM_T" in st else section_l(bf, hf, bw, h)
            self._vals.update({0: p["A"], 3: p["It"], 4: p["Iy"], 5: p["Iz"]})
        elif 0 in self._ns:
            v = self._ns[0].vals
            from robot_structural_mcp.engineering import section_props as sp
            if 100 in v:
                p = sp.section_i(v[100], v[101], v[102], v[103])
                self._vals.update({0: p["A"], 3: p["It"] * self.it_multiplier, 4: p["Iy"], 5: p["Iz"], 8: 0.5 * v[100], 16: p["Wpl_y"], 17: p["Wpl_z"], 12: v[100], 13: v[101]})
            elif 110 in v:
                p = sp.section_box(v[110], v[111], v[112], v[113])
                self._vals.update({0: p["A"], 3: p["It"] * self.it_multiplier, 4: p["Iy"], 5: p["Iz"]})
            elif 120 in v:
                p = sp.section_tube(v[120], v[121])
                self._vals.update({0: p["A"], 3: p["It"], 4: p["Iy"], 5: p["Iz"]})
            elif 130 in v:
                p = sp.section_channel(v[130], v[131], v[132], v[133])
                self._vals.update({0: p["A"], 3: p["It"] * self.it_multiplier, 4: p["Iy"], 5: p["Iz"]})
            elif 140 in v:
                p = sp.section_angle(v[140], v[141], v[142], v[143])
                self._vals.update({0: p["A"], 3: p["It"] * self.it_multiplier, 4: p["Iy"], 5: p["Iz"]})
            elif 150 in v:
                p = sp.section_rect(v[150], v[151])
                self._vals.update({0: p["A"], 3: p["It"], 4: p["Iy"], 5: p["Iz"]})

    def SetValue(self, k: int, val: float) -> None:
        self._vals[int(k)] = float(val)

    def GetValue(self, k: int) -> float:
        return self._vals.get(int(k), 0.0)


class FakeLabel:
    def __init__(self, lt: str, name: str, data: Any) -> None:
        self.Type, self.Name, self.Data = lt, name, data


def make_env(results_status: str = "I_RS_NONE") -> dict[str, Any]:
    labels_map: dict[tuple[str, str], FakeLabel] = {
        ("I_LT_MATERIAL", "S275"): FakeLabel("I_LT_MATERIAL", "S275", type("M", (), {"RO": 7850.0 * 9.81})()),
        ("I_LT_MATERIAL", "H25"): FakeLabel("I_LT_MATERIAL", "H25", type("M", (), {"RO": 2500.0 * 9.81})()),
        ("I_LT_MATERIAL", "GL24h"): FakeLabel("I_LT_MATERIAL", "GL24h", type("M", (), {"RO": 420.0 * 9.81})()),
    }
    used_counts: dict[str, int] = {}

    class FakeLabels:
        def Exist(self, lt: Any, name: str) -> int:
            return 1 if (str(lt), name) in labels_map else 0

        def IsAvailable(self, lt: Any, name: str) -> int:
            return self.Exist(lt, name)

        def IsUsed(self, lt: Any, name: str) -> int:
            return 1 if used_counts.get(name, 0) > 0 else 0

        def Get(self, lt: Any, name: str) -> FakeLabel:
            return labels_map[(str(lt), name)]

        def Create(self, lt: Any, name: str) -> FakeLabel:
            return FakeLabel(str(lt), name, FakeSectionData())

        def Store(self, lbl: FakeLabel) -> None:
            labels_map[(lbl.Type, lbl.Name)] = lbl

        def Delete(self, lt: Any, name: str) -> None:
            labels_map.pop((str(lt), name), None)

        def GetMany(self, lt: Any) -> FakeCol:
            return FakeCol([v for (t, _), v in labels_map.items() if t == str(lt)])

        def GetAvailableNames(self, lt: Any) -> FakeCol:
            return FakeCol([n for (t, n) in labels_map if t == str(lt)])

    euro = ["HEA 100", "HEA 120", "HEA 140", "HEA 160", "HEA 180", "HEA 200", "HEA 300", "HEA 400", "IPE 200", "IPE 300"]
    db = type("DB", (), {"Name": "EURO", "GetAll": staticmethod(lambda: FakeCol(euro))})()
    sdl = type("SDL", (), {"Count": 1, "GetDatabase": staticmethod(lambda _i: db)})()
    prefs = type("Prefs", (), {"SectionsActive": sdl, "SetCurrentDatabase": staticmethod(lambda *_a: None)})()
    st = type(
        "St", (),
        {
            "Labels": FakeLabels(),
            "Selections": type("S", (), {"CreateByLabel": staticmethod(lambda _ot, _lt, name: FakeCol([1] * used_counts.get(name, 0)))})(),
            "Results": type("Res", (), {"Status": FakeEnumVal(results_status)})(),
        },
    )()
    proj = type("Proj", (), {"IsActive": 1, "Name": "SecMock", "FileName": r"C:\Temp\SecMock.rtd", "Structure": st, "Preferences": prefs, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_bytes(b"BK") or True)})()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()
    return {"app": app, "labels": labels_map, "used_counts": used_counts}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_steel_concrete_timber_tapered_and_ranges() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_sec3_"))
    try:
        env = make_env(results_status="I_RS_AVAILABLE")

        def run() -> None:
            # 1. Validaciones de entrada (dimensiones inválidas)
            for bad in (
                {"name": "BAD1", "shape": "i", "h_mm": 200, "b_mm": 100, "tw_mm": 6, "tf_mm": 105},  # 2*tf > h
                {"name": "BAD2", "shape": "box", "h_mm": 200, "b_mm": 100, "tw_mm": 60, "tf_mm": 8},  # 2*tw > b
            ):
                try:
                    call_tool("robot_define_steel_section", bad)
                    raise AssertionError("Debió rechazar geometría imposible")
                except ToolError:
                    pass

            # 2. Todas las formas metálicas paramétricas (i, box, tube, angle, channel) + lectura extendida
            steel_cases = [
                {"name": "IPE_M", "shape": "i", "h_mm": 300, "b_mm": 150, "tw_mm": 7.1, "tf_mm": 10.7, "material": "S275", "dry_run": False},
                {"name": "RHS_M", "shape": "box", "h_mm": 200, "b_mm": 100, "t_mm": 8.0, "material": "S275", "dry_run": False},
                {"name": "CHS_M", "shape": "tube", "d_mm": 168.3, "t_mm": 8.0, "material": "S275", "dry_run": False},
                {"name": "UPN_M", "shape": "channel", "h_mm": 200, "b_mm": 75, "tw_mm": 8.5, "tf_mm": 11.5, "material": "S275", "dry_run": False},
                {"name": "L_M", "shape": "angle", "h_mm": 100, "b_mm": 100, "t_mm": 10.0, "material": "S275", "dry_run": False},
            ]
            for sc in steel_cases:
                dry = call_tool("robot_define_steel_section", {**sc, "dry_run": True})
                assert dry["dry_run"] and dry["computed"]["area_cm2"] > 0
                res = call_tool("robot_define_steel_section", sc)
                assert abs(res["diff_vs_computed_pct"]["area_cm2"]) < 0.1
            listed = call_tool("robot_list_sections", {"only_used": False})
            ipe_item = next(x for x in listed["items"] if x["name"] == "IPE_M")
            assert ipe_item["dimensions_mm"]["h"] == 300.0 and ipe_item["wpl_y_cm3"] > 0 and ipe_item["wel_y_cm3"] > 0 and ipe_item["mass_kg_m"] > 0

            # Overwrite rechazo y discard_results cuando está usada
            try:
                call_tool("robot_define_steel_section", {"name": "IPE_M", "shape": "i", "h_mm": 320, "b_mm": 150, "tw_mm": 7.1, "tf_mm": 10.7})
                raise AssertionError("Debió rechazar sin overwrite=true")
            except ToolError:
                pass
            env["used_counts"]["IPE_M"] = 4
            try:
                call_tool("robot_define_steel_section", {"name": "IPE_M", "shape": "i", "h_mm": 320, "b_mm": 150, "tw_mm": 7.1, "tf_mm": 10.7, "overwrite": True, "dry_run": False})
                raise AssertionError("Debió exigir discard_results=true al redefinir sección usada con resultados")
            except ToolError:
                pass

            # 3. Hormigón T, L, circular y rechazo claro de circular hueca
            for c_args in (
                {"name": "V_T", "shape": "t", "bf_cm": 60, "hf_cm": 12, "bw_cm": 30, "h_cm": 60, "iy_factor": 0.5, "dry_run": False},
                {"name": "V_L", "shape": "l", "bf_cm": 50, "hf_cm": 12, "bw_cm": 30, "h_cm": 60, "side": "left", "dry_run": False},
                {"name": "C_CIRC", "shape": "circular", "d_cm": 40, "material": "H25", "dry_run": False},
            ):
                cres = call_tool("robot_define_concrete_shape", c_args)
                assert cres["applied"] and abs(cres["diff_vs_computed_pct"]["iy_cm4"]) < 0.2
            try:
                call_tool("robot_define_concrete_shape", {"name": "C_HOLLOW", "shape": "hollow_circular", "d_cm": 50, "di_cm": 30})
                raise AssertionError("Debió explicar limitación de Robot RC para circular hueca")
            except ToolError as exc:
                assert "I_BSCDV_COL_DE" in str(exc)

            # 4. Madera rectangular y sección acartelada + fallback unverified si CreateNonstd(1) falta
            tim = call_tool("robot_define_timber_section", {"name": "MAD_14x28", "b_cm": 14, "h_cm": 28, "material": "GL24h", "dry_run": False})
            assert tim["applied"] and tim["section_after"]["area_cm2"] == 392.0
            tap = call_tool(
                "robot_define_tapered_section",
                {"name": "CART_I", "shape": "i", "h_start_mm": 300, "b_start_mm": 180, "tw_start_mm": 8, "tf_start_mm": 12, "h_end_mm": 600, "b_end_mm": 180, "tw_end_mm": 8, "tf_end_mm": 12, "dry_run": False},
            )
            assert tap["applied"]
            # Si CreateNonstd(1) falta en RobotOM, unverified devuelve ToolError claro con workaround
            orig_cns = FakeSectionData.CreateNonstd
            FakeSectionData.CreateNonstd = lambda self, pos: (_ for _ in ()).throw(AttributeError("member not found")) if pos == 1 else orig_cns(self, pos)
            try:
                call_tool("robot_define_tapered_section", {"name": "CART_FAIL", "shape": "rectangular", "h_start_mm": 300, "b_start_mm": 200, "h_end_mm": 500, "b_end_mm": 200, "dry_run": False})
                raise AssertionError("Debió atrapar CreateNonstd(1) faltante")
            except ToolError as exc:
                assert "robot_divide_bars" in str(exc) and "no expone" in str(exc)
            finally:
                FakeSectionData.CreateNonstd = orig_cns

            # 5. Range en robot_add_steel_sections con saltos existentes y sin duplicar + nombre desconocido
            call_tool("robot_add_steel_sections", {"sections": ["HEA 120", "HEA 200"], "dry_run": False})
            rng = call_tool("robot_add_steel_sections", {"range": "HEA 100..HEA 400", "dry_run": False})
            assert set(rng["skipped"]) == {"HEA 120", "HEA 200"}
            assert "HEA 100" in rng["added"] and "HEA 400" in rng["added"] and len(rng["added"]) == 6
            rng2 = call_tool("robot_add_steel_sections", {"range": "HEA 100..HEA 400", "dry_run": False})
            assert rng2["added"] == [] and len(rng2["skipped"]) == 8
            try:
                call_tool("robot_add_steel_sections", {"range": "HEA 100..HEA 9999"})
                raise AssertionError("Debió rechazar extremo inexistente en rango")
            except ToolError:
                pass

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    test_steel_concrete_timber_tapered_and_ranges()
    print("offline_sections_test: 1/1 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
