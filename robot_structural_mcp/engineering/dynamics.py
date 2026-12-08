"""Fórmulas dinámicas y de estabilidad elástica puras (sin COM ni MCP)."""

from __future__ import annotations

import math

from ..core.formatting import num

# Raíz exacta de cos(λ)·cosh(λ) + 1 = 0 para el primer modo de viga en voladizo (≈ 1.875).
CANTILEVER_LAMBDA_1 = 1.875104068711961


def cantilever_first_frequency(
    e_gpa: float, i_cm4: float, mass_kg_m: float, length_m: float
) -> dict[str, float]:
    """Primera frecuencia y periodo de flexión de un voladizo uniforme: f1 = (λ1²/2π)·√(EI/(m·L⁴))."""
    if e_gpa <= 0 or i_cm4 <= 0 or mass_kg_m <= 0 or length_m <= 0:
        raise ValueError("E, I, masa lineal y longitud deben ser estrictamente positivos.")
    ei = (e_gpa * 1e9) * (i_cm4 * 1e-8)  # N·m²
    omega1 = (CANTILEVER_LAMBDA_1**2) * math.sqrt(ei / (mass_kg_m * (length_m**4)))
    f1 = omega1 / (2.0 * math.pi)
    t1 = 1.0 / f1
    return {
        "frequency_hz": num(f1, 4),
        "period_s": num(t1, 4),
        "omega_rad_s": num(omega1, 4),
        "ei_kn_m2": num(ei * 1e-3, 3),
    }


def euler_critical_load(
    e_gpa: float, i_cm4: float, length_m: float, k_factor: float = 1.0
) -> dict[str, float]:
    """Carga crítica elástica de Euler en kN: Pcr = π²·E·I / (K·L)²."""
    if e_gpa <= 0 or i_cm4 <= 0 or length_m <= 0 or k_factor <= 0:
        raise ValueError("E, I, longitud y factor K deben ser estrictamente positivos.")
    ei = (e_gpa * 1e9) * (i_cm4 * 1e-8)  # N·m²
    l_eff = k_factor * length_m
    p_cr_kn = (math.pi**2) * ei / (l_eff**2) * 1e-3
    return {
        "p_cr_kn": num(p_cr_kn, 3),
        "k_factor": num(k_factor, 3),
        "effective_length_m": num(l_eff, 4),
        "ei_kn_m2": num(ei * 1e-3, 3),
    }
