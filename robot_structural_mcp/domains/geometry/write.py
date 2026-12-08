"""Herramientas de creación y borrado de elementos: nudos, barras, paneles y borrado."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute, _explicit_numbers, _free_numbers, _resolve
from ...core.schema import OVERWRITE, WRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NodeIn(_Strict):
    x: float = Field(description="Coordenada global X en m.")
    y: float = Field(description="Coordenada global Y en m.")
    z: float = Field(description="Coordenada global Z en m.")
    number: int | None = Field(default=None, ge=1, description="Número de nudo. Omitir = siguiente libre.")


class BarIn(_Strict):
    start_node: int = Field(ge=1, description="Nudo inicial (debe existir).")
    end_node: int = Field(ge=1, description="Nudo final (debe existir).")
    number: int | None = Field(default=None, ge=1, description="Número de barra. Omitir = siguiente libre.")
    section: str | None = Field(default=None, description="Sección existente a asignar (ver robot_list_sections).")


class PointIn(_Strict):
    x: float
    y: float
    z: float


def _work_create_nodes(s: Session, nodes: list[NodeIn], dry_run: bool, discard_results: bool) -> dict[str, Any]:
    server = s.structure.Nodes
    reserved = _explicit_numbers(nodes, server, "nudos", "Crear un nudo con un número existente le cambiaría las coordenadas.")
    take = _free_numbers(server, reserved)
    seen: set[tuple[float, float, float]] = set()
    to_create, existing = [], []
    for node in nodes:
        key = (round(node.x, 6), round(node.y, 6), round(node.z, 6))
        if key in seen:
            raise ToolError(f"Coordenadas repetidas en la petición: {key}.")
        seen.add(key)
        found = int(server.FindXYZ(node.x, node.y, node.z))
        entry = {"x": key[0], "y": key[1], "z": key[2]}
        if found:
            existing.append({"number": found, **entry})
        else:
            to_create.append({"number": node.number or take(), **entry})
    created_numbers: list[int] = []

    def apply() -> dict[str, Any]:
        for item in to_create:
            server.Create(item["number"], item["x"], item["y"], item["z"])
            if server.Exist(item["number"]):
                created_numbers.append(item["number"])
        verified = 0
        for item in to_create:
            if server.Exist(item["number"]):
                made = s.om.IRobotNode(server.Get(item["number"]))
                verified += math.dist((made.X, made.Y, made.Z), (item["x"], item["y"], item["z"])) < 1e-6
        if verified != len(to_create):
            raise ToolError(f"Robot confirmó {verified} de {len(to_create)} nudos; revisa el modelo antes de seguir.")
        return {"created": verified}

    return _execute(
        s,
        tool="robot_create_nodes",
        dry_run=dry_run,
        discard_results=discard_results,
        plan={"to_create": to_create, "already_existing": existing},
        apply=apply,
        affects_results=bool(to_create),
        rollback=lambda: _delete_created(s, s.om.IRobotObjectType.I_OT_NODE, created_numbers),
    )


async def robot_create_nodes(
    nodes: Annotated[list[NodeIn], Field(min_length=1, max_length=500, description="Nudos a crear.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea nudos por coordenadas (m). Nunca mueve ni renumera nudos existentes.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, to_create:[{number,
    x, y, z}], already_existing:[{number, x, y, z}], next_step? | created, results_status_after}.
    Si en unas coordenadas ya hay un nudo, no se duplica: aparece en already_existing con su
    número, para usarlo al crear barras. Un número explícito que ya exista es un error.
    """
    return await on_robot(lambda s: _work_create_nodes(s, nodes, dry_run, discard_results))


