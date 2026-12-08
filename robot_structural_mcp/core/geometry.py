"""Utilidades geométricas compartidas para barras y ejes locales."""

from __future__ import annotations

import math
from typing import Any

GEO_TOL = 1e-3  # m


def is_column(start: tuple[float, float, float], end: tuple[float, float, float]) -> bool:
    """True si la barra es más vertical que horizontal (|Δz| > √(Δx² + Δy²), más de 45°)."""
    return abs(end[2] - start[2]) > math.hypot(end[0] - start[0], end[1] - start[1])


def bar_ends(s: Any, bars: Any) -> dict[int, tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """{barra: (inicio, fin)} en m para una selección de barras; lee cada nudo una sola vez."""
    om, nodes, server = s.om, s.structure.Nodes, s.structure.Bars
    points: dict[int, tuple[float, float, float]] = {}
    out = {}
    for i in range(1, bars.Count + 1):
        bar = om.IRobotBar(server.Get(bars.Get(i)))
        ends = []
        for n in (int(bar.StartNode), int(bar.EndNode)):
            if n not in points:
                node = om.IRobotNode(nodes.Get(n))
                points[n] = (float(node.X), float(node.Y), float(node.Z))
            ends.append(points[n])
        out[int(bar.Number)] = (ends[0], ends[1])
    return out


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
