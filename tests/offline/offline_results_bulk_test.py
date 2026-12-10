"""Pruebas sin Robot para Fase 7A: consulta masiva, envolventes 100+ combinaciones y exportación CSV/XLSX.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_results_bulk_test.py
"""

from __future__ import annotations

import importlib.util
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
        for key, val in mapping.items():
            setattr(self, key, FakeEnumVal(key) if isinstance(val, str) else val)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType({"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE"})
    IRobotLabelType = FakeEnumType({"I_LT_SUPPORT": 1})
    IRobotResultQueryReturnType = FakeEnumType({"I_RQRT_DONE": 1, "I_RQRT_MORE_AVAILABLE": 2})
    IRobotComponentType = FakeEnumType({"I_CT_RESULT_QUERY_PARAMS": 101})
    IRobotResultParamType = FakeEnumType(
        {"I_RPT_NODE": 1, "I_RPT_BAR": 2, "I_RPT_CASE": 3, "I_RPT_POSITION": 4, "I_RPT_BAR_ELEMENT_DIV_COUNT": 5}
    )
    IRobotExtremeValueType = FakeEnumType(
        {
            "I_EVT_DISPLACEMENT_NODE_UX": 11, "I_EVT_DISPLACEMENT_NODE_UY": 12, "I_EVT_DISPLACEMENT_NODE_UZ": 13,
            "I_EVT_DISPLACEMENT_NODE_RX": 14, "I_EVT_DISPLACEMENT_NODE_RY": 15, "I_EVT_DISPLACEMENT_NODE_RZ": 16,
            "I_EVT_REACTION_FX": 21, "I_EVT_REACTION_FY": 22, "I_EVT_REACTION_FZ": 23,
            "I_EVT_REACTION_MX": 24, "I_EVT_REACTION_MY": 25, "I_EVT_REACTION_MZ": 26,
            "I_EVT_FORCE_BAR_FX": 31, "I_EVT_FORCE_BAR_FY": 32, "I_EVT_FORCE_BAR_FZ": 33,
            "I_EVT_FORCE_BAR_MX": 34, "I_EVT_FORCE_BAR_MY": 35, "I_EVT_FORCE_BAR_MZ": 36,
            "I_EVT_STRESS_BAR_SMAX": 41, "I_EVT_STRESS_BAR_SMIN": 42,
        }
    )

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
    def IRobotResultQueryParams(obj: Any) -> Any:
        return obj

    @staticmethod
    def IRobotResultRowSet(obj: Any) -> Any:
        return obj

    @staticmethod
    def RobotResultRowSet() -> Any:
        return FakeResultRowSet()

    @staticmethod
    def IRobotLabel(obj: Any) -> Any:
        return obj


class FakeSelection:
    def __init__(self, initial: list[int] | None = None) -> None:
        self.items: list[int] = list(initial or [])

    @property
    def Count(self) -> int:
        return len(self.items)

    def Get(self, idx: int) -> int:
        return self.items[idx - 1]

    def AddOne(self, num: int) -> None:
        if num not in self.items:
            self.items.append(num)

    def Add(self, other: FakeSelection) -> None:
        for x in other.items:
            self.AddOne(x)

    def FromText(self, text: str) -> None:
        self.items = [int(t) for t in text.split() if t.isdigit()]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.items)

    def And(self, other: FakeSelection) -> None:
        other_set = set(other.items)
        self.items = [x for x in self.items if x in other_set]


class FakeCollection:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> Any:
        return self._items[idx - 1]


class FakeElem:
    def __init__(self, number: int, *, has_support: bool = False) -> None:
        self.Number = number
        self._has_support = has_support

    def HasLabel(self, _lt: Any) -> bool:
        return self._has_support


class FakeCaseFactor:
    def __init__(self, case_num: int, factor: float) -> None:
        self.CaseNumber = case_num
        self.Factor = factor


class FakeCaseFactors:
    def __init__(self, items: list[FakeCaseFactor]) -> None:
        self._items = items

    @property
    def Count(self) -> int:
        return len(self._items)

    def Get(self, idx: int) -> FakeCaseFactor:
        return self._items[idx - 1]


class FakeCase:
    def __init__(self, number: int, name: str, ctype: str, comb_type: str | None = None, factors: list[tuple[int, float]] | None = None) -> None:
        self.Number = number
        self.Name = name
        self.Type = FakeEnumVal(ctype)
        self.AnalizeType = FakeEnumVal("COMB" if ctype == "COMBINATION" else "STATIC_LINEAR")
        self.CombinationType = FakeEnumVal(comb_type or "ULS")
        self.CaseFactors = FakeCaseFactors([FakeCaseFactor(c, f) for c, f in (factors or [])])


