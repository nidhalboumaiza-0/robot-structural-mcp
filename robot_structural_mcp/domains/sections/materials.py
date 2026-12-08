"""Lectura compartida y definición de materiales en Robot."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import N_TO_KN, PA_TO_MPA, enum_name, num
from ...core.guard import _execute
from ...core.labels import project_labels
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session

MaterialKind = Literal["concrete", "steel", "timber", "aluminium", "other"]
_MAT_HINT = "Define o edita el material manualmente en Robot (Herramientas > Preferencias del proyecto > Materiales)."


def material_usage(s: Session) -> dict[str, set[str]]:
    """Mapa nombre_material -> {'bars', 'sections', 'panel_thicknesses'} según uso real en el modelo."""
    om = s.om
    lt = om.IRobotLabelType
    labels = s.structure.Labels
    used_by: dict[str, set[str]] = {}
    for label in project_labels(s, lt.I_LT_BAR_SECTION, only_used=True):
        used_by.setdefault(str(om.IRobotBarSectionData(label.Data).MaterialName), set()).add("sections")
    for label in project_labels(s, lt.I_LT_PANEL_THICKNESS, only_used=True):
        used_by.setdefault(str(om.IRobotThicknessData(label.Data).MaterialName), set()).add("panel_thicknesses")
    for label in project_labels(s, lt.I_LT_MATERIAL, only_used=False):
        name = str(label.Name)
        if labels.IsUsed(lt.I_LT_MATERIAL, name):
            used_by.setdefault(name, set()).add("bars")
    return used_by


def material_item(s: Session, label: Any, used_by: dict[str, set[str]]) -> dict[str, Any]:
    """Serializa una etiqueta de material con sus propiedades mecánicas y térmicas."""
    name = str(label.Name)
    data = s.om.IRobotMaterialData(label.Data)
    lx = unverified("IRobotMaterialData.LX", lambda: data.LX, _MAT_HINT)  # API: unverified
    rt = unverified("IRobotMaterialData.RT", lambda: data.RT, _MAT_HINT)  # API: unverified
    item: dict[str, Any] = {
        "name": name,
        "used_by": sorted(used_by.get(name, ())),
        "type": enum_name(data.Type),
        "e_mpa": num(data.E * PA_TO_MPA, 1),
        "poisson": num(data.NU, 3),
        "unit_weight_kn_m3": num(data.RO * N_TO_KN, 3),
        "strength_mpa": num(data.RE * PA_TO_MPA, 2),
    }
    if lx is not None:
        item["thermal_coeff"] = num(lx, 8)
    if rt is not None:
        item["tensile_strength_mpa"] = num(rt * PA_TO_MPA, 2)
    return item


def _material_type_enum(om: Any, kind: MaterialKind) -> Any:
    mt = om.IRobotMaterialType
    specs = {
        "concrete": ("IRobotMaterialType.I_MT_CONCRETE", lambda: mt.I_MT_CONCRETE),  # API: unverified
        "steel": ("IRobotMaterialType.I_MT_STEEL", lambda: mt.I_MT_STEEL),  # API: unverified
        "timber": ("IRobotMaterialType.I_MT_TIMBER", lambda: mt.I_MT_TIMBER),  # API: unverified
        "aluminium": ("IRobotMaterialType.I_MT_ALUMINIUM", lambda: mt.I_MT_ALUMINIUM),  # API: unverified
        "other": ("IRobotMaterialType.I_MT_OTHER", lambda: mt.I_MT_OTHER),  # API: unverified
    }
    member, getter = specs[kind]
    return unverified(member, getter, _MAT_HINT)


def _copy_material_fields(om: Any, src_label: Any, dst_data: Any) -> None:
    src = om.IRobotMaterialData(src_label.Data)
    dst_data.Type = src.Type
    dst_data.E = src.E
    dst_data.NU = src.NU
    dst_data.RO = src.RO
    dst_data.RE = src.RE
    dst_data.LX = unverified("IRobotMaterialData.LX", lambda: src.LX, _MAT_HINT)  # API: unverified
    dst_data.RT = unverified("IRobotMaterialData.RT", lambda: src.RT, _MAT_HINT)  # API: unverified
    dst_data.Kirchoff = unverified("IRobotMaterialData.Kirchoff", lambda: src.Kirchoff, _MAT_HINT)  # API: unverified


def _load_from_catalog(s: Session, labels: Any, lt_mat: Any, data: Any, catalog_name: str) -> None:
    loaded = bool(unverified("IRobotMaterialData.LoadFromDBase", lambda: data.LoadFromDBase(catalog_name), _MAT_HINT))  # API: unverified
    if loaded:
        return
    if labels.Exist(lt_mat, catalog_name) or labels.IsAvailable(lt_mat, catalog_name):
        _copy_material_fields(s.om, labels.Get(lt_mat, catalog_name), data)
        return
    raise ToolError(
        f"No se encontró el material '{catalog_name}' en la base de materiales activa. "
        "Comprueba el nombre exacto o la base activa con robot_get_preferences."
    )


def _verify_material_readback(
    after: dict[str, Any], e_mpa: float | None, nu: float | None, density: float | None
) -> None:
    if e_mpa is not None and abs(after["e_mpa"] - e_mpa) > max(0.5, 0.005 * e_mpa):
        raise ToolError(f"Robot guardó otro módulo E ({after['e_mpa']} MPa frente a {e_mpa} MPa).")
    if nu is not None and abs(after["poisson"] - nu) > 0.005:
        raise ToolError(f"Robot guardó otro coeficiente de Poisson ({after['poisson']} frente a {nu}).")
    if density is not None and abs(after["unit_weight_kn_m3"] - density) > 0.05:
        raise ToolError(f"Robot guardó otro peso específico ({after['unit_weight_kn_m3']} kN/m³ frente a {density}).")


def _populate_material_data(
    s: Session,
    labels: Any,
    lt_mat: Any,
    data: Any,
    from_database: str | None,
    type: MaterialKind | None,
    e_mpa: float | None,
    nu: float | None,
    density: float | None,
    thermal_coeff: float | None,
    strength_mpa: float | None,
    tensile_strength_mpa: float | None,
) -> None:
    if from_database:
        _load_from_catalog(s, labels, lt_mat, data, from_database.strip())
    if type is not None:
        data.Type = _material_type_enum(s.om, type)
    if e_mpa is not None:
        data.E = e_mpa / PA_TO_MPA
    if nu is not None:
        data.NU = nu
    if e_mpa is not None or nu is not None:
        def _set_g() -> None:
            data.Kirchoff = data.E / (2.0 * (1.0 + data.NU))  # API: unverified
        unverified("IRobotMaterialData.Kirchoff", _set_g, _MAT_HINT)
    if density is not None:
        data.RO = density / N_TO_KN
    if thermal_coeff is not None:
        def _set_lx() -> None:
            data.LX = thermal_coeff  # API: unverified
        unverified("IRobotMaterialData.LX", _set_lx, _MAT_HINT)
    if strength_mpa is not None:
        data.RE = strength_mpa / PA_TO_MPA
    if tensile_strength_mpa is not None:
        def _set_rt() -> None:
            data.RT = tensile_strength_mpa / PA_TO_MPA  # API: unverified
        unverified("IRobotMaterialData.RT", _set_rt, _MAT_HINT)


def _work_define_material(
    s: Session,
    name: str,
    from_database: str | None,
    type: MaterialKind | None,
    e_mpa: float | None,
    nu: float | None,
    density: float | None,
    thermal_coeff: float | None,
    strength_mpa: float | None,
    tensile_strength_mpa: float | None,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    labels = s.structure.Labels
    lt_mat = om.IRobotLabelType.I_LT_MATERIAL
    if from_database is None and any(v is None for v in (type, e_mpa, nu, density)):
        raise ToolError("Sin from_database debes indicar type, e_mpa, nu y density para definir un material completo.")
    exists = bool(labels.Exist(lt_mat, name))
    used_map = material_usage(s)
    used_in = sorted(used_map.get(name, ()))
    current = material_item(s, labels.Get(lt_mat, name), used_map) if exists else None
    if exists and not overwrite:
        raise ToolError(
            f"El material '{name}' ya existe (usado en: {used_in or 'ningún elemento'}). "
            "Usa otro nombre u overwrite=true para sobrescribirlo."
        )
    wanted = {
        k: v
        for k, v in (
            ("name", name),
            ("from_database", from_database),
            ("type", type),
            ("e_mpa", e_mpa),
            ("nu", nu),
            ("density_kn_m3", density),
            ("thermal_coeff", thermal_coeff),
            ("strength_mpa", strength_mpa),
            ("tensile_strength_mpa", tensile_strength_mpa),
        )
        if v is not None
    }
    plan: dict[str, Any] = {"action": "redefine" if exists else "create", "material": wanted, "used_by": used_in}
    if current is not None:
        plan["current"] = current

    def apply() -> dict[str, Any]:
        label = labels.Get(lt_mat, name) if exists else labels.Create(lt_mat, name)
        _populate_material_data(
            s, labels, lt_mat, om.IRobotMaterialData(label.Data), from_database, type, e_mpa, nu, density, thermal_coeff, strength_mpa, tensile_strength_mpa
        )
        labels.Store(label)
        if not labels.Exist(lt_mat, name):
            raise ToolError(f"Robot no guardó la etiqueta de material '{name}'.")
        after = material_item(s, labels.Get(lt_mat, name), material_usage(s))
        _verify_material_readback(after, e_mpa, nu, density)
        return {"material_after": after}

    def rollback() -> list[str]:
        if not exists and labels.Exist(lt_mat, name):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_mat, name), _MAT_HINT)  # API: unverified
            if not labels.Exist(lt_mat, name):
                return [name]
        return []

    return _execute(
        s,
        tool="robot_define_material",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        affects_results=bool(exists and used_in),
        rollback=rollback,
    )


async def robot_define_material(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la etiqueta de material, p. ej. 'H28' o 'S355'.")],
    from_database: Annotated[
        str | None,
        Field(description="Nombre exacto en la base activa de Robot (p. ej. 'C25/30', 'S355'). Opcional: permite partir del catálogo."),
    ] = None,
    type: Annotated[
        MaterialKind | None,
        Field(description="Tipo de material: concrete, steel, timber, aluminium u other (obligatorio sin from_database)."),
    ] = None,
    e_mpa: Annotated[float | None, Field(gt=0, description="Módulo de elasticidad E en MPa (obligatorio sin from_database).")] = None,
    nu: Annotated[float | None, Field(ge=0.0, lt=0.5, description="Coeficiente de Poisson ν en [0, 0.5) (obligatorio sin from_database).")] = None,
    density: Annotated[float | None, Field(gt=0, description="Peso específico en kN/m³ (obligatorio sin from_database).")] = None,
    thermal_coeff: Annotated[float | None, Field(ge=0.0, description="Coeficiente de dilatación térmica en 1/°C, p. ej. 1e-5.")] = None,
    strength_mpa: Annotated[
        float | None, Field(ge=0.0, description="Resistencia característica RE en MPa (f'c/fck en hormigón, fy en acero).")
    ] = None,
    tensile_strength_mpa: Annotated[
        float | None, Field(ge=0.0, description="Resistencia última a tracción RT en MPa (fu en acero, fctm en hormigón).")
    ] = None,
    overwrite: Annotated[bool, Field(description="true = permite redefinir un material que ya existe en el proyecto.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o redefine un material estructural en Robot desde la base activa o con propiedades manuales.

    Si el material ya existe exige overwrite=true. Si además está asignado a barras, secciones usadas
    o espesores en uso y hay resultados vigentes, exige discard_results=true. Relee el material guardado.
    Devuelve {dry_run, applied, …, action, material, used_by, next_step? | material_after}.
    """
    return await on_robot(
        lambda s: _work_define_material(
            s, name, from_database, type, e_mpa, nu, density, thermal_coeff, strength_mpa, tensile_strength_mpa, overwrite, dry_run, discard_results
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de escritura de materiales."""
    mcp.tool(name="robot_define_material", title="Definir o cargar material", annotations=OVERWRITE)(robot_define_material)
