"""Definición de secciones metálicas paramétricas y helpers compartidos de comparación/rollback."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import M2_TO_CM2, M3_TO_CM3, M4_TO_CM4, M_TO_MM, num
from ...core.guard import _execute
from ...core.labels import section_item
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from ...engineering.section_props import section_angle, section_box, section_channel, section_i, section_tube

SteelShape = Literal["i", "box", "tube", "angle", "channel"]
_SEC_HINT = "Define la sección manualmente en Robot (Geometría > Propiedades > Secciones) o cárgala con robot_add_steel_sections."


def unverified_attr(obj: Any, iface: str, attr: str, hint: str = _SEC_HINT) -> Any:
    """Lee un miembro no verificado de RobotOM a través de core/api.unverified."""
    return unverified(f"{iface}.{attr}", lambda: getattr(obj, attr), hint)


def material_density(s: Session, material: str | None, default: float) -> float:
    """Valida que `material` exista si se indica y devuelve su densidad aproximada (kg/m³)."""
    if material is None:
        return default
    om, labels = s.om, s.structure.Labels
    lt_mat = om.IRobotLabelType.I_LT_MATERIAL
    if not (labels.Exist(lt_mat, material) or labels.IsAvailable(lt_mat, material)):
        raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials o créalo con robot_define_material.")
    try:
        ro = float(om.IRobotMaterialData(labels.Get(lt_mat, material).Data).RO)
        if ro > 0:
            return ro / 9.81
    except Exception:
        pass
    return default


def format_computed_props(props: dict[str, Any]) -> dict[str, Any]:
    """Convierte el diccionario SI de section_props.py a unidades de sección del servidor."""
    out: dict[str, Any] = {
        "shape": props["shape"],
        "area_cm2": num(props["A"] * M2_TO_CM2, 3),
        "iy_cm4": num(props["Iy"] * M4_TO_CM4, 2),
        "iz_cm4": num(props["Iz"] * M4_TO_CM4, 2),
        "it_cm4": num(props["It"] * M4_TO_CM4, 2),
        "wel_y_cm3": num(props["Wel_y"] * M3_TO_CM3, 2),
        "wel_z_cm3": num(props["Wel_z"] * M3_TO_CM3, 2),
        "wpl_y_cm3": num(props["Wpl_y"] * M3_TO_CM3, 2),
        "wpl_z_cm3": num(props["Wpl_z"] * M3_TO_CM3, 2),
        "mass_kg_m": num(props["mass_kg_m"], 3),
        "centroid_mm": {k: num(v * M_TO_MM, 2) for k, v in props["centroid"].items()},
        "it_formula": props["It_formula"],
    }
    if "Iu" in props:
        out["iu_cm4"] = num(props["Iu"] * M4_TO_CM4, 2)
        out["iv_cm4"] = num(props["Iv"] * M4_TO_CM4, 2)
        out["principal_angle_deg"] = num(props["principal_angle_deg"], 2)
    if props.get("note"):
        out["note"] = props["note"]
    return out


def compare_robot_props(after: dict[str, Any], computed: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Compara A, Iy, Iz e It leídos de Robot frente a los calculados e informa diferencias > 2%."""
    pairs = (
        ("area_cm2", after.get("area_cm2", 0.0), computed["area_cm2"]),
        ("iy_cm4", after.get("iy_cm4", 0.0), computed["iy_cm4"]),
        ("iz_cm4", after.get("iz_cm4", 0.0), computed["iz_cm4"]),
        ("it_cm4", after.get("ix_cm4", 0.0), computed["it_cm4"]),
    )
    diff_pct: dict[str, Any] = {}
    warnings: list[str] = []
    for key, rob_v, th_v in pairs:
        if th_v <= 0:
            continue
        pct = num((rob_v - th_v) / th_v * 100.0, 2)
        diff_pct[key] = pct
        if abs(pct) > 2.0:
            if key == "it_cm4":
                warnings.append(
                    f"Diferencia en It ({pct}%): Robot aplica corrección/fórmula numérica (y acuerdos), "
                    f"mientras que el cálculo analítico usa {computed['it_formula']}."
                )
            else:
                warnings.append(f"Diferencia en {key} de {pct}% (> 2%) respecto al cálculo teórico.")
    return diff_pct, warnings