def _plan_bars(s: Session, bars: list[BarIn]) -> list[dict[str, Any]]:
    om, server, nodes = s.om, s.structure.Bars, s.structure.Nodes
    section_type = om.IRobotLabelType.I_LT_BAR_SECTION
    reserved = _explicit_numbers(bars, server, "barras", "No se sobrescriben barras.")
    needed = {n for bar in bars for n in (bar.start_node, bar.end_node)}
    missing = sorted(n for n in needed if not nodes.Exist(n))
    if missing:
        raise ToolError(f"No existen los nudos {missing}. Créalos antes con robot_create_nodes.")
    for name in {bar.section for bar in bars if bar.section}:
        if not s.structure.Labels.Exist(section_type, name):
            raise ToolError(f"No existe la sección '{name}'. Consulta robot_list_sections o defínela antes.")
    pairs: dict[frozenset[int], int] = {}
    col = server.GetAll()
    for i in range(1, col.Count + 1):
        bar = om.IRobotBar(col.Get(i))
        pairs[frozenset((int(bar.StartNode), int(bar.EndNode)))] = int(bar.Number)
    coords = {n: (node.X, node.Y, node.Z) for n in needed for node in (om.IRobotNode(nodes.Get(n)),)}
    take = _free_numbers(server, reserved)
    to_create = []
    for bar in bars:
        if bar.start_node == bar.end_node:
            raise ToolError(f"Barra con el mismo nudo inicial y final ({bar.start_node}).")
        key = frozenset((bar.start_node, bar.end_node))
        if key in pairs:
            origin = f"la barra {pairs[key]}" if pairs[key] else "otra barra de esta misma petición"
            raise ToolError(f"Entre los nudos {bar.start_node} y {bar.end_node} ya existe {origin}; no se duplica.")
        pairs[key] = 0
        entry: dict[str, Any] = {
            "number": bar.number or take(),
            "start_node": bar.start_node,
            "end_node": bar.end_node,
            "length_m": num(math.dist(coords[bar.start_node], coords[bar.end_node]), 4),
        }
        if bar.section:
            entry["section"] = bar.section
        to_create.append(entry)
    return to_create


def _work_create_bars(s: Session, bars: list[BarIn], dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om, server = s.om, s.structure.Bars
    section_type = om.IRobotLabelType.I_LT_BAR_SECTION
    to_create = _plan_bars(s, bars)
    created_numbers: list[int] = []

    def apply() -> dict[str, Any]:
        verified = 0
        for item in to_create:
            server.Create(item["number"], item["start_node"], item["end_node"])
            if not server.Exist(item["number"]):
                continue
            created_numbers.append(item["number"])
            made = om.IRobotBar(server.Get(item["number"]))
            if item.get("section"):
                made.SetLabel(section_type, item["section"])
            ok = (int(made.StartNode), int(made.EndNode)) == (item["start_node"], item["end_node"])
            if item.get("section"):
                ok = ok and str(made.GetLabelName(section_type)) == item["section"]
            verified += ok
        if verified != len(to_create):
            raise ToolError(f"Robot confirmó {verified} de {len(to_create)} barras; revisa el modelo antes de seguir.")
        return {"created": verified}

    return _execute(
        s,
        tool="robot_create_bars",
        dry_run=dry_run,
        discard_results=discard_results,
        plan={"to_create": to_create},
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_BAR, created_numbers),
    )