class FakeResultRow:
    def __init__(self, params: dict[int, float], values: dict[int, float]) -> None:
        self._params = params
        self._values = values

    def GetParam(self, pid: int) -> float:
        return self._params[pid]

    def GetValue(self, eid: int) -> float:
        return self._values[eid]


class FakeResultRowSet:
    def __init__(self) -> None:
        self._rows: list[FakeResultRow] = []
        self._pos = -1

    def load(self, rows: list[FakeResultRow]) -> None:
        self._rows = rows
        self._pos = -1

    def MoveFirst(self) -> bool:
        if not self._rows:
            return False
        self._pos = 0
        return True

    def MoveNext(self) -> bool:
        self._pos += 1
        return self._pos < len(self._rows)

    @property
    def CurrentRow(self) -> FakeResultRow:
        return self._rows[self._pos]


class FakeResultIds:
    def __init__(self) -> None:
        self.ids: list[int] = []

    def SetSize(self, n: int) -> None:
        self.ids = [0] * n

    def Set(self, idx: int, val: int) -> None:
        self.ids[idx - 1] = val


class FakeQuerySelection:
    def __init__(self) -> None:
        self.elems: list[int] = []
        self.cases: list[int] = []

    def Set(self, ot: Any, sel: FakeSelection) -> None:
        if str(ot) == "I_OT_CASE":
            self.cases = list(sel.items)
        else:
            self.elems = list(sel.items)


class FakeQueryParams:
    def __init__(self) -> None:
        self.Selection = FakeQuerySelection()
        self.ResultIds = FakeResultIds()
        self.params: dict[int, int] = {}

    def SetParam(self, pid: int, val: int) -> None:
        self.params[pid] = val


class FakeValObj:
    def __init__(self, **kw: float) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


def _bar_val(bar: int, cid: int, pos: float) -> dict[str, float]:
    # En 1..120 combinaciones: valores deterministas para comprobar envolvente sin doble conteo
    sign = -1.0 if cid % 2 == 0 else 1.0
    if cid <= 2:  # Casos simples (su suma no debe duplicar combinaciones 101..220)
        my_knm = 500.0 if cid == 1 else -500.0
    else:
        my_knm = sign * (cid - 100) * (1.0 + pos) + bar * 0.5
    return {
        "FX": -(bar * 10.0 + cid) * 1e3,
        "FY": 2.0 * 1e3,
        "FZ": (15.0 + cid * 0.1) * 1e3,
        "MX": 1.5 * 1e3,
        "MY": my_knm * 1e3,
        "MZ": -3.0 * 1e3,
    }


def _node_disp(nid: int, cid: int) -> dict[str, float]:
    return {"UX": (nid + cid) * 1e-4, "UY": 2e-4, "UZ": -5e-4, "RX": 0.001, "RY": 0.002, "RZ": 0.003}


def _reac_val(nid: int, cid: int) -> dict[str, float]:
    return {"FX": 1e3, "FY": 2e3, "FZ": (50.0 + nid + cid) * 1e3, "MX": 0.0, "MY": 0.0, "MZ": 0.0}


class FakeElementServer:
    def __init__(self, elems: dict[int, FakeElem]) -> None:
        self._elems = elems

    def GetMany(self, sel: FakeSelection) -> FakeCollection:
        return FakeCollection([self._elems[i] for i in sel.items if i in self._elems])


class FakeCaseServer:
    def __init__(self, cases: list[FakeCase]) -> None:
        self._by_num = {c.Number: c for c in cases}

    def GetAll(self) -> FakeCollection:
        return FakeCollection(list(self._by_num.values()))

    def Exist(self, n: int) -> bool:
        return n in self._by_num

    def Get(self, n: int) -> FakeCase:
        return self._by_num[n]