def execute_section_definition(
    s: Session,
    *,
    tool: str,
    name: str,
    plan: dict[str, Any],
    material: str | None,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
    writer: Callable[[Any], None],
    computed_ui: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ejecuta creación/redefinición de etiqueta de sección con guarda overwrite, read-back y rollback."""
    om, labels = s.om, s.structure.Labels
    lt = om.IRobotLabelType.I_LT_BAR_SECTION
    exists = bool(labels.Exist(lt, name))
    current = section_item(s, labels.Get(lt, name)) if exists else None
    affected = current["bars_count"] if current else 0
    if exists and not overwrite:
        raise ToolError(f"La sección '{name}' ya existe y la usan {affected} barras. Usa otro nombre u overwrite=true.")
    full_plan: dict[str, Any] = {"action": "redefine" if exists else "create", "name": name, "bars_affected": affected, **plan}
    if current:
        full_plan["current"] = current

    prev_snap: dict[str, Any] | None = None

    def apply() -> dict[str, Any]:
        nonlocal prev_snap
        if exists:
            old_data = om.IRobotBarSectionData(labels.Get(lt, name).Data)
            dv = om.IRobotBarSectionDataValue
            prev_snap = {
                "shape": old_data.ShapeType,
                "material": str(old_data.MaterialName),
                "ax": float(old_data.GetValue(dv.I_BSDV_AX)),
                "ix": float(old_data.GetValue(dv.I_BSDV_IX)),
                "iy": float(old_data.GetValue(dv.I_BSDV_IY)),
                "iz": float(old_data.GetValue(dv.I_BSDV_IZ)),
            }
        label = labels.Get(lt, name) if exists else labels.Create(lt, name)
        data = om.IRobotBarSectionData(label.Data)
        writer(data)
        if material:
            data.MaterialName = material
        data.CalcNonstdGeometry()
        labels.Store(label)
        if not labels.Exist(lt, name):
            raise ToolError(f"Robot no guardó la sección '{name}'.")
        after = section_item(s, labels.Get(lt, name))
        out: dict[str, Any] = {"section_after": after}
        if computed_ui:
            diff_pct, warnings = compare_robot_props(after, computed_ui)
            out["diff_vs_computed_pct"] = diff_pct
            if warnings:
                out["warnings"] = warnings
        return out

    def rollback() -> list[str]:
        if not exists and labels.Exist(lt, name):
            labels.Delete(lt, name)  # API: unverified
            return [name] if not labels.Exist(lt, name) else []
        if exists and prev_snap is not None and labels.Exist(lt, name):
            lbl = labels.Get(lt, name)
            d = om.IRobotBarSectionData(lbl.Data)
            dv = om.IRobotBarSectionDataValue
            d.ShapeType = prev_snap["shape"]
            if prev_snap["material"]:
                d.MaterialName = prev_snap["material"]
            for m, k in ((dv.I_BSDV_AX, "ax"), (dv.I_BSDV_IX, "ix"), (dv.I_BSDV_IY, "iy"), (dv.I_BSDV_IZ, "iz")):
                try:
                    d.SetValue(m, prev_snap[k])
                except Exception:
                    pass
            labels.Store(lbl)
            return [f"restored:{name}"]
        return []

    return _execute(
        s, tool=tool, dry_run=dry_run, discard_results=discard_results,
        plan=full_plan, apply=apply, affects_results=affected > 0, rollback=rollback,
    )


def _steel_props_and_dims(
    shape: SteelShape, h_mm: float | None, b_mm: float | None, tw_mm: float | None, tf_mm: float | None, t_mm: float | None, d_mm: float | None, density: float
) -> tuple[dict[str, Any], dict[str, float]]:
    try:
        if shape == "i":
            if None in (h_mm, b_mm, tw_mm, tf_mm):
                raise ValueError("shape='i' requiere h_mm, b_mm, tw_mm y tf_mm.")
            assert h_mm is not None and b_mm is not None and tw_mm is not None and tf_mm is not None
            props = section_i(h_mm / 1e3, b_mm / 1e3, tw_mm / 1e3, tf_mm / 1e3, density)
            dims = {"h": h_mm / 1e3, "b": b_mm / 1e3, "tw": tw_mm / 1e3, "tf": tf_mm / 1e3}
        elif shape == "box":
            if h_mm is None or b_mm is None:
                raise ValueError("shape='box' requiere h_mm, b_mm y (t_mm o tw_mm + tf_mm).")
            tw = t_mm if t_mm is not None else tw_mm
            tf = t_mm if t_mm is not None else tf_mm
            if tw is None or tf is None:
                raise ValueError("shape='box' requiere t_mm o ambos tw_mm y tf_mm.")
            props = section_box(h_mm / 1e3, b_mm / 1e3, tw / 1e3, tf / 1e3, density)
            dims = {"h": h_mm / 1e3, "b": b_mm / 1e3, "tw": tw / 1e3, "tf": tf / 1e3}
        elif shape == "tube":
            if d_mm is None or t_mm is None:
                raise ValueError("shape='tube' requiere d_mm y t_mm.")
            props = section_tube(d_mm / 1e3, t_mm / 1e3, density)
            dims = {"d": d_mm / 1e3, "t": t_mm / 1e3}
        elif shape == "channel":
            if None in (h_mm, b_mm, tw_mm, tf_mm):
                raise ValueError("shape='channel' requiere h_mm, b_mm, tw_mm y tf_mm.")
            assert h_mm is not None and b_mm is not None and tw_mm is not None and tf_mm is not None
            props = section_channel(h_mm / 1e3, b_mm / 1e3, tw_mm / 1e3, tf_mm / 1e3, density)
            dims = {"h": h_mm / 1e3, "b": b_mm / 1e3, "tw": tw_mm / 1e3, "tf": tf_mm / 1e3}
        else:
            if h_mm is None or b_mm is None:
                raise ValueError("shape='angle' requiere h_mm, b_mm y (t_mm o tw_mm + tf_mm).")
            tw = t_mm if t_mm is not None else tw_mm
            tf = t_mm if t_mm is not None else tf_mm
            if tw is None or tf is None:
                raise ValueError("shape='angle' requiere t_mm o ambos tw_mm y tf_mm.")
            props = section_angle(h_mm / 1e3, b_mm / 1e3, tw / 1e3, tf / 1e3, density)
            dims = {"h": h_mm / 1e3, "b": b_mm / 1e3, "tw": tw / 1e3, "tf": tf / 1e3}
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return props, dims


def _write_steel_nonstd(om: Any, data: Any, shape: SteelShape, dims: dict[str, float]) -> None:
    bst, bsst, ndv = om.IRobotBarSectionType, om.IRobotBarSectionShapeType, om.IRobotBarSectionNonstdDataValue
    type_map = {
        "i": ("I_BST_NS_I", "I_BSST_USER_I_BISYM"),
        "box": ("I_BST_NS_BOX", "I_BSST_USER_BOX"),
        "tube": ("I_BST_NS_TUBE", "I_BSST_USER_TUBE"),
        "channel": ("I_BST_NS_C", "I_BSST_USER_C_SHAPE"),
        "angle": ("I_BST_NS_L", "I_BSST_USER_L"),
    }
    t_name, s_name = type_map[shape]
    data.Type = unverified_attr(bst, "IRobotBarSectionType", t_name)  # API: unverified
    data.ShapeType = unverified_attr(bsst, "IRobotBarSectionShapeType", s_name)  # API: unverified
    ns = unverified("IRobotBarSectionData.CreateNonstd", lambda: data.CreateNonstd(0), _SEC_HINT)  # API: unverified
    val_map = {
        "i": (("I_BSNDV_I_H", "h"), ("I_BSNDV_I_B", "b"), ("I_BSNDV_I_TW", "tw"), ("I_BSNDV_I_TF", "tf")),
        "box": (("I_BSNDV_BOX_H", "h"), ("I_BSNDV_BOX_B", "b"), ("I_BSNDV_BOX_TW", "tw"), ("I_BSNDV_BOX_TF", "tf")),
        "tube": (("I_BSNDV_TUBE_D", "d"), ("I_BSNDV_TUBE_T", "t")),
        "channel": (("I_BSNDV_C_H", "h"), ("I_BSNDV_C_B", "b"), ("I_BSNDV_C_TW", "tw"), ("I_BSNDV_C_TF", "tf")),
        "angle": (("I_BSNDV_L_H", "h"), ("I_BSNDV_L_B", "b"), ("I_BSNDV_L_TW", "tw"), ("I_BSNDV_L_TF", "tf")),
    }
    for enum_key, dkey in val_map[shape]:
        ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", enum_key), dims[dkey])  # API: unverified


def _work_define_steel_section(
    s: Session, name: str, shape: SteelShape, h_mm: float | None, b_mm: float | None, tw_mm: float | None,
    tf_mm: float | None, t_mm: float | None, d_mm: float | None, material: str | None, overwrite: bool, dry_run: bool, discard_results: bool,
) -> dict[str, Any]:
    density = material_density(s, material, 7850.0)
    props, dims = _steel_props_and_dims(shape, h_mm, b_mm, tw_mm, tf_mm, t_mm, d_mm, density)
    computed_ui = format_computed_props(props)
    plan = {"section": {"shape": shape, "dimensions_mm": {k: num(v * M_TO_MM, 2) for k, v in dims.items()}, "material": material}, "computed": computed_ui}
    return execute_section_definition(
        s, tool="robot_define_steel_section", name=name, plan=plan, material=material,
        overwrite=overwrite, dry_run=dry_run, discard_results=discard_results,
        writer=lambda data: _write_steel_nonstd(s.om, data, shape, dims), computed_ui=computed_ui,
    )


async def robot_define_steel_section(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la sección metálica.")],
    shape: Annotated[SteelShape, Field(description="Forma paramétrica: i | box | tube | angle | channel.")],
    h_mm: Annotated[float | None, Field(gt=0, description="Canto total h en mm (i, box, channel, angle).")] = None,
    b_mm: Annotated[float | None, Field(gt=0, description="Ancho de ala b en mm (i, box, channel, angle).")] = None,
    tw_mm: Annotated[float | None, Field(gt=0, description="Espesor de alma tw en mm.")] = None,
    tf_mm: Annotated[float | None, Field(gt=0, description="Espesor de ala tf en mm.")] = None,
    t_mm: Annotated[float | None, Field(gt=0, description="Espesor uniforme t en mm (tube, o box/angle si paredes iguales).")] = None,
    d_mm: Annotated[float | None, Field(gt=0, description="Diámetro exterior d en mm (solo shape='tube').")] = None,
    material: Annotated[str | None, Field(description="Material existente (robot_list_materials con only_used=false).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite redefinir una sección existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o redefine una sección metálica paramétrica desde sus dimensiones en mm y compara con cálculo analítico."""
    return await on_robot(
        lambda s: _work_define_steel_section(s, name, shape, h_mm, b_mm, tw_mm, tf_mm, t_mm, d_mm, material, overwrite, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de secciones metálicas paramétricas."""
    mcp.tool(name="robot_define_steel_section", title="Definir sección metálica paramétrica", annotations=OVERWRITE)(robot_define_steel_section)