async def robot_create_bars(
    bars: Annotated[list[BarIn], Field(min_length=1, max_length=500, description="Barras a crear.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea barras entre nudos existentes y, opcionalmente, les asigna una sección existente.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, to_create:[{number,
    start_node, end_node, length_m, section?}], next_step? | created, results_status_after}.
    Falla sin crear nada si algún nudo o sección no existe, o si ya hay una barra entre los
    mismos dos nudos. Crea antes los nudos (robot_create_nodes) y las secciones
    (robot_define_concrete_section).
    """
    return await on_robot(lambda s: _work_create_bars(s, bars, dry_run, discard_results))


def _plan_panel(
    s: Session, points: list[PointIn], thickness: str, calc_model: str | None, number: int | None
) -> tuple[list[tuple[float, float, float]], dict[str, Any]]:
    om = s.om
    lt = om.IRobotLabelType
    labels, server = s.structure.Labels, s.structure.Objects
    if not labels.Exist(lt.I_LT_PANEL_THICKNESS, thickness):
        raise ToolError(f"No existe el espesor '{thickness}'. Consulta robot_list_thicknesses o defínelo en Robot.")
    if calc_model and not labels.Exist(lt.I_LT_PANEL_CALC_MODEL, calc_model):
        raise ToolError(f"No existe el modelo de cálculo '{calc_model}'. Los usados aparecen en robot_list_panels; defínelo en Robot.")
    if number is not None and server.Exist(number):
        raise ToolError(f"Ya existe un objeto con el número {number}. Usa otro u omítelo.")
    vertices = [(p.x, p.y, p.z) for p in points]
    if len({tuple(round(c, 6) for c in v) for v in vertices}) != len(vertices):
        raise ToolError("Hay vértices repetidos en el contorno.")
    normal = [0.0, 0.0, 0.0]  # método de Newell: normal y doble del área del polígono
    for (x1, y1, z1), (x2, y2, z2) in zip(vertices, vertices[1:] + vertices[:1]):
        normal[0] += (y1 - y2) * (z1 + z2)
        normal[1] += (z1 - z2) * (x1 + x2)
        normal[2] += (x1 - x2) * (y1 + y2)
    size = math.hypot(*normal)
    if size < 1e-6:
        raise ToolError("El contorno no tiene área (puntos alineados).")
    off = max(abs(sum(n / size * (c - c0) for n, c, c0 in zip(normal, v, vertices[0]))) for v in vertices)
    if off > 0.001:
        raise ToolError(f"Los vértices no son coplanares: uno se separa {off * 1e3:.1f} mm del plano.")
    chosen = number or _free_numbers(server, set())()
    panel_plan: dict[str, Any] = {"number": chosen, "thickness": thickness, "area_m2": num(size / 2, 3), "vertices": len(vertices)}
    if calc_model:
        panel_plan["calc_model"] = calc_model
    if not str(om.IRobotThicknessData(labels.Get(lt.I_LT_PANEL_THICKNESS, thickness).Data).MaterialName):
        panel_plan["warning"] = "El espesor no tiene material: con elementos finitos el cálculo fallará en la verificación."
    return vertices, panel_plan


def _work_create_panel(
    s: Session, points: list[PointIn], thickness: str, calc_model: str | None, number: int | None, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om = s.om
    lt, server = om.IRobotLabelType, s.structure.Objects
    vertices, panel_plan = _plan_panel(s, points, thickness, calc_model, number)
    chosen = panel_plan["number"]
    created_numbers: list[int] = []

    def apply() -> dict[str, Any]:
        contour = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
        contour.SetSize(len(vertices))
        for i, (x, y, z) in enumerate(vertices, start=1):
            contour.Set(i, x, y, z)
        server.CreateContour(chosen, contour)
        if not server.Exist(chosen):
            raise ToolError(f"Robot no creó el panel {chosen}.")
        created_numbers.append(chosen)
        panel = om.IRobotObjObject(server.Get(chosen))
        panel.Main.Attribs.Meshed = 1
        panel.SetLabel(lt.I_LT_PANEL_THICKNESS, thickness)
        if calc_model:
            panel.SetLabel(lt.I_LT_PANEL_CALC_MODEL, calc_model)
        panel.Initialize()
        panel.Update()
        after = {"number": chosen, "thickness": str(panel.GetLabelName(lt.I_LT_PANEL_THICKNESS))}
        if calc_model:
            after["calc_model"] = str(panel.GetLabelName(lt.I_LT_PANEL_CALC_MODEL))
        if after.get("thickness") != thickness or after.get("calc_model", calc_model) != calc_model:
            raise ToolError(f"Robot creó el panel pero no guardó sus etiquetas: {after}. Revísalo en Robot.")
        return {"panel_after": after}

    return _execute(
        s,
        tool="robot_create_panel",
        dry_run=dry_run,
        discard_results=discard_results,
        plan={"panel": panel_plan},
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_PANEL, created_numbers),
    )


async def robot_create_panel(
    points: Annotated[list[PointIn], Field(min_length=3, max_length=50, description="Vértices del contorno en orden, en m, sin repetir el primero.")],
    thickness: Annotated[str, Field(description="Espesor existente (robot_list_thicknesses).")],
    calc_model: Annotated[
        str | None,
        Field(description="Modelo de cálculo existente (robot_list_panels muestra los usados), p. ej. el de reparto de cargas sin rigidez. Omitir = elementos finitos, el de Robot por defecto."),
    ] = None,
    number: Annotated[int | None, Field(ge=1, description="Número del panel. Omitir = siguiente libre.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea un panel plano por su contorno, con su espesor y, opcionalmente, su modelo de cálculo.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, panel:{number,
    thickness, calc_model?, area_m2, vertices, warning?}, next_step? | panel_after, results_status_after}.
    Falla sin crear nada si los puntos no son coplanares (tolerancia 1 mm), el contorno no tiene
    área, el espesor o el modelo de cálculo no existen o el número ya está usado. Las cargas
    superficiales se añaden luego con robot_add_loads (type 'panel_uniform').
    """
    return await on_robot(lambda s: _work_create_panel(s, points, thickness, calc_model, number, dry_run, discard_results))


