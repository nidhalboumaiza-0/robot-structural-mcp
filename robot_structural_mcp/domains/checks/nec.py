"""Verificaciones sísmicas según NEC-SE-DS 2015 sobre los resultados de Robot."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import num
from ...core.schema import READ_ONLY, Cases
from ...core.session import Session
from ...engineering.nec import dominant_direction, p_delta_class
from ..results.common import _cases, _results
from .nec_data import ScaledCases, frame_lines, level_nodes, storey_raw
from .nec_irregular import robot_check_irregularities


def _drift_entry(
    row: dict[str, Any],
    i: int,
    number: int,
    scale: float,
    analysis_type: str,
    lines: dict[int, tuple[str, list[list[tuple[float, float]] | None]]],
    r: float,
    limit: float,
    amplification: float,
) -> tuple[dict[str, Any], tuple[float, str] | None, dict[str, Any] | None]:
    data = row["by_case"][number]
    elastic = {axis: data[f"dr_{axis}"] / row["height"] * scale for axis in ("x", "y")}
    inelastic = {axis: amplification * r * value for axis, value in elastic.items()}
    axis = max(inelastic, key=inelastic.get)
    entry: dict[str, Any] = {
        "case": number, "scale": scale,
        "elastic_x": num(elastic["x"], 6), "elastic_y": num(elastic["y"], 6),
        "inelastic_x": num(inelastic["x"], 5), "inelastic_y": num(inelastic["y"], 5),
        "governing": num(inelastic[axis], 5), "passes": inelastic[axis] <= limit,
    }
    line_axis, level_lines = lines[number]
    below, here = level_lines[i], level_lines[i + 1]
    lower = dict(below or [])
    drifts = [(c, abs(v - lower[c])) for c, v in here or [] if c in lower]
    line_hit = None
    if drifts:
        coordinate, drift = max(drifts, key=lambda item: item[1])
        line_inelastic = amplification * r * drift / row["height"] * scale
        entry["frame_line"] = {
            "direction": line_axis.upper(), "coordinate_m": num(coordinate, 2), "drift_mm": num(drift * 1e3, 3),
            "inelastic": num(line_inelastic, 5), "passes": line_inelastic <= limit,
            "approximate": analysis_type != "STATIC_LINEAR",
        }
        line_hit = {
            "max_inelastic": line_inelastic, "storey": row["name"], "case": number,
            "direction": line_axis.upper(), "coordinate_m": num(coordinate, 2),
        }
    return entry, (inelastic[axis], axis), line_hit


def _work_drifts(s: Session, cases: ScaledCases, r: float, limit: float, amplification: float) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, " ".join(str(c.case) for c in cases), strict=True)
    numbers = [c["number"] for c in case_list]
    scales = {c.case: c.scale for c in cases}
    analysis = {c["number"]: c["analysis"] for c in case_list}
    rows = storey_raw(s, res, numbers)
    by_level = level_nodes(s, rows)
    lines: dict[int, tuple[str, list[list[tuple[float, float]] | None]]] = {}
    reads = 0
    for number in numbers:
        axis = dominant_direction(rows, number)
        level_lines, reads = frame_lines(res, by_level, number, axis, reads)
        lines[number] = (axis, level_lines)
    worst: dict[str, Any] = {"max_inelastic": 0.0}
    worst_line: dict[str, Any] = {"max_inelastic": 0.0}
    storeys = []
    for i, row in enumerate(rows):
        by_case = []
        for number in numbers:
            entry, tbl, line_hit = _drift_entry(row, i, number, scales[number], analysis[number], lines, r, limit, amplification)
            by_case.append(entry)
            if tbl and tbl[0] > worst["max_inelastic"]:
                worst = {"max_inelastic": tbl[0], "storey": row["name"], "case": number, "direction": tbl[1].upper()}
            if line_hit and line_hit["max_inelastic"] > worst_line["max_inelastic"]:
                worst_line = line_hit
        storeys.append({"storey": row["name"], "height_m": num(row["height"], 3), "by_case": by_case})
    table_max = worst["max_inelastic"]
    worst = (worst_line | {"source": "frame_line"}) if worst_line["max_inelastic"] > table_max else (worst | {"source": "storey_table"})
    worst["utilization"] = num(worst["max_inelastic"] / limit, 3)
    worst["passes"] = worst["max_inelastic"] <= limit
    worst["max_inelastic"] = num(worst["max_inelastic"], 5)
    worst["storey_table_max"] = num(table_max, 5)
    return {
        "results_status": status,
        "formula": f"ΔM = {amplification:g}·R·ΔE, con ΔE = (dr/h)·scale; límite {limit:g} (NEC-SE-DS §6.3.9)",
        "r": r, "limit": limit, "cases": case_list, "storeys": storeys, "summary": worst,
    }


async def robot_check_drifts(
    cases: ScaledCases,
    r: Annotated[float, Field(gt=0, le=12, description="Factor de reducción R del sistema estructural (NEC Tablas 15 y 16).")],
    limit: Annotated[float, Field(gt=0, le=0.05, description="Deriva máxima admisible: 0.02 hormigón, acero y madera; 0.01 mampostería.")] = 0.02,
    amplification: Annotated[float, Field(gt=0, le=1, description="Coeficiente de la NEC en ΔM = 0.75·R·ΔE.")] = 0.75,
) -> dict[str, Any]:
    """Deriva inelástica máxima por piso, ΔM = 0.75·R·ΔE, frente al límite de la NEC-SE-DS §6.3.9.

    ΔE es la deriva de entrepiso de Robot (dr/altura) multiplicada por el factor 'scale' del caso.
    Además de la tabla de pisos de Robot (un valor por planta), calcula la deriva de cada línea
    de pórtico paralela a la dirección principal del caso, con el desplazamiento medio de sus
    nudos, y reporta la mayor (frame_line). Sin diafragma rígido cada pórtico se mueve por su
    cuenta y es esa la que gobierna; la tabla de pisos puede quedarse corta.
    Devuelve {results_status, formula, r, limit, storeys:[{storey, height_m, by_case:[{case, scale,
    elastic_x, elastic_y, inelastic_x, inelastic_y, governing, passes, frame_line?:{direction,
    coordinate_m, drift_mm, inelastic, passes, approximate}}]}], summary:{max_inelastic, storey,
    case, direction, source ('storey_table' | 'frame_line'), coordinate_m?, utilization, passes,
    storey_table_max}}. Las derivas son adimensionales (0.015 = 1.5 %). coordinate_m es la Y (caso
    en X) o la X (caso en Y) de la línea. approximate=true en casos espectrales: la deriva de línea
    sale de restar desplazamientos ya combinados. Usa los casos sísmicos (no las combinaciones con
    gravedad). R y scale son datos del proyecto: si no los conoces, pregúntalos; un scale
    equivocado invalida la verificación.
    """
    return await on_robot(lambda s: _work_drifts(s, cases, r, limit, amplification))


def _work_p_delta(s: Session, seismic_cases: str, gravity_case: int) -> dict[str, Any]:
    res, status = _results(s)
    seismic = _cases(s, seismic_cases, strict=True)
    gravity = _cases(s, str(gravity_case))[0]
    numbers = [c["number"] for c in seismic]
    rows = storey_raw(s, res, numbers + [gravity["number"]])
    out_cases = []
    overall = 0.0
    for number in numbers:
        axis = dominant_direction(rows, number)
        storeys = []
        worst = 0.0
        for row in rows:
            data = row["by_case"][number]
            p = row["by_case"][gravity["number"]]["p"]
            drift, shear = data[f"dr_{axis}"], data[f"v_{axis}"]
            entry: dict[str, Any] = {
                "storey": row["name"], "p_kn": num(p / 1e3, 1),
                "drift_mm": num(drift * 1e3, 3), "shear_kn": num(shear / 1e3, 1), "height_m": num(row["height"], 3),
            }
            if shear > 0 and row["height"] > 0:
                q = p * drift / (shear * row["height"])
                entry["q"] = num(q, 4)
                entry["classification"] = p_delta_class(q)
                if entry["classification"] == "AMPLIFICAR":
                    entry["amplification_factor"] = num(1 / (1 - q), 3)
                worst = max(worst, q)
            else:
                entry["q"] = None
                entry["classification"] = "SIN_CORTANTE"
            storeys.append(entry)
        overall = max(overall, worst)
        out_cases.append({"case": number, "direction": axis.upper(), "storeys": storeys, "max_q": num(worst, 4), "classification": p_delta_class(worst)})
    return {
        "results_status": status,
        "formula": "Qi = Pi·Δi / (Vi·hi); Q < 0.10 se desprecia, 0.10–0.30 amplificar por 1/(1−Q), > 0.30 inestable (NEC-SE-DS §6.3.8)",
        "gravity_case": gravity, "cases": out_cases, "summary": {"max_q": num(overall, 4), "classification": p_delta_class(overall)},
    }


async def robot_check_p_delta(
    seismic_cases: Cases,
    gravity_case: Annotated[
        int,
        Field(ge=1, description="Caso o combinación con la carga vertical total SIN mayorar (muerta + viva), p. ej. una combinación 'CM+CV'."),
    ],
) -> dict[str, Any]:
    """Índice de estabilidad por piso, Qi = Pi·Δi / (Vi·hi), según NEC-SE-DS §6.3.8.

    Pi es la carga vertical acumulada del piso en 'gravity_case'; Δi y Vi son la deriva y el
    cortante del piso en el caso sísmico, en su dirección principal. Como Δi y Vi salen del
    mismo caso, el factor de escala del sismo no influye en Qi. Devuelve {results_status,
    formula, gravity_case, cases:[{case, direction, storeys:[{storey, p_kn, drift_mm, shear_kn,
    height_m, q, classification, amplification_factor?}], max_q, classification}], summary}.
    classification: DESPRECIABLE (Q < 0.10), AMPLIFICAR (0.10 a 0.30: multiplicar derivas y
    fuerzas por 1/(1−Q), que se da en amplification_factor) o INESTABLE (Q > 0.30: rigidizar).
    """
    return await on_robot(lambda s: _work_p_delta(s, seismic_cases, gravity_case))


def _work_base_shear(
    s: Session, cases: ScaledCases, static_shear_kn: float | None, seismic_coefficient: float | None, weight_case: int | None, min_ratio: float
) -> dict[str, Any]:
    res, status = _results(s)
    _cases(s, " ".join(str(c.case) for c in cases), strict=True)
    reactions = res.Nodes.Reactions
    out: dict[str, Any] = {"results_status": status}
    if static_shear_kn is not None:
        static = float(static_shear_kn) * 1e3
    else:
        weight_info = _cases(s, str(weight_case))[0]
        weight = abs(reactions.Sum(weight_info["number"]).FZ)
        if weight <= 0:
            raise ToolError(f"El caso {weight_case} no tiene reacción vertical; no sirve como carga reactiva W.")
        static = float(seismic_coefficient) * weight  # type: ignore[arg-type]
        out["weight_case"] = weight_info
        out["weight_kn"] = num(weight / 1e3, 1)
        out["seismic_coefficient"] = seismic_coefficient
    out["formula"] = f"V_din = V_Robot·scale ≥ {min_ratio:g}·V_est (NEC-SE-DS §6.2.2)"
    out["static_shear_kn"] = num(static / 1e3, 1)
    out["min_ratio"] = min_ratio
    rows = []
    for item in cases:
        total = reactions.Sum(item.case)
        fx, fy = abs(total.FX), abs(total.FY)
        raw = max(fx, fy)
        dynamic = raw * item.scale
        ratio = dynamic / static
        passes = ratio >= min_ratio
        factor = 1.0 if passes or dynamic == 0 else min_ratio * static / dynamic
        rows.append(
            {
                "case": item.case, "direction": "X" if fx >= fy else "Y",
                "raw_shear_kn": num(raw / 1e3, 1), "scale": item.scale, "dynamic_shear_kn": num(dynamic / 1e3, 1),
                "ratio": num(ratio, 4), "passes": passes,
                "scale_up_factor": num(factor, 4), "required_scale": num(item.scale * factor, 5),
            }
        )
    out["cases"] = rows
    out["passes"] = all(row["passes"] for row in rows)
    return out


async def robot_check_base_shear(
    cases: ScaledCases,
    static_shear_kn: Annotated[
        float | None, Field(gt=0, description="Cortante basal estático V en kN (NEC §6.3.2). Alternativa: seismic_coefficient + weight_case.")
    ] = None,
    seismic_coefficient: Annotated[
        float | None, Field(gt=0, le=2, description="Coeficiente sísmico C = I·Sa/(R·ΦP·ΦE), como fracción de W (0.12 = 12 %).")
    ] = None,
    weight_case: Annotated[
        int | None, Field(ge=1, description="Caso o combinación cuya reacción vertical total es la carga reactiva W (p. ej. la combinación de carga muerta).")
    ] = None,
    min_ratio: Annotated[float, Field(gt=0, le=1, description="Mínimo exigido: 0.80 estructuras regulares, 0.85 irregulares.")] = 0.80,
) -> dict[str, Any]:
    """Compara el cortante basal del análisis dinámico con el estático, según NEC-SE-DS §6.2.2.

    V dinámico = cortante basal del caso en Robot × scale, en su dirección principal. El estático
    se da directamente (static_shear_kn) o como coeficiente × W, con W leído de 'weight_case'.
    Devuelve {results_status, formula, static_shear_kn, weight_kn?, min_ratio, cases:[{case,
    direction, raw_shear_kn, scale, dynamic_shear_kn, ratio, passes, scale_up_factor,
    required_scale}], passes}. Si no cumple, scale_up_factor = min_ratio·V_est/V_din es por
    cuánto hay que multiplicar el caso, y required_scale el factor total resultante.
    """
    direct = static_shear_kn is not None
    by_weight = seismic_coefficient is not None or weight_case is not None
    if direct == by_weight or (by_weight and (seismic_coefficient is None or weight_case is None)):
        raise ToolError("Indica static_shear_kn, o bien seismic_coefficient junto con weight_case (una de las dos formas).")
    return await on_robot(lambda s: _work_base_shear(s, cases, static_shear_kn, seismic_coefficient, weight_case, min_ratio))


def register(mcp: MCPServer) -> None:
    """Registra las cuatro herramientas de verificación NEC-SE-DS."""
    mcp.tool(name="robot_check_drifts", title="Verificar derivas inelásticas (NEC §6.3.9)", annotations=READ_ONLY)(robot_check_drifts)
    mcp.tool(name="robot_check_p_delta", title="Verificar efectos P-Δ (NEC §6.3.8)", annotations=READ_ONLY)(robot_check_p_delta)
    mcp.tool(name="robot_check_base_shear", title="Verificar cortante basal dinámico (NEC §6.2.2)", annotations=READ_ONLY)(robot_check_base_shear)
    mcp.tool(name="robot_check_irregularities", title="Detectar irregularidades (NEC §5.2)", annotations=READ_ONLY)(robot_check_irregularities)
