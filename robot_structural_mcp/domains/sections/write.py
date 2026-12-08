"""Herramientas de escritura del dominio de secciones: hormigón rectangular, asignación y perfiles laminados."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.guard import _execute, _resolve, _usage
from ...core.labels import section_item
from ...core.schema import OVERWRITE, WRITE, DiscardResults, DryRun
from ...core.session import Session
from .catalog import _key, _names_cache, _pick_databases, active_databases, database_names, family, resolve_catalog_range


def _resolve_reduction(
    existing_red: dict[str, Any] | None, iy_factor: float | None, iz_factor: float | None, remove_reduction: bool
) -> tuple[bool, float, float, float, bool]:
    if remove_reduction:
        return False, 1.0, 1.0, 1.0, False
    if iy_factor is not None or iz_factor is not None:
        ix_val = float(existing_red["ix"]) if existing_red else 1.0
        iy_val = iy_factor if iy_factor is not None else (float(existing_red["iy"]) if existing_red else 1.0)
        iz_val = iz_factor if iz_factor is not None else (float(existing_red["iz"]) if existing_red else 1.0)
        return True, ix_val, iy_val, iz_val, bool(existing_red) and (iy_factor is None or iz_factor is None)
    if existing_red:
        return True, float(existing_red["ix"]), float(existing_red["iy"]), float(existing_red["iz"]), True
    return False, 1.0, 1.0, 1.0, False


def _work_define_concrete_section(
    s: Session,
    name: str,
    kind: Literal["column", "beam"],
    b_cm: float,
    h_cm: float,
    material: str | None,
    iy_factor: float | None,
    iz_factor: float | None,
    remove_reduction: bool,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    labels = s.structure.Labels
    lt, material_type = om.IRobotLabelType.I_LT_BAR_SECTION, om.IRobotLabelType.I_LT_MATERIAL
    exists = bool(labels.Exist(lt, name))
    current = section_item(s, labels.Get(lt, name)) if exists else None
    affected = current["bars_count"] if current else 0
    if exists and not overwrite:
        raise ToolError(
            f"La sección '{name}' ya existe y la usan {affected} barras. Usa otro nombre, o overwrite=true "
            "para redefinirla (cambiará la rigidez de esas barras)."
        )
    if material and not (labels.Exist(material_type, material) or labels.IsAvailable(material_type, material)):
        raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials con only_used=false.")
    reduce, ix_val, iy_val, iz_val, kept = _resolve_reduction(
        current.get("inertia_reduction") if current else None, iy_factor, iz_factor, remove_reduction
    )
    wanted: dict[str, Any] = {"name": name, "kind": kind, "b_cm": b_cm, "h_cm": h_cm}
    if material:
        wanted["material"] = material
    if reduce:
        wanted["inertia_reduction"] = {"ix": ix_val, "iy": iy_val, "iz": iz_val}
    plan: dict[str, Any] = {"action": "redefine" if exists else "create", "section": wanted, "bars_affected": affected}
    if kept:
        plan["inertia_reduction_kept"] = True
    if current:
        plan["current"] = current

    def apply() -> dict[str, Any]:
        cv = om.IRobotBarSectionConcreteDataValue
        shapes = om.IRobotBarSectionShapeType
        label = labels.Get(lt, name) if exists else labels.Create(lt, name)
        data = om.IRobotBarSectionData(label.Data)
        data.ShapeType = shapes.I_BSST_CONCR_COL_R if kind == "column" else shapes.I_BSST_CONCR_BEAM_RECT
        concrete = data.Concrete
        concrete.SetValue(cv.I_BSCDV_BEAM_B, b_cm / 100)
        concrete.SetValue(cv.I_BSCDV_BEAM_H, h_cm / 100)
        concrete.SetReduction(reduce, ix_val, iy_val, iz_val)
        if material:
            data.MaterialName = material
        data.CalcNonstdGeometry()
        labels.Store(label)
        after = section_item(s, labels.Get(lt, name))
        if abs(after.get("b_cm", 0) - b_cm) > 0.01 or abs(after.get("h_cm", 0) - h_cm) > 0.01:
            raise ToolError(f"Robot guardó la sección con otras dimensiones: {after}.")
        return {"section_after": after}

    return _execute(
        s, tool="robot_define_concrete_section", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=affected > 0
    )


async def robot_define_concrete_section(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la sección, p. ej. 'V30x50'.")],
    kind: Annotated[Literal["column", "beam"], Field(description="Columna o viga de hormigón armado.")],
    b_cm: Annotated[float, Field(gt=0, le=500, description="Ancho b en cm.")],
    h_cm: Annotated[float, Field(gt=0, le=500, description="Altura h en cm.")],
    material: Annotated[
        str | None, Field(description="Material existente (robot_list_materials con only_used=false). Omitir = el de Robot por defecto.")
    ] = None,
    iy_factor: Annotated[
        float | None, Field(gt=0, le=1, description="Coeficiente de inercia agrietada en el eje fuerte (NEC: 0.5 vigas, 0.8 columnas).")
    ] = None,
    iz_factor: Annotated[float | None, Field(gt=0, le=1, description="Coeficiente de inercia agrietada en el eje débil.")] = None,
    remove_reduction: Annotated[
        bool,
        Field(
            description="true = quitar los coeficientes de inercia agrietada al redefinir (si se omiten iy_factor e iz_factor sin esto, se conservan los existentes)."
        ),
    ] = False,
    overwrite: Annotated[
        bool, Field(description="true = redefinir una sección que ya existe (cambia la rigidez de las barras que la usan).")
    ] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea (o redefine, con overwrite) una sección rectangular de hormigón con inercia agrietada.

    Al redefinir con overwrite=true, cualquier coeficiente omitido (iy_factor, iz_factor o ambos)
    conserva el valor que ya tenía la sección (y se muestra en el plan); para quitar los factores
    hay que pasar explícitamente remove_reduction=true. Devuelve {dry_run, applied,
    results_status_before, invalidates_results, action (create | redefine), section:{name, kind,
    b_cm, h_cm, material?, inertia_reduction?}, inertia_reduction_kept?, bars_affected, current?,
    next_step? | section_after, results_status_after}. section_after es la sección releída de
    Robot, con iy/iz guardadas y su relación con la inercia bruta. Crear una sección nueva no
    cambia ninguna barra: asígnala con robot_assign_section o al crear barras.
    """
    if remove_reduction and (iy_factor is not None or iz_factor is not None):
        raise ToolError("No uses remove_reduction=true junto con iy_factor o iz_factor.")
    return await on_robot(
        lambda s: _work_define_concrete_section(
            s, name, kind, b_cm, h_cm, material, iy_factor, iz_factor, remove_reduction, overwrite, dry_run, discard_results
        )
    )


