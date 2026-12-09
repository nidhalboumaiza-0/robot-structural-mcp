"""Cálculo analítico puro de tensiones en barras, verificación geométrica en panel e integración de cortes (sin COM)."""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..core.formatting import num
from ..core.geometry import GEO_TOL
from ..domains.geometry._poly import plane_basis, point_in_poly, project_2d


def bending_stress_mpa(moment_knm: float, inertia_cm4: float, dist_cm: float) -> float:
    """Tensión normal por flexión pura sigma = M*z/I en MPa (M en kN·m, I en cm^4, z en cm)."""
    if inertia_cm4 <= 0 or dist_cm < 0:
        raise ValueError("Inercia positiva y distancia no negativa requeridas.")
    moment_nm = moment_knm * 1e3
    inertia_m4 = inertia_cm4 * 1e-8
    dist_m = dist_cm * 1e-2
    return (moment_nm * dist_m / inertia_m4) / 1e6


def bar_analytic_stresses(
    fx_kn: float,
    fy_kn: float,
    fz_kn: float,
    mx_knm: float,
    my_knm: float,
    mz_knm: float,
    *,
    area_cm2: float,
    iy_cm4: float,
    iz_cm4: float,
    cz_pos_cm: float,
    cz_neg_cm: float,
    cy_pos_cm: float,
    cy_neg_cm: float,
    avy_cm2: float | None = None,
    avz_cm2: float | None = None,
    wt_cm3: float | None = None,
) -> dict[str, float | None]:
    """Calcula tensiones normales (N, My, Mz, fibra extrema Smax/Smin) y cortantes en una sección de barra.

    Convención Robot para esfuerzos: FX > 0 = compresión; por ello sigma_N = -FX/A (tracción positiva).
    My actúa alrededor del eje local y (fibras ±z); Mz alrededor del eje local z (fibras ±y).
    """
    a_m2 = area_cm2 * 1e-4
    sigma_n = (-fx_kn * 1e3 / a_m2) / 1e6 if a_m2 > 0 else 0.0
    sigma_my_p = bending_stress_mpa(my_knm, iy_cm4, cz_pos_cm) if iy_cm4 > 0 and cz_pos_cm > 0 else 0.0
    sigma_my_m = bending_stress_mpa(my_knm, iy_cm4, cz_neg_cm) if iy_cm4 > 0 and cz_neg_cm > 0 else 0.0
    sigma_mz_p = bending_stress_mpa(mz_knm, iz_cm4, cy_pos_cm) if iz_cm4 > 0 and cy_pos_cm > 0 else 0.0
    sigma_mz_m = bending_stress_mpa(mz_knm, iz_cm4, cy_neg_cm) if iz_cm4 > 0 and cy_neg_cm > 0 else 0.0

    # Combinación extrema sobre los 4 vértices/fibras extremas de la envolvente elástica biaxial
    my_vals = (sigma_my_p, -sigma_my_m)
    mz_vals = (sigma_mz_p, -sigma_mz_m)
    combos = [sigma_n + sy + sz for sy in my_vals for sz in mz_vals]
    ay_m2 = (avy_cm2 if avy_cm2 and avy_cm2 > 0 else area_cm2) * 1e-4
    az_m2 = (avz_cm2 if avz_cm2 and avz_cm2 > 0 else area_cm2) * 1e-4
    tau_y = (abs(fy_kn) * 1e3 / ay_m2) / 1e6 if ay_m2 > 0 else 0.0
    tau_z = (abs(fz_kn) * 1e3 / az_m2) / 1e6 if az_m2 > 0 else 0.0
    tau_t = (abs(mx_knm) * 1e3 / (wt_cm3 * 1e-6)) / 1e6 if wt_cm3 and wt_cm3 > 0 else None

    return {
        "sigma_axial_mpa": num(sigma_n, 3),
        "sigma_my_max_mpa": num(max(sigma_my_p, -sigma_my_m), 3),
        "sigma_my_min_mpa": num(min(-sigma_my_p, sigma_my_m), 3),
        "sigma_mz_max_mpa": num(max(sigma_mz_p, -sigma_mz_m), 3),
        "sigma_mz_min_mpa": num(min(-sigma_mz_p, sigma_mz_m), 3),
        "sigma_max_mpa": num(max(combos), 3),
        "sigma_min_mpa": num(min(combos), 3),
        "tau_y_mpa": num(tau_y, 3),
        "tau_z_mpa": num(tau_z, 3),
        "tau_torsion_mpa": num(tau_t, 3) if tau_t is not None else None,
    }


