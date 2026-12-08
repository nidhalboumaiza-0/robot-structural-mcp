"""Pruebas sin Robot para los arreglos de la tarea 0.6 (objetos Robot simulados y cuentas a mano).

Uso:  .venv\\Scripts\\python.exe tests\\offline_design_test.py
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from robot_structural_mcp import results  # noqa: E402
from robot_structural_mcp import server  # noqa: E402
from robot_structural_mcp.core import connection as rc  # noqa: E402
from robot_structural_mcp.core import geometry as cg  # noqa: E402
from robot_structural_mcp.engineering import aci318  # noqa: E402


class FakeEnumVal:
    def __init__(self, name: str) -> None:
        self._name = name

    def ToString(self) -> str:
        return self._name

    def __str__(self) -> str:
        return self._name


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotObjectType = FakeEnumType(
        {
            "I_OT_BAR": "I_OT_BAR",
            "I_OT_NODE": "I_OT_NODE",
            "I_OT_CASE": "I_OT_CASE",
            "I_OT_PANEL": "I_OT_PANEL",
        }
    )
    IRobotLabelType = FakeEnumType(
        {
            "I_LT_BAR_SECTION": "I_LT_BAR_SECTION",
            "I_LT_BAR_MATERIAL": "I_LT_BAR_MATERIAL",
            "I_LT_MATERIAL": "I_LT_MATERIAL",
            "I_LT_SUPPORT": "I_LT_SUPPORT",
            "I_LT_PANEL_THICKNESS": "I_LT_PANEL_THICKNESS",
        }
    )
    IRobotBarSectionShapeType = FakeEnumType(
        {
            "I_BSST_CONCR_COL_R": "I_BSST_CONCR_COL_R",
            "I_BSST_CONCR_BEAM_RECT": "I_BSST_CONCR_BEAM_RECT",
        }
    )
    IRobotBarSectionDataValue = FakeEnumType(
        {
            "I_BSDV_AX": 1,
            "I_BSDV_IX": 2,
            "I_BSDV_IY": 3,
            "I_BSDV_IZ": 4,
        }
    )
    IRobotBarSectionConcreteDataValue = FakeEnumType(
        {
            "I_BSCDV_BEAM_B": 1,
            "I_BSCDV_BEAM_H": 2,
        }
    )
    IRobotObjectStructuralType = FakeEnumType(
        {
            "I_OST_COLUMN": "I_OST_COLUMN",
            "I_OST_BEAM": "I_OST_BEAM",
            "I_OST_UNDEFINED": "I_OST_UNDEFINED",
        }
    )
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0, "I_PSF_RTD_NORESULTS": 1})

    @staticmethod
    def IRobotNode(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBar(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCase(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotCaseCombination(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotBarSectionData(obj: Any) -> Any:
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
    def __init__(self, numbers: list[int] | None = None) -> None:
        self._numbers = list(numbers or [])

    @property
    def Count(self) -> int:
        return len(self._numbers)

    def Get(self, idx: int) -> int:
        return self._numbers[idx - 1]

    def AddOne(self, num_id: int) -> None:
        if num_id not in self._numbers:
            self._numbers.append(num_id)

    def And(self, other: FakeSelection) -> None:
        keep = set(other._numbers)
        self._numbers = [n for n in self._numbers if n in keep]

    def FromText(self, text: str) -> None:
        nums: list[int] = []
        for token in text.split():
            if "to" in token:
                a, b = token.split("to", 1)
                nums.extend(range(int(a), int(b) + 1))
            elif token.isdigit():
                nums.append(int(token))
        self._numbers = nums

    def ToText(self) -> str:
        return " ".join(str(n) for n in self._numbers)


class FakeSelections:
    def __init__(self, structure: FakeStructure) -> None:
        self._s = structure

    def Create(self, _obj_type: Any) -> FakeSelection:
        return FakeSelection()

    def CreateFull(self, obj_type: Any) -> FakeSelection:
        if str(obj_type) == "I_OT_BAR":
            return FakeSelection(sorted(self._s.Bars._bars))
        if str(obj_type) == "I_OT_NODE":
            return FakeSelection(sorted(self._s.Nodes._nodes))
        return FakeSelection()

    def CreateByLabel(self, obj_type: Any, _lt: Any, name: str) -> FakeSelection:
        if str(obj_type) == "I_OT_BAR":
            return FakeSelection([n for n, b in self._s.Bars._bars.items() if b.labels.get("I_LT_BAR_SECTION") == name])
        return FakeSelection()


class FakeNode:
    def __init__(self, number: int, x: float, y: float, z: float) -> None:
        self.Number = number
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)

    def HasLabel(self, _lt: Any) -> bool:
        return False


class FakeNodeServer:
    def __init__(self, nodes: dict[int, FakeNode]) -> None:
        self._nodes = nodes

    def Exist(self, n: int) -> bool:
        return n in self._nodes

    def Get(self, n: int) -> FakeNode:
        return self._nodes[n]

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._nodes[sel.Get(i)] for i in range(1, sel.Count + 1) if sel.Get(i) in self._nodes])

    def DeleteMany(self, sel: FakeSelection) -> None:
        for i in range(1, sel.Count + 1):
            self._nodes.pop(sel.Get(i), None)


class FakeBar:
    def __init__(self, number: int, start: int, end: int, stype: str = "UNDEFINED", section: str | None = None, gamma: float = 0.0) -> None:
        self.Number = number
        self.StartNode = start
        self.EndNode = end
        self.Gamma = float(gamma)
        self.StructuralType = FakeEnumVal(f"I_OST_{stype}")
        self.Name = ""
        self.labels: dict[str, str] = {}
        if section:
            self.labels["I_LT_BAR_SECTION"] = section

    def HasLabel(self, lt: Any) -> bool:
        return str(lt) in self.labels

    def GetLabelName(self, lt: Any) -> str:
        return self.labels[str(lt)]


class FakeBarServer:
    def __init__(self, bars: dict[int, FakeBar]) -> None:
        self._bars = bars

    def Exist(self, n: int) -> bool:
        return n in self._bars

    def Get(self, n: int) -> FakeBar:
        return self._bars[n]

    def GetAll(self) -> FakeCol:
        return FakeCol([self._bars[k] for k in sorted(self._bars)])

    def GetMany(self, sel: FakeSelection) -> FakeCol:
        return FakeCol([self._bars[sel.Get(i)] for i in range(1, sel.Count + 1) if sel.Get(i) in self._bars])

    def GetStructuralType(self, n: int) -> FakeEnumVal:
        return self._bars[n].StructuralType

    def SetStructuralType(self, text: str, val: FakeEnumVal) -> None:
        for token in text.split():
            if token.isdigit() and int(token) in self._bars:
                self._bars[int(token)].StructuralType = val


class FakeConcreteData:
    def __init__(self, b_m: float = 0.3, h_m: float = 0.5, reduced: bool = False, ix: float = 1.0, iy: float = 1.0, iz: float = 1.0) -> None:
        self._vals = {1: b_m, 2: h_m}
        self._red = (reduced, ix, iy, iz)

    def GetValue(self, k: int) -> float:
        return self._vals[k]

    def SetValue(self, k: int, v: float) -> None:
        self._vals[k] = float(v)

    def GetReduction(self, _ix: float, _iy: float, _iz: float) -> tuple[bool, float, float, float]:
        return self._red

    def SetReduction(self, reduced: bool, ix: float, iy: float, iz: float) -> None:
        self._red = (bool(reduced), float(ix), float(iy), float(iz))


class FakeSectionData:
    def __init__(self, shape: int = 1, b_m: float = 0.4, h_m: float = 0.4, reduced: bool = False, iy: float = 1.0, iz: float = 1.0) -> None:
        self.ShapeType = FakeEnumVal("I_BSST_CONCR_COL_R" if shape == 1 else "I_BSST_CONCR_BEAM_RECT")
        self.MaterialName = "H28"
        self.IsConcrete = True
        self.Concrete = FakeConcreteData(b_m, h_m, reduced, 1.0, iy, iz)
        self._props = {1: b_m * h_m, 2: 1e-4, 3: (b_m * h_m**3 / 12) * (iy if reduced else 1.0), 4: (h_m * b_m**3 / 12) * (iz if reduced else 1.0)}

    def GetValue(self, k: int) -> float:
        return self._props[k]

    def CalcNonstdGeometry(self) -> None:
        b = self.Concrete.GetValue(1)
        h = self.Concrete.GetValue(2)
        red, _, iy, iz = self.Concrete.GetReduction(0, 0, 0)
        self._props[1] = b * h
        self._props[3] = (b * h**3 / 12) * (iy if red else 1.0)
        self._props[4] = (h * b**3 / 12) * (iz if red else 1.0)


class FakeLabel:
    def __init__(self, name: str, data: FakeSectionData) -> None:
        self.Name = name
        self.Data = data


class FakeLabels:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], FakeLabel] = {}

    def Exist(self, lt: Any, name: str) -> bool:
        return (str(lt), name) in self._items

    def IsUsed(self, lt: Any, name: str) -> bool:
        return self.Exist(lt, name)

    def IsAvailable(self, lt: Any, name: str) -> bool:
        return self.Exist(lt, name)

    def Get(self, lt: Any, name: str) -> FakeLabel:
        return self._items[(str(lt), name)]

    def Create(self, _lt: Any, name: str) -> FakeLabel:
        return FakeLabel(name, FakeSectionData())

    def Store(self, label: FakeLabel) -> None:
        self._items[("I_LT_BAR_SECTION", label.Name)] = label

    def GetMany(self, lt: Any) -> FakeCol:
        return FakeCol([lbl for (t, _), lbl in self._items.items() if t == str(lt)])

    def GetAvailableNames(self, _lt: Any) -> FakeCol:
        return FakeCol([])


class FakeCaseFactor:
    def __init__(self, case_num: int, factor: float) -> None:
        self.CaseNumber = case_num
        self.Factor = factor


class FakeCase:
    def __init__(self, number: int, name: str, kind: str, analysis: str, factors: list[tuple[int, float]] | None = None) -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal(f"I_CT_{kind}")
        self.AnalizeType = FakeEnumVal(f"I_CAT_{analysis}")
        self.CaseFactors = FakeCol([FakeCaseFactor(c, f) for c, f in (factors or [])])


class FakeCaseServer:
    def __init__(self, cases: dict[int, FakeCase]) -> None:
        self._cases = cases

    def Exist(self, n: int) -> bool:
        return n in self._cases

    def Get(self, n: int) -> FakeCase:
        return self._cases[n]

    def GetAll(self) -> FakeCol:
        return FakeCol([self._cases[k] for k in sorted(self._cases)])


class FakeForceVal:
    def __init__(self, fx: float = 0, fy: float = 0, fz: float = 0, mx: float = 0, my: float = 0, mz: float = 0) -> None:
        self.FX, self.FY, self.FZ = float(fx), float(fy), float(fz)
        self.MX, self.MY, self.MZ = float(mx), float(my), float(mz)


class FakeDispVal:
    def __init__(self, ux: float = 0, uy: float = 0, uz: float = 0) -> None:
        self.UX, self.UY, self.UZ = float(ux), float(uy), float(uz)
        self.RX = self.RY = self.RZ = 0.0


class FakeDeflVal:
    def __init__(self, uz: float = 0, uy: float = 0, pos_uz: float = 0.5) -> None:
        self.UZ = float(uz)
        self.UY = float(uy)
        self.PosUZ = float(pos_uz)


class FakeResultServer:
    def __init__(self) -> None:
        self.Status = FakeEnumVal("I_RS_AVAILABLE")
        self.Available = True
        self.force_reads = 0
        self._forces: dict[tuple[int, int, float], FakeForceVal] = {}
        self._disps: dict[tuple[int, int], FakeDispVal] = {}
        self._defls: dict[tuple[int, int], FakeDeflVal] = {}
        self._defl_vals: dict[tuple[int, int, float], FakeDeflVal] = {}
        parent = self

        class _Forces:
            def Value(self, bar: int, case: int, x: float) -> FakeForceVal:
                parent.force_reads += 1
                return parent._forces.get((bar, case, round(x, 4)), parent._forces.get((bar, case, 0.0), FakeForceVal()))

        class _Disps:
            def Value(self, node: int, case: int) -> FakeDispVal:
                return parent._disps.get((node, case), FakeDispVal())

        class _Defls:
            def MaxValue(self, bar: int, case: int) -> FakeDeflVal:
                return parent._defls.get((bar, case), FakeDeflVal())

            def Value(self, bar: int, case: int, x: float) -> FakeDeflVal:
                return parent._defl_vals.get((bar, case, round(x, 4)), FakeDeflVal())

        self.Bars = type("BarsRes", (), {"Forces": _Forces(), "Deflections": _Defls()})()
        self.Nodes = type("NodesRes", (), {"Displacements": _Disps()})()


class FakeStructure:
    def __init__(self, nodes: dict[int, FakeNode], bars: dict[int, FakeBar], cases: dict[int, FakeCase]) -> None:
        self.Nodes = FakeNodeServer(nodes)
        self.Bars = FakeBarServer(bars)
        self.Objects = None
        self.Cases = FakeCaseServer(cases)
        self.Labels = FakeLabels()
        self.Results = FakeResultServer()
        self.Storeys = FakeCol([])
        self.Selections = FakeSelections(self)


class FakeApp:
    def __init__(self, structure: FakeStructure) -> None:
        self.Visible = 1
        self.Interactive = 1
        self.Project = type(
            "Proj",
            (),
            {
                "IsActive": True,
                "Name": "Mock",
                "FileName": "",
                "Structure": structure,
                "SaveToFormat": staticmethod(lambda _fmt, path: (Path(path).write_bytes(b"MOCK"), True)[1]),
            },
        )()


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    async def _run() -> dict[str, Any]:
        res = await server.mcp.call_tool(name, args)
        if hasattr(res, "structured_content") and res.structured_content is not None:
            return res.structured_content
        content = res.content if hasattr(res, "content") else res
        text = "".join(getattr(b, "text", "") for b in content)
        return json.loads(text)

    return asyncio.run(_run())


def with_mock(structure: FakeStructure, fn: Any) -> None:
    app = FakeApp(structure)
    old_load, old_conn = rc._load_om, rc._connect
    old_env = os.environ.get("LOCALAPPDATA")
    tmp_local = Path(tempfile.mkdtemp(prefix="robot_mcp_design_bk_"))
    os.environ["LOCALAPPDATA"] = str(tmp_local)
    rc._load_om = lambda: FakeOM  # type: ignore[assignment]
    rc._connect = lambda: app  # type: ignore[assignment]
    try:
        fn(structure)
    finally:
        rc._load_om = old_load
        rc._connect = old_conn
        if old_env is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = old_env
        shutil.rmtree(tmp_local, ignore_errors=True)


def test_column_spectral_sign_cases() -> None:
    # Cuenta a mano:
    # Columna 40x40 cm (b=400, h=400 mm, rec=60 mm, 8 barras, f'c=28 MPa, fy=420 MPa).
    # Caso 1 (D, STATIC_LINEAR):   P = 600 kN,  My = +50 kN·m, Mz = 0
    # Caso 2 (E, DYNAMIC_SPECTRAL): P = 620 kN,  My = +70 kN·m, Mz = +25 kN·m
    # Combinaciones 101 = 1.2·D + 1.0·E y 102 = 1.2·D - 1.0·E:
    #   Parte estática:  P_st = 1.2·600 = 720 kN, My_st = 1.2·50 = 60 kN·m, Mz_st = 0
    #   Parte espectral: P_eq = 620 kN,           My_eq = 70 kN·m,          Mz_eq = 25 kN·m
    #   Código antiguo (+E y -E unidos):
    #     101 (+E): (1340 kN, 130 kN·m, 25 kN·m) -> ρ = 1.00 % cumple (utilización = 0.975 <= 1)
    #     102 (-E): (100 kN, -10 kN·m, -25 kN·m)
    #   Código nuevo (8 signos): la combinación de baja compresión (-P, +My, +Mz) da:
    #     P = 720 - 620 = 100 kN, My = 60 + 70 = 130 kN·m, Mz = 0 + 25 = 25 kN·m
    #     Con ρ = 1 % la utilización sube a 1.361 > 1 (falla), y requiere ρ ≈ 1.49 %.
    old_demands = [(1340e3, 130e6, 25e6), (100e3, -10e6, -25e6)]
    rho_old = aci318.required_rho(old_demands, 400, 400, 60, 3, 28, 420)
    use_old, _ = aci318.column_utilization(old_demands, 400, 400, 60, 0.01, 3, 28, 420)
    assert rho_old == 0.01 and use_old <= 1.0, (rho_old, use_old)

    nodes = {1: FakeNode(1, 0, 0, 0), 2: FakeNode(2, 0, 0, 3)}
    bars = {1: FakeBar(1, 1, 2, "COLUMN", "C40x40")}
    cases = {
        1: FakeCase(1, "D", "SIMPLE", "STATIC_LINEAR"),
        2: FakeCase(2, "E", "SIMPLE", "DYNAMIC_SPECTRAL"),
        101: FakeCase(101, "1.2D+E", "COMBINATION", "COMB", [(1, 1.2), (2, 1.0)]),
        102: FakeCase(102, "1.2D-E", "COMBINATION", "COMB", [(1, 1.2), (2, -1.0)]),
    }
    st = FakeStructure(nodes, bars, cases)
    sec = FakeSectionData(shape=1, b_m=0.4, h_m=0.4)
    sec.ShapeType = FakeEnumVal("I_BSST_CONCR_COL_R")
    st.Labels.Store(FakeLabel("C40x40", sec))
    for x in (0.0, 1.0):
        st.Results._forces[(1, 1, x)] = FakeForceVal(fx=600e3, my=50e3, mz=0.0)
        st.Results._forces[(1, 2, x)] = FakeForceVal(fx=620e3, my=70e3, mz=25e3)

    def run(s: FakeStructure) -> None:
        out = call_tool("robot_check_rc_members", {"cases": "101 102", "fc_mpa": 28, "fy_mpa": 420})
        col_item = out["items"][0]
        assert col_item["rho_required"] > rho_old, col_item
        assert abs(col_item["rho_required"] - 0.0149) < 0.0005, col_item
        gov = col_item["governs"]
        assert gov["pu_kn"] == 100.0 and gov["muy_knm"] == 130.0 and gov["muz_knm"] == 25.0, gov
        assert gov["signs"] == "-P,+My,+Mz", gov
        # Caché por barra: solo 2 casos fuente × 2 estaciones = 4 lecturas (no 2 combos × 2 × 2 = 8)
        assert s.Results.force_reads == 4, s.Results.force_reads

    with_mock(st, run)

    # Verificar que combinaciones sin espectro conservan el comportamiento directo sin 'signs'
    st_static = FakeStructure(
        nodes,
        bars,
        {1: FakeCase(1, "D", "SIMPLE", "STATIC_LINEAR"), 100: FakeCase(100, "1.4D", "COMBINATION", "COMB", [(1, 1.4)])},
    )
    st_static.Labels.Store(FakeLabel("C40x40", sec))
    st_static.Results._forces[(1, 100, 0.0)] = FakeForceVal(fx=840e3, my=70e3, mz=0.0)
    st_static.Results._forces[(1, 100, 1.0)] = FakeForceVal(fx=840e3, my=70e3, mz=0.0)
    with_mock(
        st_static,
        lambda _s: (
            out := call_tool("robot_check_rc_members", {"cases": "100", "fc_mpa": 28, "fy_mpa": 420}),
            assert_true("signs" not in out["items"][0]["governs"], out),
        ),
    )

    # Vigas con espectro: peor signo en flexión y cortante
    st_beam = FakeStructure(
        {1: FakeNode(1, 0, 0, 3), 2: FakeNode(2, 5, 0, 3)},
        {1: FakeBar(1, 1, 2, "BEAM", "V30x50")},
        cases,
    )
    bsec = FakeSectionData(shape=2, b_m=0.3, h_m=0.5)
    bsec.ShapeType = FakeEnumVal("I_BSST_CONCR_BEAM_RECT")
    st_beam.Labels.Store(FakeLabel("V30x50", bsec))
    for x in (0.0, 0.25, 0.5, 0.75, 1.0):
        st_beam.Results._forces[(1, 1, x)] = FakeForceVal(fx=0.0, fz=-30e3, my=-40e3)
        st_beam.Results._forces[(1, 2, x)] = FakeForceVal(fx=0.0, fz=20e3, my=70e3)
    with_mock(
        st_beam,
        lambda _s: (
            out := call_tool("robot_check_rc_members", {"cases": "101", "fc_mpa": 28, "fy_mpa": 420}),
            # My_neg = |1.2*(-40) - 70| = 118 kN·m; My_pos = 1.2*(-40) + 70 = 22 kN·m; Vz = |1.2*(-30)| + 20 = 56 kN
            assert_true(out["items"][0]["flexure"]["mu_neg_knm"] == 118.0, out),
            assert_true(out["items"][0]["flexure"]["mu_pos_knm"] == 22.0, out),
            assert_true(out["items"][0]["shear"]["vu_kn"] == 56.0, out),
        ),
    )

    # MAX_READS: el presupuesto cuenta los casos componente del espectro
    many_cases = {i: FakeCase(i, f"C{i}", "SIMPLE", "DYNAMIC_SPECTRAL" if i == 1 else "STATIC_LINEAR") for i in range(1, 15)}
    many_cases[200] = FakeCase(200, "BIG", "COMBINATION", "COMB", [(i, 1.0) for i in range(1, 15)])
    many_bars = {k: FakeBar(k, 1, 2, "COLUMN", "C40x40") for k in range(1, 15)}  # 14 barras × 14 casos × 5 = 980 > 600
    st_budget = FakeStructure(nodes, many_bars, many_cases)
    st_budget.Labels.Store(FakeLabel("C40x40", sec))
    with_mock(st_budget, lambda _s: assert_raises(ToolError, call_tool, "robot_check_rc_members", {"cases": "200", "fc_mpa": 28, "fy_mpa": 420}))


def test_cantilever_absolute_deflection() -> None:
    # Voladizo de 3 m: L = 3.0 m, P = 50 kN, E = 30 000 MPa, sección 30×50 cm -> I = 0.30*0.50^3/12 = 0.003125 m^4
    # Flecha teórica en la punta: δ = PL^3 / (3EI) = 50_000 * 27 / (3 * 30e9 * 0.003125) = 0.0048 m = 4.800 mm
    # Curva real w(t) = -δ·t²·(3 − t)/2 con t = x/L; flecha relativa a la cuerda: uz_rel(t) = w(t) − (-δ·t).
    # Máxima desviación respecto a la cuerda en t = 1 − 1/√3 ≈ 0.4226 (+0.924 mm); en la punta (t = 1) la flecha absoluta es 4.800 mm.
    expected_m = 50_000.0 * (3.0**3) / (3.0 * 30e9 * (0.30 * 0.50**3 / 12.0))
    assert abs(expected_m * 1e3 - 4.8) < 1e-9

    nodes = {
        1: FakeNode(1, 0, 0, 0),
        2: FakeNode(2, 3.0, 0, 0),
        3: FakeNode(3, 0, 0, 3.0),
        4: FakeNode(4, 6.0, 0, 3.0),
        5: FakeNode(5, 0, 5.0, 0),
        6: FakeNode(6, 3.0, 5.0, 0),
    }
    bars = {
        1: FakeBar(1, 1, 2, "BEAM", "V30x50"),  # voladizo 3 m (Gamma = 0)
        2: FakeBar(2, 3, 4, "BEAM", "V30x50"),  # viga biapoyada 6 m (extremos sin desplazamiento)
        3: FakeBar(3, 5, 6, "BEAM", "V30x50", gamma=90.0),  # voladizo rotado Gamma = 90° (local z = -Y)
    }
    cases = {1: FakeCase(1, "P", "SIMPLE", "STATIC_LINEAR")}
    st = FakeStructure(nodes, bars, cases)
    st.Results._disps[(1, 1)] = FakeDispVal(0.0, 0.0, 0.0)
    st.Results._disps[(2, 1)] = FakeDispVal(0.0, 0.0, -expected_m)
    st.Results._defls[(1, 1)] = FakeDeflVal(uz=0.000924, uy=0.0, pos_uz=0.4226)
    for k in range(11):
        t = k / 10
        w_true = -expected_m * (t**2) * (3.0 - t) / 2.0
        w_chord = -expected_m * t
        st.Results._defl_vals[(1, 1, round(t, 4))] = FakeDeflVal(uz=w_true - w_chord, uy=0.0, pos_uz=t)
        st.Results._defl_vals[(3, 1, round(t, 4))] = FakeDeflVal(uz=w_true - w_chord, uy=0.0, pos_uz=t)
        st.Results._defl_vals[(2, 1, round(t, 4))] = FakeDeflVal(uz=-0.005 * math.sin(math.pi * t), uy=0.0, pos_uz=t)

    st.Results._disps[(3, 1)] = FakeDispVal(0.0, 0.0, 0.0)
    st.Results._disps[(4, 1)] = FakeDispVal(0.0, 0.0, 0.0)
    st.Results._defls[(2, 1)] = FakeDeflVal(uz=-0.005, uy=0.0, pos_uz=0.5)

    # Gamma = 90°: local z apunta en -Y, así que UY = -expected_m en punta da +4.8 mm en local z
    st.Results._disps[(5, 1)] = FakeDispVal(0.0, 0.0, 0.0)
    st.Results._disps[(6, 1)] = FakeDispVal(0.0, -expected_m, 0.0)
    st.Results._defls[(3, 1)] = FakeDeflVal(uz=0.000924, uy=0.0, pos_uz=0.4226)

    def run(_s: FakeStructure) -> None:
        chord = call_tool("robot_get_bar_deflections", {"cases": "1"})
        assert chord["reference"] == "chord"
        cant_chord = chord["items"][0]["by_case"][0]
        beam_chord = chord["items"][1]["by_case"][0]
        assert cant_chord["uz_mm"] == 0.924 and "x_uz_absolute" not in cant_chord, cant_chord
        assert beam_chord["uz_mm"] == 5.0, beam_chord

        absolute = call_tool("robot_get_bar_deflections", {"cases": "1", "reference": "absolute", "limit_ratio": 480})
        assert absolute["reference"] == "absolute"
        cant_abs = absolute["items"][0]["by_case"][0]
        beam_abs = absolute["items"][1]["by_case"][0]
        gamma_abs = absolute["items"][2]["by_case"][0]
        assert abs(cant_abs["uz_mm"] - 4.8) < 1e-3, cant_abs
        assert cant_abs["x_uz"] == 0.423 and cant_abs["x_uz_absolute"] == 1.0, cant_abs
        assert cant_abs["l_over_uz"] == 625.0 and cant_abs["passes"] is True, cant_abs
        # Viga biapoyada (extremos fijos): absolute == chord
        assert beam_abs["uz_mm"] == beam_chord["uz_mm"] == 5.0 and beam_abs["x_uz_absolute"] == 0.5, beam_abs
        # Barra con Gamma = 90°: proyecta UY sobre eje local z = -Y
        assert abs(gamma_abs["uz_mm"] - 4.8) < 1e-3 and gamma_abs["x_uz_absolute"] == 1.0, gamma_abs

    with_mock(st, run)

    # Presupuesto MAX_READS: 40 barras × (14 lecturas/caso + 2) = 640 > 600
    many_bars = {k: FakeBar(k, 1, 2, "BEAM", "V30x50") for k in range(1, 41)}
    st_many = FakeStructure(nodes, many_bars, cases)
    with_mock(st_many, lambda _s: assert_raises(ToolError, call_tool, "robot_get_bar_deflections", {"cases": "1", "reference": "absolute"}))


def test_section_overwrite_preserves_reduction() -> None:
    st = FakeStructure({}, {}, {})
    sec = FakeSectionData(shape=2, b_m=0.3, h_m=0.5, reduced=True, iy=0.5, iz=0.8)
    sec.ShapeType = FakeEnumVal("I_BSST_CONCR_BEAM_RECT")
    st.Labels.Store(FakeLabel("V30x50", sec))

    def run(_s: FakeStructure) -> None:
        plan = call_tool("robot_define_concrete_section", {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "overwrite": True})
        assert plan["applied"] is False
        assert plan["inertia_reduction_kept"] is True, plan
        assert plan["section"]["inertia_reduction"] == {"ix": 1.0, "iy": 0.5, "iz": 0.8}, plan

        applied = call_tool(
            "robot_define_concrete_section",
            {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "overwrite": True, "dry_run": False},
        )
        assert applied["section_after"]["inertia_reduction"] == {"ix": 1.0, "iy": 0.5, "iz": 0.8}, applied

        # Solo se pasa iy_factor: debe conservar iz=0.8 existente
        only_iy = call_tool(
            "robot_define_concrete_section",
            {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "iy_factor": 0.6, "overwrite": True, "dry_run": False},
        )
        assert only_iy["inertia_reduction_kept"] is True, only_iy
        assert only_iy["section_after"]["inertia_reduction"] == {"ix": 1.0, "iy": 0.6, "iz": 0.8}, only_iy

        # Solo se pasa iz_factor: debe conservar iy=0.6 existente
        only_iz = call_tool(
            "robot_define_concrete_section",
            {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "iz_factor": 0.7, "overwrite": True, "dry_run": False},
        )
        assert only_iz["inertia_reduction_kept"] is True, only_iz
        assert only_iz["section_after"]["inertia_reduction"] == {"ix": 1.0, "iy": 0.6, "iz": 0.7}, only_iz

        removed = call_tool(
            "robot_define_concrete_section",
            {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "overwrite": True, "remove_reduction": True, "dry_run": False},
        )
        assert "inertia_reduction" not in removed["section_after"], removed

        assert_raises(
            ToolError,
            call_tool,
            "robot_define_concrete_section",
            {"name": "V30x50", "kind": "beam", "b_cm": 35, "h_cm": 55, "iy_factor": 0.5, "remove_reduction": True, "overwrite": True},
        )

    with_mock(st, run)


def test_is_column_rule() -> None:
    assert cg.is_column((0.0, 0.0, 0.0), (0.0, 0.0, 3.0)) is True, "vertical -> columna"
    assert cg.is_column((0.0, 0.0, 3.0), (5.0, 0.0, 3.0)) is False, "horizontal -> viga"
    assert cg.is_column((0.0, 0.0, 0.0), (1.0, 0.0, math.tan(math.radians(60)))) is True, "60° -> columna"
    assert cg.is_column((0.0, 0.0, 0.0), (1.0, 0.0, math.tan(math.radians(30)))) is False, "30° -> viga"

    nodes = {
        1: FakeNode(1, 0, 0, 0),
        2: FakeNode(2, 0, 0, 3),
        3: FakeNode(3, 5, 0, 3),
        4: FakeNode(4, 1, 0, math.tan(math.radians(60))),
        5: FakeNode(5, 1, 0, math.tan(math.radians(30))),
    }
    bars = {
        1: FakeBar(1, 1, 2),
        2: FakeBar(2, 2, 3),
        3: FakeBar(3, 1, 4),
        4: FakeBar(4, 1, 5),
    }
    st = FakeStructure(nodes, bars, {})
    st.Results.Status = FakeEnumVal("I_RS_NONE")
    with_mock(
        st,
        lambda _s: (
            out := call_tool("robot_set_structural_type", {"selection": "1to4", "structural_type": "AUTO", "dry_run": False}),
            assert_true(out["to_set"] == {"COLUMN": 2, "BEAM": 2}, out),
        ),
    )


def test_node_delete_refuses_connected_bars() -> None:
    # Aunque GetConnectedBars no exista o devuelva vacío, debe detectar la barra recorriendo Bars.GetAll()
    nodes = {1: FakeNode(1, 0, 0, 0), 2: FakeNode(2, 0, 0, 3), 3: FakeNode(3, 10, 0, 0)}
    bars = {7: FakeBar(7, 1, 2)}
    st = FakeStructure(nodes, bars, {})
    st.Results.Status = FakeEnumVal("I_RS_NONE")

    def run(_s: FakeStructure) -> None:
        try:
            call_tool("robot_delete_elements", {"kind": "nodes", "selection": "1"})
            raise AssertionError("debía rechazar borrar el nudo 1 conectado a la barra 7")
        except ToolError as exc:
            assert "barras [7]" in str(exc), exc
        free = call_tool("robot_delete_elements", {"kind": "nodes", "selection": "3", "dry_run": False})
        assert free["deleted"] == 1, free

    with_mock(st, run)


def assert_true(cond: bool, info: Any) -> None:
    assert cond, info


def assert_raises(exc_type: type[Exception], fn: Any, *args: Any) -> None:
    try:
        fn(*args)
    except exc_type:
        return
    raise AssertionError(f"Se esperaba {exc_type.__name__}")


test_column_spectral_sign_cases()
test_cantilever_absolute_deflection()
test_section_overwrite_preserves_reduction()
test_is_column_rule()
test_node_delete_refuses_connected_bars()
print("offline_design_test: 5/5 correctas")
