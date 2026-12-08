"""Herramientas de solo lectura del dominio de secciones, materiales, espesores y catálogos."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page
from ...core.labels import project_labels as _labels
from ...core.labels import section_item as _section_item
from ...core.schema import READ_ONLY, Limit, Offset
from ...core.session import Session
from .catalog import _key, _pick_databases, active_databases, database_names, family

_ORTHO_DIMS = ("H", "HA", "HB", "HC", "A", "A1", "A2", "B", "B1")


def _thickness_info(s: Session, label: Any) -> dict[str, Any]:
    om = s.om
    data = om.IRobotThicknessData(label.Data)
    kind = enum_name(data.ThicknessType)
    info: dict[str, Any] = {"name": str(label.Name), "type": kind, "material": str(data.MaterialName) or None}
    if kind == "HOMOGENEOUS":
        info["thickness_cm"] = num(om.IRobotThicknessHomoData(data.Data).ThickConst * 100, 2)
    elif kind == "ORTHOTROPIC":
        ortho = om.IRobotThicknessOrthoData(data.Data)
        dims = {dim.lower() + "_cm": num(getattr(ortho, dim) * 100, 2) for dim in _ORTHO_DIMS}
        info["ortho"] = {
            "type": enum_name(ortho.Type),
            "direction": enum_name(ortho.DirType),
            **{key: value for key, value in dims.items() if value},
        }
    return info


def _work_list_sections(s: Session, only_used: bool) -> dict[str, Any]:
    lt = s.om.IRobotLabelType.I_LT_BAR_SECTION
    items = [_section_item(s, label) for label in _labels(s, lt, only_used=only_used)]
    return {"total": len(items), "items": items}


async def robot_list_sections(
    only_used: Annotated[bool, Field(description="true = solo las asignadas a alguna barra.")] = True,
) -> dict[str, Any]:
    """Lista las secciones de barra del proyecto con sus propiedades y cuántas barras las usan.

    Devuelve {total, items:[{name, shape, material, is_concrete, bars_count, b_cm?, h_cm?,
    area_cm2, ix_cm4, iy_cm4, iz_cm4, inertia_reduction?:{ix, iy, iz},
    iy_stored_over_gross?, iz_stored_over_gross?}]}.
    b_cm/h_cm solo en secciones de hormigón. inertia_reduction son los coeficientes de
    inercia agrietada definidos en la sección (p. ej. 0.5 vigas / 0.8 columnas en NEC);
    si no aparece, la sección no tiene reducción.
    OJO: iy_cm4/iz_cm4 son los valores que reporta la API y unas secciones los traen ya
    reducidos y otras brutos (i*_stored_over_gross = valor / (b·h³/12) en rectangulares de
    hormigón). Esa relación NO indica si el análisis aplica la reducción: en un edificio real
    una sección con coeficiente 0.5 y relación 1.0 se analiza con la inercia reducida
    (comprobado recalculando con y sin coeficiente). No concluyas a partir de ella que la
    reducción falta; si hay que verificarlo, compara períodos o flechas en una copia.
    """
    return await on_robot(lambda s: _work_list_sections(s, only_used))


def _work_list_materials(s: Session, only_used: bool) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType
    labels = s.structure.Labels
    used_by: dict[str, set[str]] = {}
    for label in _labels(s, lt.I_LT_BAR_SECTION, only_used=True):
        used_by.setdefault(str(om.IRobotBarSectionData(label.Data).MaterialName), set()).add("sections")
    for label in _labels(s, lt.I_LT_PANEL_THICKNESS, only_used=True):
        used_by.setdefault(str(om.IRobotThicknessData(label.Data).MaterialName), set()).add("panel_thicknesses")
    items = []
    for label in _labels(s, lt.I_LT_MATERIAL, only_used=False):
        name = str(label.Name)
        if labels.IsUsed(lt.I_LT_MATERIAL, name):
            used_by.setdefault(name, set()).add("bars")
        if only_used and name not in used_by:
            continue
        data = om.IRobotMaterialData(label.Data)
        items.append(
            {
                "name": name,
                "used_by": sorted(used_by.get(name, ())),
                "type": enum_name(data.Type),
                "e_mpa": num(data.E / 1e6, 1),
                "poisson": num(data.NU, 3),
                "unit_weight_kn_m3": num(data.RO / 1e3, 3),
                "strength_mpa": num(data.RE / 1e6, 2),
            }
        )
    return {"total": len(items), "items": items}


async def robot_list_materials(
    only_used: Annotated[
        bool, Field(description="true = solo materiales asignados a barras, secciones usadas o espesores de panel.")
    ] = True,
) -> dict[str, Any]:
    """Lista materiales del proyecto con sus propiedades mecánicas.

    Devuelve {total, items:[{name, used_by, type (STEEL | CONCRETE | ...), e_mpa, poisson,
    unit_weight_kn_m3, strength_mpa}]}. used_by indica dónde se usa: 'bars', 'sections',
    'panel_thicknesses'. strength_mpa es la resistencia característica que Robot guarda
    en el material (f'c en hormigón, fy en acero).
    """
    return await on_robot(lambda s: _work_list_materials(s, only_used))


def _work_list_thicknesses(s: Session, only_used: bool) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType.I_LT_PANEL_THICKNESS
    items = []
    for label in _labels(s, lt, only_used=only_used):
        info = _thickness_info(s, label)
        count = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_PANEL, lt, info["name"]).Count
        items.append({**info, "panels_count": count})
    return {"total": len(items), "items": items}


async def robot_list_thicknesses(
    only_used: Annotated[bool, Field(description="true = solo los asignados a algún panel.")] = True,
) -> dict[str, Any]:
    """Lista los espesores de panel (losas y muros) con su material y cuántos paneles los usan.

    Devuelve {total, items:[{name, type (HOMOGENEOUS | ORTHOTROPIC), material, panels_count,
    thickness_cm?, ortho?:{type, direction, h_cm, ha_cm, a_cm, a1_cm…}}]}.
    thickness_cm solo en espesores homogéneos. En ortótropos (losas nervadas, doble T…),
    'ortho' trae el tipo de Robot (p. ej. ONE_SIDED_UNIDIR_RIBS), la dirección de los nervios
    y las dimensiones no nulas con los mismos nombres que el diálogo de Robot (h, ha, a, a1…).
    """
    return await on_robot(lambda s: _work_list_thicknesses(s, only_used))


def _work_list_section_databases(s: Session, count_sections: bool) -> dict[str, Any]:
    items = []
    for i, (name, db) in enumerate(active_databases(s), start=1):
        item: dict[str, Any] = {"priority": i, "name": name}
        if count_sections:
            item["sections_count"] = len(database_names(name, db))
        items.append(item)
    return {"total": len(items), "items": items}


async def robot_list_section_databases(
    count_sections: Annotated[
        bool, Field(description="true = contar los perfiles de cada base (la primera vez puede tardar unos segundos por base).")
    ] = False,
) -> dict[str, Any]:
    """Lista las bases de datos de secciones activas en el proyecto (catálogos de perfiles laminados).

    Devuelve {total, items:[{priority, name, sections_count?}]}. priority 1 es la primera en
    que Robot busca un perfil por nombre. Ejemplos de bases: EURO (perfiles europeos IPE, HEA,
    HEB, UPN…), ARCLR (ArcelorMittal), AISC (W, HSS…), RCAT (catálogo francés). Para ver qué
    perfiles tiene una base usa robot_list_catalog_sections; para cargarlos al proyecto,
    robot_add_steel_sections.
    """
    return await on_robot(lambda s: _work_list_section_databases(s, count_sections))


def _work_list_catalog_sections(
    s: Session, database: str | None, family_filter: str | None, search: str | None, limit: Limit, offset: Offset
) -> dict[str, Any]:
    dbs = _pick_databases(s, database)
    if not family_filter and not search:
        summary = []
        for name, db in dbs:
            counts: dict[str, int] = {}
            for section in database_names(name, db):
                counts[family(section)] = counts.get(family(section), 0) + 1
            summary.append({"name": name, "sections_count": sum(counts.values()), "families": dict(sorted(counts.items()))})
        return {"databases": summary, "hint": "Repite con family_filter (p. ej. 'IPE') o search para ver los perfiles."}
    labels = s.structure.Labels
    lt = s.om.IRobotLabelType.I_LT_BAR_SECTION
    wanted_family = family_filter.strip().upper() if family_filter else None
    wanted_text = _key(search) if search else None
    matched = []
    for name, db in dbs:
        for section in database_names(name, db):
            if wanted_family and family(section) != wanted_family:
                continue
            if wanted_text and wanted_text not in _key(section):
                continue
            matched.append((section, name))
    items = [
        {"name": section, "family": family(section), "database": db_name, "in_project": bool(labels.Exist(lt, section))}
        for section, db_name in matched[offset : offset + limit]
    ]
    return page(len(matched), offset, limit, items)


async def robot_list_catalog_sections(
    database: Annotated[str | None, Field(description="Base de datos (robot_list_section_databases). Omitir = todas las activas.")] = None,
    family_filter: Annotated[
        str | None,
        Field(description="Familia de perfil: 'IPE', 'HEA', 'HEB', 'UPN', 'L', 'W'… Omitir = solo el resumen de familias."),
    ] = None,
    search: Annotated[str | None, Field(description="Texto contenido en el nombre, sin importar espacios ni mayúsculas, p. ej. '200'.")] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Perfiles laminados disponibles en los catálogos de Robot, para elegirlos antes de cargarlos.

    Sin family_filter ni search devuelve solo el resumen {databases:[{name, families:{familia: n}}]},
    para no listar miles de perfiles. Con filtro devuelve {total, count, offset, has_more,
    next_offset?, items:[{name, family, database, in_project}]}; in_project=true si ya es una
    sección del proyecto. Los nombres son los exactos de Robot (p. ej. 'IPE 200'): pásalos tal
    cual a robot_add_steel_sections.
    """
    return await on_robot(lambda s: _work_list_catalog_sections(s, database, family_filter, search, limit, offset))


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de secciones, materiales, espesores y catálogos."""
    mcp.tool(name="robot_list_sections", title="Listar secciones de barra", annotations=READ_ONLY)(robot_list_sections)
    mcp.tool(name="robot_list_materials", title="Listar materiales", annotations=READ_ONLY)(robot_list_materials)
    mcp.tool(name="robot_list_thicknesses", title="Listar espesores de panel", annotations=READ_ONLY)(robot_list_thicknesses)
    mcp.tool(name="robot_list_section_databases", title="Bases de datos de perfiles (catálogos)", annotations=READ_ONLY)(robot_list_section_databases)
    mcp.tool(name="robot_list_catalog_sections", title="Perfiles laminados de un catálogo", annotations=READ_ONLY)(robot_list_catalog_sections)