def _dist_pt_seg_2d(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-18:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def point_on_polygon_3d(
    point: tuple[float, float, float],
    vertices: Sequence[tuple[float, float, float]],
    tol: float = GEO_TOL,
) -> tuple[bool, float]:
    """Comprueba si `point` está en el plano del polígono e interior o en su contorno dentro de `tol`."""
    if len(vertices) < 3:
        return False, float("inf")
    origin, normal, u, v = plane_basis(list(vertices))
    poly_2d, _ = project_2d(list(vertices), origin, normal, u, v)
    pts_2d, off_plane = project_2d([point], origin, normal, u, v)
    if off_plane > tol:
        return False, off_plane
    p2 = pts_2d[0]
    if point_in_poly(p2, poly_2d):
        return True, off_plane
    edge_dist = min(_dist_pt_seg_2d(p2, a, b) for a, b in zip(poly_2d, poly_2d[1:] + poly_2d[:1]))
    return edge_dist <= tol, max(off_plane, edge_dist)


def sample_segment_3d(
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    n_points: int,
) -> tuple[list[tuple[float, float, float]], list[float], float]:
    """Discretiza el segmento [p1, p2] en `n_points` puntos equiespaciados: devuelve (puntos, s_m, longitud_m)."""
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if n_points < 2:
        raise ValueError("n_points debe ser >= 2.")
    pts: list[tuple[float, float, float]] = []
    s_vals: list[float] = []
    for k in range(n_points):
        t = k / (n_points - 1)
        pts.append((p1[0] + t * dx, p1[1] + t * dy, p1[2] + t * dz))
        s_vals.append(t * length)
    return pts, s_vals, length


def idw_interpolate(
    target: tuple[float, float, float],
    samples: Sequence[tuple[tuple[float, float, float], dict[str, float]]],
    *,
    k_nearest: int = 6,
) -> dict[str, float]:
    """Interpolación IDW (1/d^2) sobre las muestras EF más cercanas, exacta en coincidencia nodal."""
    if not samples:
        raise ValueError("No hay muestras EF disponibles para interpolar.")
    ranked: list[tuple[float, dict[str, float]]] = []
    for xyz, vals in samples:
        d = math.sqrt((xyz[0] - target[0]) ** 2 + (xyz[1] - target[1]) ** 2 + (xyz[2] - target[2]) ** 2)
        if d <= 1e-6:
            return dict(vals)
        ranked.append((d, vals))
    ranked.sort(key=lambda pair: pair[0])
    chosen = ranked[:k_nearest]
    weights = [1.0 / (d * d) for d, _ in chosen]
    w_sum = sum(weights)
    keys = list(chosen[0][1].keys())
    return {
        key: sum(w * vals[key] for w, (_, vals) in zip(weights, chosen) if key in vals) / w_sum
        for key in keys
    }


def _trapezoid(s_vals: Sequence[float], y_vals: Sequence[float]) -> float:
    return sum(0.5 * (y_vals[i] + y_vals[i + 1]) * (s_vals[i + 1] - s_vals[i]) for i in range(len(s_vals) - 1))


def integrate_panel_cut(
    s_vals: Sequence[float],
    field_samples: Sequence[dict[str, float]],
    cut_vec_local: tuple[float, float],
) -> dict[str, float]:
    """Integra esfuerzos FE (Nxx, Nyy, Nxy, Qxx, Qyy, Mxx, Myy, Mxy) a lo largo de una línea de corte.

    `cut_vec_local` = vector tangente unitario del corte en ejes locales (x, y) del panel.
    Transforma al sistema del corte (n perpendicular al corte, t tangente) e integra por trapecios:
    - normal_n_kn = ∫ n_perp ds
    - shear_in_plane_kn = ∫ n_nt ds
    - shear_out_plane_kn = ∫ q_n ds
    - moment_out_plane_knm = ∫ m_perp ds (flexión de losa transversal al corte)
    - moment_torsion_knm = ∫ m_nt ds
    - moment_in_plane_knm = ∫ (s - L/2) * n_perp ds (flexión en el plano de muro respecto al centro)
    """
    tx, ty = cut_vec_local
    tlen = math.hypot(tx, ty)
    if tlen <= 1e-12:
        raise ValueError("La dirección del corte en el plano del panel es nula.")
    tx, ty = tx / tlen, ty / tlen
    # Normal unitaria en el plano del panel: rotación +90° de la tangente -> n = (-ty, tx)
    nx, ny = -ty, tx
    length = float(s_vals[-1] - s_vals[0])
    s_mid = 0.5 * (s_vals[0] + s_vals[-1])

    n_perp: list[float] = []
    v_in: list[float] = []
    v_out: list[float] = []
    m_perp: list[float] = []
    m_tor: list[float] = []
    m_in: list[float] = []

    for s, f in zip(s_vals, field_samples):
        nxx, nyy, nxy = f.get("NXX", 0.0), f.get("NYY", 0.0), f.get("NXY", 0.0)
        qxx, qyy = f.get("QXX", 0.0), f.get("QYY", 0.0)
        mxx, myy, mxy = f.get("MXX", 0.0), f.get("MYY", 0.0), f.get("MXY", 0.0)
        np_val = nxx * nx * nx + nyy * ny * ny + 2.0 * nxy * nx * ny
        vin_val = (nyy - nxx) * nx * ny + nxy * (nx * nx - ny * ny)
        vout_val = qxx * nx + qyy * ny
        mp_val = mxx * nx * nx + myy * ny * ny + 2.0 * mxy * nx * ny
        mt_val = (myy - mxx) * nx * ny + mxy * (nx * nx - ny * ny)

        n_perp.append(np_val)
        v_in.append(vin_val)
        v_out.append(vout_val)
        m_perp.append(mp_val)
        m_tor.append(mt_val)
        m_in.append((s - s_mid) * np_val)

    return {
        "cut_length_m": num(length, 4),
        "normal_n_kn": num(_trapezoid(s_vals, n_perp), 3),
        "shear_in_plane_kn": num(_trapezoid(s_vals, v_in), 3),
        "shear_out_plane_kn": num(_trapezoid(s_vals, v_out), 3),
        "moment_out_plane_knm": num(_trapezoid(s_vals, m_perp), 3),
        "moment_torsion_knm": num(_trapezoid(s_vals, m_tor), 3),
        "moment_in_plane_knm": num(_trapezoid(s_vals, m_in), 3),
    }
