"""Lectores puros de geometría en CSV, XLSX y DXF (sin COM ni MCP)."""

from __future__ import annotations

import csv
import math
import unicodedata
from pathlib import Path
from typing import Any, Literal

from ..core.formatting import num
from ..core.geometry import GEO_TOL

ImportFormat = Literal["auto", "csv", "xlsx", "dxf"]
LengthUnit = Literal["m", "cm", "mm"]
DxfPlane = Literal["xy", "xz", "yz"]

_UNIT_SCALE = {"m": 1.0, "cm": 0.01, "mm": 0.001}
_NODE_SHEETS = {"nodes", "nudos", "nodos", "noeuds"}
_BAR_SHEETS = {"bars", "barras", "barres"}
_KIND_COLS = {"kind", "type", "entity", "tipo", "entidad", "element", "elemento"}
_NODE_KINDS = {"node", "nudo", "nodo", "noeud"}
_BAR_KINDS = {"bar", "barra", "barre"}

_NODE_ALIASES = {
    "id": {"id", "node", "node_id", "nudo", "nodo", "noeud", "no", "num", "numero", "number"},
    "x": {"x", "coord_x", "x_m"},
    "y": {"y", "coord_y", "y_m"},
    "z": {"z", "coord_z", "z_m"},
}
_BAR_ALIASES = {
    "id": {"id", "bar", "bar_id", "barra", "barre", "num", "numero", "number"},
    "start": {"start", "start_node", "node_i", "i", "from", "inicio", "nudo_i", "nodo_i", "debut", "origine", "origen"},
    "end": {"end", "end_node", "node_j", "j", "to", "fin", "nudo_j", "nodo_j", "extremite", "destino"},
    "section": {"section", "seccion", "profil", "profile", "section_name"},
    "material": {"material", "materiau", "mat"},
    "gamma": {"gamma", "angle", "gamma_deg", "angulo"},
}


def _norm(text: Any) -> str:
    s = unicodedata.normalize("NFKD", str(text or ""))
    ascii_s = "".join(ch for ch in s if not unicodedata.combining(ch)).strip().lower()
    for ch in (" ", "-", "/", "[", "]"):
        ascii_s = ascii_s.replace(ch, "_")
    return ascii_s.strip("_")


def _map_headers(raw_headers: list[Any], aliases: dict[str, set[str]]) -> dict[str, int]:
    normed = [_norm(h) for h in raw_headers]
    out: dict[str, int] = {}
    for canonical, opts in aliases.items():
        for idx, h in enumerate(normed):
            if h in opts:
                out[canonical] = idx
                break
    return out


def _cell(row: list[Any], idx: int | None) -> Any:
    if idx is None or idx >= len(row):
        return None
    val = row[idx]
    if isinstance(val, str):
        val = val.strip()
        return val if val else None
    return val


def _to_float(val: Any, label: str, row_num: int) -> float:
    if val is None or val == "":
        raise ValueError(f"Falta valor numérico para '{label}' en fila {row_num}.")
    try:
        return float(str(val).replace(",", ".")) if isinstance(val, str) and "," in val and "." not in val else float(val)
    except ValueError as exc:
        raise ValueError(f"Valor inválido '{val}' en '{label}' (fila {row_num}).") from exc


def _to_id(val: Any, fallback: int) -> int | str:
    if val is None or val == "":
        return fallback
    if isinstance(val, (int, float)) and float(val).is_integer():
        return int(val)
    txt = str(val).strip()
    return int(txt) if txt.isdigit() else txt


