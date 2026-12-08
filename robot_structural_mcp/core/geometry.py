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
