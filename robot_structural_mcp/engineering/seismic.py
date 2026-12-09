"""Cálculos puros de espectro sísmico EC8 (EN 1998-1:2004) y cortante basal equivalente."""

from __future__ import annotations

import math
from typing import Any, Literal

G_ACC = 9.81

# EN 1998-1:2004 Tablas 3.2 (Tipo 1) y 3.3 (Tipo 2): (S, TB, TC, TD)
EC8_SPECTRA_TABLES: dict[int, dict[str, tuple[float, float, float, float]]] = {
    1: {
        "A": (1.00, 0.15, 0.40, 2.00),
        "B": (1.20, 0.15, 0.50, 2.00),
        "C": (1.15, 0.20, 0.60, 2.00),
        "D": (1.35, 0.20, 0.80, 2.00),
        "E": (1.40, 0.15, 0.50, 2.00),
    },
    2: {
        "A": (1.00, 0.05, 0.25, 1.20),
        "B": (1.35, 0.05, 0.25, 1.20),
        "C": (1.50, 0.10, 0.25, 1.20),
        "D": (1.80, 0.10, 0.30, 1.20),
        "E": (1.60, 0.05, 0.25, 1.20),
    },
}


def ec8_ground_params(ground_type: str, spectrum_type: int = 1) -> tuple[float, float, float, float]:
    """Devuelve (S, TB, TC, TD) según EN 1998-1 §3.2.2 para suelo A-E y espectro tipo 1 o 2."""
    gt = ground_type.strip().upper()
    if spectrum_type not in EC8_SPECTRA_TABLES:
        raise ValueError(f"spectrum_type debe ser 1 o 2 (recibido {spectrum_type!r}).")
    table = EC8_SPECTRA_TABLES[spectrum_type]
    if gt not in table:
        raise ValueError(f"ground_type '{ground_type}' no válido. Admitidos: {list(table)}.")
    return table[gt]


def ec8_elastic_spectrum(
    period_s: float,
    *,
    ground_type: Literal["A", "B", "C", "D", "E"] = "C",
    spectrum_type: Literal[1, 2] = 1,
    ag_g: float = 0.15,
    importance_factor: float = 1.0,
    damping_pct: float = 5.0,
) -> dict[str, Any]:
    """Espectro elástico de respuesta horizontal Se(T) según EN 1998-1:2004 §3.2.2.2 (eq. 3.2–3.5).

    Devuelve Se en m/s² y en g, los parámetros de suelo (S, TB, TC, TD), η y la rama activa.
    """
    if period_s < 0:
        raise ValueError("El periodo T debe ser >= 0.")
    if ag_g <= 0 or importance_factor <= 0:
        raise ValueError("ag_g e importance_factor deben ser positivos.")
    if damping_pct < 0:
        raise ValueError("El amortiguamiento (%) debe ser >= 0.")
    s_soil, tb, tc, td = ec8_ground_params(ground_type, spectrum_type)
    eta = max(0.55, math.sqrt(10.0 / (5.0 + damping_pct)))
    ag_ms2 = ag_g * importance_factor * G_ACC
    t = float(period_s)
    if t <= tb:
        se = ag_ms2 * s_soil * (1.0 + (t / tb) * (2.5 * eta - 1.0))
        branch = "ascending_0_TB"
    elif t <= tc:
        se = ag_ms2 * s_soil * 2.5 * eta
        branch = "plateau_TB_TC"
    elif t <= td:
        se = ag_ms2 * s_soil * 2.5 * eta * (tc / t)
        branch = "descending_TC_TD"
    else:
        se = ag_ms2 * s_soil * 2.5 * eta * (tc * td / (t * t))
        branch = "displacement_TD_4s"
    return {
        "period_s": t,
        "se_ms2": se,
        "se_g": se / G_ACC,
        "ag_ms2": ag_ms2,
        "eta": eta,
        "branch": branch,
        "soil": {"ground_type": ground_type.upper(), "spectrum_type": spectrum_type, "S": s_soil, "TB": tb, "TC": tc, "TD": td},
    }