def _parse_node_bar_rows(
    node_rows: list[list[Any]],
    bar_rows: list[list[Any]],
    n_hdrs: list[Any],
    b_hdrs: list[Any],
    scale: float,
    z_default: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nmap = _map_headers(n_hdrs, _NODE_ALIASES)
    if "x" not in nmap or "y" not in nmap:
        raise ValueError("Faltan columnas X/Y en la tabla de nudos.")
    nodes: list[dict[str, Any]] = []
    seen_ids: set[int | str] = set()
    for row_idx, row in enumerate(node_rows, start=2):
        if not any(c is not None and str(c).strip() != "" for c in row):
            continue
        nid = _to_id(_cell(row, nmap.get("id")), len(nodes) + 1)
        if nid in seen_ids:
            raise ValueError(f"ID de nudo repetido: '{nid}' (fila {row_idx}).")
        seen_ids.add(nid)
        z_raw = _cell(row, nmap.get("z"))
        z_val = z_default if z_raw is None else _to_float(z_raw, "z", row_idx) * scale
        nodes.append(
            {
                "id": nid,
                "x": num(_to_float(_cell(row, nmap["x"]), "x", row_idx) * scale),
                "y": num(_to_float(_cell(row, nmap["y"]), "y", row_idx) * scale),
                "z": num(z_val),
            }
        )

    bars: list[dict[str, Any]] = []
    if bar_rows:
        bmap = _map_headers(b_hdrs, _BAR_ALIASES)
        if "start" not in bmap or "end" not in bmap:
            raise ValueError("Faltan columnas start/end en la tabla de barras.")
        for row_idx, row in enumerate(bar_rows, start=2):
            if not any(c is not None and str(c).strip() != "" for c in row):
                continue
            s_id = _to_id(_cell(row, bmap["start"]), 0)
            e_id = _to_id(_cell(row, bmap["end"]), 0)
            if s_id not in seen_ids or e_id not in seen_ids:
                raise ValueError(f"La barra en fila {row_idx} referencia nudo inexistente ({s_id} -> {e_id}).")
            if s_id == e_id:
                raise ValueError(f"Barra de longitud nula ({s_id} -> {e_id}) en fila {row_idx}.")
            gam_raw = _cell(row, bmap.get("gamma"))
            sec_raw = _cell(row, bmap.get("section"))
            mat_raw = _cell(row, bmap.get("material"))
            bars.append(
                {
                    "id": _to_id(_cell(row, bmap.get("id")), len(bars) + 1) if "id" in bmap and _cell(row, bmap.get("id")) is not None else None,
                    "start": s_id,
                    "end": e_id,
                    "section": str(sec_raw) if sec_raw is not None else None,
                    "material": str(mat_raw) if mat_raw is not None else None,
                    "gamma": num(_to_float(gam_raw, "gamma", row_idx), 3) if gam_raw is not None else None,
                    "layer": None,
                }
            )
    return nodes, bars


def _read_csv_table(file_path: Path) -> tuple[list[str], list[list[str]]]:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = file_path.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"No se pudo decodificar '{file_path.name}' como UTF-8 ni Latin-1.")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"El archivo CSV '{file_path.name}' está vacío.")
    sample = "\n".join(lines[:5])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        delim = dialect.delimiter
    except csv.Error:
        delim = ";" if lines[0].count(";") > lines[0].count(",") else ","
    rows = list(csv.reader(lines, delimiter=delim))
    return rows[0], rows[1:]


def _parse_csv(path: Path, bars_path: Path | None, scale: float, z_default: float) -> dict[str, Any]:
    hdrs, rows = _read_csv_table(path)
    if bars_path is not None:
        b_hdrs, b_rows = _read_csv_table(bars_path)
        nodes, bars = _parse_node_bar_rows(rows, b_rows, hdrs, b_hdrs, scale, z_default)
    else:
        normed = [_norm(h) for h in hdrs]
        kind_idx = next((i for i, h in enumerate(normed) if h in _KIND_COLS), None)
        if kind_idx is not None:
            n_rows = [r for r in rows if _norm(r[kind_idx]) in _NODE_KINDS]
            b_rows = [r for r in rows if _norm(r[kind_idx]) in _BAR_KINDS]
            nodes, bars = _parse_node_bar_rows(n_rows, b_rows, hdrs, hdrs, scale, z_default)
        else:
            nodes, bars = _parse_node_bar_rows(rows, [], hdrs, [], scale, z_default)
    return _finalize("csv", nodes, bars)


