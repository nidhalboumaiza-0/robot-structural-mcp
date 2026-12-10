"""Pruebas sin Robot para Fase 9A: control de vistas, capturas PNG/ImageContent, PrintEngine RTF e informes DOCX/HTML.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_views_reports_test.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import struct
import sys
import tempfile
import types
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from robot_structural_mcp.domains.views import capture as _cap_mod  # noqa: E402
from robot_structural_mcp.domains.views.capture import _png_dimensions  # noqa: E402
from robot_structural_mcp.registry import register_all  # noqa: E402
from tests._harness import FakeEnumVal  # noqa: E402
from tests._harness import call_tool as _call_tool  # noqa: E402
from tests._harness import with_mock as _with_mock  # noqa: E402


def _make_png(width: int, height: int) -> bytes:
    row = b"\x00" + (b"\x20\x80\xff\xff" * width)
    raw = row * height

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")


class FakeEnumType:
    def __init__(self, mapping: dict[str, int | str]) -> None:
        for k, v in mapping.items():
            setattr(self, k, FakeEnumVal(k) if isinstance(v, str) else v)


class FakeOM:
    IRobotProjectSaveFormat = FakeEnumType({"I_PSF_RTD": 0})
    IRobotObjectType = FakeEnumType(
        {"I_OT_NODE": "I_OT_NODE", "I_OT_BAR": "I_OT_BAR", "I_OT_PANEL": "I_OT_PANEL", "I_OT_CASE": "I_OT_CASE", "I_OT_OBJECT": "I_OT_OBJECT"}
    )
    IRobotLabelType = FakeEnumType({"I_LT_MATERIAL": 1, "I_LT_BAR_SECTION": 2, "I_LT_SUPPORT": 3})
    IRobotViewType = FakeEnumType({"I_VT_STANDARD": 1})
    IRobotLayoutId = FakeEnumType({"I_LI_START": "I_LI_START", "I_LI_GEOMETRY": "I_LI_GEOMETRY"})
    IRobotViewProjection = FakeEnumType({"I_VP_3DXYZ": "3DXYZ", "I_VP_XY": "XY", "I_VP_XZ": "XZ", "I_VP_YZ": "YZ"})
    IRobotViewDiagramResultType = FakeEnumType(
        {
            "I_VDRT_NTM_FX": 1, "I_VDRT_NTM_FY": 2, "I_VDRT_NTM_FZ": 3,
            "I_VDRT_NTM_MX": 4, "I_VDRT_NTM_MY": 5, "I_VDRT_NTM_MZ": 6,
            "I_VDRT_DEFORMATION": 7,
            "I_VDRT_REACTION_FX": 8, "I_VDRT_REACTION_FY": 9, "I_VDRT_REACTION_FZ": 10,
        }
    )
    IRobotViewDiagramSignDifferType = FakeEnumType({"I_VDSDT_DIFFERENTIATED": 1, "I_VDSDT_UNDIFFERENTIATED": 0})
    IRobotViewDisplayAttributes = FakeEnumType(
        {
            "I_VDA_STRUCTURE_NODE_NUMBERS": 101,
            "I_VDA_STRUCTURE_BAR_NUMBERS": 102,
            "I_VDA_SECTIONS_SHAPE": 103,
            "I_VDA_STRUCTURE_SUPPORT_SYMBOLS": 104,
            "I_VDA_LOADS_SYMBOLS_CONCENTRATED": 105,
            "I_VDA_LOADS_SYMBOLS_LINEAR": 106,
            "I_VDA_LOADS_VALUES": 107,
        }
    )
    IRobotComponentType = FakeEnumType({"I_CT_VIEW_SCREEN_CAPTURE_PARAMS": 301})
    IRobotViewScreenCaptureUpdateType = FakeEnumType({"I_SCUT_COPY_TO_CLIPBOARD": 1, "I_SCUT_CURRENT_VIEW": 2})
    IRobotViewScreenCaptureResolution = FakeEnumType({"I_VSCR_1024": 1, "I_VSCR_2048": 2, "I_VSCR_4096": 3})
    IRobotOutputFileFormat = FakeEnumType({"I_OFF_RTF_JPEG": 1, "I_OFF_HTML": 2, "I_OFF_TEXT": 3})
    IRobotCodeType = FakeEnumType({})
    IRobotUnitType = FakeEnumType({})

    @staticmethod
    def IRobotView3(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotView(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotViewScreenCaptureParams(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotCase(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotCaseCombination(o: Any) -> Any:
        return o

    @staticmethod
    def IRobotLabel(o: Any) -> Any:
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
        return len(self._items_safe())

    def _items_safe(self) -> list[int]:
        return self.items

    def AddOne(self, n: int) -> None:
        if int(n) not in self.items:
            self.items.append(int(n))

    def Get(self, i: int) -> int:
        return self.items[i - 1]

    def ToText(self) -> str:
        return " ".join(str(x) for x in self.items)


class FakeObj:
    def __init__(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


class FakeParamMap:
    def __init__(self) -> None:
        self.values: dict[int, bool] = {}

    def Set(self, k: int, v: bool) -> None:
        self.values[int(k)] = bool(v)


class FakeView:
    def __init__(self) -> None:
        self.Projection = FakeEnumVal("XY")
        self.DiagramMagnification = 100
        self.Title = "View"
        self.ParamsDiagram = FakeObj(Set=self._set_diag, PositiveNegative=0)
        self._diag = FakeParamMap()
        self.ParamsDisplay = FakeParamMap()
        self.ParamsFeMap = FakeParamMap()
        self.redraws: list[int] = []
        self.captures: list[str] = []
        self.selections_set: list[tuple[str, list[int]]] = []
        self.Window = FakeObj(Activate=lambda: None)

        class _MultiSel:
            def __init__(self, outer: FakeView) -> None:
                self._outer = outer

            def Set(self, ot: Any, sel: FakeSelection) -> None:
                self._outer.selections_set.append((str(ot), list(sel.items)))

        self.Selection = _MultiSel(self)

    def _set_diag(self, k: int, v: bool) -> None:
        self._diag.Set(k, v)

    def Redraw(self, zoom_fit: int) -> None:
        self.redraws.append(int(zoom_fit))

    def MakeScreenCapture(self, sc: Any) -> None:
        self.captures.append(str(sc.Name))


class FakeTableFrame:
    def __init__(self, handle: int, on_close: Any = None) -> None:
        self.closed = False
        self._on_close = on_close

        def _send(msg: int, _w: int, _l: int) -> None:
            if msg == 0x0010:
                self.closed = True
                if callable(self._on_close):
                    self._on_close(self)

        self.Window = FakeObj(Handle=handle, SendMessage=_send)


class FakePrintEngine:
    def __init__(self, *, html_img: bytes | None = None) -> None:
        self.reset_calls = 0
        self.added_tmpls: list[str] = []
        self.added_caps: list[str] = []
        self.ScreenCaptures = FakeCol(["Cap1", "Cap2"])
        self._html_img = html_img

    def ResetReport(self) -> None:
        self.reset_calls += 1
        self.added_tmpls.clear()
        self.added_caps.clear()

    def AddTemplateToReport(self, name: str) -> bool:
        if name == "UnknownTmpl":
            return False
        self.added_tmpls.append(name)
        return True

    def AddScToReport(self, name: str) -> bool:
        self.added_caps.append(name)
        return True

    def SaveReportToFile(self, path: str, _fmt: Any) -> bool:
        p = Path(path)
        if p.suffix.lower() == ".html" and self._html_img is not None:
            p.write_text("<html><img src='cap.png'></html>", encoding="utf-8")
            (p.parent / "cap.png").write_bytes(self._html_img)
            return True
        if p.suffix.lower() == ".html":
            return False
        p.write_text("{\\rtf1\\ansi Note de calcul Robot}", encoding="utf-8")
        return True


def _build_mock(
    tmpdir: Path,
    *,
    png_bytes: bytes | None = None,
    no_layout_enum: bool = False,
    same_handle: bool = False,
    stuck_tables: bool = False,
    frozen_clip_seq: bool = False,
    html_img: bytes | None = None,
) -> tuple[Any, Any, FakeView, list[FakeTableFrame], FakePrintEngine]:
    om = FakeOM
    if no_layout_enum:
        class NoLayoutOM(FakeOM):
            IRobotLayoutId = None  # type: ignore[assignment]
        om = NoLayoutOM

    view = FakeView()
    tables: list[FakeTableFrame] = []

    def _pop_tbl(tf: FakeTableFrame) -> None:
        if not stuck_tables and tf in tables:
            tables.remove(tf)

    tables.extend(
        [
            FakeTableFrame(100 if same_handle else 201, _pop_tbl),
            FakeTableFrame(202, _pop_tbl),
        ]
    )
    pe = FakePrintEngine(html_img=html_img)

    class _ViewMngr:
        def __init__(self) -> None:
            self.CurrentLayout = FakeEnumVal("I_LI_RESULTS")
            self.refreshes = 0

        @property
        def ViewCount(self) -> int:
            return 1

        @property
        def TableCount(self) -> int:
            return len(tables)

        @staticmethod
        def GetView(_i: int) -> FakeView:
            return view

        @staticmethod
        def GetTable(i: int) -> FakeTableFrame:
            return tables[i - 1]

        def Refresh(self) -> None:
            self.refreshes += 1

    vm = _ViewMngr()
    cases = {
        1: FakeObj(Number=1, Name="DL", Type=FakeEnumVal("SIMPLE"), AnalizeType=FakeEnumVal("STATIC_LINEAR"), Nature=FakeEnumVal("PERMANENT"), Records=FakeCol([]), ModesCount=0),
        101: FakeObj(Number=101, Name="ULS1", Type=FakeEnumVal("COMBINATION"), AnalizeType=FakeEnumVal("COMB"), CombinationType=FakeEnumVal("ULS"), CaseFactors=FakeCol([FakeObj(CaseNumber=1, Factor=1.35)]), ModesCount=0),
    }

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

    class _Selections:
        @staticmethod
        def Create(_ot: Any) -> FakeSelection:
            return FakeSelection([])

        @staticmethod
        def CreateFull(_ot: Any) -> FakeSelection:
            return FakeSelection([1, 2])

        @staticmethod
        def CreateByStorey(_ot: Any, _name: str) -> FakeSelection:
            return FakeSelection([1])

    class _Labels:
        @staticmethod
        def GetMany(_lt: Any) -> FakeCol:
            return FakeCol([])

        @staticmethod
        def GetAvailableNames(_lt: Any) -> FakeCol:
            return FakeCol([])

        @staticmethod
        def Exist(_lt: Any, _n: str) -> bool:
            return False

    class _Storeys:
        Count = 1

        @staticmethod
        def Get(_i: int) -> Any:
            return FakeObj(Name="Nivel 1")

    structure = FakeObj(
        Nodes=FakeObj(GetAll=lambda: FakeCol([])),
        Bars=FakeObj(GetAll=lambda: FakeCol([])),
        Objects=FakeObj(GetAll=lambda: FakeCol([])),
        Cases=_Cases(),
        Selections=_Selections(),
        Labels=_Labels(),
        Storeys=_Storeys(),
        Results=FakeObj(Status=FakeEnumVal("NONE"), Available=False),
    )
    project = FakeObj(
        Name="Pórtico Test",
        FileName=str(tmpdir / "proyecto.rtd"),
        IsActive=True,
        Type=FakeEnumVal("FRAME_3D"),
        Structure=structure,
        Preferences=FakeObj(),
        ViewMngr=vm,
        PrintEngine=pe,
    )
    sc_obj = FakeObj(Name="", UpdateType=None, Resolution=None)
    clip_state = {"seq": 10, "text": "texto previo"}

    def _cap_and_bump(sc: Any) -> None:
        view.captures.append(str(sc.Name))
        if not frozen_clip_seq and getattr(sc, "UpdateType", None) == 1:
            clip_state["seq"] += 1

    view.MakeScreenCapture = _cap_and_bump  # type: ignore[method-assign]
    app = FakeObj(
        Visible=1,
        Window=FakeObj(Handle=100),
        Project=project,
        CmpntFactory=FakeObj(Create=lambda _ct: sc_obj),
    )
    def _bind_hooks() -> None:
        _cap_mod._HOOK_CLIPBOARD_SEQ = lambda: clip_state["seq"]
        _cap_mod._HOOK_GET_CLIPBOARD_TEXT = lambda: clip_state["text"]
        _cap_mod._HOOK_SET_CLIPBOARD_TEXT = lambda t: clip_state.update({"text": t})
        _cap_mod._HOOK_GRAB_CLIPBOARD_PNG = lambda: png_bytes or _make_png(2400, 1200)

    _bind_hooks()
    app._clip_state = clip_state
    app._bind_hooks = _bind_hooks
    return om, app, view, tables, pe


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
        om, app, view, tables, pe = _build_mock(tmp)

        print("== 9.5 robot_set_view (proyecciones, diagramas, casos y visualización)")
        for proj, expected in (("3d_xyz", "I_VP_3DXYZ"), ("xy", "I_VP_XY"), ("xz", "I_VP_XZ"), ("yz", "I_VP_YZ"), ("plan_storey", "I_VP_XY")):
            kw: dict[str, Any] = {"projection": proj}
            if proj == "plan_storey":
                kw["storey"] = "Nivel 1"
            res: dict[str, Any] = {}
            _with_mock(om, app, lambda k=kw: res.update(_call_tool(srv, "robot_set_view", k)))
            ok(str(view.Projection) == expected, f"proyección '{proj}' -> {view.Projection}")

        sv: dict[str, Any] = {}
        _with_mock(
            om,
            app,
            lambda: sv.update(
                _call_tool(
                    srv,
                    "robot_set_view",
                    {
                        "projection": "xz",
                        "diagrams": ["MY", "FX"],
                        "diagram_scale": 150,
                        "normalize_diagrams": True,
                        "cases": "1",
                        "show_node_numbers": True,
                        "show_bar_numbers": True,
                        "show_sections": True,
                        "show_supports": True,
                        "show_loads": False,
                    },
                )
            ),
        )
        ok(view._diag.values[5] is True and view._diag.values[1] is True and view._diag.values[3] is False, "MY y FX encendidos, FZ apagado")
        ok(view.DiagramMagnification == 150 and view.ParamsDisplay.values[101] is True and view.ParamsDisplay.values[105] is False, "escala=150 y atributos de visualización aplicados")

        print("== 9.5 robot_reset_view (vista limpia 3D + guardas WM_CLOSE + not_possible)")
        closed_refs = list(tables)
        rv: dict[str, Any] = {}
        _with_mock(om, app, lambda: rv.update(_call_tool(srv, "robot_reset_view", {})))
        ok(rv["reset"] and str(view.Projection) == "I_VP_3DXYZ" and all(not v for v in view._diag.values.values()), "robot_reset_view apaga diagramas y pone 3D XYZ")
        ok(all(t.closed for t in closed_refs) and len(tables) == 0, "robot_reset_view cierra los cuadros abiertos comprobando descenso de TableCount")

        # Guarda: handle igual al principal -> NUNCA envía WM_CLOSE
        om_sh, app_sh, _, tbl_sh, _ = _build_mock(tmp, same_handle=True)
        rv_sh: dict[str, Any] = {}
        _with_mock(om_sh, app_sh, lambda: rv_sh.update(_call_tool(srv, "robot_reset_view", {})))
        ok(not tbl_sh[0].closed and any(np["step"] == "close_tables" for np in rv_sh["not_possible"]), "handle == ventana principal: rechaza WM_CLOSE y registra not_possible")

        # Guarda: TableCount no baja tras cerrar -> se detiene y reporta not_possible
        om_st, app_st, _, tbl_st, _ = _build_mock(tmp, stuck_tables=True)
        rv_st: dict[str, Any] = {}
        _with_mock(om_st, app_st, lambda: rv_st.update(_call_tool(srv, "robot_reset_view", {})))
        ok(not tbl_st[0].closed and tbl_st[1].closed and any(np["step"] == "close_tables" for np in rv_st["not_possible"]), "TableCount sin cambios: detiene el bucle tras el primer cuadro")

        om_nol, app_nol, _, _, _ = _build_mock(tmp, no_layout_enum=True)
        rv2: dict[str, Any] = {}
        _with_mock(om_nol, app_nol, lambda: rv2.update(_call_tool(srv, "robot_reset_view", {})))
        ok(any(np["step"] == "standard_layout" and "manual_hint_fr" in np for np in rv2["not_possible"]), "not_possible informa manual_hint_fr si falta IRobotLayoutId")

        print("== 9.1 robot_capture_view (PNG <= 1600 px, secuencia portapapeles, PrintEngine HTML)")
        app._bind_hooks()
        async def _cap() -> Any:
            return await srv.call_tool("robot_capture_view", {"filename": "portico_my", "projection": "xz", "diagrams": ["MY"]})

        cap_holder: dict[str, Any] = {}
        _with_mock(om, app, lambda: cap_holder.setdefault("res", asyncio.run(_cap())))
        content = cap_holder["res"].content
        ok(len(content) == 2 and content[0].type == "text" and content[1].type == "image" and content[1].mime_type == "image/png", "devuelve TextContent + ImageContent (image/png)")
        meta = json.loads(content[0].text)
        png_path = Path(meta["path"])
        ok(
            meta["capture_method"] == "clipboard"
            and meta.get("clipboard_restored") is True
            and app._clip_state["text"] == "texto previo"
            and meta["original_width"] == 2400
            and meta["width"] == 1600
            and meta["height"] == 800
            and _png_dimensions(png_path.read_bytes()) == (1600, 800),
            f"clipboard valida secuencia, restaura texto previo y redimensiona PNG -> {meta['width']}x{meta['height']}",
        )

        # Rechazo si GetClipboardSequenceNumber no cambia
        om_fz, app_fz, _, _, _ = _build_mock(tmp, frozen_clip_seq=True)
        try:
            _with_mock(om_fz, app_fz, lambda: _call_tool(srv, "robot_capture_view", {"filename": "stale"}))
            raise AssertionError("Esperado ToolError si GetClipboardSequenceNumber no cambia")
        except Exception as exc:
            ok("secuencia del portapapeles no cambió" in str(exc), f"rechaza portapapeles sin cambios: {exc}")

        # Ruta sin portapapeles vía PrintEngine.AddScToReport + I_OFF_HTML
        om_pe, app_pe, _, _, _ = _build_mock(tmp, html_img=_make_png(800, 600))
        pe_meta: dict[str, Any] = {}
        _with_mock(om_pe, app_pe, lambda: pe_meta.update(_call_tool(srv, "robot_capture_view", {"filename": "pe_cap", "output_dir": str(tmp)})))
        ok(pe_meta["capture_method"] == "print_engine_html" and pe_meta["width"] == 800, f"ruta no portapapeles reporta capture_method={pe_meta['capture_method']}")

        try:
            app._bind_hooks()
            _with_mock(om, app, lambda: _call_tool(srv, "robot_capture_view", {"filename": "portico_my", "overwrite": False}))
            raise AssertionError("Esperado error al sobrescribir PNG sin overwrite=True")
        except Exception as exc:
            ok("overwrite=true" in str(exc), "rechaza sobrescribir captura sin overwrite=True")

        print("== 9.2 robot_export_calc_note (PrintEngine RTF)")
        cn: dict[str, Any] = {}
        _with_mock(om, app, lambda: cn.update(_call_tool(srv, "robot_export_calc_note", {"filename": "nota", "templates": ["Nodes", "UnknownTmpl"], "output_dir": str(tmp)})))
        ok(cn["exported"] and Path(cn["path"]).exists() and cn["templates_added"] == ["Nodes"] and cn["templates_skipped"] == ["UnknownTmpl"] and cn["captures_added"] == ["Cap1", "Cap2"], f"PrintEngine RTF exportado con plantillas y capturas: {cn}")
        try:
            _with_mock(om, app, lambda: _call_tool(srv, "robot_export_calc_note", {"filename": "nota", "output_dir": str(tmp), "overwrite": False}))
            raise AssertionError("Esperado error al sobrescribir RTF sin overwrite=True")
        except Exception as exc:
            ok("overwrite=true" in str(exc), "rechaza sobrescribir RTF sin overwrite=True")

        print("== 9.3 robot_generate_report (HTML fallback + DOCX mock)")
        rep_html: dict[str, Any] = {}
        _with_mock(
            om,
            app,
            lambda: rep_html.update(
                _call_tool(
                    srv,
                    "robot_generate_report",
                    {
                        "filename": "rapport_test",
                        "language": "fr",
                        "format": "docx",
                        "image_paths": [str(png_path)],
                        "checks_data": {"NEC Drifts": {"passes": True, "summary": "0.012 < 0.02", "limit_desc": "0.02"}},
                        "output_dir": str(tmp),
                    },
                )
            ),
        )
        has_docx = importlib.util.find_spec("docx") is not None
        if not has_docx:
            ok(rep_html["format"] == "html" and "python-docx" in rep_html.get("fallback_reason", ""), "sin python-docx cae limpiamente a HTML completo")
            html_txt = Path(rep_html["path"]).read_text(encoding="utf-8")
            ok(
                "Note de synthèse structurale" in html_txt
                and "10. Tableau récapitulatif des vérifications" in html_txt
                and "data:image/png;base64," in html_txt
                and "PASS" in html_txt
                and "NEC Drifts" in html_txt,
                "HTML contiene secciones FR, tabla de verificaciones PASS/FAIL e imagen incrustada",
            )
        else:
            ok(rep_html["format"] == "docx" and Path(rep_html["path"]).exists(), "DOCX generado con python-docx real")

        # Prueba español + DOCX con mock python-docx si no está instalado
        rep_es: dict[str, Any] = {}
        _with_mock(om, app, lambda: rep_es.update(_call_tool(srv, "robot_generate_report", {"filename": "memoria_es", "language": "es", "format": "html", "output_dir": str(tmp)})))
        ok("Memoria resumen de cálculo estructural" in Path(rep_es["path"]).read_text(encoding="utf-8"), "idioma 'es' genera cabeceras en español")

        try:
            _with_mock(om, app, lambda: _call_tool(srv, "robot_generate_report", {"filename": "memoria_es", "format": "html", "output_dir": str(tmp), "overwrite": False}))
            raise AssertionError("Esperado error al sobrescribir informe sin overwrite=True")
        except Exception as exc:
            ok("overwrite=true" in str(exc), "rechaza sobrescribir informe sin overwrite=True")

        # Mock python-docx para probar ruta DOCX + fallo docx2pdf limpio
        fake_headings: list[str] = []
        fake_pics: list[str] = []

        class _FakeTable:
            def __init__(self, rows: int, cols: int) -> None:
                self.style = ""
                self.rows = [FakeObj(cells=[FakeObj(text="") for _ in range(cols)]) for _ in range(rows)]

        class _FakeDoc:
            def add_heading(self, txt: str, level: int = 1) -> None:
                fake_headings.append(txt)

            def add_paragraph(self, _txt: str, style: str | None = None) -> None:
                pass

            def add_picture(self, p: str, width: Any = None) -> None:
                fake_pics.append(p)

            def add_table(self, rows: int, cols: int) -> _FakeTable:
                return _FakeTable(rows, cols)

            def save(self, p: str) -> None:
                Path(p).write_bytes(b"PK\x03\x04FAKE_DOCX")

        fake_docx = types.ModuleType("docx")
        fake_docx.Document = _FakeDoc  # type: ignore[attr-defined]
        fake_shared = types.ModuleType("docx.shared")
        fake_shared.Inches = lambda v: v  # type: ignore[attr-defined]
        old_d, old_ds = sys.modules.get("docx"), sys.modules.get("docx.shared")
        sys.modules["docx"] = fake_docx
        sys.modules["docx.shared"] = fake_shared
        try:
            rep_dx: dict[str, Any] = {}
            _with_mock(
                om,
                app,
                lambda: rep_dx.update(
                    _call_tool(srv, "robot_generate_report", {"filename": "rapport_dx", "format": "docx", "image_paths": [str(png_path)], "export_pdf": True, "output_dir": str(tmp)})
                ),
            )
            ok(rep_dx["format"] == "docx" and len(fake_headings) >= 10 and len(fake_pics) == 1 and "pdf_note" in rep_dx, f"ruta DOCX crea secciones e imagen y reporta pdf_note sin Word: {rep_dx.get('pdf_note')}")
        finally:
            if old_d is None:
                sys.modules.pop("docx", None)
            else:
                sys.modules["docx"] = old_d
            if old_ds is None:
                sys.modules.pop("docx.shared", None)
            else:
                sys.modules["docx.shared"] = old_ds

        ro_names = {t.name for t in srv_ro._tool_manager.list_tools()}
        rw_names = {t.name for t in srv._tool_manager.list_tools()}
        ok(len(ro_names) >= 42 and len(rw_names) >= 106, f"conteo herramientas: read_only={len(ro_names)} (>=42), normal={len(rw_names)} (>=106)")

    _cap_mod._HOOK_CLIPBOARD_SEQ = None
    _cap_mod._HOOK_GET_CLIPBOARD_TEXT = None
    _cap_mod._HOOK_SET_CLIPBOARD_TEXT = None
    _cap_mod._HOOK_GRAB_CLIPBOARD_PNG = None
    print(f"offline_views_reports_test: {passed}/{passed} correctas")
    return 0


if __name__ == "__main__":
    sys.exit(run())
