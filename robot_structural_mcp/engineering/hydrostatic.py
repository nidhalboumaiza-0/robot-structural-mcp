"""Cálculos hidrostáticos puros sobre paneles 3D: recorte bajo superficie libre e integración exacta."""

from __future__ import annotations

import math
from typing import Any

from ..core.formatting import num

Point3 = tuple[float, float, float]

# Puntos y pesos de cuadratura simétrica de Gauss de grado 2 sobre triángulo de referencia (exacta hasta grado 2).
_TRI_GAUSS_PTS = ((1.0 / 6.0, 1.0 / 6.0), (2.0 / 3.0, 1.0 / 6.0), (1.0 / 6.0, 2.0 / 3.0))


def clip_submerged_polygon(verts: list[Point3], fluid_level_z: float) -> list[Point3]:
    """Recorta un polígono 3D plano mediante el semiespacio z <= fluid_level_z (Sutherland-Hodgman)."""
    if len(verts) < 3:
        return []
    out: list[Point3] = []
    n = len(verts)
    for i in range(n):
        a = verts[i]
        b = verts[(i + 1) % n]
        in_a = a[2] <= fluid_level_z + 1e-9
        in_b = b[2] <= fluid_level_z + 1e-9
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (fluid_level_z - a[2]) / (b[2] - a[2])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), fluid_level_z))
        elif not in_a and in_b:
            t = (fluid_level_z - a[2]) / (b[2] - a[2])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), fluid_level_z))
            out.append(b)
    # Elimina vértices consecutivos duplicados tras el recorte en cota exacta.
    cleaned: list[Point3] = []
    for p in out:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1], p[2] - cleaned[-1][2]) > 1e-7:
            cleaned.append(p)
    if len(cleaned) >= 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1], cleaned[0][2] - cleaned[-1][2]) <= 1e-7:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def _tri_area(a: Point3, b: Point3, c: Point3) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return 0.5 * math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)


def hydrostatic_resultant(verts: list[Point3], fluid_level_z: float, gamma_kn_m3: float) -> dict[str, Any]:
    """Calcula la resultante exacta (kN, kN/m) y centro de presiones sobre la parte sumergida del panel."""
    clipped = clip_submerged_polygon(verts, fluid_level_z)
    if not clipped:
        return {"submerged": False, "partial": False, "force_kn": 0.0, "area_m2": 0.0}
    z_min = min(v[2] for v in verts)
    z_max = max(v[2] for v in verts)
    partial = z_max > fluid_level_z + 1e-6 and z_min < fluid_level_z - 1e-6
    total_f = total_fx = total_fy = total_fz = total_area = 0.0
    anchor = clipped[0]
    for i in range(1, len(clipped) - 1):
        a, b, c = anchor, clipped[i], clipped[i + 1]
        area = _tri_area(a, b, c)
        if area <= 1e-12:
            continue
        total_area += area
        for l1, l2 in _TRI_GAUSS_PTS:
            l0 = 1.0 - l1 - l2
            x = l0 * a[0] + l1 * b[0] + l2 * c[0]
            y = l0 * a[1] + l1 * b[1] + l2 * c[1]
            z = l0 * a[2] + l1 * b[2] + l2 * c[2]
            p = gamma_kn_m3 * max(0.0, fluid_level_z - z)
            df = (area / 3.0) * p
            total_f += df
            total_fx += df * x
            total_fy += df * y
            total_fz += df * z
    # Anchura horizontal característica en XY del polígono sumergido para estimar fuerza por metro.
    xs_ys = [(v[0], v[1]) for v in clipped]
    width_xy = max(math.hypot(p[0] - q[0], p[1] - q[1]) for idx, p in enumerate(xs_ys) for q in xs_ys[idx + 1 :])
    cx, cy, cz = (total_fx / total_f, total_fy / total_f, total_fz / total_f) if total_f > 1e-12 else (0.0, 0.0, z_min)
    return {
        "submerged": True,
        "partial": partial,
        "area_m2": num(total_area, 4),
        "force_kn": num(total_f, 4),
        "force_per_m_kn": num(total_f / width_xy, 4) if width_xy > 1e-6 else None,
        "center": [num(cx, 4), num(cy, 4), num(cz, 4)],
        "height_above_base_m": num(cz - z_min, 4),
        "clipped_vertices": [[num(c, 4) for c in v] for v in clipped],
    }
