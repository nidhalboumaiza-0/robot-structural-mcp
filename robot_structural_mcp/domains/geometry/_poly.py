"""Utilidades geométricas 2D/3D para contornos de panel, huecos interiores y malla."""

from __future__ import annotations

import math
from typing import Any

from ...core.api import unverified
from ...core.formatting import enum_name, num
from ...core.geometry import GEO_TOL
from ...core.session import Session

_OPENING_HINT = "Crea o consulta huecos manualmente en Robot (Geometría > Huecos)."


def panel_contour_vertices(panel: Any, om: Any) -> list[tuple[float, float, float]]:
    """Vértices del contorno exterior de un objeto IRobotObjObject."""
    geo = unverified("IRobotObjObject.Main.GetGeometry", lambda: panel.Main.GetGeometry(), _OPENING_HINT)  # API: unverified
    ctype = unverified("IRobotGeoObjectType.I_GOT_CONTOUR", lambda: om.IRobotGeoObjectType.I_GOT_CONTOUR, _OPENING_HINT)  # API: unverified
    gtype = unverified("IRobotGeoObject.Type", lambda: geo.Type, _OPENING_HINT)  # API: unverified
    if geo is None or enum_name(gtype) != enum_name(ctype):
        return []
    contour = om.IRobotGeoContour(geo)
    segs = unverified("IRobotGeoContour.Segments", lambda: contour.Segments, _OPENING_HINT)  # API: unverified
    out = []
    for i in range(1, int(segs.Count) + 1):
        p1 = unverified("IRobotGeoSegment.P1", lambda idx=i: segs.Get(idx).P1, _OPENING_HINT)  # API: unverified
        out.append((float(p1.X), float(p1.Y), float(p1.Z)))
    return out


