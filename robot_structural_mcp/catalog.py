"""Perfiles laminados: bases de datos de secciones de Robot (catálogos) y carga de perfiles al proyecto.

Robot guarda los perfiles estándar (IPE, HEA, HEB, UPN, L, tubos, W…) en bases de datos de
secciones (EURO, AISC, ARCLR, RCAT…). Las que el proyecto puede usar son las «activas»
(Preferencias del proyecto > Bases de datos > Secciones de acero y madera). Aquí:

  robot_list_section_databases  bases activas y cuántos perfiles tiene cada una (lectura)
  robot_list_catalog_sections   familias o perfiles de una base, con filtro (lectura)
  robot_add_steel_sections      carga perfiles del catálogo como secciones del proyecto (escritura)

API usada (verificada en ejemplos de Autodesk y del foro, no por reflexión sobre la DLL):
  Project.Preferences.SectionsActive -> Count, GetDatabase(i).Name, GetDatabase(i).GetAll() -> nombres,
  SectionsActive.Add(nombre), Preferences.SetCurrentDatabase(I_DT_SECTIONS, nombre),
  Labels.Create(I_LT_BAR_SECTION, nombre) + IRobotBarSectionData.LoadFromDBase(nombre) + Labels.Store.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .core.connection import on_robot
from .core.formatting import page
from .core.guard import _execute
from .core.labels import section_item
from .core.schema import READ_ONLY, WRITE, DryRun, Limit, Offset
from .core.session import Session

_FAMILY = re.compile(r"^[^\d\s]+")  # 'IPE 200' -> 'IPE'; 'HEA 300' -> 'HEA'; 'L 50x5' -> 'L'
_names_cache: dict[str, list[str]] = {}  # nombre de base -> perfiles (leerlos cuesta una llamada COM cada uno)


def _key(name: str) -> str:
    """Forma comparable de un nombre de perfil: sin espacios ni mayúsculas ('ipe200' = 'IPE 200')."""
    return re.sub(r"\s+", "", name).upper()


def family(name: str) -> str:
    match = _FAMILY.match(name.strip())
    return match.group(0).upper() if match else name.strip().upper()


def active_databases(s: Session) -> list[tuple[str, Any]]:
    """[(nombre, base)] de las bases de secciones activas, en el orden de prioridad de Robot."""
    sdl = s.project.Preferences.SectionsActive
    cast = getattr(s.om, "IRobotSectionDatabase", None)
    out = []
    for i in range(1, int(sdl.Count) + 1):
        db = sdl.GetDatabase(i)
        if cast is not None:
            try:
                db = cast(db)
            except Exception:  # ya viene con su interfaz
                pass
        out.append((str(db.Name), db))
    return out


def database_names(db_name: str, db: Any) -> list[str]:
    """Todos los perfiles de una base (en caché durante la vida del servidor)."""
    if db_name not in _names_cache:
        names = db.GetAll()
        _names_cache[db_name] = [str(names.Get(i)) for i in range(1, int(names.Count) + 1)]
    return _names_cache[db_name]


def _pick_databases(s: Session, database: str | None) -> list[tuple[str, Any]]:
    dbs = active_databases(s)
    if not dbs:
        raise ToolError("El proyecto no tiene bases de secciones activas. Añádelas en Robot (Preferencias del proyecto > Bases de datos).")
    if database is None:
        return dbs
    chosen = [(name, db) for name, db in dbs if name.upper() == database.strip().upper()]
    if not chosen:
        raise ToolError(f"La base '{database}' no está activa. Bases activas: {[n for n, _ in dbs]}.")
    return chosen


def register_read(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_list_section_databases", title="Bases de datos de perfiles (catálogos)", annotations=READ_ONLY)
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

        def work(s: Session) -> dict[str, Any]:
            items = []
            for i, (name, db) in enumerate(active_databases(s), start=1):
                item: dict[str, Any] = {"priority": i, "name": name}
                if count_sections:
                    item["sections_count"] = len(database_names(name, db))
                items.append(item)
            return {"total": len(items), "items": items}

        return await on_robot(work)

    @mcp.tool(name="robot_list_catalog_sections", title="Perfiles laminados de un catálogo", annotations=READ_ONLY)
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

        def work(s: Session) -> dict[str, Any]:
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

        return await on_robot(work)


def register_write(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_add_steel_sections", title="Cargar perfiles laminados al proyecto", annotations=WRITE)
    async def robot_add_steel_sections(
        sections: Annotated[
            list[str],
            Field(min_length=1, max_length=100, description="Perfiles del catálogo, p. ej. ['IPE 200', 'HEA 300', 'UPN 160']. Se aceptan sin espacio ('IPE200')."),
        ],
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
    ) -> dict[str, Any]:
        """Carga perfiles laminados del catálogo de Robot como secciones del proyecto (como «Nueva sección > Estándar»).

        No asigna los perfiles a ninguna barra: hazlo luego con robot_assign_section o al crear barras.
        No invalida resultados. Los que ya son secciones del proyecto no se tocan (already_in_project).
        Falla sin cargar nada si algún nombre no está en el catálogo; el error sugiere nombres parecidos.
        Devuelve {dry_run, applied, …, database, to_load:[{name, database}], already_in_project,
        next_step? | loaded:[{name, area_cm2, iy_cm4, iz_cm4, material}]}.
        """

        def work(s: Session) -> dict[str, Any]:
            om = s.om
            labels = s.structure.Labels
            lt, material_type = om.IRobotLabelType.I_LT_BAR_SECTION, om.IRobotLabelType.I_LT_MATERIAL
            active = active_databases(s)
            active_names = [n for n, _ in active]
            needs_activation = bool(database) and database.strip().upper() not in [n.upper() for n in active_names]
            if needs_activation and not activate_database:
                raise ToolError(
                    f"La base '{database}' no está activa (activas: {active_names}). Repite con activate_database=true "
                    "para añadirla al proyecto, o elige una activa."
                )
            if material and not (labels.Exist(material_type, material) or labels.IsAvailable(material_type, material)):
                raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials con only_used=false.")
            requested = list(dict.fromkeys(name.strip() for name in sections if name.strip()))
            if not requested:
                raise ToolError("La lista de perfiles está vacía.")

            def resolve(dbs: list[tuple[str, Any]]) -> tuple[list[dict[str, str]], list[str], dict[str, list[str]]]:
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

            plan: dict[str, Any] = {"database": database or "primera base activa que lo tenga", "material": material}
            if needs_activation:
                plan["activates_database"] = database
                plan["to_load"] = [{"name": name, "database": database} for name in requested]
                plan["note"] = "La base aún no está activa: los nombres se comprobarán al aplicar."
            else:
                found, existing, missing = resolve(_pick_databases(s, database))
                if missing:
                    detail = "; ".join(f"'{n}' (parecidos: {', '.join(alts) or 'ninguno de esa familia'})" for n, alts in missing.items())
                    raise ToolError(f"No están en el catálogo: {detail}. Consulta robot_list_catalog_sections.")
                plan["to_load"] = found
                plan["already_in_project"] = existing

            created_sections: list[str] = []

            def apply() -> dict[str, Any]:
                prefs = s.project.Preferences
                if needs_activation:
                    prefs.SectionsActive.Add(database)
                    _names_cache.pop(database, None)
                    if database.strip().upper() not in [n.upper() for n, _ in active_databases(s)]:
                        raise ToolError(f"Robot no activó la base '{database}'. Comprueba el nombre en Preferencias del proyecto.")
                    todo, existing_now, missing_now = resolve(_pick_databases(s, database))
                    if missing_now:
                        raise ToolError(f"La base '{database}' quedó activa, pero no tiene: {sorted(missing_now)}. No se cargó ningún perfil.")
                    plan["to_load"], plan["already_in_project"] = todo, existing_now
                else:
                    todo = plan["to_load"]
                if database:  # LoadFromDBase busca por orden de prioridad: se da prioridad a la base pedida
                    prefs.SetCurrentDatabase(om.IRobotDatabaseType.I_DT_SECTIONS, database)
                loaded = []
                for item in todo:
                    label = labels.Create(lt, item["name"])
                    data = om.IRobotBarSectionData(label.Data)
                    if not data.LoadFromDBase(item["name"]):
                        raise ToolError(
                            f"Robot no pudo leer '{item['name']}' del catálogo; se cargaron {len(loaded)} antes: "
                            f"{[x['name'] for x in loaded]}."
                        )
                    if material:
                        data.MaterialName = material
                    labels.Store(label)
                    if not labels.Exist(lt, item["name"]):
                        raise ToolError(f"Robot no guardó la sección '{item['name']}'.")
                    created_sections.append(item["name"])
                    after = section_item(s, labels.Get(lt, item["name"]))
                    if not after["area_cm2"]:
                        raise ToolError(f"La sección '{item['name']}' quedó sin área; revísala en Robot.")
                    loaded.append(
                        {"name": item["name"], "area_cm2": after["area_cm2"], "iy_cm4": after["iy_cm4"], "iz_cm4": after["iz_cm4"], "material": after["material"]}
                    )
                return {"loaded": loaded}

            def rollback() -> list[str]:
                deleted = []
                for sec_name in created_sections:
                    if labels.Exist(lt, sec_name):
                        labels.Delete(lt, sec_name)  # API: unverified
                        if not labels.Exist(lt, sec_name):
                            deleted.append(sec_name)
                return deleted

            return _execute(
                s,
                dry_run=dry_run,
                discard_results=False,
                plan=plan,
                apply=apply,
                affects_results=False,
                tool="robot_add_steel_sections",
                rollback=rollback,
            )

        return await on_robot(work)
