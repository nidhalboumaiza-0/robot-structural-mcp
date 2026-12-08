"""Herramientas de escritura del dominio de cargas: casos, cargas, combinaciones y borrado."""

from __future__ import annotations

from typing import Annotated, Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import enum_name
from ...core.guard import _delete_created, _execute, _explicit_numbers, _free_numbers, _resolve
from ...core.labels import generated_records
from ...core.schema import OVERWRITE, WRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection
from ...engineering.nec import nec_combinations
from . import bar_loads, panel_loads, special_loads
from .models import (
    NATURES,
    BarMomentLoad,
    BarPointLoad,
    BarThermalLoad,
    BarTrapezoidLoad,
    BarUniformLoad,
    CladdingUniformLoad,
    CombinationIn,
    LoadIn,
    Nature,
    NodeDisplacementLoad,
    NodeForceLoad,
    PanelContourLoad,
    PanelHydrostaticLoad,
    PanelLinearLoad,
    PanelPointLoad,
    PanelUniformLoad,
    SelfWeightLoad,
    case_table,
)


def _combinations(s: Session, combinations: list[CombinationIn], dry_run: bool, *, tool: str = "robot_create_combinations") -> dict[str, Any]:
    """Valida y crea combinaciones lineales (robot_create_combinations y robot_create_nec_combinations)."""
    om = s.om
    server = s.structure.Cases
    table = case_table(s)
    names = {name.strip().lower() for name, _ in table.values()}
    reserved = _explicit_numbers(combinations, server, "casos", "No se sobrescriben casos.")
    take = _free_numbers(server, reserved)
    to_create = []
    for combo in combinations:
        if combo.name.lower() in names:
            raise ToolError(f"Ya existe un caso o combinación llamado '{combo.name}'. Usa otro nombre.")
        names.add(combo.name.lower())
        missing = [f.case for f in combo.factors if f.case not in table]
        if missing:
            raise ToolError(f"La combinación '{combo.name}' usa casos que no existen: {missing}.")
        if any(f.factor == 0 for f in combo.factors):
            raise ToolError(f"La combinación '{combo.name}' tiene un factor 0.")
        if len({f.case for f in combo.factors}) != len(combo.factors):
            raise ToolError(f"La combinación '{combo.name}' repite un caso.")
        to_create.append(
            {
                "number": combo.number or take(),
                "name": combo.name,
                "type": combo.type,
                "nature": combo.nature,
                "expression": " + ".join(f"{f.factor:g}·{table[f.case][0]}" for f in combo.factors),
                "factors": [f.model_dump() for f in combo.factors],
            }
        )
    created_numbers: list[int] = []

    def apply() -> dict[str, Any]:
        created = 0
        for item in to_create:
            made = server.CreateCombination(
                item["number"],
                item["name"],
                getattr(om.IRobotCombinationType, f"I_CBT_{item['type']}"),
                getattr(om.IRobotCaseNature, NATURES[item["nature"]]),
                om.IRobotCaseAnalizeType.I_CAT_COMB,
            )
            if server.Exist(item["number"]):
                created_numbers.append(item["number"])
            for factor in item["factors"]:
                made.CaseFactors.New(factor["case"], factor["factor"])
            created += int(made.CaseFactors.Count) == len(item["factors"])
        if created != len(to_create):
            raise ToolError(f"Robot confirmó {created} de {len(to_create)} combinaciones; revísalas en Robot.")
        return {"created": created}

    return _execute(
        s,
        dry_run=dry_run,
        discard_results=False,
        plan={"to_create": to_create},
        apply=apply,
        affects_results=False,
        tool=tool,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_CASE, created_numbers),
    )


