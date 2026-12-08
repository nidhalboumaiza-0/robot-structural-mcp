"""Secciones de hormigón (T, L, circular), madera rectangular y variables/acarteladas."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import M_TO_CM, M_TO_MM
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session
from ...engineering.section_props import section_circle, section_i, section_l, section_rect, section_t
from .custom import execute_section_definition, format_computed_props, material_density, unverified_attr

ConcreteShape = Literal["rectangular", "t", "l", "circular", "hollow_circular"]
TaperShape = Literal["i", "rectangular"]
_CONCR_HINT = "Define la sección de hormigón manualmente en Robot (Geometría > Propiedades > Secciones)."
_TAPER_HINT = "Si Robot no admite sección variable en tu versión, divide la barra con robot_divide_bars y asigna secciones escalonadas."


def _concrete_props_and_writer(
    s: Session,
    shape: ConcreteShape,
    kind: Literal["beam", "column"],
    b_cm: float | None,
    h_cm: float | None,
    bf_cm: float | None,
    hf_cm: float | None,
    bw_cm: float | None,
    side: Literal["left", "right"],
    d_cm: float | None,
    di_cm: float | None,
    iy_factor: float | None,
    iz_factor: float | None,
    density: float,
) -> tuple[dict[str, Any], dict[str, Any], Any]:
    om = s.om
    if shape == "hollow_circular":
        raise ToolError(
            "IRobotBarSectionConcreteData no expone diámetro interior para secciones circulares huecas de hormigón "
            "(solo I_BSCDV_COL_DE). Usa robot_define_steel_section(shape='tube', material=...) o un diámetro macizo equivalente."
        )
    try:
        if shape == "rectangular":
            if b_cm is None or h_cm is None:
                raise ValueError("shape='rectangular' requiere b_cm y h_cm.")
            props = section_rect(b_cm / M_TO_CM, h_cm / M_TO_CM, density)
            dims_ui: dict[str, Any] = {"b_cm": b_cm, "h_cm": h_cm, "kind": kind}
        elif shape == "circular":
            if d_cm is None:
                raise ValueError("shape='circular' requiere d_cm.")
            _ = di_cm
            props = section_circle(d_cm / M_TO_CM, density)
            dims_ui = {"d_cm": d_cm}
        elif shape == "t":
            if None in (bf_cm, hf_cm, bw_cm, h_cm):
                raise ValueError("shape='t' requiere bf_cm, hf_cm, bw_cm y h_cm.")
            assert bf_cm is not None and hf_cm is not None and bw_cm is not None and h_cm is not None
            props = section_t(bf_cm / M_TO_CM, hf_cm / M_TO_CM, bw_cm / M_TO_CM, h_cm / M_TO_CM, density)
            dims_ui = {"bf_cm": bf_cm, "hf_cm": hf_cm, "bw_cm": bw_cm, "h_cm": h_cm}
        else:
            if None in (bf_cm, hf_cm, bw_cm, h_cm):
                raise ValueError("shape='l' requiere bf_cm, hf_cm, bw_cm y h_cm.")
            assert bf_cm is not None and hf_cm is not None and bw_cm is not None and h_cm is not None
            props = section_l(bf_cm / M_TO_CM, hf_cm / M_TO_CM, bw_cm / M_TO_CM, h_cm / M_TO_CM, side=side, density=density)
            dims_ui = {"bf_cm": bf_cm, "hf_cm": hf_cm, "bw_cm": bw_cm, "h_cm": h_cm, "side": side}
    except ValueError as exc:
        raise ToolError(str(exc)) from exc

    def write(data: Any) -> None:
        shapes = om.IRobotBarSectionShapeType
        cv = om.IRobotBarSectionConcreteDataValue
        concrete = data.Concrete
        if shape == "rectangular":
            data.ShapeType = shapes.I_BSST_CONCR_COL_R if kind == "column" else shapes.I_BSST_CONCR_BEAM_RECT
            concrete.SetValue(cv.I_BSCDV_BEAM_B, dims_ui["b_cm"] / M_TO_CM)
            concrete.SetValue(cv.I_BSCDV_BEAM_H, dims_ui["h_cm"] / M_TO_CM)
        elif shape == "circular":
            data.ShapeType = unverified_attr(shapes, "IRobotBarSectionShapeType", "I_BSST_CONCR_COL_C", _CONCR_HINT)  # API: unverified
            concrete.SetValue(unverified_attr(cv, "IRobotBarSectionConcreteDataValue", "I_BSCDV_COL_DE", _CONCR_HINT), dims_ui["d_cm"] / M_TO_CM)  # API: unverified
        else:
            st_name = "I_BSST_CONCR_BEAM_T" if shape == "t" else "I_BSST_CONCR_BEAM_L"
            data.ShapeType = unverified_attr(shapes, "IRobotBarSectionShapeType", st_name, _CONCR_HINT)  # API: unverified
            concrete.SetValue(cv.I_BSCDV_BEAM_B, dims_ui["bw_cm"] / M_TO_CM)
            concrete.SetValue(cv.I_BSCDV_BEAM_H, dims_ui["h_cm"] / M_TO_CM)
            concrete.SetValue(unverified_attr(cv, "IRobotBarSectionConcreteDataValue", "I_BSCDV_BEAM_BF", _CONCR_HINT), dims_ui["bf_cm"] / M_TO_CM)  # API: unverified
            concrete.SetValue(unverified_attr(cv, "IRobotBarSectionConcreteDataValue", "I_BSCDV_BEAM_HF", _CONCR_HINT), dims_ui["hf_cm"] / M_TO_CM)  # API: unverified
        if iy_factor is not None or iz_factor is not None:
            concrete.SetReduction(True, 1.0, iy_factor or 1.0, iz_factor or 1.0)

    return props, dims_ui, write


def _work_define_concrete_shape(
    s: Session, name: str, shape: ConcreteShape, kind: Literal["beam", "column"], b_cm: float | None, h_cm: float | None,
    bf_cm: float | None, hf_cm: float | None, bw_cm: float | None, side: Literal["left", "right"], d_cm: float | None, di_cm: float | None,
    material: str | None, iy_factor: float | None, iz_factor: float | None, overwrite: bool, dry_run: bool, discard_results: bool,
) -> dict[str, Any]:
    density = material_density(s, material, 2500.0)
    props, dims_ui, writer = _concrete_props_and_writer(
        s, shape, kind, b_cm, h_cm, bf_cm, hf_cm, bw_cm, side, d_cm, di_cm, iy_factor, iz_factor, density
    )
    computed_ui = format_computed_props(props)
    plan: dict[str, Any] = {"section": {"shape": shape, **dims_ui, "material": material}, "computed": computed_ui}
    if iy_factor is not None or iz_factor is not None:
        plan["section"]["inertia_reduction"] = {"ix": 1.0, "iy": iy_factor or 1.0, "iz": iz_factor or 1.0}
    return execute_section_definition(
        s, tool="robot_define_concrete_shape", name=name, plan=plan, material=material,
        overwrite=overwrite, dry_run=dry_run, discard_results=discard_results, writer=writer, computed_ui=computed_ui,
    )


async def robot_define_concrete_shape(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la sección de hormigón.")],
    shape: Annotated[ConcreteShape, Field(description="Forma: rectangular | t | l | circular | hollow_circular.")],
    kind: Annotated[Literal["beam", "column"], Field(description="Solo para rectangular: beam | column.")] = "beam",
    b_cm: Annotated[float | None, Field(gt=0, le=500, description="Ancho b en cm (rectangular).")] = None,
    h_cm: Annotated[float | None, Field(gt=0, le=500, description="Altura total h en cm (rectangular, t, l).")] = None,
    bf_cm: Annotated[float | None, Field(gt=0, le=1000, description="Ancho de ala bf en cm (t, l).")] = None,
    hf_cm: Annotated[float | None, Field(gt=0, le=500, description="Espesor de ala hf en cm (t, l).")] = None,
    bw_cm: Annotated[float | None, Field(gt=0, le=500, description="Ancho de nervio bw en cm (t, l).")] = None,
    side: Annotated[Literal["left", "right"], Field(description="Lado del ala respecto al alma en forma 'l'.")] = "right",
    d_cm: Annotated[float | None, Field(gt=0, le=500, description="Diámetro exterior d en cm (circular).")] = None,
    di_cm: Annotated[float | None, Field(gt=0, le=500, description="Diámetro interior en cm (solo informativo; Robot RC no lo soporta).")] = None,
    material: Annotated[str | None, Field(description="Material existente (robot_list_materials).")] = None,
    iy_factor: Annotated[float | None, Field(gt=0, le=1, description="Factor de inercia agrietada Iy.")] = None,
    iz_factor: Annotated[float | None, Field(gt=0, le=1, description="Factor de inercia agrietada Iz.")] = None,
    overwrite: Annotated[bool, Field(description="true = permite redefinir una sección existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o redefine secciones de hormigón en T, L, circular o rectangular manteniendo factores de rigidez."""
    return await on_robot(
        lambda s: _work_define_concrete_shape(
            s, name, shape, kind, b_cm, h_cm, bf_cm, hf_cm, bw_cm, side, d_cm, di_cm, material, iy_factor, iz_factor, overwrite, dry_run, discard_results
        )
    )


