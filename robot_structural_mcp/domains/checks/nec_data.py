"""Lectura de datos por piso y desplazamientos nodales por línea de pórtico para NEC-SE-DS."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.api import as_iface
from ...core.session import Session
from ...engineering.nec import LEVEL_TOLERANCE_M, NODES_PER_LINE
from ..results.common import MAX_READS


class ScaledCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case: int = Field(ge=1, description="Número del caso sísmico (ver robot_list_load_cases).")
    scale: float = Field(
        default=1.0,
        gt=0,
        description="Factor que lleva los resultados del caso al nivel de diseño reducido. 1.0 si el espectro "
        "ya se cargó reducido; si se cargó elástico, el factor con que ese caso entra en las combinaciones "
        "(ver robot_list_combinations), que equivale a I/(R·ΦP·ΦE) por el ajuste de unidades.",
    )


ScaledCases = Annotated[
    list[ScaledCase],
    Field(min_length=1, max_length=10, description="Casos sísmicos a verificar, cada uno con su factor de escala."),
]


def storey_raw(s: Session, res: Any, case_numbers: list[int], mass_case: int | None = None) -> list[dict[str, Any]]:
    """Tabla de pisos en unidades de la API (m, N, kg), de abajo hacia arriba.

    La masa de piso que da Robot depende del caso consultado cuando el modelo no tiene masas
    dinámicas definidas, así que se lee de `mass_case` (por defecto, el primer caso).
    """
    manager = s.structure.Storeys
    if manager.Count == 0:
        raise ToolError("El modelo no tiene pisos definidos; créalos en Robot para poder verificar por piso.")
    if manager.Count * len(case_numbers) * 2 > MAX_READS:
        raise ToolError("Demasiados pisos × casos para una sola llamada; verifica menos casos cada vez.")
    rows = []
    for index in range(1, manager.Count + 1):
        storey = as_iface(manager.Get(index), "IRobotStorey", s.om)
        height = float(storey.Height)
        by_case = {}
        for number in case_numbers:
            moved = res.Storeys.Displacements(index, number)
            forces = res.Storeys.ReducedForces(index, number)
            by_case[number] = {
                "dr_x": abs(moved.DrUX),
                "dr_y": abs(moved.DrUY),
                "v_x": abs(forces.FX),
                "v_y": abs(forces.FY),
                "p": abs(forces.FZ),
            }
        rows.append(
            {
                "name": str(storey.Name),
                "level": float(storey.Level),
                "top": float(storey.Level) + height,
                "height": height,
                "mass": float(res.Storeys.Values(index, mass_case or case_numbers[0]).Mass),
                "by_case": by_case,
            }
        )
    rows.sort(key=lambda row: row["level"])
    return rows


def level_nodes(s: Session, rows: list[dict[str, Any]]) -> list[list[tuple[int, float, float]]]:
    """Nudos (número, X, Y) de cada nivel: la base del primer piso y el techo de cada piso."""
    om = s.om
    levels = [rows[0]["level"]] + [row["top"] for row in rows]
    col = s.structure.Nodes.GetMany(s.select(om.IRobotObjectType.I_OT_NODE))
    by_level: list[list[tuple[int, float, float]]] = [[] for _ in levels]
    for i in range(1, col.Count + 1):
        node = om.IRobotNode(col.Get(i))
        for index, level in enumerate(levels):
            if abs(node.Z - level) <= LEVEL_TOLERANCE_M:
                by_level[index].append((int(node.Number), float(node.X), float(node.Y)))
                break
    return by_level


def frame_lines(
    res: Any, by_level: list[list[tuple[int, float, float]]], case: int, axis: str, reads: int
) -> tuple[list[list[tuple[float, float]] | None], int]:
    """Por nivel, desplazamiento medio (m) de cada línea de pórtico paralela a `axis`: [(coordenada, valor)].

    None en los niveles con menos de dos líneas. Devuelve también las lecturas acumuladas.
    """
    displacements = res.Nodes.Displacements
    component = "UX" if axis == "x" else "UY"
    out: list[list[tuple[float, float]] | None] = []
    for nodes in by_level:
        groups: dict[float, list[int]] = {}
        for n, x, y in nodes:
            groups.setdefault(round(y if axis == "x" else x, 2), []).append(n)
        if len(groups) < 2 or max(groups) - min(groups) < 0.5:
            out.append(None)
            continue
        lines = []
        for coordinate in sorted(groups):
            sample = groups[coordinate][:NODES_PER_LINE]
            reads += len(sample)
            if reads > MAX_READS:
                raise ToolError("Demasiados nudos × casos para una sola llamada; verifica menos casos cada vez.")
            values = [getattr(displacements.Value(n, case), component) for n in sample]
            lines.append((coordinate, sum(values) / len(values)))
        out.append(lines)
    return out, reads
