"""Cálculos geométricos puros de áreas tributarias y detección de barras de apoyo para revestimientos."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.formatting import num
from ..geometry._poly import plane_basis, poly_contains_point, project_2d

BarGeom = tuple[int, tuple[float, float, float], tuple[float, float, float]]


def cladding_basis(
    verts: list[tuple[float, float, float]],
) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Base canónica (origin, normal, lx, ly) de un revestimiento según ejes locales por defecto."""
    origin, normal, _, _ = plane_basis(verts)
    ref = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    dot = ref[0] * normal[0] + ref[1] * normal[1] + ref[2] * normal[2]
    lx_raw = (ref[0] - dot * normal[0], ref[1] - dot * normal[1], ref[2] - dot * normal[2])
    lx_len = math.hypot(*lx_raw)
    lx = (lx_raw[0] / lx_len, lx_raw[1] / lx_len, lx_raw[2] / lx_len)
    ly = (
        normal[1] * lx[2] - normal[2] * lx[1],
        normal[2] * lx[0] - normal[0] * lx[2],
        normal[0] * lx[1] - normal[1] * lx[0],
    )
    return origin, normal, lx, ly


def contour_area_m2(verts: list[tuple[float, float, float]]) -> float:
    """Área de un polígono 3D planar en m² mediante fórmula de Gauss (shoelace)."""
    if len(verts) < 3:
        return 0.0
    origin, normal, lx, ly = cladding_basis(verts)
    pts_2d, _ = project_2d(verts, origin, normal, lx, ly)
    return 0.5 * abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts_2d, pts_2d[1:] + pts_2d[:1])))


def _seg_dist(pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    len2 = vx * vx + vy * vy
    if len2 <= 1e-18:
        return math.hypot(pt[0] - a[0], pt[1] - a[1])
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * vx + (pt[1] - a[1]) * vy) / len2))
    return math.hypot(pt[0] - (a[0] + t * vx), pt[1] - (a[1] + t * vy))


def _segment_overlap_in_poly(
    a: tuple[float, float], b: tuple[float, float], poly: list[tuple[float, float]], tol: float = 0.02
) -> float:
    """Longitud aproximada del segmento ab dentro o sobre el contorno de poly."""
    seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
    if seg_len <= 1e-6:
        return 0.0
    steps = max(20, min(100, int(seg_len / 0.1) + 1))
    inside_count = 0
    for k in range(steps):
        t = (k + 0.5) / steps
        pt = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        if poly_contains_point(pt, poly, tol):
            inside_count += 1
    return seg_len * (inside_count / steps)


def detect_supporting_bars(verts: list[tuple[float, float, float]], bars_3d: list[BarGeom]) -> list[int]:
    """Barras coplanares que descansan en el interior o sobre los bordes del revestimiento."""
    if len(verts) < 3 or not bars_3d:
        return []
    origin, normal, lx, ly = cladding_basis(verts)
    poly_2d, _ = project_2d(verts, origin, normal, lx, ly)
    hits: list[int] = []
    for bar_num, p1, p2 in bars_3d:
        pts_2d, max_off = project_2d([p1, p2], origin, normal, lx, ly)
        if max_off > 0.02:
            continue
        if _segment_overlap_in_poly(pts_2d[0], pts_2d[1], poly_2d, tol=0.02) >= 0.05:
            hits.append(bar_num)
    return hits


