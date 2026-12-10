"""Captura de pantalla de vistas de Robot a PNG (redimensionada ≤ 1600 px) e ImageContent MCP (9.1)."""

from __future__ import annotations

import ctypes
import json
import struct
import tempfile
import zlib
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ImageContent, TextContent, ToolAnnotations
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.schema import Cases
from ...core.session import Session
from .control import _active_view, apply_view_settings

CAPTURE_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
_CAP_HINT = "Captura la vista manualmente en Robot (Archivo > Captura de pantalla)."
_RES_ENUM = {"normal": "I_VSCR_1024", "high": "I_VSCR_2048", "ultra": "I_VSCR_4096"}

_HOOK_CLIPBOARD_SEQ: Callable[[], int] | None = None
_HOOK_GET_CLIPBOARD_TEXT: Callable[[], str | None] | None = None
_HOOK_SET_CLIPBOARD_TEXT: Callable[[str], None] | None = None
_HOOK_GRAB_CLIPBOARD_PNG: Callable[[], bytes] | None = None


def _png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n") or len(png_bytes) < 24:
        raise ToolError("Los bytes capturados no corresponden a un PNG válido.")
    w, h = struct.unpack(">II", png_bytes[16:24])
    return int(w), int(h)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _pure_resize_png(png_bytes: bytes, w: int, h: int, target_w: int, target_h: int) -> bytes | None:
    bit_depth, color_type, comp, flt, interlace = struct.unpack(">BBBBB", png_bytes[24:29])
    if bit_depth != 8 or color_type not in (2, 6) or comp != 0 or flt != 0 or interlace != 0:
        return None
    bpp = 3 if color_type == 2 else 4
    idat = bytearray()
    pos = 8
    while pos + 8 <= len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        tag = png_bytes[pos + 4 : pos + 8]
        chunk_data = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IDAT":
            idat.extend(chunk_data)
        elif tag == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    stride = w * bpp
    rows: list[bytearray] = []
    idx = 0
    prev = bytearray(stride)
    for _ in range(h):
        ftype = raw[idx]
        idx += 1
        scan = bytearray(raw[idx : idx + stride])
        idx += stride
        if ftype == 1:
            for i in range(bpp, stride):
                scan[i] = (scan[i] + scan[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                scan[i] = (scan[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = scan[i - bpp] if i >= bpp else 0
                scan[i] = (scan[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = scan[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                scan[i] = (scan[i] + pr) & 0xFF
        rows.append(scan)
        prev = scan

    out_raw = bytearray()
    for ny in range(target_h):
        sy = min(h - 1, int(ny * h / target_h))
        src_row = rows[sy]
        out_raw.append(0)
        for nx in range(target_w):
            sx = min(w - 1, int(nx * w / target_w)) * bpp
            out_raw.extend(src_row[sx : sx + bpp])

    ihdr = struct.pack(">IIBBBBB", target_w, target_h, 8, color_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(bytes(out_raw), 6)) + _png_chunk(b"IEND", b"")


def resize_png_max_width(png_bytes: bytes, max_width: int = 1600) -> tuple[bytes, int, int, int, int]:
    """Redimensiona un PNG a un ancho máximo de `max_width` píxeles manteniendo la relación de aspecto."""
    w, h = _png_dimensions(png_bytes)
    if w <= max_width:
        return png_bytes, w, h, w, h
    target_w = max_width
    target_h = max(1, round(h * target_w / w))
    try:
        from PIL import Image as PilImage  # type: ignore[import-not-found]

        with PilImage.open(BytesIO(png_bytes)) as im:
            resampling = getattr(getattr(PilImage, "Resampling", PilImage), "LANCZOS", 1)
            resized = im.resize((target_w, target_h), resampling)
            buf = BytesIO()
            resized.save(buf, format="PNG", optimize=True)
            return buf.getvalue(), w, h, target_w, target_h
    except ImportError:
        pure = _pure_resize_png(png_bytes, w, h, target_w, target_h)
        if pure is not None:
            return pure, w, h, target_w, target_h
        raise ToolError("La captura supera 1600 px y requiere Pillow para convertir este formato PNG.")


def _clipboard_seq(_s: Session) -> int | None:
    if callable(_HOOK_CLIPBOARD_SEQ):
        return int(_HOOK_CLIPBOARD_SEQ())
    try:
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())  # type: ignore[attr-defined]
    except Exception:
        return None


def _get_clipboard_text(_s: Session) -> str | None:
    if callable(_HOOK_GET_CLIPBOARD_TEXT):
        return _HOOK_GET_CLIPBOARD_TEXT()
    try:
        import clr  # type: ignore[import-not-found]

        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import Clipboard  # type: ignore[import-not-found]

        return str(Clipboard.GetText()) if Clipboard.ContainsText() else None
    except Exception:
        return None


def _restore_clipboard_text(_s: Session, prev_text: str | None) -> tuple[bool | None, str | None]:
    if prev_text is None:
        return None, None
    try:
        if callable(_HOOK_SET_CLIPBOARD_TEXT):
            _HOOK_SET_CLIPBOARD_TEXT(prev_text)
            return True, None
        import clr  # type: ignore[import-not-found]

        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import Clipboard  # type: ignore[import-not-found]

        Clipboard.SetText(prev_text)
        return True, None
    except Exception as exc:
        return False, f"No se pudo restaurar el texto previo del portapapeles: {exc}"


def _try_print_engine_html_png(s: Session, sc_name: str, view: Any) -> bytes | None:
    om = s.om
    pe = getattr(s.project, "PrintEngine", None)
    if pe is None:
        return None
    try:
        ct_sc = unverified(
            "IRobotComponentType.I_CT_VIEW_SCREEN_CAPTURE_PARAMS",
            lambda: om.IRobotComponentType.I_CT_VIEW_SCREEN_CAPTURE_PARAMS,
            _CAP_HINT,
        )
        sc_par = om.IRobotViewScreenCaptureParams(s.app.CmpntFactory.Create(ct_sc))
        sc_par.Name = sc_name
        sc_par.UpdateType = unverified(
            "IRobotViewScreenCaptureUpdateType.I_SCUT_CURRENT_VIEW",
            lambda: om.IRobotViewScreenCaptureUpdateType.I_SCUT_CURRENT_VIEW,
            _CAP_HINT,
        )
        view.MakeScreenCapture(sc_par)
        off = unverified("IRobotOutputFileFormat", lambda: om.IRobotOutputFileFormat, _CAP_HINT)
        html_fmt = getattr(off, "I_OFF_HTML", None)
        if html_fmt is None:
            return None
        with tempfile.TemporaryDirectory() as td:
            html_path = Path(td) / "cap.html"
            pe.ResetReport()
            if not pe.AddScToReport(sc_name):
                return None
            if not pe.SaveReportToFile(str(html_path), html_fmt):
                return None
            imgs = [p for p in Path(td).rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".gif") and p.stat().st_size > 0]
            if not imgs:
                return None
            png_first = next((p for p in imgs if p.suffix.lower() == ".png"), imgs[0])
            raw = png_first.read_bytes()
            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                return raw
            try:
                from PIL import Image as PilImage  # type: ignore[import-not-found]

                with PilImage.open(png_first) as im:
                    buf = BytesIO()
                    im.save(buf, format="PNG")
                    return buf.getvalue()
            except Exception:
                return None
    except Exception:
        return None


def _grab_clipboard_png(_s: Session) -> bytes:
    if callable(_HOOK_GRAB_CLIPBOARD_PNG):
        data = _HOOK_GRAB_CLIPBOARD_PNG()
        if isinstance(data, (bytes, bytearray)) and bytes(data):
            return bytes(data)
    try:
        from PIL import ImageGrab  # type: ignore[import-not-found]

        img = ImageGrab.grabclipboard()
        if img is not None:
            buf = BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        pass
    try:
        import clr  # type: ignore[import-not-found]

        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        from System.Drawing.Imaging import ImageFormat  # type: ignore[import-not-found]
        from System.IO import MemoryStream  # type: ignore[import-not-found]
        from System.Windows.Forms import Clipboard  # type: ignore[import-not-found]

        if Clipboard.ContainsImage():
            bmp = Clipboard.GetImage()
            ms = MemoryStream()
            bmp.Save(ms, ImageFormat.Png)
            return bytes(ms.ToArray())
    except Exception:
        pass
    raise ToolError("Robot no dejó imagen en el portapapeles (comprueba que la ventana de Robot esté visible).")


def _resolve_folder(s: Session, output_dir: str | None) -> Path:
    if output_dir:
        folder = Path(output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    rtd = str(getattr(s.project, "FileName", "") or "")
    return Path(rtd).parent if rtd else Path.cwd()


def capture_view_to_file(
    s: Session,
    *,
    filename: str | None = None,
    projection: str | None = None,
    diagrams: list[str] | None = None,
    cases: str | None = None,
    title: str | None = None,
    show_supports: bool | None = None,
    show_loads: bool | None = None,
    resolution: Literal["normal", "high", "ultra"] = "high",
    output_dir: str | None = None,
    overwrite: bool = False,
) -> tuple[Path, bytes, dict[str, Any]]:
    """Captura la vista (configurándola antes si se pide), la redimensiona a ≤ 1600 px y la guarda en PNG."""
    view_info = None
    if any(x is not None for x in (projection, diagrams, cases, title, show_supports, show_loads)):
        view_info = apply_view_settings(
            s,
            projection=projection,
            zoom_fit=True,
            diagrams=diagrams,
            cases=cases,
            show_supports=show_supports,
            show_loads=show_loads,
            title=title,
        )

    view = _active_view(s)
    om = s.om
    sc_name = title or filename or f"vista_{datetime.now():%Y%m%d_%H%M%S}"
    raw_png = _try_print_engine_html_png(s, sc_name, view)
    capture_method = "print_engine_html"
    clipboard_restored: bool | None = None
    clipboard_note: str | None = None

    if raw_png is None:
        capture_method = "clipboard"
        prev_clip_text = _get_clipboard_text(s)
        seq_before = _clipboard_seq(s)
        try:
            ct_sc = unverified(
                "IRobotComponentType.I_CT_VIEW_SCREEN_CAPTURE_PARAMS",
                lambda: om.IRobotComponentType.I_CT_VIEW_SCREEN_CAPTURE_PARAMS,
                _CAP_HINT,
            )
            sc_par = om.IRobotViewScreenCaptureParams(s.app.CmpntFactory.Create(ct_sc))
            sc_par.Name = sc_name
            sc_par.UpdateType = unverified(
                "IRobotViewScreenCaptureUpdateType.I_SCUT_COPY_TO_CLIPBOARD",
                lambda: om.IRobotViewScreenCaptureUpdateType.I_SCUT_COPY_TO_CLIPBOARD,
                _CAP_HINT,
            )
            res_attr = _RES_ENUM[resolution]
            sc_par.Resolution = unverified(
                f"IRobotViewScreenCaptureResolution.{res_attr}",
                lambda: getattr(om.IRobotViewScreenCaptureResolution, res_attr),
                _CAP_HINT,
            )
            view.MakeScreenCapture(sc_par)
        except ToolError:
            view.CopyToClipboard()
        seq_after = _clipboard_seq(s)
        if seq_before is not None and seq_after is not None and seq_after == seq_before:
            raise ToolError(
                "El número de secuencia del portapapeles no cambió tras capturar (GetClipboardSequenceNumber invariable); "
                "se evita devolver una captura antigua del usuario."
            )
        raw_png = _grab_clipboard_png(s)
        clipboard_restored, clipboard_note = _restore_clipboard_text(s, prev_clip_text)

    png_bytes, orig_w, orig_h, out_w, out_h = resize_png_max_width(raw_png, max_width=1600)

    folder = _resolve_folder(s, output_dir)
    base_name = Path(filename).name if filename else f"vista_{datetime.now():%Y%m%d_%H%M%S_%f}"
    if not base_name.lower().endswith(".png"):
        base_name += ".png"
    out_path = folder / base_name
    if out_path.exists() and not overwrite:
        raise ToolError(f"La imagen '{out_path}' ya existe. Usa overwrite=true para sobrescribirla.")
    out_path.write_bytes(png_bytes)

    meta = {
        "captured": True,
        "capture_method": capture_method,
        "path": str(out_path),
        "title": sc_name,
        "width": out_w,
        "height": out_h,
        "original_width": orig_w,
        "original_height": orig_h,
        "bytes": len(png_bytes),
        **({"clipboard_restored": clipboard_restored} if clipboard_restored is not None else {}),
        **({"clipboard_note": clipboard_note} if clipboard_note else {}),
        **({"view_applied": view_info} if view_info else {}),
    }
    return out_path, png_bytes, meta


async def robot_capture_view(
    filename: Annotated[str | None, Field(description="Nombre del PNG de salida (omitir = autogenerado con marca temporal).")] = None,
    projection: Annotated[Literal["3d_xyz", "xy", "xz", "yz", "plan_storey"] | None, Field(description="Opcional: fija la proyección antes de capturar.")] = None,
    diagrams: Annotated[list[Literal["FX", "FY", "FZ", "MX", "MY", "MZ", "DEFORMED", "REACTIONS", "PANEL_MAPS"]] | None, Field(description="Opcional: diagramas a mostrar antes de capturar.")] = None,
    cases: Cases | None = None,
    title: Annotated[str | None, Field(description="Título de la captura / vista.")] = None,
    show_supports: Annotated[bool | None, Field(description="Mostrar símbolos de apoyos.")] = None,
    show_loads: Annotated[bool | None, Field(description="Mostrar símbolos/valores de cargas.")] = None,
    resolution: Annotated[Literal["normal", "high", "ultra"], Field(description="Resolución de captura en Robot.")] = "high",
    output_dir: Annotated[str | None, Field(description="Carpeta destino (omitir = junto al .rtd abierto).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite sobrescribir el PNG si ya existe.")] = False,
) -> list[TextContent | ImageContent]:
    """Captura la vista activa de Robot en PNG (redimensionada a ≤ 1600 px), la guarda en disco y devuelve la imagen al cliente MCP."""
    _, png_bytes, meta = await on_robot(
        lambda s: capture_view_to_file(
            s,
            filename=filename,
            projection=projection,
            diagrams=diagrams,
            cases=cases,
            title=title,
            show_supports=show_supports,
            show_loads=show_loads,
            resolution=resolution,
            output_dir=output_dir,
            overwrite=overwrite,
        )
    )
    return [TextContent(type="text", text=json.dumps(meta, ensure_ascii=False)), Image(data=png_bytes, format="png").to_image_content()]


def register_capture(mcp: MCPServer) -> None:
    """Registra robot_capture_view en el servidor MCP."""
    mcp.tool(name="robot_capture_view", title="Capturar vista de Robot a PNG", annotations=CAPTURE_ANNOTATIONS)(robot_capture_view)