def _work_assign_section(s: Session, selection: str, section: str, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om = s.om
    bar_type, lt = om.IRobotObjectType.I_OT_BAR, om.IRobotLabelType.I_LT_BAR_SECTION
    chosen, count, not_found = _resolve(s, bar_type, selection, "barras")
    if not s.structure.Labels.Exist(lt, section):
        raise ToolError(f"No existe la sección '{section}'. Consulta robot_list_sections con only_used=false.")
    current = _usage(s, bar_type, lt, selection)
    plan = {
        "section": section,
        "bars_count": count,
        "not_found": not_found,
        "current_sections": current,
        "bars_changing": count - current.get(section, 0),
    }

    def apply() -> dict[str, Any]:
        s.structure.Bars.SetLabel(chosen, lt, section)
        assigned = s.select(bar_type, selection, label=(lt, section)).Count
        if assigned != count:
            raise ToolError(f"Robot asignó la sección a {assigned} de {count} barras; revisa el modelo.")
        return {"assigned": assigned}

    return _execute(
        s, tool="robot_assign_section", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=plan["bars_changing"] > 0
    )


async def robot_assign_section(
    selection: Annotated[str, Field(description="Barras a modificar: '1to8', '9 12 15'. Obligatorio.")],
    section: Annotated[str, Field(description="Sección existente (ver robot_list_sections con only_used=false).")],
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna una sección existente a las barras indicadas, reemplazando la que tuvieran.

    Devuelve {dry_run, applied, results_status_before, invalidates_results, section, bars_count,
    not_found, current_sections:{nombre: nº de barras}, bars_changing, next_step? | assigned,
    results_status_after}. current_sections es lo que tienen hoy esas barras: muéstralo al
    usuario antes de aplicar, porque la asignación anterior se pierde.
    """
    return await on_robot(lambda s: _work_assign_section(s, selection, section, dry_run, discard_results))


def _resolve_catalog_requests(
    labels: Any, lt: Any, requested: list[str], dbs: list[tuple[str, Any]]
) -> tuple[list[dict[str, str]], list[str], dict[str, list[str]]]:
    index: dict[str, tuple[str, str]] = {}
    for db_name, db in dbs:
        for section in database_names(db_name, db):
            index.setdefault(_key(section), (section, db_name))
    found, existing, missing = [], [], {}
    for name in requested:
        hit = index.get(_key(name))
        if hit is None:
            same = sorted({sec for sec, _ in index.values() if family(sec) == family(name)})
            missing[name] = same[:15]
        elif labels.Exist(lt, hit[0]):
            existing.append(hit[0])
        else:
            found.append({"name": hit[0], "database": hit[1]})
    return found, existing, missing


def _load_one_steel_section(s: Session, labels: Any, lt: Any, name: str, material: str | None, prior_names: list[str]) -> dict[str, Any]:
    om = s.om
    label = labels.Create(lt, name)
    data = om.IRobotBarSectionData(label.Data)
    if not data.LoadFromDBase(name):
        raise ToolError(f"Robot no pudo leer '{name}' del catálogo; se cargaron {len(prior_names)} antes: {prior_names}.")
    if material:
        data.MaterialName = material
    labels.Store(label)
    if not labels.Exist(lt, name):
        raise ToolError(f"Robot no guardó la sección '{name}'.")
    after = section_item(s, labels.Get(lt, name))
    if not after["area_cm2"]:
        raise ToolError(f"La sección '{name}' quedó sin área; revísala en Robot.")
    return {"name": name, "area_cm2": after["area_cm2"], "iy_cm4": after["iy_cm4"], "iz_cm4": after["iz_cm4"], "material": after["material"]}


def _work_add_steel_sections(
    s: Session,
    sections: list[str] | None,
    range_expr: str | None,
    database: str | None,
    activate_database: bool,
    material: str | None,
    dry_run: bool,
) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    lt, material_type = om.IRobotLabelType.I_LT_BAR_SECTION, om.IRobotLabelType.I_LT_MATERIAL
    if not sections and not range_expr:
        raise ToolError("Indica 'sections' o 'range' (p. ej. 'HEA 100..HEA 400').")
    active_names = [n for n, _ in active_databases(s)]
    needs_activation = bool(database) and database.strip().upper() not in [n.upper() for n in active_names]
    if needs_activation and not activate_database:
        raise ToolError(
            f"La base '{database}' no está activa (activas: {active_names}). Repite con activate_database=true "
            "para añadirla al proyecto, o elige una activa."
        )
    if material and not (labels.Exist(material_type, material) or labels.IsAvailable(material_type, material)):
        raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials con only_used=false.")
    raw_list: list[str] = list(sections or [])
    if range_expr and not needs_activation:
        raw_list.extend(resolve_catalog_range(range_expr, _pick_databases(s, database)))
    requested = list(dict.fromkeys(name.strip() for name in raw_list if name.strip()))
    if not requested and not (range_expr and needs_activation):
        raise ToolError("La lista de perfiles está vacía.")
    plan: dict[str, Any] = {"database": database or "primera base activa que lo tenga", "material": material}
    if range_expr:
        plan["range"] = range_expr
    if needs_activation:
        plan["activates_database"] = database
        plan["to_load"] = [{"name": name, "database": database} for name in requested]
        plan["added"] = list(requested)
        plan["skipped"] = []
        plan["not_found"] = []
        plan["note"] = "La base aún no está activa: los perfiles/rango se resolverán al aplicar."
    else:
        found, existing, missing = _resolve_catalog_requests(labels, lt, requested, _pick_databases(s, database))
        if missing:
            detail = "; ".join(f"'{n}' (parecidos: {', '.join(alts) or 'ninguno de esa familia'})" for n, alts in missing.items())
            raise ToolError(f"No están en el catálogo: {detail}. Consulta robot_list_catalog_sections.")
        plan["to_load"] = found
        plan["already_in_project"] = existing
        plan["added"] = [x["name"] for x in found]
        plan["skipped"] = existing
        plan["not_found"] = []
    created_sections: list[str] = []

    def apply() -> dict[str, Any]:
        prefs = s.project.Preferences
        if needs_activation and database:
            prefs.SectionsActive.Add(database)
            _names_cache.pop(database, None)
            if database.strip().upper() not in [n.upper() for n, _ in active_databases(s)]:
                raise ToolError(f"Robot no activó la base '{database}'. Comprueba el nombre en Preferencias del proyecto.")
            dbs_now = _pick_databases(s, database)
            req_now = list(requested)
            if range_expr:
                req_now = list(dict.fromkeys([*req_now, *resolve_catalog_range(range_expr, dbs_now)]))
            todo, existing_now, missing_now = _resolve_catalog_requests(labels, lt, req_now, dbs_now)
            if missing_now:
                raise ToolError(f"La base '{database}' quedó activa, pero no tiene: {sorted(missing_now)}. No se cargó ningún perfil.")
            plan["to_load"], plan["already_in_project"] = todo, existing_now
            plan["skipped"] = existing_now
        else:
            todo = plan["to_load"]
        if database:  # LoadFromDBase busca por orden de prioridad: se da prioridad a la base pedida
            prefs.SetCurrentDatabase(om.IRobotDatabaseType.I_DT_SECTIONS, database)
        loaded: list[dict[str, Any]] = []
        for item in todo:
            entry = _load_one_steel_section(s, labels, lt, item["name"], material, [x["name"] for x in loaded])
            created_sections.append(item["name"])
            loaded.append(entry)
        return {
            "loaded": loaded,
            "added": [x["name"] for x in loaded],
            "skipped": list(plan.get("already_in_project", [])),
            "not_found": [],
        }

    def rollback() -> list[str]:
        deleted = []
        for sec_name in created_sections:
            if labels.Exist(lt, sec_name):
                labels.Delete(lt, sec_name)  # API: unverified
                if not labels.Exist(lt, sec_name):
                    deleted.append(sec_name)
        return deleted

    return _execute(
        s, dry_run=dry_run, discard_results=False, plan=plan, apply=apply, affects_results=False, tool="robot_add_steel_sections", rollback=rollback
    )


async def robot_add_steel_sections(
    sections: Annotated[
        list[str] | None,
        Field(min_length=1, max_length=100, description="Perfiles del catálogo, p. ej. ['IPE 200', 'HEA 300', 'UPN 160']. Se aceptan sin espacio ('IPE200')."),
    ] = None,
    database: Annotated[
        str | None, Field(description="Base de la que cargarlos (EURO, ARCLR, AISC…). Omitir = la primera base activa que tenga cada perfil.")
    ] = None,
    activate_database: Annotated[
        bool, Field(description="true = si 'database' no está activa en el proyecto, añadirla a las bases activas antes de cargar.")
    ] = False,
    material: Annotated[
        str | None,
        Field(description="Material de acero existente para estas secciones, p. ej. 'S275' o 'S355' (robot_list_materials con only_used=false). Omitir = el que trae el catálogo."),
    ] = None,
    dry_run: DryRun = True,
    range: Annotated[
        str | None, Field(description="Rango en orden de catálogo, p. ej. 'HEA 100..HEA 400' o 'HEA 100..400'. Omitir los ya cargados.")
    ] = None,
) -> dict[str, Any]:
    """Carga perfiles laminados del catálogo de Robot como secciones del proyecto (como «Nueva sección > Estándar»).

    No asigna los perfiles a ninguna barra: hazlo luego con robot_assign_section o al crear barras.
    No invalida resultados. Los que ya son secciones del proyecto no se tocan (already_in_project / skipped).
    Falla sin cargar nada si algún nombre o extremo de range no está en el catálogo; el error sugiere nombres parecidos.
    Devuelve {dry_run, applied, …, database, to_load:[{name, database}], already_in_project, added, skipped, not_found,
    next_step? | loaded:[{name, area_cm2, iy_cm4, iz_cm4, material}]}.
    """
    return await on_robot(lambda s: _work_add_steel_sections(s, sections, range, database, activate_database, material, dry_run))


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de escritura de secciones."""
    mcp.tool(name="robot_define_concrete_section", title="Definir sección rectangular de hormigón", annotations=OVERWRITE)(robot_define_concrete_section)
    mcp.tool(name="robot_assign_section", title="Asignar sección a barras", annotations=OVERWRITE)(robot_assign_section)
    mcp.tool(name="robot_add_steel_sections", title="Cargar perfiles laminados al proyecto", annotations=WRITE)(robot_add_steel_sections)
