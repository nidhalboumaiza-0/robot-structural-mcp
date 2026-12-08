"""Pruebas sin Robot para Fase 2C (importación CSV, XLSX y DXF).

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_import_test.py
"""

from __future__ import annotations

import builtins
import importlib.util
import shutil
import sys
import tempfile
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from robot_structural_mcp import server  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType({"I_LT_BAR_SECTION": "I_LT_BAR_SECTION", "I_LT_BAR_MATERIAL": "I_LT_BAR_MATERIAL", "I_LT_MATERIAL": "I_LT_MATERIAL"})

    @staticmethod
    def IRobotNode(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBar(obj: Any) -> Any:
        return obj


class FakeCol:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeSelection:
    def __init__(self) -> None:
        self._nums: list[int] = []

    @property
    def Count(self) -> int:
        return len(self._nums)

    def Get(self, idx: int) -> int:
        return self._nums[idx - 1]

    def AddOne(self, n: int) -> None:
        if n not in self._nums:
            self._nums.append(n)


class FakeNode:
    def __init__(self, num: int, x: float, y: float, z: float) -> None:
        self.Number, self.X, self.Y, self.Z = num, float(x), float(y), float(z)


class FakeBar:
    def __init__(self, num: int, a: int, b: int) -> None:
        self.Number, self.StartNode, self.EndNode = num, a, b
        self.Gamma = 0.0
        self._labels: dict[str, str] = {}

    def HasLabel(self, lt: Any) -> int:
        return 1 if str(lt) in self._labels else 0

    def GetLabelName(self, lt: Any) -> str:
        return self._labels[str(lt)]

    def SetLabel(self, lt: Any, name: str) -> None:
        self._labels[str(lt)] = name


class FakeLabels:
    def __init__(self) -> None:
        self._items = {("I_LT_BAR_SECTION", "HEA 200"), ("I_LT_BAR_SECTION", "IPE 300"), ("I_LT_MATERIAL", "S275")}

    def Exist(self, lt: Any, name: str) -> int:
        return 1 if (str(lt), name) in self._items else 0

    def IsAvailable(self, lt: Any, name: str) -> int:
        return self.Exist(lt, name)


def make_env() -> dict[str, Any]:
    nodes: dict[int, FakeNode] = {}
    bars: dict[int, FakeBar] = {}
    labels = FakeLabels()
    st = type(
        "St", (),
        {
            "Nodes": type("N", (), {
                "FreeNumber": property(lambda _s: max(nodes, default=0) + 1),
                "Exist": staticmethod(lambda n: 1 if n in nodes else 0),
                "Create": staticmethod(lambda n, x, y, z: nodes.__setitem__(n, FakeNode(n, x, y, z))),
                "Get": staticmethod(lambda n: nodes[n]),
                "GetAll": staticmethod(lambda: FakeCol(list(nodes.values()))),
                "DeleteMany": staticmethod(lambda sel: [nodes.pop(sel.Get(i), None) for i in range(1, sel.Count + 1)]),
            })(),
            "Bars": type("B", (), {
                "FreeNumber": property(lambda _s: max(bars, default=0) + 1),
                "Exist": staticmethod(lambda n: 1 if n in bars else 0),
                "Create": staticmethod(lambda n, a, b: bars.__setitem__(n, FakeBar(n, a, b))),
                "Get": staticmethod(lambda n: bars[n]),
                "GetAll": staticmethod(lambda: FakeCol(list(bars.values()))),
                "DeleteMany": staticmethod(lambda sel: [bars.pop(sel.Get(i), None) for i in range(1, sel.Count + 1)]),
            })(),
            "Labels": labels,
            "Selections": type("Sels", (), {"Create": staticmethod(lambda _ot: FakeSelection())})(),
            "Results": type("Res", (), {"Status": FakeEnumVal("I_RS_NONE")})(),
        },
    )()
    proj = type("Proj", (), {"IsActive": 1, "Name": "ImpMock", "FileName": r"C:\Temp\ImpMock.rtd", "Structure": st, "SaveToFormat": staticmethod(lambda _f, p: Path(p).write_bytes(b"BK") or True)})()
    app = type("App", (), {"Visible": 1, "Interactive": 1, "ProgramVersion": "2024", "Project": proj})()
    return {"app": app, "nodes": nodes, "bars": bars}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _call_tool(server.mcp, name, args)


def _block_imports(*blocked: str):
    real_import = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.split(".")[0] in blocked:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    class _Ctx:
        def __enter__(self) -> None:
            builtins.__import__ = guarded

        def __exit__(self, *_: Any) -> None:
            builtins.__import__ = real_import

    return _Ctx()


def test_csv_import_and_rollback() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_csv_"))
    try:
        env = make_env()

        def run() -> None:
            # Archivo inexistente -> ToolError claro
            try:
                call_tool("robot_import_geometry", {"path": str(tmp / "no_existe.csv")})
                raise AssertionError("Debió rechazar archivo inexistente")
            except ToolError:
                pass

            # CSV doble con encabezados en francés (Noeud / Début / Fin) y delimitador ';'
            dry = call_tool("robot_import_geometry", {"path": str(FIXTURES / "import_nodes.csv"), "bars_path": str(FIXTURES / "import_bars.csv")})
            assert dry["dry_run"] and dry["format"] == "csv" and dry["nodes_to_create"] == 4 and dry["bars_to_create"] == 3
            assert dry["bounding_box"] == {"min": [0.0, 0.0, 0.0], "max": [6.0, 0.0, 4.0]}

            applied = call_tool("robot_import_geometry", {"path": str(FIXTURES / "import_nodes.csv"), "bars_path": str(FIXTURES / "import_bars.csv"), "dry_run": False})
            assert applied["created_nodes"] == 4 and applied["created_bars"] == 3
            assert any(b.GetLabelName("I_LT_BAR_SECTION") == "IPE 300" for b in env["bars"].values())

            # Rollback si falla la creación del 2º grupo (import_combined.csv)
            orig_bar_create = env["app"].Project.Structure.Bars.Create
            call_cnt = 0

            def fail_second(n: int, a: int, b: int) -> None:
                nonlocal call_cnt
                call_cnt += 1
                if call_cnt == 2:
                    raise RuntimeError("boom bar")
                orig_bar_create(n, a, b)

            env["app"].Project.Structure.Bars.Create = fail_second
            try:
                call_tool("robot_import_geometry", {"path": str(FIXTURES / "import_combined.csv"), "dry_run": False})
                raise AssertionError("Debió fallar Create bar")
            except ToolError:
                pass
            finally:
                env["app"].Project.Structure.Bars.Create = orig_bar_create
            assert len(env["nodes"]) == 4 and len(env["bars"]) == 3

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_xlsx_and_dxf_import() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_xd_"))
    try:
        xlsx_path = tmp / "model.xlsx"
        dxf_path = tmp / "plan.dxf"
        xlsx_path.write_bytes(b"PK")
        dxf_path.write_text("0\nEOF\n", encoding="utf-8")
        env = make_env()

        def run() -> None:
            # 1. Dependencias faltantes -> mensaje claro con pip install
            with _block_imports("openpyxl", "ezdxf"):
                for p, flag in ((xlsx_path, "openpyxl"), (dxf_path, "ezdxf")):
                    try:
                        call_tool("robot_import_geometry", {"path": str(p)})
                        raise AssertionError(f"Debió exigir {flag}")
                    except ToolError as exc:
                        assert "pip install" in str(exc) and flag in str(exc)

            # 2. XLSX simulado con hojas en español (Nudos / Barras) y encabezados alias
            class FakeWS:
                def __init__(self, rows: list[tuple[Any, ...]]) -> None:
                    self._rows = rows

                def iter_rows(self, values_only: bool = True) -> list[tuple[Any, ...]]:
                    _ = values_only
                    return self._rows

            class FakeWB:
                sheetnames = ["Nudos", "Barras"]

                def close(self) -> None:
                    pass

                def __getitem__(self, name: str) -> FakeWS:
                    rows = (
                        [("Nudo", "X", "Y", "Z"), (1, 0, 0, 0), (2, 4, 0, 0), (None, None, None, None)]
                        if name == "Nudos"
                        else [("Barra", "Inicio", "Fin", "Seccion"), (1, 1, 2, "IPE 300")]
                    )
                    return FakeWS(rows)

            fake_openpyxl = types.SimpleNamespace(load_workbook=lambda *_a, **_kw: FakeWB())
            sys.modules["openpyxl"] = fake_openpyxl  # type: ignore[assignment]
            try:
                dry_x = call_tool("robot_import_geometry", {"path": str(xlsx_path)})
                assert dry_x["format"] == "xlsx" and dry_x["nodes_to_create"] == 2 and dry_x["bars_to_create"] == 1
            finally:
                sys.modules.pop("openpyxl", None)

            # 3. DXF simulado (mm -> m, z=3.0, LINE + LWPOLYLINE + CIRCLE ignorado + longitud nula + dedup + layer_map)
            ents = [
                types.SimpleNamespace(dxftype=lambda: "LINE", dxf=types.SimpleNamespace(layer="POTEAUX", start=(0.0, 0.0, 0.0), end=(5000.0, 0.0, 0.0))),
                types.SimpleNamespace(dxftype=lambda: "LINE", dxf=types.SimpleNamespace(layer="ZERO_LEN", start=(0.0, 0.0, 0.0), end=(0.2, 0.0, 0.0))),  # 0.2 mm < GEO_TOL -> saltada
                types.SimpleNamespace(
                    dxftype=lambda: "LWPOLYLINE",
                    closed=False,
                    dxf=types.SimpleNamespace(layer="POUTRES", elevation=0.0),
                    get_points=lambda _fmt="xy": [(5000.2, 0.0), (5000.0, 4000.0)],  # inicio coincide en <1mm con línea 1
                ),
                types.SimpleNamespace(dxftype=lambda: "CIRCLE", dxf=types.SimpleNamespace(layer="TEXT")),
            ]
            fake_ezdxf = types.SimpleNamespace(readfile=lambda _p: types.SimpleNamespace(modelspace=lambda: ents))
            sys.modules["ezdxf"] = fake_ezdxf  # type: ignore[assignment]
            try:
                dry_d = call_tool(
                    "robot_import_geometry",
                    {"path": str(dxf_path), "units": "mm", "z": 3.0, "layer_map": {"POTEAUX": "HEA 200", "POUTRES": "IPE 300"}},
                )
                assert dry_d["nodes_to_create"] == 3 and dry_d["bars_to_create"] == 2
                assert dry_d["duplicates_merged"] == 1 and dry_d["zero_length_skipped"] == 1
                assert dry_d["plane"] == "xy"
                assert dry_d["ignored_entities"] == {"CIRCLE": 1}
                assert dry_d["bounding_box"] == {"min": [0.0, 0.0, 3.0], "max": [5.0, 4.0, 3.0]}
                app_d = call_tool(
                    "robot_import_geometry",
                    {"path": str(dxf_path), "units": "mm", "z": 3.0, "layer_map": {"POTEAUX": "HEA 200", "POUTRES": "IPE 300"}, "dry_run": False},
                )
                assert app_d["created_nodes"] == 3 and app_d["created_bars"] == 2
            finally:
                sys.modules.pop("ezdxf", None)

            # 4. Pórtico 6 m x 3 m dibujado en mm en alzado 'xz' (z=10.0 desplaza en Y) -> pilares a lo largo de Z
            portal_ents = [
                types.SimpleNamespace(
                    dxftype=lambda: "LWPOLYLINE",
                    closed=False,
                    dxf=types.SimpleNamespace(layer="PORTAL", elevation=0.0),
                    get_points=lambda _fmt="xy": [(0.0, 0.0), (0.0, 3000.0), (6000.0, 3000.0), (6000.0, 0.0)],
                ),
            ]
            sys.modules["ezdxf"] = types.SimpleNamespace(readfile=lambda _p: types.SimpleNamespace(modelspace=lambda: portal_ents))  # type: ignore[assignment]
            try:
                xz_dry = call_tool(
                    "robot_import_geometry",
                    {"path": str(dxf_path), "units": "mm", "plane": "xz", "z": 10.0, "layer_map": {"PORTAL": "HEA 200"}},
                )
                assert xz_dry["plane"] == "xz" and xz_dry["nodes_to_create"] == 4 and xz_dry["bars_to_create"] == 3
                assert xz_dry["bounding_box"] == {"min": [0.0, 10.0, 0.0], "max": [6.0, 10.0, 3.0]}
                xz_app = call_tool(
                    "robot_import_geometry",
                    {"path": str(dxf_path), "units": "mm", "plane": "xz", "z": 10.0, "layer_map": {"PORTAL": "HEA 200"}, "dry_run": False},
                )
                assert xz_app["created_nodes"] == 4 and xz_app["created_bars"] == 3
                col_bars = [b for b in list(env["bars"].values())[-3:] if abs(env["nodes"][b.StartNode].X - env["nodes"][b.EndNode].X) < 1e-6]
                assert len(col_bars) == 2 and all(abs(env["nodes"][b.StartNode].Z - env["nodes"][b.EndNode].Z) == 3.0 for b in col_bars)
            finally:
                sys.modules.pop("ezdxf", None)

            # 5. Prueba real con ezdxf/openpyxl si estuvieran instalados en el entorno
            if importlib.util.find_spec("ezdxf"):
                import ezdxf

                real_dxf = tmp / "real.dxf"
                doc = ezdxf.new()
                doc.modelspace().add_line((0, 0, 0), (3000, 0, 0), dxfattribs={"layer": "POTEAUX"})
                doc.saveas(str(real_dxf))
                real_res = call_tool("robot_import_geometry", {"path": str(real_dxf), "units": "mm", "layer_map": {"POTEAUX": "HEA 200"}})
                assert real_res["bars_to_create"] == 1
            else:
                print("   (real ezdxf no instalado: caso DXF nativo omitido)")

        _with_mock(FakeOM, env["app"], run, local_app_data=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    test_csv_import_and_rollback()
    test_xlsx_and_dxf_import()
    print("offline_import_test: 2/2 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