def _check_delete_deps(s: Session, kind: str, numbers: list[int], server: Any, plan: dict[str, Any]) -> bool:
    om = s.om
    if kind == "nodes":
        doomed_nodes = set(numbers)
        bars_col = s.structure.Bars.GetAll()
        connected = []
        for i in range(1, bars_col.Count + 1):
            bar = om.IRobotBar(bars_col.Get(i))
            if int(bar.StartNode) in doomed_nodes or int(bar.EndNode) in doomed_nodes:
                connected.append(int(bar.Number))
        if connected:
            bars = sorted(set(connected))
            raise ToolError(f"Esos nudos los usan las barras {bars[:30]}{'…' if len(bars) > 30 else ''}. Bórralas antes.")
    if kind == "cases":
        col = s.structure.Cases.GetAll()
        table = {int(c.Number): (str(c.Name), enum_name(c.Type)) for i in range(1, col.Count + 1) for c in (om.IRobotCase(col.Get(i)),)}
        plan["cases"] = [{"number": n, "name": table[n][0], "type": table[n][1]} for n in numbers]
        doomed = set(numbers)
        for n, (name, case_type) in table.items():
            if case_type != "COMBINATION" or n in doomed:
                continue
            factors = om.IRobotCaseCombination(server.Get(n)).CaseFactors
            used = {int(factors.Get(j).CaseNumber) for j in range(1, factors.Count + 1)} & doomed
            if used:
                raise ToolError(f"La combinación {n} ('{name}') usa los casos {sorted(used)}. Bórrala a la vez o quita esos casos.")
        return any(table[n][1] != "COMBINATION" for n in numbers)
    return True


def _work_delete_elements(s: Session, kind: str, selection: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    ot = s.om.IRobotObjectType
    obj_type, server, what = {
        "bars": (ot.I_OT_BAR, s.structure.Bars, "barras"),
        "nodes": (ot.I_OT_NODE, s.structure.Nodes, "nudos"),
        "panels": (ot.I_OT_PANEL, s.structure.Objects, "paneles"),
        "cases": (ot.I_OT_CASE, s.structure.Cases, "casos"),
    }[kind]
    chosen, count, not_found = _resolve(s, obj_type, selection, what)
    numbers = [int(chosen.Get(i)) for i in range(1, count + 1)]
    plan: dict[str, Any] = {"kind": kind, "count": count, "numbers": canonical_selection(str(chosen.ToText())), "not_found": not_found}
    affects = _check_delete_deps(s, kind, numbers, server, plan)

    def apply() -> dict[str, Any]:
        server.DeleteMany(chosen)
        left = [n for n in numbers if server.Exist(n)]
        if left:
            raise ToolError(f"Robot no borró {left[:30]}; revisa el modelo.")
        return {"deleted": len(numbers)}

    return _execute(s, tool="robot_delete_elements", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=affects)


async def robot_delete_elements(
    kind: Annotated[Literal["bars", "nodes", "panels", "cases"], Field(description="Qué borrar: barras, nudos, paneles o casos/combinaciones.")],
    selection: Annotated[str, Field(description="Números a borrar: '17to20', '5 9'. Obligatorio; no se admite 'todos'.")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Borra elementos del modelo. NO hay deshacer: haz el ensayo, enséñalo y aplica solo con permiso expreso.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, kind, count, numbers,
    not_found, cases?:[{number, name, type}], next_step? | deleted, results_status_after}.
    Se niega a borrar nudos que usan barras (borra antes las barras) y casos que usa una
    combinación que no se borra a la vez. Borrar solo combinaciones no invalida resultados.
    Recomienda al usuario guardar antes (robot_save_project con path, como copia).
    """
    return await on_robot(lambda s: _work_delete_elements(s, kind, selection, dry_run, discard_results))


def register_elements(mcp: MCPServer) -> None:
    """Registra creación de nudos, barras, paneles y borrado de elementos."""
    mcp.tool(name="robot_create_nodes", title="Crear nudos", annotations=WRITE)(robot_create_nodes)
    mcp.tool(name="robot_create_bars", title="Crear barras", annotations=WRITE)(robot_create_bars)
    mcp.tool(name="robot_create_panel", title="Crear panel (losa o muro)", annotations=WRITE)(robot_create_panel)
    mcp.tool(name="robot_delete_elements", title="Borrar barras, nudos, paneles o casos", annotations=OVERWRITE)(robot_delete_elements)
