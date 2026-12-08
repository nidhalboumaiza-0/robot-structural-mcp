"""Fórmulas ACI 318-19 puras para vigas y columnas rectangulares de hormigón (N, mm, MPa)."""

from __future__ import annotations

import math
from typing import Any

ES = 200_000.0  # MPa
EPS_CU = 0.003
RHO_MIN_COLUMN, RHO_MAX_COLUMN = 0.01, 0.06
RHO_MAX_BEAM = 0.025


def beta1(fc: float) -> float:
    """Factor β1 del bloque equivalente de compresiones según f'c en MPa (ACI 318-19 §22.2.2.4.3)."""
    return max(0.65, min(0.85, 0.85 - 0.05 * (fc - 28) / 7))


def beam_steel(mu: float, b: float, d: float, fc: float, fy: float) -> float | None:
    """As (mm²) para el momento último mu (N·mm) en una sección b × d; None si el hormigón no alcanza."""
    if mu <= 0:
        return 0.0
    rn = mu / (0.9 * b * d * d)
    root = 1 - 2 * rn / (0.85 * fc)
    if root < 0:
        return None
    return 0.85 * fc / fy * (1 - math.sqrt(root)) * b * d


def shear_steel(vu: float, nu: float, b: float, h: float, d: float, fc: float, fyt: float) -> dict[str, Any]:
    """Av/s (mm²/mm) requerido y mínimo para vu (N), con axial nu (N, compresión +)."""
    ag = b * h
    vc = max(0.0, (0.17 * math.sqrt(fc) + min(nu / (6 * ag), 0.05 * fc)) * b * d)
    vs = max(0.0, vu / 0.75 - vc)
    minimum = max(0.062 * math.sqrt(fc), 0.35) * b / fyt if vu > 0.5 * 0.75 * vc else 0.0
    return {"vc": vc, "av_s": vs / (fyt * d), "av_s_min": minimum, "ok": vs <= 0.66 * math.sqrt(fc) * b * d}


def column_curve(width: float, depth: float, cover: float, rho: float, per_face: int, fc: float, fy: float) -> list[tuple[float, float]]:
    """Diagrama de interacción uniaxial [(φMn, φPn)] (N·mm, N) de tracción pura a compresión máxima.

    Barras repartidas en el perímetro: per_face barras en cada cara (4·(per_face−1) en total).
    """
    total_bars = 4 * (per_face - 1)
    ast = rho * width * depth
    bar = ast / total_bars
    layers = [(cover + k * (depth - 2 * cover) / (per_face - 1), bar * (per_face if k in (0, per_face - 1) else 2)) for k in range(per_face)]
    b1, eps_y = beta1(fc), fy / ES
    p0 = 0.85 * fc * (width * depth - ast) + fy * ast
    cap = 0.65 * 0.80 * p0  # §22.4.2.1, columnas con estribos
    dt = depth - cover
    points = [(0.0, -0.9 * fy * ast)]
    for k in range(1, 121):
        c = depth * (k / 40) ** 1.5  # más puntos cerca de la flexión pura
        a = min(b1 * c, depth)
        pn = 0.85 * fc * a * width
        mn = pn * (depth / 2 - a / 2)
        for y, area in layers:
            fs = max(-fy, min(fy, ES * EPS_CU * (c - y) / c))
            force = area * (fs - (0.85 * fc if y < a else 0.0))
            pn += force
            mn += force * (depth / 2 - y)
        eps_t = EPS_CU * (dt - c) / c
        phi = 0.65 + 0.25 * min(1.0, max(0.0, (eps_t - eps_y) / 0.003))
        points.append((max(0.0, phi * mn), min(phi * pn, cap)))
    points.append((0.0, cap))
    return points


def moment_capacity(curve: list[tuple[float, float]], pu: float) -> float | None:
    """φMn (N·mm) del diagrama para la carga axial pu (N); None si pu está fuera del diagrama."""
    best = None
    for (m1, p1), (m2, p2) in zip(curve, curve[1:]):
        if min(p1, p2) <= pu <= max(p1, p2):
            m = m1 if p1 == p2 else m1 + (m2 - m1) * (pu - p1) / (p2 - p1)
            best = m if best is None else max(best, m)
    return best


def column_utilization(demands: list[tuple[float, float, float]], b: float, h: float, cover: float, rho: float, per_face: int, fc: float, fy: float) -> tuple[float, int]:
    """Máxima utilización Muy/φMny + Muz/φMnz de las demandas (Pu, Muy, Muz) y el índice de la que manda.

    Muy flexiona alrededor del eje local y (canto h); Muz alrededor de z (canto b).
    """
    about_y = column_curve(b, h, cover, rho, per_face, fc, fy)
    about_z = column_curve(h, b, cover, rho, per_face, fc, fy)
    worst, index = 0.0, 0
    for i, (pu, muy, muz) in enumerate(demands):
        cap_y, cap_z = moment_capacity(about_y, pu), moment_capacity(about_z, pu)
        if cap_y is None or cap_z is None:
            return math.inf, i
        use = (abs(muy) / cap_y if muy else 0.0) + (abs(muz) / cap_z if muz else 0.0) if cap_y > 0 and cap_z > 0 else math.inf
        if use > worst:
            worst, index = use, i
    return worst, index


def required_rho(demands: list[tuple[float, float, float]], b: float, h: float, cover: float, per_face: int, fc: float, fy: float) -> float | None:
    """Menor ρ entre 1 % y 6 % que resiste todas las demandas (precisión 0.01 %); None si ni el 6 % alcanza."""
    if column_utilization(demands, b, h, cover, RHO_MAX_COLUMN, per_face, fc, fy)[0] > 1:
        return None
    if column_utilization(demands, b, h, cover, RHO_MIN_COLUMN, per_face, fc, fy)[0] <= 1:
        return RHO_MIN_COLUMN
    low, high = RHO_MIN_COLUMN, RHO_MAX_COLUMN
    while high - low > 1e-4:
        mid = (low + high) / 2
        low, high = (low, mid) if column_utilization(demands, b, h, cover, mid, per_face, fc, fy)[0] <= 1 else (mid, high)
    return high