def ec8_design_spectrum(
    period_s: float,
    *,
    ground_type: Literal["A", "B", "C", "D", "E"] = "C",
    spectrum_type: Literal[1, 2] = 1,
    ag_g: float = 0.15,
    q: float = 3.0,
    importance_factor: float = 1.0,
    beta: float = 0.20,
) -> dict[str, Any]:
    """Espectro de cálculo Sd(T) según EN 1998-1:2004 §3.2.2.5 (eq. 3.13–3.16).

    Nota: la rama descendente respeta la cota mínima β·ag (por defecto β = 0.20).
    """
    if period_s < 0:
        raise ValueError("El periodo T debe ser >= 0.")
    if ag_g <= 0 or importance_factor <= 0:
        raise ValueError("ag_g e importance_factor deben ser positivos.")
    if q < 1.0:
        raise ValueError("El coeficiente de comportamiento q debe ser >= 1.0.")
    if beta <= 0:
        raise ValueError("beta debe ser > 0.")
    s_soil, tb, tc, td = ec8_ground_params(ground_type, spectrum_type)
    ag_ms2 = ag_g * importance_factor * G_ACC
    t = float(period_s)
    lower = beta * ag_ms2
    if t <= tb:
        sd = ag_ms2 * s_soil * ((2.0 / 3.0) + (t / tb) * (2.5 / q - 2.0 / 3.0))
        branch = "ascending_0_TB"
    elif t <= tc:
        sd = ag_ms2 * s_soil * (2.5 / q)
        branch = "plateau_TB_TC"
    elif t <= td:
        raw = ag_ms2 * s_soil * (2.5 / q) * (tc / t)
        sd = max(lower, raw)
        branch = "lower_bound" if raw < lower else "descending_TC_TD"
    else:
        raw = ag_ms2 * s_soil * (2.5 / q) * (tc * td / (t * t))
        sd = max(lower, raw)
        branch = "lower_bound" if raw < lower else "displacement_TD_4s"
    return {
        "period_s": t,
        "sd_ms2": sd,
        "sd_g": sd / G_ACC,
        "ag_ms2": ag_ms2,
        "q": float(q),
        "beta": float(beta),
        "branch": branch,
        "soil": {"ground_type": ground_type.upper(), "spectrum_type": spectrum_type, "S": s_soil, "TB": tb, "TC": tc, "TD": td},
    }


def ec8_lateral_base_shear(
    t1_s: float,
    mass_t: float,
    *,
    ground_type: Literal["A", "B", "C", "D", "E"] = "C",
    spectrum_type: Literal[1, 2] = 1,
    ag_g: float = 0.15,
    q: float = 3.0,
    importance_factor: float = 1.0,
    lam: float = 0.85,
    beta: float = 0.20,
) -> dict[str, Any]:
    """Cortante basal por el método de fuerzas laterales EC8 §4.3.3.2.2: Fb = Sd(T1) · m · λ (kN)."""
    if mass_t <= 0:
        raise ValueError("La masa sísmica total mass_t (t) debe ser positiva.")
    if not 0 < lam <= 1.0:
        raise ValueError("El factor de corrección λ debe estar en (0, 1].")
    spec = ec8_design_spectrum(
        t1_s,
        ground_type=ground_type,
        spectrum_type=spectrum_type,
        ag_g=ag_g,
        q=q,
        importance_factor=importance_factor,
        beta=beta,
    )
    fb_kn = spec["sd_ms2"] * mass_t * lam  # t * (m/s^2) = 1000 kg * m/s^2 = kN
    return {
        **spec,
        "mass_t": float(mass_t),
        "lambda": float(lam),
        "base_shear_kn": fb_kn,
        "formula": "Fb = Sd(T1) · m · λ (EN 1998-1 §4.3.3.2.2)",
    }
