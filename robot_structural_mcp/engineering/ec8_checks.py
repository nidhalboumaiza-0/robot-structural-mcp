"""Cálculos puros de derivas y sensibilidad P-Δ según Eurocódigo 8 (EN 1998-1:2004 §4.4)."""

from __future__ import annotations

from typing import Any, Literal

EC8_DRIFT_LIMITS = {
    "brittle": 0.005,
    "ductile": 0.0075,
    "fixed": 0.010,
}


def ec8_interstorey_drift(
    de_m: float,
    height_m: float,
    *,
    q_d: float = 3.0,
    nu: float = 0.5,
    damage_class: Literal["brittle", "ductile", "fixed"] = "brittle",
) -> dict[str, Any]:
    """Verifica dr·ν <= α·h según EN 1998-1 §4.4.3.2, con dr = qd·de."""
    if height_m <= 0 or q_d <= 0 or nu <= 0:
        raise ValueError("height_m, q_d y nu deben ser positivos.")
    if damage_class not in EC8_DRIFT_LIMITS:
        raise ValueError(f"damage_class '{damage_class}' no válido. Admitidos: {list(EC8_DRIFT_LIMITS)}.")
    dr_m = abs(de_m) * q_d
    limit_ratio = EC8_DRIFT_LIMITS[damage_class]
    limit_m = limit_ratio * height_m
    check_m = dr_m * nu
    ratio = check_m / height_m
    return {
        "de_mm": abs(de_m) * 1000.0,
        "dr_mm": dr_m * 1000.0,
        "dr_nu_mm": check_m * 1000.0,
        "drift_ratio": ratio,
        "limit_ratio": limit_ratio,
        "limit_mm": limit_m * 1000.0,
        "utilization": ratio / limit_ratio,
        "passes": ratio <= limit_ratio,
    }


def ec8_p_delta_theta(p_tot_kn: float, dr_m: float, v_tot_kn: float, height_m: float) -> dict[str, Any]:
    """Coeficiente de sensibilidad EC8 §4.4.2.2: θ = Ptot·dr / (Vtot·h)."""
    if height_m <= 0:
        raise ValueError("La altura de entrepiso h debe ser positiva.")
    if v_tot_kn <= 0 or p_tot_kn <= 0:
        return {"theta": 0.0, "classification": "SIN_CORTANTE", "amplification": 1.0, "passes": True}
    theta = (abs(p_tot_kn) * abs(dr_m)) / (abs(v_tot_kn) * height_m)
    if theta <= 0.10:
        cls = "DESPRECIABLE"
        amp, ok = 1.0, True
    elif theta <= 0.20:
        cls = "AMPLIFICAR"
        amp, ok = 1.0 / (1.0 - theta), True
    elif theta <= 0.30:
        cls = "SEGUNDO_ORDEN_REQUERIDO"
        amp, ok = 1.0 / (1.0 - theta), False
    else:
        cls = "EXCEDE_030"
        amp, ok = 1.0 / max(1e-6, 1.0 - theta), False
    return {"theta": theta, "classification": cls, "amplification": amp, "passes": ok}
