"""Pruebas sin Robot para herramientas de Fase 1: preferencias, materiales y propiedades de proyecto.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_project_setup_test.py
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
    IRobotProjectType = FakeEnumType({"I_PT_FRAME_3D": "I_PT_FRAME_3D"})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL"})
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
        }
    )
    IRobotDatabaseType = FakeEnumType({"I_DT_SECTIONS": 1})
    IRobotCodeType = FakeEnumType(
        {
            "I_CT_STEEL_STRUCTURES": 0,
            "I_CT_STEEL_CONNECTIONS": 1,
            "I_CT_TIMBER_STRUCTURES": 2,
            "I_CT_RC_REAL_REINF": 3,
            "I_CT_RC_THEORETICAL_REINF": 4,
            "I_CT_FOUNDATIONS_DESIGN": 5,
            "I_CT_SNOW_WIND_LOADS": 6,
            "I_CT_SEISMIC_LOADS": 7,
            "I_CT_MOVING_LOADS": 8,
            "I_CT_CODE_COMBINATIONS": 9,
        }
    )
    IRobotUnitType = FakeEnumType(
        {
            "I_UT_STRUCTURE_DIMENSION": 0,
            "I_UT_SECTION_DIMENSION": 1,
            "I_UT_DISPLACEMENT": 2,
            "I_UT_FORCE": 3,
            "I_UT_MOMENT": 4,
            "I_UT_STRESS": 5,
            "I_UT_MASS": 6,
            "I_UT_TEMPERATURE": 7,
        }
    )
    IRobotMaterialType = FakeEnumType(
        {
            "I_MT_STEEL": "I_MT_STEEL",
            "I_MT_CONCRETE": "I_MT_CONCRETE",
            "I_MT_ALUMINIUM": "I_MT_ALUMINIUM",
            "I_MT_TIMBER": "I_MT_TIMBER",
            "I_MT_OTHER": "I_MT_OTHER",
        }
    )

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotMaterialData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarSectionData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotThicknessData(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotMaterialDatabase(obj: Any) -> Any:
        return obj


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeMaterialData:
    def __init__(
        self,
        *,
        mat_type: Any = None,
        e: float = 3.0e10,
        nu: float = 0.2,
        ro: float = 25000.0,
        re: float = 25e6,
        lx: float = 1e-5,
        rt: float = 2.6e6,
        catalog: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.Type = mat_type or FakeEnumVal("I_MT_CONCRETE")
        self.E = e
        self.NU = nu
        self.RO = ro
        self.RE = re
        self.LX = lx
        self.RT = rt
        self.Kirchoff = e / (2.0 * (1.0 + nu))
        self._catalog = catalog or {}

    def LoadFromDBase(self, name: str) -> bool:
        entry = self._catalog.get(name)
        if not entry:
            return False
        for k, v in entry.items():
            setattr(self, k, v)
        self.Kirchoff = self.E / (2.0 * (1.0 + self.NU))
        return True


class FakeLabel:
    def __init__(self, ltype: str, name: str, data: Any) -> None:
        self.Type = ltype
        self.Name = name
        self.Data = data


class FakeLabels:
    def __init__(
        self,
        initial: dict[tuple[str, str], FakeLabel] | None = None,
        used: set[tuple[str, str]] | None = None,
        catalog_materials: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._items = dict(initial or {})
        self._used = set(used or set())
        self._catalog_materials = catalog_materials or {}

    def Exist(self, ltype: Any, name: str) -> int:
        return 1 if (str(ltype), name) in self._items else 0

    def IsAvailable(self, ltype: Any, name: str) -> int:
        return 1 if self.Exist(ltype, name) or (str(ltype) == "I_LT_MATERIAL" and name in self._catalog_materials) else 0

    def IsUsed(self, ltype: Any, name: str) -> int:
        return 1 if (str(ltype), name) in self._used else 0

    def Get(self, ltype: Any, name: str) -> FakeLabel:
        return self._items[(str(ltype), name)]

    def Create(self, ltype: Any, name: str) -> FakeLabel:
        if str(ltype) == "I_LT_MATERIAL":
            return FakeLabel(str(ltype), name, FakeMaterialData(catalog=self._catalog_materials))
        raise AssertionError(f"Unsupported label type in mock: {ltype}")

    def Store(self, label: FakeLabel) -> None:
        self._items[(label.Type, label.Name)] = label

    def Delete(self, ltype: Any, name: str) -> None:
        self._items.pop((str(ltype), name), None)

    def GetMany(self, ltype: Any) -> FakeCol:
        return FakeCol([v for (t, _), v in self._items.items() if t == str(ltype)])

    def GetAvailableNames(self, ltype: Any) -> FakeCol:
        return FakeCol([n for (t, n) in self._items if t == str(ltype)])


class FakeUnitData:
    def __init__(self, name: str, precision: int = 2, exp: bool = False, name2: str | None = None) -> None:
        self.Name = name
        self.Precision = precision
        self.E = exp
        if name2 is not None:
            self.Name2 = name2


class FakeUnitMngr:
    def __init__(self) -> None:
        self.units: dict[int, FakeUnitData] = {
            0: FakeUnitData("m", 2),
            1: FakeUnitData("cm", 1),
            2: FakeUnitData("mm", 1),
            3: FakeUnitData("kN", 2),
            4: FakeUnitData("kN", 2, False, "m"),
            5: FakeUnitData("MPa", 2),
            6: FakeUnitData("kg", 1),
            7: FakeUnitData("C", 1),
        }
        self.refreshes = 0

    def Get(self, ut: int) -> FakeUnitData:
        u = self.units[int(ut)]
        return FakeUnitData(u.Name, u.Precision, u.E, getattr(u, "Name2", None))

    def Set(self, ut: int, data: FakeUnitData) -> None:
        if data.Name == "BAD_UNIT":
            return
        self.units[int(ut)] = FakeUnitData(data.Name, data.Precision, data.E, getattr(data, "Name2", None))

    def Refresh(self) -> None:
        self.refreshes += 1


class FakeDbEntry:
    def __init__(self, name: str) -> None:
        self.Name = name

    def Load(self, name: str) -> int:
        self.Name = name
        return 1


class FakeDbList:
    def __init__(self, names: list[str]) -> None:
        self.names = names

    @property
    def Count(self) -> int:
        return len(self.names)

    def GetDatabase(self, idx: int) -> FakeDbEntry:
        return FakeDbEntry(self.names[idx - 1])

    def Add(self, name: str) -> bool:
        if name not in self.names:
            self.names.append(name)
        return True


class FakePreferences:
    def __init__(self) -> None:
        self.Units = FakeUnitMngr()
        self.Materials = FakeDbEntry("EUROCODE")
        self.SectionsActive = FakeDbList(["EURO", "ARCLR"])
        self.SectionsFound = FakeDbList(["EURO", "ARCLR", "AISC"])
        self.valid_codes = {
            0: ["EN 1993-1:2005/AC:2009", "ANSI/AISC 360-16"],
            1: ["EN 1993-1-8:2005"],
            2: ["EN 1995-1-1:2004"],
            3: ["ACI 318-19", "EN 1992-1-1:2004"],
            4: ["ACI 318-19", "EN 1992-1-1:2004"],
            5: ["ACI 318-19"],
            6: ["ASCE 7-16"],
            7: ["ASCE 7-16", "EN 1998-1:2004"],
            8: ["EN 1991-2"],
            9: ["ACI 318-19", "EN 1990:2002"],
        }
        self.codes = {k: v[0] for k, v in self.valid_codes.items()}

    def GetActiveCode(self, ct: int) -> str:
        return self.codes[int(ct)]

    def SetActiveCode(self, ct: int, name: str) -> bool:
        if name not in self.valid_codes.get(int(ct), []):
            return False
        self.codes[int(ct)] = name
        return True

    def SetCurrentDatabase(self, dt: int, name: str) -> None:
        if int(dt) == 1 and name in self.SectionsActive.names:
            self.SectionsActive.names.remove(name)
            self.SectionsActive.names.insert(0, name)


class FakeProject:
    def __init__(self, structure: Any) -> None:
        self.IsActive = 1
        self.Name = "EdificioNorte"
        self.FileName = r"C:\Temp\EdificioNorte.rtd"
        self.Type = FakeEnumVal("I_PT_FRAME_3D")
        self.UniqueId = "UID-1234"
        self.Structure = structure
        self.Preferences = FakePreferences()

    def SaveToFormat(self, _fmt: Any, path: str) -> bool:
        Path(path).write_bytes(b"BK")
        return True


def make_app(results_status: str = "I_RS_AVAILABLE") -> tuple[Any, FakeLabels]:
    catalog_mats = {
        "S355": {
            "Type": FakeEnumVal("I_MT_STEEL"),
            "E": 210000e6,
            "NU": 0.3,
            "RO": 78500.0,
            "RE": 355e6,
            "LX": 1.2e-5,
            "RT": 510e6,
        }
    }
    mat_c25 = FakeLabel("I_LT_MATERIAL", "C25/30", FakeMaterialData(),)
    sec_v30 = FakeLabel("I_LT_BAR_SECTION", "V30x50", type("SecD", (), {"MaterialName": "C25/30"})())
    labels = FakeLabels(
        initial={("I_LT_MATERIAL", "C25/30"): mat_c25, ("I_LT_BAR_SECTION", "V30x50"): sec_v30},
        used={("I_LT_BAR_SECTION", "V30x50")},
        catalog_materials=catalog_mats,
    )
    st = type(
        "St",
        (),
        {"Labels": labels, "Results": type("Res", (), {"Status": FakeEnumVal(results_status), "Available": results_status == "I_RS_AVAILABLE"})()},
    )()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "Project": FakeProject(st)})()
    return app, labels


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def test_preferences_read_and_write() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_prefs_"))
    try:
        app, _ = make_app("I_RS_AVAILABLE")

        def run() -> None:
            got = call_tool("robot_get_preferences", {})
            assert got["codes"]["steel"] == "EN 1993-1:2005/AC:2009"
            assert got["display_units"]["force"] == {"unit": "kN", "precision": 2, "exponential": False}
            assert got["display_units"]["moment"] == {"unit": "kN", "precision": 2, "exponential": False, "unit2": "m"}
            assert got["materials_database"] == "EUROCODE"
            assert got["sections_databases_available"] == ["EURO", "ARCLR", "AISC"]

            # Validación: sin parámetros, categoría inválida, base de secciones inexistente
            for bad_args in (
                {},
                {"codes": {"invalid_cat": "X"}},
                {"units": {"bad_unit_kind": {"unit": "m"}}},
                {"sections_database": "NO_EXISTE"},
            ):
                try:
                    call_tool("robot_set_preferences", bad_args)
                    raise AssertionError(f"Debió fallar con {bad_args}")
                except ToolError:
                    pass

            # dry_run=true no modifica nada
            plan = call_tool(
                "robot_set_preferences",
                {"codes": {"steel": "ANSI/AISC 360-16"}, "units": {"force": {"unit": "N", "precision": 0}}},
            )
            assert plan["dry_run"] is True and plan["applied"] is False and plan["invalidates_results"] is False
            assert app.Project.Preferences.GetActiveCode(0) == "EN 1993-1:2005/AC:2009"

            # Código inválido al aplicar: falla y revierte cambios previos (p. ej. unidad)
            try:
                call_tool(
                    "robot_set_preferences",
                    {"units": {"force": {"unit": "N", "precision": 0}}, "codes": {"steel": "NORMA_INVENTADA"}, "dry_run": False},
                )
                raise AssertionError("Debió rechazar norma inválida")
            except ToolError as exc:
                assert "NORMA_INVENTADA" in str(exc) and "Ejemplos válidos" in str(exc)
            assert app.Project.Preferences.Units.Get(3).Name == "kN"

            # Aplicar todo correctamente: código + bases + unidad simple y compuesta
            res = call_tool(
                "robot_set_preferences",
                {
                    "codes": {"steel": "ANSI/AISC 360-16", "seismic": "EN 1998-1:2004"},
                    "materials_database": "ACI",
                    "sections_database": "AISC",
                    "units": {
                        "force": {"unit": "N", "precision": 1, "exponential": False},
                        "moment": {"unit": "N", "unit2": "m", "precision": 0},
                    },
                    "dry_run": False,
                },
            )
            assert res["applied"] is True and res["results_status_after"] == "AVAILABLE"
            after = res["preferences_after"]
            assert after["codes"]["steel"] == "ANSI/AISC 360-16"
            assert after["codes"]["seismic"] == "EN 1998-1:2004"
            assert after["materials_database"] == "ACI"
            assert after["sections_databases_active"][0] == "AISC"
            assert after["display_units"]["force"] == {"unit": "N", "precision": 1, "exponential": False}
            assert after["display_units"]["moment"] == {"unit": "N", "precision": 0, "exponential": False, "unit2": "m"}
            assert app.Project.Preferences.Units.refreshes >= 1

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_materials_define_and_list() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_mats_"))
    try:
        app, labels = make_app("I_RS_AVAILABLE")

        def run() -> None:
            listed = call_tool("robot_list_materials", {"only_used": False})
            c25 = listed["items"][0]
            assert c25["name"] == "C25/30" and c25["used_by"] == ["sections"]
            assert c25["thermal_coeff"] == 1e-5 and c25["tensile_strength_mpa"] == 2.6

            # Sin from_database faltan obligatorios
            try:
                call_tool("robot_define_material", {"name": "H_INCOMPLETO", "type": "concrete"})
                raise AssertionError("Debió exigir e_mpa, nu y density")
            except ToolError:
                pass

            # dry_run=True para material nuevo
            plan = call_tool(
                "robot_define_material",
                {"name": "H28", "type": "concrete", "e_mpa": 25000.0, "nu": 0.2, "density": 24.0, "strength_mpa": 28.0},
            )
            assert plan["dry_run"] is True and plan["action"] == "create" and not labels.Exist("I_LT_MATERIAL", "H28")

            # Crear material nuevo no invalida resultados vigentes
            created = call_tool(
                "robot_define_material",
                {
                    "name": "H28",
                    "type": "concrete",
                    "e_mpa": 25000.0,
                    "nu": 0.2,
                    "density": 24.0,
                    "thermal_coeff": 1.1e-5,
                    "strength_mpa": 28.0,
                    "tensile_strength_mpa": 2.8,
                    "dry_run": False,
                },
            )
            assert created["applied"] is True and created["results_status_after"] == "AVAILABLE"
            after_h28 = created["material_after"]
            assert after_h28["e_mpa"] == 25000.0 and after_h28["thermal_coeff"] == 1.1e-5 and after_h28["tensile_strength_mpa"] == 2.8

            # Cargar desde catálogo
            cat = call_tool("robot_define_material", {"name": "ACERO_355", "from_database": "S355", "dry_run": False})
            assert cat["material_after"]["type"] == "STEEL" and cat["material_after"]["strength_mpa"] == 355.0

            # Sobrescribir sin overwrite=true falla
            try:
                call_tool(
                    "robot_define_material",
                    {"name": "C25/30", "type": "concrete", "e_mpa": 32000.0, "nu": 0.2, "density": 25.0},
                )
                raise AssertionError("Debió rechazar overwrite=false")
            except ToolError:
                pass

            # Material en uso + resultados AVAILABLE -> exige discard_results=true
            try:
                call_tool(
                    "robot_define_material",
                    {
                        "name": "C25/30",
                        "type": "concrete",
                        "e_mpa": 32000.0,
                        "nu": 0.2,
                        "density": 25.0,
                        "overwrite": True,
                        "dry_run": False,
                    },
                )
                raise AssertionError("Debió exigir discard_results=true")
            except ToolError as exc:
                assert "discard_results=true" in str(exc)

            # Con overwrite=true y discard_results=true aplica y relee
            redef = call_tool(
                "robot_define_material",
                {
                    "name": "C25/30",
                    "type": "concrete",
                    "e_mpa": 32000.0,
                    "nu": 0.2,
                    "density": 25.0,
                    "overwrite": True,
                    "dry_run": False,
                    "discard_results": True,
                },
            )
            assert redef["applied"] is True and redef["material_after"]["e_mpa"] == 32000.0

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_project_info_and_missing_api_member() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_props_"))
    try:
        app, _ = make_app("I_RS_AVAILABLE")
        # Añade Selecciones/Cases/Storeys mínimos para robot_get_project_info
        st = app.Project.Structure
        st.Selections = type("Sels", (), {"CreateFull": staticmethod(lambda _t: FakeCol([1]))})()
        st.Cases = type("Cases", (), {"GetAll": staticmethod(lambda: FakeCol([1]))})()
        st.Storeys = FakeCol([1])

        def run() -> None:
            info = call_tool("robot_get_project_info", {})
            assert info["project_name"] == "EdificioNorte"
            assert "IRobotProject" in info["api_limitations"]

            # Mock sin miembro no verificado en preferencias -> mensaje claro (no traceback .NET)
            orig_get_code = app.Project.Preferences.GetActiveCode
            delattr(FakePreferences, "GetActiveCode")
            try:
                try:
                    call_tool("robot_get_preferences", {})
                    raise AssertionError("Debió fallar con ToolError claro")
                except ToolError as exc:
                    msg = str(exc)
                    assert "Esta versión de Robot no expone IRobotProjectPreferences.GetActiveCode en la API." in msg
                    assert "Traceback" not in msg
            finally:
                FakePreferences.GetActiveCode = orig_get_code

            # Mock que lanza MissingMethodException simulada al acceder a LX
            class MissingMethodException(Exception):
                pass

            orig_mat = app.Project.Structure.Labels.Get("I_LT_MATERIAL", "C25/30").Data
            del orig_mat.LX
            try:
                try:
                    call_tool("robot_list_materials", {"only_used": False})
                    raise AssertionError("Debió fallar con ToolError claro por LX")
                except ToolError as exc:
                    assert "Esta versión de Robot no expone IRobotMaterialData.LX en la API." in str(exc)
            finally:
                orig_mat.LX = 1e-5

            # Excepción .NET MissingMethodException traducida por core.api.unverified
            from robot_structural_mcp.core.api import unverified

            try:
                unverified("IRobotDemo.Missing", lambda: (_ for _ in ()).throw(MissingMethodException("nope")), "Hazlo en Robot.")
                raise AssertionError("Debió traducir MissingMethodException")
            except ToolError as exc:
                assert str(exc) == "Esta versión de Robot no expone IRobotDemo.Missing en la API. Hazlo en Robot."

        _with_mock(FakeOM, app, run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    tests = (test_preferences_read_and_write, test_materials_define_and_list, test_project_info_and_missing_api_member)
    for fn in tests:
        fn()
    print(f"offline_project_setup_test: {len(tests)}/{len(tests)} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
