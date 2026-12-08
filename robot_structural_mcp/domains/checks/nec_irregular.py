"""Verificación de irregularidades en planta y elevación según NEC-SE-DS §5.2."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import num
from ...core.schema import Cases
from ...core.session import Session
from ...engineering.nec import DIAPHRAGM_TOLERANCE, dominant_direction, interior_deviation
from ..results.common import _cases, _modal_case, _results
from .nec_data import frame_lines, level_nodes, storey_raw


def _irregular_soft(rows: list[dict[str, Any]], numbers: list[int]) -> list[dict[str, Any]]:
    top = len(rows) - 1
    soft = []
    for number in numbers:
        axis = dominant_direction(rows, number)
        stiffness = [data[f"v_{axis}"] / data[f"dr_{axis}"] if data[f"dr_{axis}"] > 0 else None for row in rows for data in (row["by_case"][number],)]
        storeys = []
        for i, row in enumerate(rows):
            above = [k for k in stiffness[i + 1 : i + 4] if k]
            k = stiffness[i]
            to_above = k / stiffness[i + 1] if k and i < top and stiffness[i + 1] else None
            to_three = k / (sum(above) / 3) if k and len(above) == 3 else None
            storeys.append(
                {
                    "storey": row["name"], "stiffness_kn_per_mm": num(k / 1e6, 2) if k else None,
                    "ratio_to_above": num(to_above, 3) if to_above else None, "ratio_to_3_above": num(to_three, 3) if to_three else None,
                    "irregular": bool((to_above and to_above < 0.7) or (to_three and to_three < 0.8)),
                }
            )
        soft.append({"case": number, "direction": axis.upper(), "storeys": storeys})
    return soft


def _irregular_torsional(
    s: Session, res: Any, rows: list[dict[str, Any]], numbers: list[int], analysis: dict[int, str]
) -> list[dict[str, Any]]:
    by_level = level_nodes(s, rows)
    torsional, reads = [], 0
    for number in numbers:
        axis = dominant_direction(rows, number)
        level_lines, reads = frame_lines(res, by_level, number, axis, reads)
        storeys = []
        for i, row in enumerate(rows):
            below, here = level_lines[i], level_lines[i + 1]
            lower = dict(below or [])
            if below is None or here is None or here[0][0] not in lower or here[-1][0] not in lower:
                storeys.append({"storey": row["name"], "ratio": None, "irregular": None})
                continue
            d1, d2 = abs(here[0][1] - lower[here[0][0]]), abs(here[-1][1] - lower[here[-1][0]])
            average = (d1 + d2) / 2
            ratio = max(d1, d2) / average if average > 0 else None
            deviation = interior_deviation(here)
            rigid = None if deviation is None else deviation <= DIAPHRAGM_TOLERANCE
            entry: dict[str, Any] = {
                "storey": row["name"], "edge_drift_1_mm": num(d1 * 1e3, 3), "edge_drift_2_mm": num(d2 * 1e3, 3),
                "ratio": num(ratio, 3) if ratio else None,
                "irregular": None if rigid is False else bool(ratio and ratio > 1.2),  # Sin diafragma rígido no juzga torsión
                "rigid_diaphragm": rigid,
            }
            if deviation is not None:
                entry["interior_deviation"] = num(deviation, 3)
                entry["line_displacements_mm"] = [[num(c, 2), num(v * 1e3, 2)] for c, v in here]
            storeys.append(entry)
        torsional.append({"case": number, "direction": axis.upper(), "approximate": analysis[number] != "STATIC_LINEAR", "storeys": storeys})
    return torsional


def _work_irregularities(s: Session, cases: str, mass_case: int | None) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases, strict=True)
    numbers = [c["number"] for c in case_list]
    analysis = {c["number"]: c["analysis"] for c in case_list}
    source = mass_case
    if source is None:
        source = _modal_case(s) or numbers[0]
    elif not s.structure.Cases.Exist(source):
        raise ToolError(f"No existe el caso {source} indicado en mass_case.")
    rows = storey_raw(s, res, numbers, mass_case=source)
    top = len(rows) - 1
    mass = []
    for i, row in enumerate(rows):
        neighbours = [rows[j]["mass"] for j in (i - 1, i + 1) if 0 <= j <= top and rows[j]["mass"] > 0]
        ratio = max((row["mass"] / other for other in neighbours), default=None)
        mass.append(
            {
                "storey": row["name"], "mass_t": num(row["mass"] / 1e3, 2),
                "ratio_to_adjacent": num(ratio, 3) if ratio else None, "irregular": bool(ratio and ratio > 1.5 and i != top),
            }
        )
    soft = _irregular_soft(rows, numbers)
    torsional = _irregular_torsional(s, res, rows, numbers, analysis)
    non_rigid = any(st.get("rigid_diaphragm") is False for case in torsional for st in case["storeys"])
    notes = [
        "Torsional: Δmax > 1.2·(Δ1+Δ2)/2; piso flexible: K < 70 % del superior o < 80 % del promedio de 3 superiores; masa: > 1.5 veces la de un piso adyacente (NEC-SE-DS §5.2).",
        "En casos espectrales la deriva de borde es aproximada (diferencia de desplazamientos combinados).",
        "No se revisan retrocesos, discontinuidad de diafragma, ejes no paralelos ni irregularidad geométrica.",
    ]
    if non_rigid:
        notes.append(
            "AVISO: en algún piso los desplazamientos de las líneas de pórtico no varían linealmente entre bordes "
            "(rigid_diaphragm=false): los pórticos se mueven por separado y el piso no actúa como diafragma rígido en "
            "el modelo. Ahí la relación de bordes no mide torsión y no se juzga. Conviene confirmar con el usuario si "
            "el edificio real tiene diafragma (p. ej. capa de compresión) y, si lo tiene, modelarlo."
        )
    return {
        "results_status": status, "cases": case_list, "mass_case": source, "mass": mass, "soft_storey": soft, "torsional": torsional,
        "summary": {
            "torsional": any(st["irregular"] for case in torsional for st in case["storeys"]),
            "soft_storey": any(st["irregular"] for case in soft for st in case["storeys"]),
            "mass": any(item["irregular"] for item in mass),
            "non_rigid_floor": non_rigid,
        },
        "notes": notes,
    }


async def robot_check_irregularities(
    cases: Cases,
    mass_case: Annotated[
        int | None,
        Field(ge=1, description="Caso del que leer la masa de cada piso. Omitir = el caso modal si existe; si no, el primero de 'cases'."),
    ] = None,
) -> dict[str, Any]:
    """Detecta irregularidad torsional, piso flexible e irregularidad de masa, según NEC-SE-DS §5.2.

    - Torsional (planta): por piso, Δmax > 1.2·(Δ1+Δ2)/2, con Δ1 y Δ2 las derivas de los dos
      bordes opuestos de la planta en la dirección del caso, leídas de los nudos de cada nivel.
    - Piso flexible (elevación): rigidez K = V/Δ menor que el 70 % de la del piso superior, o
      que el 80 % del promedio de los tres superiores.
    - Masa (elevación): masa del piso mayor que 1.5 veces la de un piso adyacente (no la cubierta).
      La masa se lee de mass_case; sin análisis modal, Robot da una masa distinta por caso.
    Devuelve {results_status, cases, mass_case, mass:[…], soft_storey:[{case, direction, storeys:[…]}],
    torsional:[{case, direction, approximate, storeys:[{storey, edge_drift_1_mm, edge_drift_2_mm,
    ratio, irregular, rigid_diaphragm, interior_deviation?, line_displacements_mm?}]}],
    summary:{torsional, soft_storey, mass, non_rigid_floor}, notes}.
    rigid_diaphragm indica si los desplazamientos de las líneas de pórtico del piso varían
    linealmente entre bordes (como exige un diafragma rígido). Si es false, los pórticos se
    mueven por separado, la relación de bordes no mide torsión e 'irregular' queda en null:
    en ese caso avisa al usuario de que el modelo no tiene diafragma rígido, enséñale
    line_displacements_mm ([coordenada m, desplazamiento mm] por línea) y pregúntale si el
    edificio real lo tiene.
    Límites que hay que decir al usuario: en casos espectrales la deriva de borde se aproxima
    como diferencia de desplazamientos combinados (approximate=true); la torsional debe
    evaluarse con la excentricidad accidental incluida en el caso; y no se revisan las demás
    irregularidades de la norma (retrocesos, discontinuidad de diafragma, ejes no paralelos,
    geométrica), que dependen de la geometría.
    """
    return await on_robot(lambda s: _work_irregularities(s, cases, mass_case))
