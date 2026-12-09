"""Exportación a disco (CSV UTF-8 con BOM y XLSX) de cualquier tabla de resultados (7.5)."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from ...core.connection import on_robot
from ...core.schema import SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session
from .bulk import _work_get_envelope, _work_query_results

EXPORT_ANNOTATIONS = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

_SHEET_TRANS = str.maketrans({"/": "_", "\\": "_", "?": "_", "*": "_", "[": "_", "]": "_", ":": "_", "'": "", '"': ""})

_DEFAULT_UNIT = {
    "fx_kn": "kN", "fy_kn": "kN", "fz_kn": "kN", "mx_knm": "kN·m", "my_knm": "kN·m", "mz_knm": "kN·m",
    "ux_mm": "mm", "uy_mm": "mm", "uz_mm": "mm", "rx_rad": "rad", "ry_rad": "rad", "rz_rad": "rad",
    "period_s": "s", "frequency_hz": "Hz", "critical_factor": "-",
    "max_ux_mm": "mm", "max_uy_mm": "mm", "drift_x_mm": "mm", "drift_y_mm": "mm", "shear_fx_kn": "kN", "shear_fy_kn": "kN",
}


class ExportQuerySpec(BaseModel):
    """Especificación de consulta directa para exportar sin pasar filas al modelo de IA."""

    object_type: Annotated[Literal["nodes", "reactions", "bars", "panels"], Field(description="Tipo de resultado a consultar.")]
    cases: Annotated[str | None, Field(description="Casos o combinaciones (p. ej. '101to250').")] = None
    case_filter: Annotated[Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"], Field(description="Filtro si se omite 'cases'.")] = "ALL"
    selection: Selection = None
    section: SectionFilter = None
    storey: StoreyFilter = None
    structural_type: StructuralTypeFilter = None
    quantities: Annotated[list[str] | None, Field(description="Magnitudes concretas a exportar.")] = None
    points: Annotated[int, Field(ge=2, le=11, description="Estaciones por barra (2..11).")] = 3
    positions: Annotated[int | None, Field(ge=2, le=11, description="Alias de 'points' (estaciones por barra).")] = None


class ExportEnvelopeSpec(ExportQuerySpec):
    """Especificación de envolvente directa para exportar todas las filas sin pasarlas por la IA."""

    case_filter: Annotated[Literal["ALL", "SIMPLE", "COMBINATION", "ULS", "SLS", "ALS"], Field(description="Filtro por defecto 'ULS'.")] = "ULS"


def sanitize_sheet_names(raw_names: Iterable[str]) -> list[str]:
    """Limpia nombres de hoja Excel (/ \\ ? * [ ] : -> '_', sin comillas), recorta a 31 y garantiza unicidad."""
    used: set[str] = set()
    cleaned: list[str] = []
    for raw in raw_names:
        base = (str(raw).translate(_SHEET_TRANS).strip() or "Hoja")[:31]
        cand = base
        idx = 2
        while cand.lower() in used:
            suffix = f" ({idx})"
            cand = f"{base[: 31 - len(suffix)]}{suffix}"
            idx += 1
        used.add(cand.lower())
        cleaned.append(cand)
    return cleaned


def flatten_result_table(data: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """Convierte cualquier respuesta de herramienta de resultados en (cabeceras_con_unidad, filas)."""
    units_map: dict[str, str] = dict(data.get("units") or {})
    if "columns" in data and "rows" in data:
        cols = [str(c) for c in data["columns"]]
        headers = [f"{c} ({units_map[c]})" if c in units_map else c for c in cols]
        return headers, [list(r) for r in data["rows"]]

    items = data.get("items") or []
    if items and isinstance(items[0], dict) and "envelopes" in items[0]:
        headers = ["object", "quantity", "unit", "max_value", "max_case", "max_position", "min_value", "min_case", "min_position"]
        rows: list[list[Any]] = []
        for it in items:
            oid = it.get("object")
            for q, spec in it.get("envelopes", {}).items():
                mx, mn = spec.get("max", {}), spec.get("min", {})
                rows.append([oid, q, spec.get("unit", ""), mx.get("value"), mx.get("case"), mx.get("position"), mn.get("value"), mn.get("case"), mn.get("position")])
        return headers, rows

    if items and isinstance(items[0], dict) and "by_case" in items[0]:
        id_key = "node" if "node" in items[0] else ("bar" if "bar" in items[0] else "object")
        flat: list[dict[str, Any]] = []
        for it in items:
            oid = it.get(id_key)
            for bc in it.get("by_case", []):
                if "stations" in bc:
                    for st in bc["stations"]:
                        flat.append({id_key: oid, "case": bc.get("case"), **st})
                else:
                    flat.append({id_key: oid, **bc})
        return _dicts_to_table(flat, units_map)

    for list_key in ("items", "modes", "storeys", "extremes", "cases"):
        seq = data.get(list_key)
        if isinstance(seq, list) and seq and isinstance(seq[0], dict):
            if list_key == "storeys" and "by_case" in seq[0]:
                flat = [{"storey": s.get("name"), "level_m": s.get("bottom_level_m"), **bc} for s in seq for bc in s.get("by_case", [])]
                return _dicts_to_table(flat, units_map)
            return _dicts_to_table(seq, units_map)
    raise ToolError("No se reconoció ninguna tabla exportable en 'data'. Pasa la salida de robot_query_results, robot_get_envelope u otra herramienta de resultados.")


def _dicts_to_table(dicts: list[dict[str, Any]], units_map: dict[str, str]) -> tuple[list[str], list[list[Any]]]:
    if not dicts:
        return [], []
    cols: list[str] = []
    for d in dicts:
        for k in d:
            if k not in cols:
                cols.append(k)
    headers = []
    for c in cols:
        u = units_map.get(c) or _DEFAULT_UNIT.get(c)
        headers.append(f"{c} ({u})" if u else c)
    rows = [[d.get(c) for c in cols] for d in dicts]
    return headers, rows


def _resolve_output_dir(s: Session | None, output_dir: str | None) -> Path:
    if output_dir:
        folder = Path(output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    if s is not None:
        rtd = str(getattr(s.project, "FileName", "") or "")
        if rtd:
            return Path(rtd).parent
    return Path.cwd()


def _source_tables(
    s: Session | None,
    data: dict[str, Any] | None,
    tables: dict[str, dict[str, Any]] | None,
    query: ExportQuerySpec | None,
    envelope: ExportEnvelopeSpec | None,
) -> tuple[dict[str, dict[str, Any]], str]:
    provided = sum(x is not None for x in (data, tables, query, envelope))
    if provided != 1:
        raise ToolError("Debes indicar exactamente una fuente: 'data', 'tables', 'query' o 'envelope'.")
    if data is not None:
        return {"Resultados": data}, "provided_data"
    if tables is not None:
        if not tables:
            raise ToolError("El mapa 'tables' no puede estar vacío.")
        return tables, "provided_tables"
    assert s is not None
    if query is not None:
        pts = query.positions if query.positions is not None else query.points
        res = _work_query_results(
            s, query.object_type, query.cases, query.case_filter, query.selection, query.section, query.storey, query.structural_type, query.quantities, pts, None, 0
        )
        return {"Consulta": res}, str(res.get("method", "robot_query"))
    assert envelope is not None
    pts = envelope.positions if envelope.positions is not None else envelope.points
    res = _work_get_envelope(
        s, envelope.object_type, envelope.cases, envelope.case_filter, envelope.selection, envelope.section, envelope.storey, envelope.structural_type, envelope.quantities, pts, None, 0
    )
    return {"Envolvente": res}, str(res.get("method", "python_envelope"))


def _work_export_results(
    s: Session | None,
    data: dict[str, Any] | None,
    tables: dict[str, dict[str, Any]] | None,
    query: ExportQuerySpec | None,
    envelope: ExportEnvelopeSpec | None,
    filename: str,
    fmt: Literal["csv", "xlsx"],
    delimiter: Literal[",", ";"],
    output_dir: str | None,
    overwrite: bool,
) -> dict[str, Any]:
    named_tables, method = _source_tables(s, data, tables, query, envelope)
    safe_names = sanitize_sheet_names(named_tables.keys())
    parsed = {sname: flatten_result_table(tbl) for sname, tbl in zip(safe_names, named_tables.values(), strict=True)}
    folder = _resolve_output_dir(s, output_dir)
    clean_name = Path(filename).name
    expected_ext = f".{fmt}"
    if not clean_name.lower().endswith(expected_ext):
        clean_name += expected_ext
    out_path = folder / clean_name
    if out_path.exists() and not overwrite:
        raise ToolError(f"El archivo '{out_path}' ya existe. Usa overwrite=true para sobrescribirlo.")

    if fmt == "csv":
        if len(parsed) > 1:
            raise ToolError("CSV solo admite una tabla; para varias hojas usa format='xlsx'.")
        sheet_name, (headers, rows) = next(iter(parsed.items()))
        with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh, delimiter=delimiter, lineterminator="\r\n")
            writer.writerow(headers)
            writer.writerows(rows)
        return {
            "exported": True, "format": "csv", "delimiter": delimiter, "method": method,
            "path": str(out_path), "sheets": [sheet_name], "rows_written": len(rows), "columns": headers,
        }

    try:
        import openpyxl  # type: ignore[import-not-found]
        from openpyxl.styles import Font  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ToolError("La exportación a Excel (.xlsx) requiere el paquete opcional 'openpyxl'. Instálalo o usa format='csv'.") from exc

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    total_rows = 0
    sheet_names: list[str] = []
    first_headers: list[str] = []
    for sname, (headers, rows) in parsed.items():
        ws = wb.create_sheet(title=sname)
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for row in rows:
            ws.append(row)
        total_rows += len(rows)
        sheet_names.append(sname)
        if not first_headers:
            first_headers = headers
    wb.save(out_path)
    return {
        "exported": True, "format": "xlsx", "method": method,
        "path": str(out_path), "sheets": sheet_names, "rows_written": total_rows, "columns": first_headers,
    }


async def robot_export_results(
    filename: Annotated[str, Field(min_length=1, max_length=120, description="Nombre del archivo de salida (p. ej. 'esfuerzos_uls.csv').")],
    data: Annotated[dict[str, Any] | None, Field(description="Salida JSON pequeña ya obtenida de una herramienta de resultados.")] = None,
    tables: Annotated[dict[str, dict[str, Any]] | None, Field(description="Opcional para XLSX multihoja: mapa {nombre_hoja: salida_de_resultados}.")] = None,
    query: Annotated[ExportQuerySpec | None, Field(description="Consulta directa a Robot (todas las páginas) transmitida al archivo sin devolver filas.")] = None,
    envelope: Annotated[ExportEnvelopeSpec | None, Field(description="Envolvente directa sobre Robot (todas las combinaciones) transmitida al archivo.")] = None,
    format: Annotated[Literal["csv", "xlsx"], Field(description="Formato de archivo: 'csv' (UTF-8 BOM) o 'xlsx' (requiere openpyxl).")] = "csv",
    delimiter: Annotated[Literal[",", ";"], Field(description="Separador CSV (';' recomendado para Excel en español/francés).")] = ",",
    output_dir: Annotated[str | None, Field(description="Carpeta destino. Omitir = junto al .rtd abierto (o directorio actual).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite sobrescribir si el archivo ya existe.")] = False,
) -> dict[str, Any]:
    """Exporta tablas de resultados a disco en CSV (UTF-8 BOM) o XLSX (transmite query/envelope sin pasar filas por la IA)."""
    if query is None and envelope is None and output_dir is not None:
        return _work_export_results(None, data, tables, query, envelope, filename, format, delimiter, output_dir, overwrite)
    return await on_robot(lambda s: _work_export_results(s, data, tables, query, envelope, filename, format, delimiter, output_dir, overwrite))


def register_export(mcp: MCPServer) -> None:
    """Registra la herramienta de exportación a disco (solo escritura en disco, sin backup de modelo)."""
    mcp.tool(name="robot_export_results", title="Exportar resultados a CSV o XLSX", annotations=EXPORT_ANNOTATIONS)(robot_export_results)
