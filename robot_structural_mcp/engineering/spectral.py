"""Combinación de casos estáticos y espectrales (envoltura sin signo en sismo dinámico)."""

from __future__ import annotations

ForceVec = tuple[float, float, float, float, float]  # (N, Vy, Vz, My_Nmm, Mz_Nmm)


def split_station_forces(
    static_terms: list[tuple[float, ForceVec]],
    spectral_terms: list[tuple[float, ForceVec]],
) -> tuple[ForceVec, ForceVec]:
    """Suma parte estática (factor·fuerza) y sísmica espectral (|factor|·|fuerza|) en una estación."""
    static = [0.0, 0.0, 0.0, 0.0, 0.0]
    for factor, vals in static_terms:
        for idx in range(5):
            static[idx] += factor * vals[idx]
    seismic = [0.0, 0.0, 0.0, 0.0, 0.0]
    for factor, vals in spectral_terms:
        af = abs(factor)
        for idx in range(5):
            seismic[idx] += af * abs(vals[idx])
    return (
        (static[0], static[1], static[2], static[3], static[4]),
        (seismic[0], seismic[1], seismic[2], seismic[3], seismic[4]),
    )


def column_spectral_demands(static: ForceVec, seismic: ForceVec) -> list[tuple[float, float, float, str]]:
    """Las 8 combinaciones de signo (P, My, Mz estático ± sísmico) para una estación de columna."""
    p_st, _, _, my_st, mz_st = static
    p_eq, _, _, my_eq, mz_eq = seismic
    demands: list[tuple[float, float, float, str]] = []
    for sp in (1, -1):
        for smy in (1, -1):
            for smz in (1, -1):
                tag = f"{'+' if sp > 0 else '-'}P,{'+' if smy > 0 else '-'}My,{'+' if smz > 0 else '-'}Mz"
                demands.append((p_st + sp * p_eq, my_st + smy * my_eq, mz_st + smz * mz_eq, tag))
    return demands


def beam_spectral_bounds(static: ForceVec, seismic: ForceVec) -> dict[str, float]:
    """Envolvente de peor signo en una estación para vigas y cortante en columnas."""
    p_st, vy_st, vz_st, my_st, mz_st = static
    p_eq, vy_eq, vz_eq, my_eq, mz_eq = seismic
    return {
        "my_max": my_st + my_eq,
        "my_min": my_st - my_eq,
        "vy_max": abs(vy_st) + vy_eq,
        "vz_max": abs(vz_st) + vz_eq,
        "n_abs_max": abs(p_st) + p_eq,
        "n_min_shear": p_st - p_eq,
        "mz_max": abs(mz_st) + mz_eq,
    }