class FakeResultServer:
    def __init__(self, *, enable_query: bool = True, page_size: int = 250) -> None:
        self.Available = True
        self.Status = FakeEnumVal("AVAILABLE")
        self.enable_query = enable_query
        self.page_size = page_size
        self._cursor: list[FakeResultRow] | None = None
        self._offset = 0
        self.query_calls = 0

        class _Nodes:
            class Reactions:
                @staticmethod
                def Value(nid: int, cid: int) -> FakeValObj:
                    return FakeValObj(**_reac_val(nid, cid))

                @staticmethod
                def Sum(_cid: int) -> FakeValObj:
                    return FakeValObj(FX=0.0, FY=0.0, FZ=500e3)

            class Displacements:
                @staticmethod
                def Value(nid: int, cid: int) -> FakeValObj:
                    return FakeValObj(**_node_disp(nid, cid))

        class _Bars:
            class Forces:
                @staticmethod
                def Value(bid: int, cid: int, pos: float) -> FakeValObj:
                    return FakeValObj(**_bar_val(bid, cid, pos))

        self.Nodes = _Nodes()
        self.Bars = _Bars()

    def Query(self, qp: FakeQueryParams, row_set: FakeResultRowSet) -> int:
        if not self.enable_query:
            raise AttributeError("Query disabled")
        self.query_calls += 1
        if self._cursor is None:
            pts = qp.params.get(5, 3)
            stations = [k / (pts - 1) for k in range(pts)] if pts > 1 else [0.0]
            rows: list[FakeResultRow] = []
            for oid in qp.Selection.elems:
                for cid in qp.Selection.cases:
                    if 31 in qp.ResultIds.ids or 35 in qp.ResultIds.ids or any(i in range(31, 37) for i in qp.ResultIds.ids):
                        for pos in stations:
                            raw = _bar_val(oid, cid, pos)
                            vals = {31 + idx: raw[name] for idx, name in enumerate(("FX", "FY", "FZ", "MX", "MY", "MZ"))}
                            rows.append(FakeResultRow({2: oid, 3: cid, 4: pos}, vals))
                    elif any(i in range(21, 27) for i in qp.ResultIds.ids):
                        raw = _reac_val(oid, cid)
                        vals = {21 + idx: raw[name] for idx, name in enumerate(("FX", "FY", "FZ", "MX", "MY", "MZ"))}
                        rows.append(FakeResultRow({1: oid, 3: cid}, vals))
                    else:
                        raw = _node_disp(oid, cid)
                        vals = {11 + idx: raw[name] for idx, name in enumerate(("UX", "UY", "UZ", "RX", "RY", "RZ"))}
                        rows.append(FakeResultRow({1: oid, 3: cid}, vals))
            self._cursor = rows
            self._offset = 0
        chunk = self._cursor[self._offset : self._offset + self.page_size]
        self._offset += len(chunk)
        row_set.load(chunk)
        if self._offset < len(self._cursor):
            return 2  # I_RQRT_MORE_AVAILABLE
        self._cursor = None
        self._offset = 0
        return 1  # I_RQRT_DONE


class FakeSession:
    def __init__(self, *, enable_query: bool = True, tmpdir: Path | None = None) -> None:
        self.om = FakeOM()
        if not enable_query:
            class NoQueryOM(FakeOM):
                IRobotComponentType = FakeEnumType({})
            self.om = NoQueryOM()  # type: ignore[assignment]
        nodes = {i: FakeElem(i, has_support=True) for i in range(1, 36)}
        bars = {i: FakeElem(i) for i in range(1, 26)}
        cases = [FakeCase(1, "DL", "SIMPLE"), FakeCase(2, "LL", "SIMPLE")]
        for k in range(1, 121):
            cases.append(FakeCase(100 + k, f"ULS-{k}", "COMBINATION", "ULS", [(1, 1.2), (2, 1.6)]))

        class _Selections:
            @staticmethod
            def Create(_ot: Any) -> FakeSelection:
                return FakeSelection([])

            @staticmethod
            def CreateFull(ot: Any) -> FakeSelection:
                return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else nodes))

            @staticmethod
            def CreateByLabel(_ot: Any, _lt: Any, _name: str) -> FakeSelection:
                return FakeSelection(list(nodes))

            @staticmethod
            def Get(ot: Any) -> FakeSelection:
                return FakeSelection(list(bars if str(ot) == "I_OT_BAR" else nodes))

        class _Labels:
            class _SupLbl:
                Name = "Fixed"

            @staticmethod
            def GetMany(_lt: Any) -> FakeCollection:
                return FakeCollection([_Labels._SupLbl()])

            @staticmethod
            def GetAvailableNames(_lt: Any) -> FakeCollection:
                return FakeCollection(["Fixed"])

            @staticmethod
            def Exist(_lt: Any, name: str) -> bool:
                return name == "Fixed"

            @staticmethod
            def IsUsed(_lt: Any, name: str) -> bool:
                return name == "Fixed"

            @staticmethod
            def Get(_lt: Any, _name: str) -> Any:
                return _Labels._SupLbl()

        class _Storeys:
            Count = 0

        class _Structure:
            Nodes = FakeElementServer(nodes)
            Bars = FakeElementServer(bars)
            Cases = FakeCaseServer(cases)
            Selections = _Selections()
            Labels = _Labels()
            Storeys = _Storeys()
            Results = FakeResultServer(enable_query=enable_query, page_size=250)

        class _CmpntFactory:
            @staticmethod
            def Create(ct: Any) -> Any:
                return FakeQueryParams() if int(ct) == 101 else FakeResultRowSet()

        class _Project:
            FileName = str((tmpdir or Path(".")) / "modelo.rtd")
            IsActive = True
            Type = FakeEnumVal("FRAME_3D")
            Structure = _Structure()

        class _App:
            CmpntFactory = _CmpntFactory()
            Project = _Project()
            Visible = 1

        self.structure = _Project.Structure
        self.app = _App()
        self.project = _App.Project


