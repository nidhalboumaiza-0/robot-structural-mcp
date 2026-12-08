"""Presiones de viento (EN 1991-1-4) y cargas de nieve (EN 1991-1-3) sin COM ni MCP."""

from __future__ import annotations

import math
from typing import Any

from ..core.formatting import num

# EN 1991-1-4 Tabla 4.1: parámetros de rugosidad del terreno (z_0 en m, z_min en m).
TERRAIN_CATEGORIES: dict[str, tuple[float, float]] = {
    "0": (0.003, 1.0),
    "I": (0.01, 1.0),
    "II": (0.05, 2.0),
    "III": (0.30, 5.0),
    "IV": (1.00, 10.0),
}

# EN 1991-1-4 Tabla 7.1: c_pe,10 para muros verticales según relación h/d.
_WALL_CPE10_ROWS: list[tuple[float, dict[str, float]]] = [
    (0.25, {"A": -1.2, "B": -0.8, "C": -0.5, "D": 0.7, "E": -0.3}),
    (1.0, {"A": -1.2, "B": -0.8, "C": -0.5, "D": 0.8, "E": -0.5}),
    (5.0, {"A": -1.2, "B": -0.8, "C": -0.5, "D": 0.8, "E": -0.7}),
]

# EN 1991-1-4 Tablas 7.4a (theta=0°) y 7.4b (theta=90°) simplificadas en parejas (c_pe_neg, c_pe_pos).
_ROOF_0_ROWS: list[tuple[float, dict[str, tuple[float, float]]]] = [
    (5.0, {"F": (-1.7, 0.0), "G": (-1.2, 0.0), "H": (-0.6, 0.0), "I": (-0.6, 0.2), "J": (-0.6, 0.2)}),
    (15.0, {"F": (-0.9, 0.2), "G": (-0.8, 0.2), "H": (-0.3, 0.2), "I": (-0.4, 0.0), "J": (-1.0, 0.0)}),
    (30.0, {"F": (-0.5, 0.7), "G": (-0.5, 0.7), "H": (-0.2, 0.4), "I": (-0.4, 0.0), "J": (-0.5, 0.0)}),
    (45.0, {"F": (0.0, 0.7), "G": (0.0, 0.7), "H": (0.0, 0.6), "I": (-0.2, 0.0), "J": (-0.3, 0.0)}),
    (60.0, {"F": (0.7, 0.7), "G": (0.7, 0.7), "H": (0.7, 0.7), "I": (-0.2, 0.0), "J": (-0.3, 0.0)}),
    (75.0, {"F": (0.8, 0.8), "G": (0.8, 0.8), "H": (0.8, 0.8), "I": (-0.2, 0.0), "J": (-0.3, 0.0)}),
]

_ROOF_90_ROWS: list[tuple[float, dict[str, float]]] = [
    (5.0, {"F": -1.6, "G": -1.3, "H": -0.7, "I": -0.6}),
    (15.0, {"F": -1.3, "G": -1.3, "H": -0.6, "I": -0.5}),
    (30.0, {"F": -1.1, "G": -1.4, "H": -0.8, "I": -0.5}),
    (45.0, {"F": -1.1, "G": -1.4, "H": -0.9, "I": -0.5}),
    (60.0, {"F": -1.1, "G": -1.2, "H": -0.8, "I": -0.5}),
    (75.0, {"F": -1.1, "G": -1.2, "H": -0.8, "I": -0.5}),
]