def _parse_xlsx(path: Path, scale: float, z_default: float) -> dict[str, Any]:
    try:
        import openpyxl
    except ImportError as exc:
        raise ImportError("openpyxl") from exc
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    try:
        sheets: list[tuple[str, list[Any], list[list[Any]]]] = []
        for name in wb.sheetnames:
            ws = wb[name]
            all_rows = [list(r) for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
            if all_rows:
                sheets.append((_norm(name), all_rows[0], all_rows[1:]))
    finally:
        wb.close()
    if not sheets:
        raise ValueError(f"El libro XLSX '{path.name}' no tiene hojas con datos.")
    n_sheet = next((s for s in sheets if s[0] in _NODE_SHEETS), None)
    b_sheet = next((s for s in sheets if s[0] in _BAR_SHEETS), None)
    if n_sheet is None:
        n_sheet = next((s for s in sheets if {"x", "y"} <= set(_map_headers(s[1], _NODE_ALIASES))), None)
    if b_sheet is None:
        b_sheet = next((s for s in sheets if {"start", "end"} <= set(_map_headers(s[1], _BAR_ALIASES)) and s is not n_sheet), None)
    if n_sheet is None:
        raise ValueError("No se encontró hoja de nudos (columnas X, Y) en el XLSX.")
    nodes, bars = _parse_node_bar_rows(
        n_sheet[2], b_sheet[2] if b_sheet else [], n_sheet[1], b_sheet[1] if b_sheet else [], scale, z_default
    )
    return _finalize("xlsx", nodes, bars)


def _map_dxf_point(dx: float, dy: float, dz: float, scale: float, offset: float, plane: DxfPlane) -> tuple[float, float, float]:
    sx, sy, sz = float(dx) * scale, float(dy) * scale, float(dz) * scale + offset
    if plane == "xz":
        return (sx, sz, sy)
    if plane == "yz":
        return (sz, sx, sy)
    return (sx, sy, sz)


def _dxf_segments(
    entity: Any, scale: float, z_default: float, plane: DxfPlane
) -> tuple[str, str, list[tuple[tuple[float, float, float], tuple[float, float, float]]]]:
    etype = str(entity.dxftype())
    layer = str(getattr(entity.dxf, "layer", "0"))
    if etype == "LINE":
        p1, p2 = entity.dxf.start, entity.dxf.end
        a = _map_dxf_point(p1[0], p1[1], p1[2] if len(p1) > 2 else 0.0, scale, z_default, plane)
        b = _map_dxf_point(p2[0], p2[1], p2[2] if len(p2) > 2 else 0.0, scale, z_default, plane)
        return etype, layer, [(a, b)]
    if etype == "LWPOLYLINE":
        elev = float(getattr(entity.dxf, "elevation", 0.0))
        pts = [_map_dxf_point(pt[0], pt[1], elev, scale, z_default, plane) for pt in entity.get_points("xy")]
        closed = bool(getattr(entity, "closed", False) or getattr(entity, "is_closed", False))
        segs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if closed and len(pts) >= 2 else [])
        return etype, layer, segs
    if etype == "POLYLINE":
        pts = [
            _map_dxf_point(v.dxf.location[0], v.dxf.location[1], v.dxf.location[2] if len(v.dxf.location) > 2 else 0.0, scale, z_default, plane)
            for v in entity.vertices
        ]
        segs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if getattr(entity, "is_closed", False) and len(pts) >= 2 else [])
        return etype, layer, segs
    return etype, layer, []