def _work_define_timber_section(
    s: Session, name: str, b_cm: float, h_cm: float, material: str | None, overwrite: bool, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    density = material_density(s, material, 500.0)
    props = section_rect(b_cm / M_TO_CM, h_cm / M_TO_CM, density)
    computed_ui = format_computed_props(props)
    plan = {"section": {"shape": "WOOD_RECT", "b_cm": b_cm, "h_cm": h_cm, "material": material}, "computed": computed_ui}
    om = s.om

    def write(data: Any) -> None:
        bst, bsst, ndv = om.IRobotBarSectionType, om.IRobotBarSectionShapeType, om.IRobotBarSectionNonstdDataValue
        data.Type = unverified_attr(bst, "IRobotBarSectionType", "I_BST_NS_RECT")  # API: unverified
        data.ShapeType = unverified_attr(bsst, "IRobotBarSectionShapeType", "I_BSST_WOOD_RECT")  # API: unverified
        ns = unverified("IRobotBarSectionData.CreateNonstd", lambda: data.CreateNonstd(0), _CONCR_HINT)  # API: unverified
        ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", "I_BSNDV_RECT_B"), b_cm / M_TO_CM)  # API: unverified
        ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", "I_BSNDV_RECT_H"), h_cm / M_TO_CM)  # API: unverified

    return execute_section_definition(
        s, tool="robot_define_timber_section", name=name, plan=plan, material=material,
        overwrite=overwrite, dry_run=dry_run, discard_results=discard_results, writer=write, computed_ui=computed_ui,
    )


async def robot_define_timber_section(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la sección de madera.")],
    b_cm: Annotated[float, Field(gt=0, le=300, description="Ancho b en cm.")],
    h_cm: Annotated[float, Field(gt=0, le=300, description="Canto h en cm.")],
    material: Annotated[str | None, Field(description="Material de madera existente (p. ej. GL24h / C24).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite redefinir una sección existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define una sección rectangular de madera (I_BSST_WOOD_RECT) con material opcional y verificación geométrica."""
    return await on_robot(lambda s: _work_define_timber_section(s, name, b_cm, h_cm, material, overwrite, dry_run, discard_results))


def _work_define_tapered_section(
    s: Session, name: str, shape: TaperShape, h_start_mm: float, b_start_mm: float, tw_start_mm: float | None, tf_start_mm: float | None,
    h_end_mm: float, b_end_mm: float, tw_end_mm: float | None, tf_end_mm: float | None, material: str | None,
    overwrite: bool, dry_run: bool, discard_results: bool,
) -> dict[str, Any]:
    density = material_density(s, material, 7850.0 if shape == "i" else 2500.0)
    try:
        if shape == "i":
            if None in (tw_start_mm, tf_start_mm, tw_end_mm, tf_end_mm):
                raise ValueError("shape='i' requiere tw_start_mm, tf_start_mm, tw_end_mm y tf_end_mm.")
            assert tw_start_mm is not None and tf_start_mm is not None and tw_end_mm is not None and tf_end_mm is not None
            p0 = section_i(h_start_mm / M_TO_MM, b_start_mm / M_TO_MM, tw_start_mm / M_TO_MM, tf_start_mm / M_TO_MM, density)
            p1 = section_i(h_end_mm / M_TO_MM, b_end_mm / M_TO_MM, tw_end_mm / M_TO_MM, tf_end_mm / M_TO_MM, density)
        else:
            p0 = section_rect(b_start_mm / M_TO_MM, h_start_mm / M_TO_MM, density)
            p1 = section_rect(b_end_mm / M_TO_MM, h_end_mm / M_TO_MM, density)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    plan = {"section": {"shape": shape, "material": material}, "computed_start": format_computed_props(p0), "computed_end": format_computed_props(p1)}
    om = s.om

    def write(data: Any) -> None:
        bst, bsst, ndv = om.IRobotBarSectionType, om.IRobotBarSectionShapeType, om.IRobotBarSectionNonstdDataValue
        data.Type = unverified_attr(bst, "IRobotBarSectionType", "I_BST_NS_I" if shape == "i" else "I_BST_NS_RECT", _TAPER_HINT)  # API: unverified
        data.ShapeType = unverified_attr(bsst, "IRobotBarSectionShapeType", "I_BSST_USER_I_BISYM" if shape == "i" else "I_BSST_RECT_FILLED", _TAPER_HINT)  # API: unverified
        ns0 = unverified("IRobotBarSectionData.CreateNonstd(0)", lambda: data.CreateNonstd(0), _TAPER_HINT)  # API: unverified
        ns1 = unverified("IRobotBarSectionData.CreateNonstd(1)", lambda: data.CreateNonstd(1), _TAPER_HINT)  # API: unverified
        if shape == "i":
            assert tw_start_mm is not None and tf_start_mm is not None and tw_end_mm is not None and tf_end_mm is not None
            for ns, (hm, bm, twm, tfm) in ((ns0, (h_start_mm, b_start_mm, tw_start_mm, tf_start_mm)), (ns1, (h_end_mm, b_end_mm, tw_end_mm, tf_end_mm))):
                for ek, val_mm in (("I_BSNDV_I_H", hm), ("I_BSNDV_I_B", bm), ("I_BSNDV_I_TW", twm), ("I_BSNDV_I_TF", tfm)):
                    ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", ek, _TAPER_HINT), val_mm / M_TO_MM)  # API: unverified
        else:
            for ns, (bm, hm) in ((ns0, (b_start_mm, h_start_mm)), (ns1, (b_end_mm, h_end_mm))):
                ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", "I_BSNDV_RECT_B", _TAPER_HINT), bm / M_TO_MM)  # API: unverified
                ns.SetValue(unverified_attr(ndv, "IRobotBarSectionNonstdDataValue", "I_BSNDV_RECT_H", _TAPER_HINT), hm / M_TO_MM)  # API: unverified

    return execute_section_definition(
        s, tool="robot_define_tapered_section", name=name, plan=plan, material=material,
        overwrite=overwrite, dry_run=dry_run, discard_results=discard_results, writer=write,
    )


async def robot_define_tapered_section(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la sección variable/acartelada.")],
    shape: Annotated[TaperShape, Field(description="Forma variable: i | rectangular.")],
    h_start_mm: Annotated[float, Field(gt=0, description="Canto inicial h1 en mm.")],
    b_start_mm: Annotated[float, Field(gt=0, description="Ancho inicial b1 en mm.")],
    h_end_mm: Annotated[float, Field(gt=0, description="Canto final h2 en mm.")],
    b_end_mm: Annotated[float, Field(gt=0, description="Ancho final b2 en mm.")],
    tw_start_mm: Annotated[float | None, Field(gt=0, description="Espesor de alma inicial tw1 en mm (shape='i').")] = None,
    tf_start_mm: Annotated[float | None, Field(gt=0, description="Espesor de ala inicial tf1 en mm (shape='i').")] = None,
    tw_end_mm: Annotated[float | None, Field(gt=0, description="Espesor de alma final tw2 en mm (shape='i').")] = None,
    tf_end_mm: Annotated[float | None, Field(gt=0, description="Espesor de ala final tf2 en mm (shape='i').")] = None,
    material: Annotated[str | None, Field(description="Material existente (robot_list_materials).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite redefinir una sección existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define una sección de canto variable (acartelada) en I o rectangular mediante CreateNonstd(0) y CreateNonstd(1)."""
    return await on_robot(
        lambda s: _work_define_tapered_section(
            s, name, shape, h_start_mm, b_start_mm, tw_start_mm, tf_start_mm, h_end_mm, b_end_mm, tw_end_mm, tf_end_mm, material, overwrite, dry_run, discard_results
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra secciones de hormigón con formas, madera y variables."""
    mcp.tool(name="robot_define_concrete_shape", title="Definir sección de hormigón (T, L, circular)", annotations=OVERWRITE)(robot_define_concrete_shape)
    mcp.tool(name="robot_define_timber_section", title="Definir sección rectangular de madera", annotations=OVERWRITE)(robot_define_timber_section)
    mcp.tool(name="robot_define_tapered_section", title="Definir sección de canto variable", annotations=OVERWRITE)(robot_define_tapered_section)