def _interp_rows(x: float, rows: list[tuple[float, dict[str, Any]]]) -> dict[str, Any]:
    if x <= rows[0][0]:
        return dict(rows[0][1])
    if x >= rows[-1][0]:
        return dict(rows[-1][1])
    for (x0, r0), (x1, r1) in zip(rows, rows[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            out: dict[str, Any] = {}
            for k in r0:
                v0, v1 = r0[k], r1[k]
                if isinstance(v0, tuple):
                    out[k] = (v0[0] + t * (v1[0] - v0[0]), v0[1] + t * (v1[1] - v0[1]))
                else:
                    out[k] = v0 + t * (v1 - v0)
            return out
    return dict(rows[-1][1])


def en1991_wind_qp(
    v_b0_m_s: float,
    terrain: str,
    z_m: float,
    *,
    c_dir: float = 1.0,
    c_season: float = 1.0,
    c_o: float = 1.0,
    air_density_kg_m3: float = 1.25,
) -> dict[str, float]:
    """Presión dinámica de pico qp(z) en kN/m² según EN 1991-1-4 §4.2–4.5."""
    if v_b0_m_s <= 0:
        raise ValueError("La velocidad básica v_b0 debe ser positiva.")
    if terrain not in TERRAIN_CATEGORIES:
        raise ValueError(f"Categoría de terreno '{terrain}' no válida; usa 0, I, II, III o IV.")
    if z_m <= 0:
        raise ValueError("La altura de referencia z debe ser > 0.")
    z_0, z_min = TERRAIN_CATEGORIES[terrain]
    z_eff = max(min(z_m, 200.0), z_min)
    k_r = 0.19 * (z_0 / 0.05) ** 0.07
    log_term = math.log(z_eff / z_0)
    c_r = k_r * log_term
    v_b = c_dir * c_season * v_b0_m_s
    v_m = c_r * c_o * v_b
    i_v = 1.0 / (c_o * log_term)
    q_b = 0.5 * air_density_kg_m3 * v_b * v_b * 1e-3
    q_p = (1.0 + 7.0 * i_v) * 0.5 * air_density_kg_m3 * v_m * v_m * 1e-3
    return {
        "v_b_m_s": num(v_b, 3),
        "k_r": num(k_r, 4),
        "c_r": num(c_r, 4),
        "v_m_m_s": num(v_m, 3),
        "I_v": num(i_v, 4),
        "q_b_kn_m2": num(q_b, 4),
        "c_e": num(q_p / q_b, 4),
        "q_p_kn_m2": num(q_p, 4),
    }


def wall_cpe_zones(h_m: float, d_m: float) -> dict[str, float]:
    """Coeficientes c_pe,10 en muros verticales (zonas A–E) según EN 1991-1-4 Tabla 7.1."""
    if h_m <= 0 or d_m <= 0:
        raise ValueError("h y d deben ser positivos.")
    return {k: num(v, 3) for k, v in _interp_rows(h_m / d_m, _WALL_CPE10_ROWS).items()}


def duopitch_roof_cpe(pitch_deg: float, theta_deg: int = 0) -> dict[str, float]:
    """Coeficientes c_pe,10 críticos (10 m²) en cubierta a dos aguas (F–J) para θ=0° o θ=90°."""
    alpha = abs(pitch_deg)
    if theta_deg == 0:
        raw = _interp_rows(alpha, _ROOF_0_ROWS)
        out: dict[str, float] = {}
        for zone, (c_neg, c_pos) in raw.items():
            out[f"{zone}_suction"] = num(c_neg, 3)
            out[f"{zone}_pressure"] = num(c_pos, 3)
            out[zone] = num(c_neg if abs(c_neg) >= abs(c_pos) else c_pos, 3)
        return out
    if theta_deg == 90:
        return {k: num(v, 3) for k, v in _interp_rows(alpha, _ROOF_90_ROWS).items()}
    raise ValueError("theta_deg debe ser 0 o 90.")


def snow_shape_mu1(pitch_deg: float) -> float:
    """Coeficiente de forma μ1 de carga de nieve según EN 1991-1-3 Tabla 5.2."""
    alpha = abs(pitch_deg)
    if alpha <= 30.0:
        return 0.8
    if alpha < 60.0:
        return num(0.8 * (60.0 - alpha) / 30.0, 4)
    return 0.0


def en1991_snow_load(s_k_kn_m2: float, pitch_deg: float, *, c_e: float = 1.0, c_t: float = 1.0) -> dict[str, float]:
    """Carga de nieve s = μ1 · Ce · Ct · sk en cubierta a dos aguas (sin acumulación/deriva)."""
    if s_k_kn_m2 < 0:
        raise ValueError("s_k no puede ser negativo.")
    mu1 = snow_shape_mu1(pitch_deg)
    s_val = mu1 * c_e * c_t * s_k_kn_m2
    return {"mu1": num(mu1, 4), "ce": num(c_e, 3), "ct": num(c_t, 3), "sk_kn_m2": num(s_k_kn_m2, 4), "s_kn_m2": num(s_val, 4)}
