"""Exportación de la nota de cálculo nativa de Robot vía IRobotPrintEngine (9.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.session import Session

REPORT_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
_PRINT_HINT = "Configura y guarda la nota de cálculo manualmente en Robot (Archivo > Composición de impresión)."

_DEFAULT_TEMPLATES = [
    "Nodes",
    "Bars",
    "Sections",
    "Materials",
    "Supports",
    "Loads",
    "Combinations",
    "Reactions",
    "Displacements",
    "Forces",
]

_FMT_ATTRS = {
    "rtf": ("I_OFF_RTF_JPEG", "I_OFF_RTF"),
    "html": ("I_OFF_HTML",),
    "text": ("I_OFF_TEXT",),
}
_EXT = {"rtf": ".rtf", "html": ".html", "text": ".txt"}


def _output_format(om: Any, fmt: str) -> Any:
    off = unverified("IRobotOutputFileFormat", lambda: om.IRobotOutputFileFormat, _PRINT_HINT)  # API: unverified
    for attr in _FMT_ATTRS[fmt]:
        val = getattr(off, attr, None)  # API: unverified
        if val is not None:
            return val
    raise ToolError(f"Esta versión de Robot no expone {_FMT_ATTRS[fmt][0]} en IRobotOutputFileFormat. {_PRINT_HINT}")


def _work_export_calc_note(
    s: Session,
    filename: str,
    fmt: Literal["rtf", "html", "text"],
    templates: list[str] | None,
    capture_names: list[str] | None,
    reset_first: bool,
    output_dir: str | None,
    overwrite: bool,
) -> dict[str, Any]:
    pe = s.project.PrintEngine
    if reset_first:
        pe.ResetReport()

    wanted_tmpls = templates if templates is not None else list(_DEFAULT_TEMPLATES)
    templates_added: list[str] = []
    templates_skipped: list[str] = []
    for tmpl in wanted_tmpls:
        try:
            ok = bool(pe.AddTemplateToReport(str(tmpl)))
        except Exception:
            ok = False
        (templates_added if ok else templates_skipped).append(str(tmpl))

    sc_mngr = pe.ScreenCaptures
    wanted_caps = list(capture_names) if capture_names is not None else [str(sc_mngr.Get(i)) for i in range(1, int(sc_mngr.Count) + 1)]
    captures_added: list[str] = []
    captures_skipped: list[str] = []
    for sc in wanted_caps:
        try:
            ok = bool(pe.AddScToReport(str(sc)))
        except Exception:
            ok = False
        (captures_added if ok else captures_skipped).append(str(sc))

    rtd = str(getattr(s.project, "FileName", "") or "")
    folder = Path(output_dir) if output_dir else (Path(rtd).parent if rtd else Path.cwd())
    folder.mkdir(parents=True, exist_ok=True)
    clean_name = Path(filename).name
    if not clean_name.lower().endswith(_EXT[fmt]):
        clean_name += _EXT[fmt]
    out_path = folder / clean_name
    if out_path.exists() and not overwrite:
        raise ToolError(f"El archivo '{out_path}' ya existe. Usa overwrite=true para sobrescribirlo.")

    fmt_val = _output_format(s.om, fmt)
    saved = bool(pe.SaveReportToFile(str(out_path), fmt_val))
    if not saved:
        raise ToolError("Robot PrintEngine.SaveReportToFile devolvió False (comprueba plantillas activas o permisos de ruta).")

    return {
        "exported": True,
        "format": fmt,
        "path": str(out_path),
        "templates_added": templates_added,
        "templates_skipped": templates_skipped,
        "captures_added": captures_added,
        "captures_skipped": captures_skipped,
        "api_note": "IRobotPrintEngine.SaveReportToFile exporta nativamente a RTF/HTML/TXT (no PDF ni DOCX directo; para DOCX/HTML completo usa robot_generate_report).",
    }


async def robot_export_calc_note(
    filename: Annotated[str, Field(min_length=1, max_length=120, description="Nombre del archivo de salida.")] = "note_de_calcul",
    format: Annotated[Literal["rtf", "html", "text"], Field(description="Formato nativo de PrintEngine: 'rtf', 'html' o 'text'.")] = "rtf",
    templates: Annotated[list[str] | None, Field(description="Plantillas estándar de Robot (omitir = juego completo estándar).")] = None,
    capture_names: Annotated[list[str] | None, Field(description="Nombres de capturas ya registradas en PrintEngine.ScreenCaptures (omitir = todas).")] = None,
    reset_first: Annotated[bool, Field(description="true = limpia la composición de impresión previa antes de armar la nota.")] = True,
    output_dir: Annotated[str | None, Field(description="Carpeta destino (omitir = junto al .rtd abierto).")] = None,
    overwrite: Annotated[bool, Field(description="true = sobrescribe si el archivo ya existe.")] = False,
) -> dict[str, Any]:
    """Genera la nota de cálculo nativa de Autodesk Robot mediante IRobotPrintEngine en RTF, HTML o texto."""
    return await on_robot(lambda s: _work_export_calc_note(s, filename, format, templates, capture_names, reset_first, output_dir, overwrite))


def register_calc_note(mcp: MCPServer) -> None:
    """Registra robot_export_calc_note en el servidor MCP."""
    mcp.tool(name="robot_export_calc_note", title="Exportar nota de cálculo nativa de Robot", annotations=REPORT_ANNOTATIONS)(robot_export_calc_note)
