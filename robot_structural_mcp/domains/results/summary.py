"""Lectura de resultados agregados: esfuerzos en paneles, envolventes, modos y pisos."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.schema import READ_ONLY, Cases, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection
from .common import DISPLACEMENTS, FORCES, _cases, _check_budget, _modal_case, _results, _supported_nodes
from .modal import modal_mode_extra, modal_table_meta


def _work_panel_forces(s: Session, cases: str, selection: str | None, chosen: list[str]) -> dict[str, Any]:
    om = s.om
    res, status = _results(s)
    case_list = _cases(s, cases)
    ot = om.IRobotObjectType
    panels = s.select(ot.I_OT_PANEL, selection)
    if panels.Count == 0:
        raise ToolError("No hay paneles en la selección; consulta robot_list_panels.")
    case_sel = s.structure.Selections.Create(ot.I_OT_CASE)
    for c in case_list:
        case_sel.AddOne(c["number"])
    params = om.IRobotFeExtremeParams(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_FE_EXTREME_PARAMS))
    params.PanelSel = str(panels.ToText())
    params.CaseSel = str(case_sel.ToText())

    def describe(value: Any) -> dict[str, Any] | None:
        if not value.IsAvailable:
            return None
        return {"value": num(value.Value / 1e3, 3), "node": value.Node, "element": value.Element, "case": value.Case}

    extremes = []
    for component in chosen:
        params.ResultId = getattr(om.IRobotFeResultType, f"I_FRT_DETAILED_{component}")
        extremes.append(
            {
                "component": component,
                "unit": "kN·m/m" if component[0] == "M" else "kN/m",
                "max": describe(res.FiniteElems.MaxValue(params)),
                "min": describe(res.FiniteElems.MinValue(params)),
            }
        )
    return {"results_status": status, "cases": case_list, "panels_count": panels.Count, "extremes": extremes}


async def robot_get_panel_forces(
    cases: Cases,
    selection: Annotated[str | None, Field(description="Paneles: '100', '1to20'. Omitir = todos.")] = None,
    components: Annotated[
        list[Literal["MXX", "MYY", "MXY", "NXX", "NYY", "NXY", "QXX", "QYY"]] | None,
        Field(description="Esfuerzos a evaluar. Omitir = los ocho."),
    ] = None,
) -> dict[str, Any]:
    """Máximo y mínimo de los esfuerzos de placa en paneles con elementos finitos (muros y losas).

    Devuelve {results_status, cases, panels_count, extremes:[{component, unit, max:{value,
    node, element, case}, min:{…}}]}. node es el nudo de la malla (robot_list_nodes da sus
    coordenadas); Robot no dice el panel, así que para saberlo consulta los paneles de uno en uno. Unidades: MXX, MYY, MXY en kN·m/m; NXX, NYY, NXY, QXX, QYY
    en kN/m. Ejes locales de cada panel (x según su definición en Robot). Los paneles de solo
    reparto de cargas (robot_list_panels: calc_model.finite_elements=false) no tienen malla:
    sus valores salen null.
    """
    chosen = list(dict.fromkeys(components or ["MXX", "MYY", "MXY", "NXX", "NYY", "NXY", "QXX", "QYY"]))
    return await on_robot(lambda s: _work_panel_forces(s, cases, selection, chosen))


def _bar_extreme_context(s: Session, number: int, storey_bars: dict[str, Any]) -> dict[str, Any]:
    om = s.om
    ot = om.IRobotObjectType
    bar = om.IRobotBar(s.structure.Bars.Get(number))
    section_type = om.IRobotLabelType.I_LT_BAR_SECTION
    context: dict[str, Any] = {
        "structural_type": enum_name(bar.StructuralType),
        "start_node": bar.StartNode,
        "end_node": bar.EndNode,
    }
    if bar.HasLabel(section_type):
        context["section"] = str(bar.GetLabelName(section_type))
    if not storey_bars:
        for name in s.storey_names():
            storey_bars[name] = s.structure.Selections.CreateByStorey(ot.I_OT_BAR, name)
    context["storey"] = next((name for name, group in storey_bars.items() if group.Contains(number)), None)
    return context


def _work_result_extremes(
    s: Session,
    quantity: str,
    cases: str,
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    chosen: list[str],
) -> dict[str, Any]:
    om = s.om
    res, status = _results(s)
    case_list = _cases(s, cases)
    ot = om.IRobotObjectType
    if quantity == "bar_forces":
        obj_type, elements, prefix, key = ot.I_OT_BAR, bar_selection(s, selection, section, storey, structural_type), "FORCE_BAR", "bar"
    elif quantity == "reactions":
        obj_type, elements, prefix, key = ot.I_OT_NODE, _supported_nodes(s, selection), "REACTION", "node"
    else:
        obj_type, elements, prefix, key = ot.I_OT_NODE, s.select(ot.I_OT_NODE, selection), "DISPLACEMENT_NODE", "node"
    if elements.Count == 0:
        raise ToolError("La selección no contiene ningún elemento; revisa selection, section y storey.")
    case_sel = s.structure.Selections.Create(ot.I_OT_CASE)
    for c in case_list:
        case_sel.AddOne(c["number"])
    params = om.IRobotExtremeParams(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_EXTREME_PARAMS))
    params.Selection.Set(obj_type, elements)
    params.Selection.Set(ot.I_OT_CASE, case_sel)
    params.BarDivision = 11
    storey_bars: dict[str, Any] = {}  # piso -> selección de sus barras, solo si hace falta

    def describe(value: Any, scale: float, digits: int) -> dict[str, Any] | None:
        if not value.IsAvailable:
            return None
        out: dict[str, Any] = {"value": num(value.Value * scale, digits), "case": value.Case}
        if key == "bar":
            out["bar"] = value.Bar
            out["x"] = num(value.Position, 3)
            out.update(_bar_extreme_context(s, value.Bar, storey_bars))
        else:
            out["node"] = value.Node
        return out

    extremes = []
    for component in chosen:
        if component[0] == "U":
            unit, scale, digits = "mm", 1e3, 4
        elif component[0] == "R":
            unit, scale, digits = "rad", 1.0, 7
        else:
            unit, scale, digits = ("kN" if component[0] == "F" else "kN·m"), 1e-3, 3
        params.ValueType = getattr(om.IRobotExtremeValueType, f"I_EVT_{prefix}_{component}")
        extremes.append(
            {
                "component": component,
                "unit": unit,
                "max": describe(res.Extremes.MaxValue(params), scale, digits),
                "min": describe(res.Extremes.MinValue(params), scale, digits),
            }
        )
    return {"results_status": status, "quantity": quantity, "cases": case_list, "elements_count": elements.Count, "extremes": extremes}


async def robot_get_result_extremes(
    quantity: Annotated[
        Literal["bar_forces", "reactions", "node_displacements"],
        Field(description="Qué resultado envolver: esfuerzos en barras, reacciones o desplazamientos de nudos."),
    ],
    cases: Cases,
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    components: Annotated[
        list[Literal["FX", "FY", "FZ", "MX", "MY", "MZ", "UX", "UY", "UZ", "RX", "RY", "RZ"]] | None,
        Field(description="Componentes a evaluar. Omitir = las seis de la magnitud (F/M o U/R)."),
    ] = None,
) -> dict[str, Any]:
    """Máximo y mínimo de cada componente sobre un conjunto de elementos y casos, con su ubicación.

    Es la forma rápida de obtener envolventes (Robot busca internamente). Devuelve
    {results_status, quantity, cases, elements_count, extremes:[{component, unit,
    max:{value, bar|node, case, x?}, min:{value, bar|node, case, x?}}]}.
    Unidades: fuerzas kN, momentos kN·m, desplazamientos mm, giros rad. x = posición
    relativa en la barra (se evalúan 11 estaciones). En bar_forces cada extremo trae además
    structural_type, section, storey, start_node y end_node de la barra, para no tener que
    consultarla aparte. section, storey y structural_type solo aplican a bar_forces (para
    «la columna más cargada» usa structural_type='COLUMN'). En node_displacements se
    incluyen los nudos de la malla de paneles.
    Mismas convenciones de signo que robot_get_bar_forces; en casos espectrales el
    signo no es físico.
    """
    valid = DISPLACEMENTS if quantity == "node_displacements" else FORCES
    chosen = list(dict.fromkeys(components)) if components else list(valid)
    wrong = [c for c in chosen if c not in valid]
    if wrong:
        raise ToolError(f"Componentes no válidas para {quantity}: {wrong}. Admitidas: {list(valid)}.")
    if quantity != "bar_forces" and (section or storey or structural_type):
        raise ToolError("section, storey y structural_type solo se pueden usar con quantity='bar_forces'.")
    return await on_robot(lambda s: _work_result_extremes(s, quantity, cases, selection, section, storey, structural_type, chosen))


def _work_modal_results(s: Session, case: int | None, max_modes: int) -> dict[str, Any]:
    om = s.om
    res, status = _results(s)
    server = s.structure.Cases
    if case is None:
        number = _modal_case(s)
        if number is None:
            raise ToolError("El modelo no tiene ningún caso de análisis modal.")
    else:
        number = case
        if not server.Exist(number):
            raise ToolError(f"No existe el caso {number}. Consulta robot_list_load_cases.")
    robot_case = as_iface(server.Get(number), "IRobotCase", om)
    if enum_name(robot_case.Type) != "SIMPLE":
        raise ToolError(f"El caso {number} es una combinación; indica el caso modal.")
    count = as_iface(robot_case, "IRobotSimpleCase", om).ModesCount
    if count <= 0:
        raise ToolError(f"El caso {number} ('{robot_case.Name}') no tiene modos calculados.")
    eigen, mass = res.Advanced.Eigenvalues, res.Advanced.MassSum
    total = mass.Total(number, count)
    modes = []
    eigen_vals = []
    reach_90: dict[str, int | None] = {"ux": None, "uy": None, "uz": None}
    for mode in range(1, count + 1):
        relative = mass.Relative(number, mode)
        for axis, value in (("ux", relative.UX), ("uy", relative.UY), ("uz", relative.UZ)):
            if reach_90[axis] is None and value >= 90.0:
                reach_90[axis] = mode
        value = eigen.Value(number, mode)
        eigen_vals.append(value)
        if mode > max_modes:
            continue
        current = mass.Current(number, mode)
        freq = float(value.Frequence)
        entry: dict[str, Any] = {
            "mode": mode, "period_s": num(value.Period, 4), "frequency_hz": num(freq, 4),
            "angular_frequency_rad_s": num(2.0 * 3.141592653589793 * freq, 4),
            "mass_ux_pct": num(current.UX, 3), "mass_uy_pct": num(current.UY, 3), "mass_uz_pct": num(current.UZ, 3),
            "cum_ux_pct": num(relative.UX, 3), "cum_uy_pct": num(relative.UY, 3), "cum_uz_pct": num(relative.UZ, 3),
        }
        for ax in ("RX", "RY", "RZ"):
            c_val = getattr(current, ax, None)
            r_val = getattr(relative, ax, None)
            if c_val is not None:
                entry[f"mass_{ax.lower()}_pct"] = num(float(c_val), 3)
            if r_val is not None:
                entry[f"cum_{ax.lower()}_pct"] = num(float(r_val), 3)
        entry.update(modal_mode_extra(value, current, total))
        modes.append(entry)
    last = mass.Relative(number, count)
    return {
        "results_status": status, "case": number, "name": str(robot_case.Name), "modes_count": count,
        "total_mass_t": {"x": num(total.UX / 1e3, 2), "y": num(total.UY / 1e3, 2), "z": num(total.UZ / 1e3, 2)},
        "cumulative_mass_pct": {"ux": num(last.UX, 3), "uy": num(last.UY, 3), "uz": num(last.UZ, 3)},
        "modes_to_90_pct": reach_90,
        **modal_table_meta(s, robot_case, total, eigen_vals),
        "modes": modes,
    }


async def robot_get_modal_results(
    case: Annotated[
        int | None, Field(ge=1, description="Número del caso modal. Omitir = primer caso de análisis modal.")
    ] = None,
    max_modes: Annotated[int, Field(ge=1, le=200, description="Máximo de modos a listar.")] = 30,
) -> dict[str, Any]:
    """Periodos, frecuencias y masa participante por modo (% de la masa total), con acumulados.

    Devuelve {results_status, case, name, modes_count, total_mass_t:{x, y, z},
    cumulative_mass_pct:{ux, uy, uz}, modes_to_90_pct:{ux, uy}, modes:[{mode, period_s,
    frequency_hz, mass_ux_pct, mass_uy_pct, mass_uz_pct, cum_ux_pct, cum_uy_pct, cum_uz_pct}]}.
    cumulative_mass_pct es el acumulado con TODOS los modos calculados (no solo los listados);
    modes_to_90_pct es el primer modo en que el acumulado alcanza 90 % en X y en Y, o null
    si no se alcanza (la NEC-SE-DS exige ≥ 90 % en cada dirección horizontal).
    """
    return await on_robot(lambda s: _work_modal_results(s, case, max_modes))


def _work_storey_results(s: Session, cases: str) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases)
    manager = s.structure.Storeys
    if manager.Count == 0:
        raise ToolError("El modelo no tiene pisos definidos; créalos en Robot para obtener derivas por piso.")
    _check_budget(manager.Count, len(case_list) * 3, "pisos")
    # Sin masas dinámicas, la masa de piso depende del caso (0 en combinaciones): mejor la del modal
    mass_case = _modal_case(s) or case_list[0]["number"]
    storeys = []
    for index in range(1, manager.Count + 1):
        storey = as_iface(manager.Get(index), "IRobotStorey", s.om)
        height = float(storey.Height)
        general = res.Storeys.Values(index, mass_case)
        by_case = []
        for c in case_list:
            moved = res.Storeys.Displacements(index, c["number"])
            forces = res.Storeys.ReducedForces(index, c["number"])
            by_case.append(
                {
                    "case": c["number"], "max_ux_mm": num(moved.MaxUX * 1e3, 3), "max_uy_mm": num(moved.MaxUY * 1e3, 3),
                    "node_max_ux": moved.NodeMaxUX, "node_max_uy": moved.NodeMaxUY,
                    "drift_x_mm": num(moved.DrUX * 1e3, 3), "drift_y_mm": num(moved.DrUY * 1e3, 3),
                    "drift_ratio_x": num(moved.DrUX / height, 6) if height > 0 else None,
                    "drift_ratio_y": num(moved.DrUY / height, 6) if height > 0 else None,
                    "shear_fx_kn": num(forces.FX / 1e3, 2), "shear_fy_kn": num(forces.FY / 1e3, 2),
                    "axial_fz_kn": num(forces.FZ / 1e3, 2),
                }
            )
        storeys.append(
            {
                "name": str(storey.Name), "bottom_level_m": num(storey.Level, 4),
                "height_m": num(height, 4), "mass_t": num(general.Mass / 1e3, 2),
                "center_of_mass": {"x": num(general.G.X, 3), "y": num(general.G.Y, 3), "z": num(general.G.Z, 3)},
                "center_of_rigidity": {"x": num(general.R.X, 3), "y": num(general.R.Y, 3), "z": num(general.R.Z, 3)},
                "by_case": by_case,
            }
        )
    storeys.sort(key=lambda item: item["bottom_level_m"])
    return {"results_status": status, "cases": case_list, "storeys": storeys}


async def robot_get_storey_results(cases: Cases) -> dict[str, Any]:
    """Tabla de pisos de Robot: desplazamientos, derivas, cortantes, masa y centros, por caso.

    Devuelve {results_status, cases, storeys:[{name, bottom_level_m, height_m, mass_t,
    center_of_mass:{x, y, z}, center_of_rigidity:{x, y, z}, by_case:[{case, max_ux_mm,
    max_uy_mm, node_max_ux, node_max_uy, drift_x_mm, drift_y_mm, drift_ratio_x, drift_ratio_y,
    shear_fx_kn, shear_fy_kn, axial_fz_kn}]}]} de abajo hacia arriba.
    drift_* es el 'dr' que Robot calcula para ese caso, SIN amplificar; drift_ratio = dr / altura
    del piso. Para verificar una norma hay que aplicar sus factores (NEC-SE-DS: ΔM = 0.75·R·ΔE,
    límite 0.02 en hormigón) y, si el espectro se cargó elástico y la reducción está en las
    combinaciones, ese mismo factor. shear_* es el cortante acumulado del piso (en el primero,
    el cortante basal). mass_t y los centros se leen del caso modal si existe (si no, del
    primer caso pedido; en una combinación Robot da masa 0). Requiere pisos definidos.
    """
    return await on_robot(lambda s: _work_storey_results(s, cases))


def register_summary(mcp: MCPServer) -> None:
    """Registra paneles, envolventes, resultados modales y tabla de pisos."""
    mcp.tool(name="robot_get_panel_forces", title="Esfuerzos en paneles (máximos)", annotations=READ_ONLY)(robot_get_panel_forces)
    mcp.tool(name="robot_get_result_extremes", title="Máximos y mínimos (envolvente)", annotations=READ_ONLY)(robot_get_result_extremes)
    mcp.tool(name="robot_get_modal_results", title="Modos de vibración y masas participantes", annotations=READ_ONLY)(robot_get_modal_results)
    mcp.tool(name="robot_get_storey_results", title="Resultados por piso: derivas y cortantes", annotations=READ_ONLY)(robot_get_storey_results)
