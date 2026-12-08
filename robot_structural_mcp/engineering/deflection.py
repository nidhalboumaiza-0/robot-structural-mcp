"""Cálculos puros de deflexión absoluta y eje local z en barras."""

from __future__ import annotations

import math

DEFLECTION_STATIONS = tuple(k / 10 for k in range(11))


def bar_local_z(
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    gamma_deg: float = 0.0,
) -> tuple[float, float, float]:
    """Vector unitario del eje local z de una barra, considerando el ángulo Gamma (grados, IRobotBar.Gamma).

    NOTA: para barras verticales exactas la orientación de referencia con Gamma = 0 depende de Robot
    y conviene verificarla contra un modelo real.
    """
    dx, dy, dz = end[0] - start[0], end[1] - start[1], end[2] - start[2]
    length = math.hypot(dx, dy, dz)
    if length == 0:
        return (0.0, 0.0, 1.0)
    horiz = math.hypot(dx, dy)
    if horiz <= 1e-6 * length:
        ey0 = (0.0, 1.0, 0.0)
        ez0 = (-1.0, 0.0, 0.0) if dz >= 0 else (1.0, 0.0, 0.0)
    else:
        ex = (dx / length, dy / length, dz / length)
        ey0 = (-ex[1] / (horiz / length), ex[0] / (horiz / length), 0.0)
        ez0 = (-ex[2] * ey0[1], ex[2] * ey0[0], ex[0] * ey0[1] - ex[1] * ey0[0])
    if not gamma_deg:
        return ez0
    rad = math.radians(gamma_deg)
    c, s = math.cos(rad), math.sin(rad)
    return (c * ez0[0] - s * ey0[0], c * ez0[1] - s * ey0[1], c * ez0[2] - s * ey0[2])


def max_absolute_deflection_z(
    station_uz: list[tuple[float, float]],
    disp_a: tuple[float, float, float],
    disp_b: tuple[float, float, float],
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    gamma_deg: float = 0.0,
) -> tuple[float, float]:
    """Máximo |UZ(x) + desplazamiento_extremos_local_z(x)| sobre las estaciones y su posición x (0..1)."""
    ez = bar_local_z(start, end, gamma_deg)
    wa = disp_a[0] * ez[0] + disp_a[1] * ez[1] + disp_a[2] * ez[2]
    wb = disp_b[0] * ez[0] + disp_b[1] * ez[1] + disp_b[2] * ez[2]
    best_abs = -1.0
    best_x = 0.0
    for x, chord_uz in station_uz:
        val = abs(chord_uz + (1.0 - x) * wa + x * wb)
        if val > best_abs:
            best_abs = val
            best_x = x
    return best_abs, best_x