def _call(srv: Any, s: FakeSession, tool_name: str, **kw: Any) -> Any:
    box: dict[str, Any] = {}
    _with_mock(s.om, s.app, lambda: box.setdefault("res", _call_tool(srv, tool_name, kw)))
    return box["res"]


def run() -> int:
    passed = 0

    def ok(cond: bool, msg: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(msg)
        passed += 1
        print(f"  [OK] {msg}")

    srv = MCPServer("test_rw")
    register_all(srv, read_only=False)
    srv_ro = MCPServer("test_ro")
    register_all(srv_ro, read_only=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        s = FakeSession(enable_query=True, tmpdir=tmp)

        print("== 7.1 consulta masiva 10.000+ valores con paginación interna Results.Query")
        bulk = _call(
            srv,
            s,
            "robot_query_results",
            object_type="bars",
            cases="101to130",
            selection=" ".join(str(i) for i in range(1, 21)),
            points=3,
            limit=5000,
        )
        n_rows = bulk["total"]
        n_vals = n_rows * 6  # 20 barras x 30 casos x 3 puntos x 6 esfuerzos = 10.800
        ok(bulk["method"] == "robot_query" and n_rows == 1800 and n_vals == 10800, f"robot_query_results devuelve {n_rows} filas ({n_vals} valores) en 1 llamada")
        ok(s.structure.Results.query_calls == 8, f"Results.Query paginó internamente con MORE_AVAILABLE ({s.structure.Results.query_calls} páginas)")

        print("== 7.1 herramientas existentes > MAX_READS (600) usando robot_query")
        bf = _call(srv, s, "robot_get_bar_forces", cases="101to110", selection=" ".join(str(i) for i in range(1, 26)), points=3, limit=25)
        ok(bf["method"] == "robot_query" and len(bf["items"]) == 25 and len(bf["items"][0]["by_case"]) == 10, "robot_get_bar_forces (25×10×3 = 750 > 600) usa robot_query")
        nd = _call(srv, s, "robot_get_node_displacements", cases="101to125", limit=30)
        ok(nd["method"] == "robot_query" and len(nd["items"]) == 30, "robot_get_node_displacements (30×25 = 750 > 600) usa robot_query")
        rc = _call(srv, s, "robot_get_reactions", cases="101to125", limit=30)
        ok(rc["method"] == "robot_query" and len(rc["items"]) == 30, "robot_get_reactions (30×25 = 750 > 600) usa robot_query")

        print("== 7.1 respaldo por lotes y presupuesto si falta Results.Query")
        s_fb = FakeSession(enable_query=False, tmpdir=tmp)
        fb = _call(srv, s_fb, "robot_query_results", object_type="bars", cases="101to105", selection="1 2", points=3, limit=100)
        ok(fb["method"] == "batched_fallback" and fb["total"] == 30, "robot_query_results cae limpiamente a batched_fallback")
        try:
            _call(srv, s_fb, "robot_get_bar_forces", cases="101to110", points=3, limit=25)
            raise AssertionError("Esperado ToolError sin Results.Query > MAX_READS")
        except Exception as exc:
            ok("600" in str(exc), f"sin Results.Query se mantiene el tope de 600 lecturas: {exc}")

        print("== 7.4 envolvente sobre 120 combinaciones ULS (sin doble conteo)")
        env = _call(srv, s, "robot_get_envelope", object_type="bars", case_filter="ULS", selection="1 2", quantities=["MY", "FX"], points=3)
        ok(env["cases_evaluated"] == 120 and env["method"] == "python_envelope_over_robot_query", "envolvente evaluó las 120 combinaciones ULS")
        b1 = env["items"][0]["envelopes"]
        # Caso 219 (impar, +119*(1+1)+0.5=238.5) supera al simple ±500 que quedó excluido
        ok(abs(b1["MY"]["max"]["value"] - 238.5) < 1e-6 and b1["MY"]["max"]["case"] == 219 and b1["MY"]["max"]["position"] == 1.0, f"barra 1 MY max={b1['MY']['max']} sin doble conteo de simples")
        ok(abs(b1["MY"]["min"]["value"] - (-239.5)) < 1e-6 and b1["MY"]["min"]["case"] == 220 and b1["MY"]["min"]["position"] == 1.0, f"barra 1 MY min={b1['MY']['min']}")

        print("== 7.5 exportación CSV (BOM + ;) y XLSX")
        csv_out = _call(srv, s, "robot_export_results", filename="env_uls", data=env, format="csv", delimiter=";")
        csv_path = Path(csv_out["path"])
        raw_bytes = csv_path.read_bytes()
        ok(raw_bytes.startswith(b"\xef\xbb\xbf") and ";" in raw_bytes.decode("utf-8-sig"), "CSV escrito con UTF-8 BOM y separador ';'")
        ok(csv_out["rows_written"] == 4, f"CSV escribió {csv_out['rows_written']} filas")
        try:
            _call(srv, s, "robot_export_results", filename="env_uls", data=env, format="csv", overwrite=False)
            raise AssertionError("Esperado error al sobrescribir sin overwrite=True")
        except Exception as exc:
            ok("overwrite=true" in str(exc), "rechaza sobrescribir sin overwrite=True")
        csv_over = _call(srv, s, "robot_export_results", filename="env_uls", data=env, format="csv", overwrite=True)
        ok(csv_over["exported"] is True, "permite sobrescribir con overwrite=True")

        has_openpyxl = importlib.util.find_spec("openpyxl") is not None
        if has_openpyxl:
            import openpyxl

            xl_out = _call(srv, s, "robot_export_results", filename="resumen", tables={"Envolvente": env, "Tabla": bulk}, format="xlsx", output_dir=str(tmp))
            wb = openpyxl.load_workbook(xl_out["path"])
            ok(wb.sheetnames == ["Envolvente", "Tabla"] and bool(wb["Envolvente"]["A1"].font.bold), "XLSX multihoja con cabecera en negrita y unidades")
        else:
            try:
                _call(srv, s, "robot_export_results", filename="resumen", data=env, format="xlsx", output_dir=str(tmp))
                raise AssertionError("Esperado ToolError si falta openpyxl")
            except Exception as exc:
                ok("openpyxl" in str(exc), f"XLSX sin openpyxl informa dependencia opcional: {exc}")

        print("== 7A-fix Step 0: nombres de hoja XLSX y exportación directa de 10.000+ filas")
        from robot_structural_mcp.domains.results.export import sanitize_sheet_names

        n1 = "TablaDeEsfuerzosEnBarrasMuyLarga_Parte_1"
        n2 = "TablaDeEsfuerzosEnBarrasMuyLarga_Parte_2"
        cleaned_sheets = sanitize_sheet_names(["ELU/ELS", n1, n2, "'A:B?[C]*\\D'"])
        ok(
            cleaned_sheets[0] == "ELU_ELS"
            and len(cleaned_sheets[1]) == 31
            and len(cleaned_sheets[2]) == 31
            and cleaned_sheets[1] != cleaned_sheets[2]
            and cleaned_sheets[2].endswith(" (2)")
            and cleaned_sheets[3] == "A_B__C___D",
            f"sanitize_sheet_names limpia caracteres y recorta/desduplica: {cleaned_sheets}",
        )

        # Exportación XLSX end-to-end con mock openpyxl cuando no está instalado
        import types

        fake_sheets: dict[str, list[list[Any]]] = {}

        class _FakeCell:
            font = None

        class _FakeWS:
            def __init__(self, title: str) -> None:
                self.title = title
                self.rows: list[list[Any]] = []
                fake_sheets[title] = self.rows

            def append(self, r: list[Any]) -> None:
                self.rows.append(r)

            def __getitem__(self, _idx: int) -> list[_FakeCell]:
                return [_FakeCell()]

        class _FakeWB:
            def __init__(self) -> None:
                self.active = "Sheet"
                self.sheets: list[_FakeWS] = []

            def remove(self, _s: Any) -> None:
                pass

            def create_sheet(self, title: str) -> _FakeWS:
                if any(c in title for c in "/\\?*[]:") or len(title) > 31 or title in [w.title for w in self.sheets]:
                    raise ValueError(f"Invalid sheet title: {title}")
                ws = _FakeWS(title)
                self.sheets.append(ws)
                return ws

            def save(self, p: Path) -> None:
                Path(p).write_bytes(b"FAKE_XLSX")

        fake_opx = types.ModuleType("openpyxl")
        fake_opx.Workbook = _FakeWB  # type: ignore[attr-defined]
        fake_styles = types.ModuleType("openpyxl.styles")
        fake_styles.Font = lambda **_kw: object()  # type: ignore[attr-defined]
        old_opx, old_st = sys.modules.get("openpyxl"), sys.modules.get("openpyxl.styles")
        sys.modules["openpyxl"] = fake_opx
        sys.modules["openpyxl.styles"] = fake_styles
        try:
            xl_clean = _call(
                srv,
                s,
                "robot_export_results",
                filename="hojas_limpias",
                tables={"ELU/ELS": env, n1: env, n2: env},
                format="xlsx",
                output_dir=str(tmp),
            )
            ok(xl_clean["sheets"] == cleaned_sheets[:3], f"XLSX acepta 'ELU/ELS' y dos nombres de 40 chars: {xl_clean['sheets']}")
        finally:
            if old_opx is None:
                sys.modules.pop("openpyxl", None)
            else:
                sys.modules["openpyxl"] = old_opx
            if old_st is None:
                sys.modules.pop("openpyxl.styles", None)
            else:
                sys.modules["openpyxl.styles"] = old_st

        # Exportación directa por query >= 10.000 filas sin devolver filas a la IA (25 barras x 80 casos x 5 puntos = 10.000)
        direct_csv = _call(
            srv,
            s,
            "robot_export_results",
            filename="direct_10k",
            query={"object_type": "bars", "cases": "101to180", "selection": " ".join(str(i) for i in range(1, 26)), "positions": 5},
            format="csv",
            delimiter=";",
            output_dir=str(tmp),
        )
        ok(
            direct_csv["rows_written"] == 10000
            and direct_csv["method"] == "robot_query"
            and "rows" not in direct_csv
            and "items" not in direct_csv,
            f"exportación directa streaming escribió {direct_csv['rows_written']} filas sin devolverlas en JSON",
        )
        line_count = len(Path(direct_csv["path"]).read_text(encoding="utf-8-sig").splitlines())
        ok(line_count == 10001, f"archivo CSV en disco contiene {line_count} líneas (cabecera + 10000 filas)")

        direct_env = _call(
            srv,
            s,
            "robot_export_results",
            filename="direct_env",
            envelope={"object_type": "bars", "case_filter": "ULS", "selection": "1 2", "quantities": ["MY", "FX"], "points": 3},
            format="csv",
            output_dir=str(tmp),
        )
        ok(direct_env["rows_written"] == 4 and direct_env["method"] == "python_envelope_over_robot_query", f"exportación directa de envolvente: {direct_env['method']}")

        try:
            _call(srv, s, "robot_export_results", filename="bad0", format="csv", output_dir=str(tmp))
            raise AssertionError("Esperado ToolError sin fuente")
        except Exception as exc:
            ok("exactamente una fuente" in str(exc), "rechaza 0 fuentes de exportación")
        try:
            _call(srv, s, "robot_export_results", filename="bad2", data=env, query={"object_type": "bars"}, format="csv", output_dir=str(tmp))
            raise AssertionError("Esperado ToolError con 2 fuentes")
        except Exception as exc:
            ok("exactamente una fuente" in str(exc), "rechaza múltiples fuentes simultáneas")

        print("== registro read-only vs normal")
        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        rw_names = {t.name for t in srv._tool_manager.list_tools()}
        ok("robot_query_results" in ro_names and "robot_get_envelope" in ro_names and "robot_export_results" not in ro_names, "query/envelope en solo lectura; export solo en normal")
        ok("robot_export_results" in rw_names, "robot_export_results registrada en servidor normal")

    print(f"offline_results_bulk_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
