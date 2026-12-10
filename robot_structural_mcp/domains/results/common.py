"""Utilidades compartidas para lectura de resultados y control de presupuesto COM."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import as_iface
from ...core.connection import READ_ONLY as READ_ONLY_MODE
from ...core.formatting import enum_name, num
from ...core.labels import project_labels
from ...core.session import Session, parse_selection

MAX_CASES = 30
MAX_READS = 600  # lecturas de resultado por llamada (~10 ms cada una por COM)

FORCES = ("FX", "FY", "FZ", "MX", "MY", "MZ")
DISPLACEMENTS = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def _force_dict(data: Any) -> dict[str, float]:
    """FX..MZ de Robot (N, N·m) -> fx_kn..mz_knm."""
    return {
        f"{name.lower()}_{'kn' if name[0] == 'F' else 'knm'}": num(getattr(data, name) / 1e3, 3) for name in FORCES
    }


def _displacement_dict(data: Any) -> dict[str, float]:
    """UX..RZ de Robot (m, rad) -> ux_mm..rz_rad."""
    out: dict[str, float] = {}
    for name in DISPLACEMENTS:
        if name[0] == "U":
            out[f"{name.lower()}_mm"] = num(getattr(data, name) * 1e3, 4)
        else:
            out[f"{name.lower()}_rad"] = num(getattr(data, name), 7)
    return out


def _results(s: Session) -> tuple[Any, str]:
    """Servidor de resultados y su estado; falla con una instrucción clara si no hay resultados."""
    res = s.structure.Results
    status = enum_name(res.Status)
    if not res.Available:
        how = (
            "Calcula en Robot (Análisis > Calcular) y reintenta; este servidor está en solo lectura."
            if READ_ONLY_MODE
            else "Calcula con robot_run_calculation (pide antes permiso al usuario) o en Robot (Análisis > Calcular) y reintenta."
        )
        if status == "OUT_OF_DATE":  # Robot no entrega resultados caducados por la API
            raise ToolError(f"Los resultados están desactualizados: el modelo cambió después del último cálculo. {how}")
        raise ToolError(f"El modelo no tiene resultados. {how}")
    return res, status


def _cases(s: Session, text: str, strict: bool = False) -> list[dict[str, Any]]:
    """'5 101to108' -> [{number, name, analysis}] de los casos que existen.

    strict=True (verificaciones): falla si alguno de los pedidos no existe, en vez de omitirlo.
    """
    numbers: dict[int, None] = {}
    for first, last, step in parse_selection(text):
        if (last - first) // step > 5000:
            raise ToolError(f"El rango de casos {first}-{last} es demasiado amplio.")
        numbers.update(dict.fromkeys(range(first, last + 1, step)))
    server = s.structure.Cases
    out = []
    for number in numbers:
        if server.Exist(number):
            case = as_iface(server.Get(number), "IRobotCase", getattr(s, "om", None))
            out.append({"number": number, "name": str(case.Name), "analysis": enum_name(case.AnalizeType)})
    if not out:
        raise ToolError(f"Ninguno de los casos '{text}' existe. Consulta los números con robot_list_load_cases.")
    missing = sorted(set(numbers) - {c["number"] for c in out})
    if strict and missing:
        raise ToolError(f"No existen los casos {missing}. Consulta robot_list_load_cases.")
    if len(out) > MAX_CASES:
        raise ToolError(f"Demasiados casos ({len(out)}); el máximo por llamada es {MAX_CASES}.")
    return out


def _modal_case(s: Session) -> int | None:
    """Número del primer caso de análisis modal, o None si el modelo no tiene."""
    col = s.structure.Cases.GetAll()
    for i in range(1, col.Count + 1):
        case = as_iface(col.Get(i), "IRobotCase", getattr(s, "om", None))
        if enum_name(case.AnalizeType) == "DYNAMIC_MODAL":
            return int(case.Number)
    return None


def _check_budget(elements: int, per_element: int, what: str) -> None:
    reads = elements * per_element
    if reads > MAX_READS:
        allowed = max(1, MAX_READS // per_element)
        raise ToolError(
            f"La consulta pide {reads} lecturas ({elements} {what} × {per_element}) y el máximo es {MAX_READS}. "
            f"Usa limit ≤ {allowed}, menos casos, o robot_get_result_extremes si buscas máximos."
        )


def _supported_nodes(s: Session, selection: str | None) -> Any:
    om = s.om
    node, support = om.IRobotObjectType.I_OT_NODE, om.IRobotLabelType.I_LT_SUPPORT
    factory = s.structure.Selections
    supported = factory.Create(node)
    for label in project_labels(s, support, only_used=False):
        supported.Add(factory.CreateByLabel(node, support, label.Name))
    if selection and selection.strip():
        chosen = s.select(node, selection)
        chosen.And(supported)
        return chosen
    return supported
