"""Cálculos puros de verificaciones sísmicas y combinaciones según la NEC-SE-DS / NEC-SE-CG."""

from __future__ import annotations

from typing import Any

LEVEL_TOLERANCE_M = 0.01
NODES_PER_LINE = 3  # nudos leídos por línea de pórtico (bajo diafragma rígido todos valen lo mismo)
DIAPHRAGM_TOLERANCE = 0.10  # desviación interior admitida para considerar el piso diafragma rígido


def dominant_direction(rows: list[dict[str, Any]], case: int) -> str:
    """Dirección principal del caso: la del mayor cortante en el piso inferior."""
    base = rows[0]["by_case"][case]
    return "x" if base["v_x"] >= base["v_y"] else "y"


def interior_deviation(lines: list[tuple[float, float]]) -> float | None:
    """Cuánto se apartan las líneas interiores de la recta que une las dos líneas de borde.

    `lines` = [(coordenada, desplazamiento)] ordenadas. Un diafragma rígido hace que el
    desplazamiento varíe linealmente con la coordenada (traslación + giro), y entonces el
    resultado es ~0. Se normaliza con el desplazamiento medio de los bordes. None si no hay
    líneas interiores.
    """
    if len(lines) < 3:
        return None
    (c1, v1), (c2, v2) = lines[0], lines[-1]
    scale = (abs(v1) + abs(v2)) / 2
    if scale == 0 or c2 == c1:
        return None
    return max(abs(v - (v1 + (v2 - v1) * (c - c1) / (c2 - c1))) for c, v in lines[1:-1]) / scale


def p_delta_class(q: float) -> str:
    """Clasificación del coeficiente de estabilidad Qi según NEC-SE-DS §6.3.8."""
    if q < 0.10:
        return "DESPRECIABLE"
    return "AMPLIFICAR" if q <= 0.30 else "INESTABLE"


def nec_combinations(
    dead: list[int],
    live: list[int],
    roof: list[int],
    wind: list[int],
    seismic_x: list[int],
    seismic_y: list[int],
    *,
    seismic_live_factor: float = 1.0,
    seismic_scale_x: float = 1.0,
    seismic_scale_y: float = 1.0,
    both_signs: bool = True,
    orthogonal: bool = False,
    service: bool = True,
    prefix: str = "NEC",
) -> list[dict[str, Any]]:
    """Combinaciones LRFD de la NEC-SE-CG §3.4.3 (y de servicio D+L) desarrolladas por caso.

    Los casos de una misma categoría (D, L, Lr) se suman con el mismo factor; cada caso de viento y
    cada caso sísmico entra por separado. Con orthogonal, cada sismo X se acompaña del 30 % del
    sismo Y de la misma posición en la lista, y viceversa. La escala sísmica multiplica el factor
    de cada caso X o Y (E7 con escala 0.2 entra como 0.2; 0.3E10 con 0.25, como 0.075); el
    nombre conserva la forma de la norma. Lanza ValueError si falta carga muerta, un caso se
    repite entre categorías o las listas ortogonales difieren en longitud.
    """
    groups = {"D": dead, "L": live, "Lr": roof, "W": wind, "Ex": seismic_x, "Ey": seismic_y}
    seen: dict[int, str] = {}
    for key, cases in groups.items():
        for case in cases:
            if case in seen:
                raise ValueError(f"El caso {case} está a la vez en {seen[case]} y en {key}; cada caso va en una sola categoría.")
            seen[case] = key
    if not dead:
        raise ValueError("Hace falta al menos un caso de carga muerta (dead).")
    if orthogonal and len(seismic_x) != len(seismic_y):
        raise ValueError("Con orthogonal=true, seismic_x y seismic_y deben tener el mismo número de casos (se emparejan por posición).")
    out: list[dict[str, Any]] = []
    scale = {e: seismic_scale_x for e in seismic_x} | {e: seismic_scale_y for e in seismic_y}

    def combo(terms: list[tuple[float, str, list[int]]], kind: str = "ULS", nature: str = "PERMANENT") -> None:
        """terms = [(factor, símbolo para el nombre, casos)]; los términos sin casos se omiten."""
        used = [(f, symbol, cases) for f, symbol, cases in terms if cases and f]
        label = ""
        factors: dict[int, float] = {}
        for i, (f, symbol, cases) in enumerate(used):
            sign = "-" if f < 0 else ("" if i == 0 else "+")
            label += f"{sign}{'' if abs(f) == 1 else f'{abs(f):g}'}{symbol}"
            for case in cases:
                factors[case] = round(factors.get(case, 0.0) + f * scale.get(case, 1.0), 4)
        name = f"{prefix}{len(out) + 1} {label}"[:60]
        out.append({"name": name, "type": kind, "nature": nature, "factors": [{"case": c, "factor": v} for c, v in factors.items() if v]})

    combo([(1.4, "D", dead)])
    combo([(1.2, "D", dead), (1.6, "L", live), (0.5, "Lr", roof)])
    if roof:
        combo([(1.2, "D", dead), (1.6, "Lr", roof), (1.0, "L", live)])
        for w in wind:
            combo([(1.2, "D", dead), (1.6, "Lr", roof), (0.5, f"W{w}", [w])], nature="WIND")
    for w in wind:
        combo([(1.2, "D", dead), (1.0, f"W{w}", [w]), (1.0, "L", live), (0.5, "Lr", roof)], nature="WIND")
    signs = (1.0, -1.0) if both_signs else (1.0,)
    if orthogonal:
        pairs = list(zip(seismic_x, seismic_y)) + list(zip(seismic_y, seismic_x))
        actions = [[(a, f"E{main}", [main]), (0.3 * b, f"E{other}", [other])] for main, other in pairs for a in signs for b in signs]
    else:
        actions = [[(a, f"E{e}", [e])] for e in seismic_x + seismic_y for a in signs]
    for action in actions:
        combo([(1.2, "D", dead), *action, (seismic_live_factor, "L", live)], nature="SEISMIC")
    for w in wind:
        combo([(0.9, "D", dead), (1.0, f"W{w}", [w])], nature="WIND")
    for action in actions:
        combo([(0.9, "D", dead), *action], nature="SEISMIC")
    if service and live:
        combo([(1.0, "D", dead), (1.0, "L", live)], kind="SLS")
    return out