def plane_basis(verts: list[tuple[float, float, float]]) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Base ortonormal (origin, normal, u, v) de un polígono 3D por método de Newell."""
    nx = ny = nz = 0.0
    for (x1, y1, z1), (x2, y2, z2) in zip(verts, verts[1:] + verts[:1]):
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    nlen = math.hypot(nx, ny, nz)
    normal = (nx / nlen, ny / nlen, nz / nlen)
    ref = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    ux = normal[1] * ref[2] - normal[2] * ref[1]
    uy = normal[2] * ref[0] - normal[0] * ref[2]
    uz = normal[0] * ref[1] - normal[1] * ref[0]
    ulen = math.hypot(ux, uy, uz)
    u = (ux / ulen, uy / ulen, uz / ulen)
    v = (
        normal[1] * u[2] - normal[2] * u[1],
        normal[2] * u[0] - normal[0] * u[2],
        normal[0] * u[1] - normal[1] * u[0],
    )
    return verts[0], normal, u, v


def project_2d(
    pts: list[tuple[float, float, float]],
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    u: tuple[float, float, float],
    v: tuple[float, float, float],
) -> tuple[list[tuple[float, float]], float]:
    """Proyecta puntos 3D al plano (u, v) y devuelve (pts_2d, max_off_plane_m)."""
    out, max_off = [], 0.0
    for px, py, pz in pts:
        dx, dy, dz = px - origin[0], py - origin[1], pz - origin[2]
        max_off = max(max_off, abs(dx * normal[0] + dy * normal[1] + dz * normal[2]))
        out.append((dx * u[0] + dy * u[1] + dz * u[2], dx * v[0] + dy * v[1] + dz * v[2]))
    return out, max_off


def point_in_poly(pt: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    """Ray-casting estándar para punto interior estricto en polígono 2D."""
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y):
            x_int = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_int:
                inside = not inside
    return inside


def _orient(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(a1: tuple[float, float], a2: tuple[float, float], b1: tuple[float, float], b2: tuple[float, float]) -> bool:
    """Comprueba si dos segmentos 2D se cruzan o tocan dentro de tolerancia."""
    o1, o2 = _orient(a1, a2, b1), _orient(a1, a2, b2)
    o3, o4 = _orient(b1, b2, a1), _orient(b1, b2, a2)
    if (o1 * o2 < 0) and (o3 * o4 < 0):
        return True
    for p, q1, q2 in ((b1, a1, a2), (b2, a1, a2), (a1, b1, b2), (a2, b1, b2)):
        if min(q1[0], q2[0]) - GEO_TOL <= p[0] <= max(q1[0], q2[0]) + GEO_TOL and min(q1[1], q2[1]) - GEO_TOL <= p[1] <= max(q1[1], q2[1]) + GEO_TOL:
            seg_len = math.hypot(q2[0] - q1[0], q2[1] - q1[1])
            if seg_len > 1e-9 and abs(_orient(q1, q2, p)) / seg_len < GEO_TOL:
                return True
    return False


def poly_inside_poly(inner: list[tuple[float, float]], outer: list[tuple[float, float]]) -> bool:
    """True si todos los vértices de inner son interiores a outer y ningún borde se cruza."""
    if not all(point_in_poly(p, outer) for p in inner):
        return False
    e_in = list(zip(inner, inner[1:] + inner[:1]))
    e_out = list(zip(outer, outer[1:] + outer[:1]))
    return not any(segments_intersect(a1, a2, b1, b2) for a1, a2 in e_in for b1, b2 in e_out)


def point_on_segment(pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float], tol: float = GEO_TOL) -> bool:
    """True si pt está sobre el segmento 2D ab dentro de la tolerancia tol."""
    seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
    if seg_len <= 1e-12:
        return math.hypot(pt[0] - a[0], pt[1] - a[1]) <= tol
    proj = ((pt[0] - a[0]) * (b[0] - a[0]) + (pt[1] - a[1]) * (b[1] - a[1])) / seg_len
    if proj < -tol or proj > seg_len + tol:
        return False
    return abs(_orient(a, b, pt)) / seg_len <= tol


def poly_contains_point(pt: tuple[float, float], poly: list[tuple[float, float]], tol: float = GEO_TOL) -> bool:
    """True si pt es interior o está sobre el contorno de poly dentro de tol."""
    if any(point_on_segment(pt, a, b, tol) for a, b in zip(poly, poly[1:] + poly[:1])):
        return True
    return point_in_poly(pt, poly)


def poly_contained_in_poly(inner: list[tuple[float, float]], outer: list[tuple[float, float]], tol: float = GEO_TOL) -> bool:
    """True si el polígono inner está contenido en outer (se admiten bordes coincidentes)."""
    if not all(poly_contains_point(p, outer, tol) for p in inner):
        return False
    # Comprueba puntos medios de cada arista de inner para descartar cuerdas que salgan por zonas cóncavas.
    for a, b in zip(inner, inner[1:] + inner[:1]):
        if not poly_contains_point(((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0), outer, tol):
            return False
    return True


def polys_overlap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """True si dos polígonos 2D se cruzan o alguno contiene vértices del otro."""
    e_a = list(zip(a, a[1:] + a[:1]))
    e_b = list(zip(b, b[1:] + b[:1]))
    if any(segments_intersect(a1, a2, b1, b2) for a1, a2 in e_a for b1, b2 in e_b):
        return True
    return any(point_in_poly(p, b) for p in a) or any(point_in_poly(p, a) for p in b)


def panel_openings_map(s: Session) -> dict[int, list[dict[str, Any]]]:
    """Asocia cada panel mallado a los contornos no mallados contenidos en su plano/contorno."""
    om = s.om
    all_objs = s.structure.Objects.GetMany(s.select(om.IRobotObjectType.I_OT_PANEL, None))
    meshed_panels: list[tuple[int, list[tuple[float, float, float]]]] = []
    unmeshed_holes: list[tuple[int, list[tuple[float, float, float]]]] = []
    for i in range(1, all_objs.Count + 1):
        obj = om.IRobotObjObject(all_objs.Get(i))
        verts = panel_contour_vertices(obj, om)
        if len(verts) < 3:
            continue
        is_meshed = int(unverified("IRobotObjObject.Main.Attribs.Meshed", lambda o=obj: o.Main.Attribs.Meshed, _OPENING_HINT))  # API: unverified
        if is_meshed:
            meshed_panels.append((int(obj.Number), verts))
        else:
            unmeshed_holes.append((int(obj.Number), verts))
    out: dict[int, list[dict[str, Any]]] = {num_p: [] for num_p, _ in meshed_panels}
    for p_num, p_verts in meshed_panels:
        origin, normal, u, v = plane_basis(p_verts)
        outer_2d, _ = project_2d(p_verts, origin, normal, u, v)
        for h_num, h_verts in unmeshed_holes:
            h_2d, off = project_2d(h_verts, origin, normal, u, v)
            if off <= 1e-3 and poly_inside_poly(h_2d, outer_2d):
                out[p_num].append({"number": h_num, "vertices": [[num(c) for c in pt] for pt in h_verts]})
    return out