def _one_way_widths(
    poly_2d: list[tuple[float, float]],
    segments: list[tuple[int, tuple[float, float], tuple[float, float], float]],
    axis: int,
    direction: str,
) -> list[dict[str, Any]]:
    """Anchos tributarios exactos 1D para barras paralelas (axis=0 reparte en X sobre vigas // Y)."""
    ortho = 1 - axis
    carrying: list[tuple[int, float, float]] = []
    for bar_num, p1, p2, ov_len in segments:
        dx = abs(p2[axis] - p1[axis])
        dy = abs(p2[ortho] - p1[ortho])
        if dy > 1e-6 and dx <= 0.15 * dy:
            carrying.append((bar_num, 0.5 * (p1[axis] + p2[axis]), ov_len))
    if not carrying:
        raise ToolError(f"El reparto '{direction}' no encontró barras de apoyo perpendiculares al sentido de carga.")
    carrying.sort(key=lambda item: item[1])
    lines: list[tuple[float, list[tuple[int, float]]]] = []
    for bar_num, coord, ov_len in carrying:
        if lines and abs(coord - lines[-1][0]) <= 0.05:
            prev_c, prev_bars = lines[-1]
            prev_bars.append((bar_num, ov_len))
            lines[-1] = ((prev_c * (len(prev_bars) - 1) + coord) / len(prev_bars), prev_bars)
        else:
            lines.append((coord, [(bar_num, ov_len)]))
    if len(lines) < 2:
        raise ToolError(f"El reparto '{direction}' requiere al menos 2 líneas de apoyo paralelas; solo se halló 1.")
    coords = [c for c, _ in lines]
    min_c, max_c = min(pt[axis] for pt in poly_2d), max(pt[axis] for pt in poly_2d)
    line_widths = [
        (max(0.0, pos - min_c) if idx == 0 else 0.5 * (pos - coords[idx - 1]))
        + (max(0.0, max_c - pos) if idx == len(coords) - 1 else 0.5 * (coords[idx + 1] - pos))
        for idx, pos in enumerate(coords)
    ]
    out: list[dict[str, Any]] = []
    span_depth = max(pt[ortho] for pt in poly_2d) - min(pt[ortho] for pt in poly_2d)
    for w_line, (_, group) in zip(line_widths, lines):
        total_ov = sum(ov for _, ov in group)
        scale = min(1.0, span_depth / total_ov) if total_ov > span_depth + 0.1 else 1.0
        for bar_num, ov_len in group:
            out.append({"bar": bar_num, "width_m": num(w_line * scale, 4), "overlap_m": num(ov_len, 4)})
    return out


def compute_tributary_widths(
    verts: list[tuple[float, float, float]], direction: str, bars_3d: list[BarGeom]
) -> list[dict[str, Any]]:
    """Calcula anchos tributarios equivalentes sobre las barras de apoyo del revestimiento."""
    if len(verts) < 3:
        raise ToolError("El revestimiento no tiene un contorno poligonal válido.")
    origin, normal, lx, ly = cladding_basis(verts)
    poly_2d, _ = project_2d(verts, origin, normal, lx, ly)
    area = 0.5 * abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(poly_2d, poly_2d[1:] + poly_2d[:1])))
    segments: list[tuple[int, tuple[float, float], tuple[float, float], float]] = []
    for bar_num, p1, p2 in bars_3d:
        pts_2d, max_off = project_2d([p1, p2], origin, normal, lx, ly)
        if max_off > 0.02:
            continue
        ov = _segment_overlap_in_poly(pts_2d[0], pts_2d[1], poly_2d, tol=0.02)
        if ov >= 0.05:
            segments.append((bar_num, pts_2d[0], pts_2d[1], ov))
    if not segments:
        raise ToolError("No se encontraron barras de apoyo coplanares bajo el revestimiento para calcular anchos tributarios.")
    if direction == "one_way_x":
        return _one_way_widths(poly_2d, segments, axis=0, direction=direction)
    if direction == "one_way_y":
        return _one_way_widths(poly_2d, segments, axis=1, direction=direction)
    xs, ys = [p[0] for p in poly_2d], [p[1] for p in poly_2d]
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    nx = ny = 64
    dx, dy = (xmax - xmin) / nx, (ymax - ymin) / ny
    counts = [0] * len(segments)
    total_pts = 0
    for ix in range(nx):
        px = xmin + (ix + 0.5) * dx
        for iy in range(ny):
            pt = (px, ymin + (iy + 0.5) * dy)
            if poly_contains_point(pt, poly_2d, tol=1e-6):
                total_pts += 1
                best = min(range(len(segments)), key=lambda idx: _seg_dist(pt, segments[idx][1], segments[idx][2]))
                counts[best] += 1
    if total_pts == 0 or area <= 0:
        raise ToolError("No se pudo triangular el área del revestimiento para el reparto bidireccional.")
    return [
        {"bar": bar_num, "width_m": num((area * (cnt / total_pts)) / ov_len, 4), "overlap_m": num(ov_len, 4)}
        for (bar_num, _, _, ov_len), cnt in zip(segments, counts)
        if cnt > 0
    ]