def _parse_dxf(path: Path, scale: float, z_default: float, layer_map: dict[str, str] | None, plane: DxfPlane = "xy") -> dict[str, Any]:
    try:
        import ezdxf
    except ImportError as exc:
        raise ImportError("ezdxf") from exc
    doc = ezdxf.readfile(str(path))
    pts: list[tuple[float, float, float]] = []
    bars: list[dict[str, Any]] = []
    seen_edges: set[tuple[int, int]] = set()
    ignored: dict[str, int] = {}
    unmapped: set[str] = set()
    dups_merged = zero_skipped = dup_bars_skipped = 0

    def get_node(p: tuple[float, float, float]) -> int:
        nonlocal dups_merged
        for idx, q in enumerate(pts):
            if math.dist(p, q) < GEO_TOL:
                dups_merged += 1
                return idx
        pts.append(p)
        return len(pts) - 1

    for ent in doc.modelspace():
        etype, layer, segs = _dxf_segments(ent, scale, z_default, plane)
        if etype not in ("LINE", "LWPOLYLINE", "POLYLINE"):
            ignored[etype] = ignored.get(etype, 0) + 1
            continue
        for pa, pb in segs:
            if math.dist(pa, pb) < GEO_TOL:
                zero_skipped += 1
                continue
            ia, ib = get_node(pa), get_node(pb)
            if ia == ib:
                zero_skipped += 1
                continue
            edge = (min(ia, ib), max(ia, ib))
            if edge in seen_edges:
                dup_bars_skipped += 1
                continue
            seen_edges.add(edge)
            section = layer_map.get(layer) if layer_map else None
            if section is None:
                unmapped.add(layer)
            bars.append({"id": None, "start": ia, "end": ib, "section": section, "material": None, "gamma": None, "layer": layer})

    nodes = [{"id": i, "x": num(x), "y": num(y), "z": num(zv)} for i, (x, y, zv) in enumerate(pts)]
    out = _finalize(
        "dxf", nodes, bars, duplicates_merged=dups_merged, zero_length_skipped=zero_skipped,
        duplicate_bars_skipped=dup_bars_skipped, ignored_entities=ignored, unmapped_layers=sorted(unmapped),
    )
    out["plane"] = plane
    return out


def _finalize(
    fmt: str,
    nodes: list[dict[str, Any]],
    bars: list[dict[str, Any]],
    duplicates_merged: int = 0,
    zero_length_skipped: int = 0,
    duplicate_bars_skipped: int = 0,
    ignored_entities: dict[str, int] | None = None,
    unmapped_layers: list[str] | None = None,
) -> dict[str, Any]:
    if nodes:
        xs, ys, zs = [n["x"] for n in nodes], [n["y"] for n in nodes], [n["z"] for n in nodes]
        bbox: dict[str, list[float]] | None = {"min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]}
    else:
        bbox = None
    return {
        "format": fmt,
        "nodes": nodes,
        "bars": bars,
        "bounding_box": bbox,
        "duplicates_merged": duplicates_merged,
        "zero_length_skipped": zero_length_skipped,
        "duplicate_bars_skipped": duplicate_bars_skipped,
        "ignored_entities": ignored_entities or {},
        "unmapped_layers": unmapped_layers or [],
    }


def parse_geometry_file(
    path: str | Path,
    bars_path: str | Path | None = None,
    fmt: ImportFormat = "auto",
    units: LengthUnit = "m",
    z: float = 0.0,
    layer_map: dict[str, str] | None = None,
    plane: DxfPlane = "xy",
) -> dict[str, Any]:
    """Lee un archivo CSV, XLSX o DXF y devuelve nudos, barras y resumen de depuración."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"No existe el archivo: {p}")
    bp = Path(bars_path) if bars_path else None
    if bp is not None and not bp.is_file():
        raise FileNotFoundError(f"No existe el archivo de barras: {bp}")
    chosen = p.suffix.lower().lstrip(".") if fmt == "auto" else fmt
    if chosen not in ("csv", "xlsx", "dxf"):
        raise ValueError(f"Formato no soportado '{chosen}'. Usa 'csv', 'xlsx' o 'dxf'.")
    if plane not in ("xy", "xz", "yz"):
        raise ValueError(f"Plano DXF inválido '{plane}'. Usa 'xy', 'xz' o 'yz'.")
    scale = _UNIT_SCALE[units]
    if chosen == "csv":
        return _parse_csv(p, bp, scale, float(z))
    if chosen == "xlsx":
        return _parse_xlsx(p, scale, float(z))
    return _parse_dxf(p, scale, float(z), layer_map, plane=plane)