def _work_create_load_case(
    s: Session, name: str, nature: Nature, number: int | None, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om, server = s.om, s.structure.Cases
    table = case_table(s)
    if number is not None and number in table:
        raise ToolError(f"Ya existe el caso {number} ('{table[number][0]}'). Usa otro número u omítelo.")
    same = [n for n, (existing, _) in table.items() if existing.strip().lower() == name.lower()]
    if same:
        raise ToolError(f"Ya existe un caso llamado '{name}' (número {same[0]}). Usa otro nombre.")
    chosen = number or _free_numbers(server, set())()
    plan = {"case": {"number": chosen, "name": name, "nature": nature}}
    created_numbers: list[int] = []

    def apply() -> dict[str, Any]:
        server.CreateSimple(chosen, name, getattr(om.IRobotCaseNature, NATURES[nature]), om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR)
        if not server.Exist(chosen):
            raise ToolError(f"Robot no creó el caso {chosen}.")
        created_numbers.append(chosen)
        return {}

    return _execute(
        s,
        tool="robot_create_load_case",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_CASE, created_numbers),
    )


async def robot_create_load_case(
    name: Annotated[str, Field(min_length=1, max_length=60, description="Nombre del caso, p. ej. 'Carga Muerta'.")],
    nature: Annotated[Nature, Field(description="Naturaleza: PERMANENT (muerta), LIVE (viva), WIND, SNOW, SEISMIC…")],
    number: Annotated[int | None, Field(ge=1, description="Número de caso. Omitir = siguiente libre.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea un caso de carga simple de análisis estático lineal, vacío.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, case:{number, name,
    nature}, next_step? | results_status_after}. Añádele cargas con robot_add_loads. No crea
    casos modales ni espectrales (se definen en Robot).
    """
    return await on_robot(lambda s: _work_create_load_case(s, name, nature, number, dry_run, discard_results))


def _record_writer(records: Any, kind: Any, values: dict[Any, float], targets: Any | None) -> Callable[[], None]:
    def write() -> None:
        record = records.Get(records.New(kind))
        for key, value in values.items():
            record.SetValue(int(key), value)
        if targets is not None:
            record.Objects.Add(targets)

    return write


def _prepare_load(s: Session, records: Any, load: LoadIn) -> tuple[dict[str, Any], Callable[[], int]]:
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    if isinstance(load, SelfWeightLoad):
        dead = om.IRobotDeadRecordValues
        w = _record_writer(records, kinds.I_LRT_DEAD, {dead.I_DRV_ENTIRE_STRUCTURE: 1.0, dead.I_DRV_Z: -load.factor}, None)
        return (
            {"type": "self_weight", "factor": load.factor, "direction": "-Z", "objects": "toda la estructura"},
            lambda w=w: (w(), 1)[1],
        )
    if isinstance(load, NodeForceLoad):
        force = om.IRobotNodeForceRecordValues
        values = {
            force.I_NFRV_FX: load.fx_kn, force.I_NFRV_FY: load.fy_kn, force.I_NFRV_FZ: load.fz_kn,
            force.I_NFRV_CX: load.mx_knm, force.I_NFRV_CY: load.my_knm, force.I_NFRV_CZ: load.mz_knm,
        }  # fmt: skip
        if not any(values.values()):
            raise ToolError("Una carga 'node_force' tiene todas sus componentes en cero.")
        targets, count, not_found = _resolve(s, ot.I_OT_NODE, load.nodes, "nudos")
        desc = {**load.model_dump(exclude={"nodes"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}
        w = _record_writer(records, kinds.I_LRT_NODE_FORCE, {k: v * 1e3 for k, v in values.items() if v}, targets)
        return desc, lambda w=w: (w(), 1)[1]
    if isinstance(load, (PanelUniformLoad, CladdingUniformLoad)):
        return panel_loads.prepare_surface_uniform(s, records, load)
    if isinstance(load, BarUniformLoad):
        uniform = om.IRobotBarUniformRecordValues
        values = {uniform.I_BURV_PX: load.px_kn_m, uniform.I_BURV_PY: load.py_kn_m, uniform.I_BURV_PZ: load.pz_kn_m}
        if not any(values.values()):
            raise ToolError("Una carga 'bar_uniform' tiene todas sus componentes en cero.")
        targets, count, not_found = _resolve(s, ot.I_OT_BAR, load.bars, "barras")
        scaled = {k: v * 1e3 for k, v in values.items() if v}
        if load.local:
            scaled[uniform.I_BURV_LOCAL] = 1.0
        desc = {**load.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}
        w = _record_writer(records, kinds.I_LRT_BAR_UNIFORM, scaled, targets)
        return desc, lambda w=w: (w(), 1)[1]
    dispatch: dict[type[Any], Callable[[], tuple[dict[str, Any], Callable[[], int]]]] = {
        BarPointLoad: lambda: bar_loads.prepare_bar_point(s, records, load, _record_writer),  # type: ignore[arg-type]
        BarTrapezoidLoad: lambda: bar_loads.prepare_bar_trapezoid(s, records, load),  # type: ignore[arg-type]
        BarMomentLoad: lambda: bar_loads.prepare_bar_moment(s, records, load),  # type: ignore[arg-type]
        BarThermalLoad: lambda: bar_loads.prepare_bar_thermal(s, records, load),  # type: ignore[arg-type]
        PanelContourLoad: lambda: panel_loads.prepare_panel_contour(s, records, load),  # type: ignore[arg-type]
        PanelLinearLoad: lambda: panel_loads.prepare_panel_linear(s, records, load),  # type: ignore[arg-type]
        PanelPointLoad: lambda: panel_loads.prepare_panel_point(s, records, load),  # type: ignore[arg-type]
        PanelHydrostaticLoad: lambda: special_loads.prepare_panel_hydrostatic(s, records, load),  # type: ignore[arg-type]
        NodeDisplacementLoad: lambda: special_loads.prepare_node_displacement(s, records, load),  # type: ignore[arg-type]
    }
    return dispatch[type(load)]()


def _work_add_loads(s: Session, case: int, loads: list[LoadIn], dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om = s.om
    table = case_table(s)
    if case not in table:
        raise ToolError(f"No existe el caso {case}. Consulta robot_list_load_cases o créalo.")
    robot_case = s.structure.Cases.Get(case)
    if table[case][1] != "SIMPLE" or enum_name(robot_case.AnalizeType) != "STATIC_LINEAR":
        raise ToolError(f"El caso {case} ('{table[case][0]}') no es un caso simple estático; no admite estas cargas.")
    records = om.IRobotSimpleCase(robot_case).Records

    def user_records() -> int:  # sin las que Robot genera al repartir paneles: cambian al modificar
        return int(records.Count) - len(generated_records(om, records))

    raw_before = int(records.Count)
    before = user_records()
    prepared = [_prepare_load(s, records, load) for load in loads]
    described = [item[0] for item in prepared]
    writers = [item[1] for item in prepared]
    plan = {"case": {"number": case, "name": table[case][0]}, "records_before": before, "loads": described}

    def apply() -> dict[str, Any]:
        expected = sum(write() for write in writers)
        after = user_records()
        if after != before + expected:
            raise ToolError(f"El caso tiene {after} cargas y se esperaban {before + expected}; revísalo en Robot.")
        return {"records_after": after}

    def rollback() -> list[int]:
        removed = []
        for idx in range(int(records.Count), raw_before, -1):
            records.Delete(idx)
            removed.append(idx)
        return removed

    return _execute(
        s, tool="robot_add_loads", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback
    )


async def robot_add_loads(
    case: Annotated[int, Field(ge=1, description="Número de un caso simple estático (ver robot_list_load_cases).")],
    loads: Annotated[
        list[LoadIn],
        Field(
            min_length=1,
            max_length=100,
            description="Cargas a añadir. type: 'self_weight' (peso propio), 'node_force' (fuerza/momento en nudos, kN y kN·m), "
            "'bar_uniform' (carga repartida en barras, kN/m) o 'panel_uniform' (carga superficial en paneles, kN/m²). "
            "Ejes globales; Z negativo = hacia abajo.",
        ),
    ],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Añade cargas a un caso simple existente. No modifica ni borra las cargas que ya tenga.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, case:{number, name},
    records_before, loads:[{type, objects?, objects_count?, valores…}], next_step? | records_after,
    results_status_after}. records_* cuentan solo las cargas del usuario: si los paneles son de
    reparto, Robot genera además las cargas sobre las vigas al calcular. Tras aplicar, comprueba
    el total con robot_get_reactions una vez recalculado.
    """
    return await on_robot(lambda s: _work_add_loads(s, case, loads, dry_run, discard_results))


async def robot_create_combinations(
    combinations: Annotated[list[CombinationIn], Field(min_length=1, max_length=50, description="Combinaciones a crear.")],
    dry_run: DryRun = True,
) -> dict[str, Any]:
    """Crea combinaciones manuales (lineales) con sus factores por caso. No invalida resultados.

    Devuelve {dry_run, applied, results_status_before, invalidates_results:false, to_create:[{number,
    name, type, nature, expression, factors}], next_step? | created, results_status_after}.
    Robot calcula las combinaciones al vuelo, así que quedan disponibles sin recalcular si los
    casos que usan ya tienen resultados. Falla sin crear nada si un caso no existe o un nombre
    o número ya está usado. Las combinaciones de norma (NEC, ACI) hay que darlas ya desarrolladas.
    """
    return await on_robot(lambda s: _combinations(s, combinations, dry_run, tool="robot_create_combinations"))


async def robot_create_nec_combinations(
    dead: Annotated[list[int], Field(min_length=1, max_length=20, description="Casos de carga muerta D (peso propio y sobrecarga permanente); se suman.")],
    live: Annotated[list[int], Field(max_length=20, description="Casos de carga viva L; se suman.")] = [],  # noqa: B006
    roof_live: Annotated[list[int], Field(max_length=20, description="Casos de carga viva de cubierta Lr (o granizo); se suman.")] = [],  # noqa: B006
    wind: Annotated[list[int], Field(max_length=8, description="Casos de viento W; cada uno entra por separado.")] = [],  # noqa: B006
    seismic_x: Annotated[list[int], Field(max_length=6, description="Casos sísmicos en X (estático o espectral); cada uno por separado.")] = [],  # noqa: B006
    seismic_y: Annotated[list[int], Field(max_length=6, description="Casos sísmicos en Y; cada uno por separado.")] = [],  # noqa: B006
    seismic_live_factor: Annotated[
        float, Field(ge=0.5, le=1.0, description="Factor de L en 1.2D+E+L: 1.0, o 0.5 donde la NEC lo permite (L ≤ 4.8 kN/m², salvo garajes y lugares de reunión).")
    ] = 1.0,
    seismic_scale_x: Annotated[
        float, Field(gt=0, le=100, description="Escala de los casos sísmicos X (p. ej. I·g/R, o el ajuste al cortante estático). 1 = el caso ya está escalado.")
    ] = 1.0,
    seismic_scale_y: Annotated[float, Field(gt=0, le=100, description="Escala de los casos sísmicos Y; igual que seismic_scale_x.")] = 1.0,
    both_signs: Annotated[bool, Field(description="true = cada sismo con + y − (los espectrales no tienen signo físico).")] = True,
    orthogonal: Annotated[bool, Field(description="true = 100 % de una dirección + 30 % de la otra, emparejando seismic_x[i] con seismic_y[i].")] = False,
    service: Annotated[bool, Field(description="true = añadir la combinación de servicio D+L (SLS) para flechas.")] = True,
    prefix: Annotated[str, Field(min_length=1, max_length=10, description="Prefijo del nombre de cada combinación.")] = "NEC",
    dry_run: DryRun = True,
) -> dict[str, Any]:
    """Genera y crea las combinaciones LRFD de la NEC-SE-CG §3.4.3 a partir de los casos indicados.

    1.4D · 1.2D+1.6L+0.5Lr · 1.2D+1.6Lr+(L o 0.5W) · 1.2D+W+L+0.5Lr · 1.2D±E+L · 0.9D±W ·
    0.9D±E, más D+L de servicio. Las categorías vacías se omiten. Devuelve lo mismo que
    robot_create_combinations: {dry_run, applied, …, to_create:[{number, name, type, nature,
    expression, factors}], next_step? | created}. El nombre lleva el número de caso (E7 = caso
    7). Si la escala del espectro (I·g/R, ajuste al cortante estático) no está en los casos
    sísmicos sino en las combinaciones, pásala en seismic_scale_x/y: multiplica el factor de cada
    caso sísmico, también en el 30 % ortogonal. Es un dato del proyecto; si no lo sabes, pregunta
    o copia el de las combinaciones existentes (robot_list_combinations). No invalida resultados. Falla sin crear nada si ya existe una combinación con el mismo nombre
    (cambia prefix) o si un caso no existe.
    """
    try:
        raw_combos = nec_combinations(
            dead, live, roof_live, wind, seismic_x, seismic_y,
            seismic_live_factor=seismic_live_factor, seismic_scale_x=seismic_scale_x, seismic_scale_y=seismic_scale_y, both_signs=both_signs, orthogonal=orthogonal, service=service, prefix=prefix,
        )  # fmt: skip
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    combos = [CombinationIn.model_validate(item) for item in raw_combos]
    if len(combos) > 80:
        raise ToolError(f"Saldrían {len(combos)} combinaciones (máximo 80). Usa menos casos de viento o sismo, o orthogonal=false.")
    return await on_robot(lambda s: _combinations(s, combos, dry_run, tool="robot_create_nec_combinations"))


def _work_delete_loads(s: Session, case: int, indexes: list[int], dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om = s.om
    table = case_table(s)
    if case not in table:
        raise ToolError(f"No existe el caso {case}. Consulta robot_list_load_cases.")
    if table[case][1] != "SIMPLE":
        raise ToolError(f"El caso {case} es una combinación; no tiene cargas propias.")
    records = om.IRobotSimpleCase(s.structure.Cases.Get(case)).Records
    generated = generated_records(om, records)
    wrong = sorted({i for i in indexes if not 1 <= i <= records.Count})
    if wrong:
        raise ToolError(f"El caso {case} no tiene las cargas {wrong} (tiene {records.Count}). Consulta robot_list_loads.")
    robot_made = sorted(set(indexes) & generated)
    if robot_made:
        raise ToolError(f"Las cargas {robot_made} las genera Robot al repartir paneles; borra la carga del panel.")
    doomed = sorted(set(indexes), reverse=True)  # de atrás adelante: los índices se corren al borrar
    listed = []
    for index in sorted(doomed):
        record = records.Get(index)
        try:
            objects = canonical_selection(str(record.Objects.ToText())) or None
        except Exception:  # registro sin elementos (espectro)
            objects = None
        listed.append({"index": index, "type": enum_name(record.Type), "objects": objects})
    before = int(records.Count) - len(generated)
    plan = {"case": {"number": case, "name": table[case][0]}, "records_before": before, "to_delete": listed}

    def apply() -> dict[str, Any]:
        for index in doomed:
            records.Delete(index)
        after = int(records.Count) - len(generated_records(om, records))
        if after != before - len(doomed):
            raise ToolError(f"El caso tiene {after} cargas y se esperaban {before - len(doomed)}; revísalo en Robot.")
        return {"records_after": after}

    return _execute(s, tool="robot_delete_loads", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply)


async def robot_delete_loads(
    case: Annotated[int, Field(ge=1, description="Número del caso simple.")],
    indexes: Annotated[list[int], Field(min_length=1, max_length=100, description="Campo 'index' de las cargas en robot_list_loads.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Borra cargas (registros) de un caso por su índice. NO hay deshacer.

    Consulta antes robot_list_loads para obtener los índices: cambian tras cada borrado, así que
    vuelve a listar antes de borrar otra vez. Devuelve {dry_run, applied, results_status_before,
    invalidates_results, case:{number, name}, records_before, to_delete:[{index, type, objects}],
    next_step? | records_after, results_status_after}. Se niega a borrar las cargas que Robot
    genera al repartir paneles (desaparecen solas al borrar la carga del panel).
    """
    return await on_robot(lambda s: _work_delete_loads(s, case, indexes, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura de casos, cargas y combinaciones."""
    mcp.tool(name="robot_create_load_case", title="Crear caso de carga", annotations=WRITE)(robot_create_load_case)
    mcp.tool(name="robot_add_loads", title="Añadir cargas a un caso", annotations=WRITE)(robot_add_loads)
    mcp.tool(name="robot_create_combinations", title="Crear combinaciones de carga", annotations=WRITE)(robot_create_combinations)
    mcp.tool(name="robot_create_nec_combinations", title="Crear las combinaciones NEC-SE-CG", annotations=WRITE)(robot_create_nec_combinations)
    mcp.tool(name="robot_delete_loads", title="Borrar cargas de un caso", annotations=OVERWRITE)(robot_delete_loads)
