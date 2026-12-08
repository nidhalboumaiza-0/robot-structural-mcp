"""Espesores, modelos de cálculo y opciones de malla para paneles."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection
from ..sections.read import _thickness_info

_PANEL_HINT = "Configura este espesor, modelo o malla manualmente en Robot (Geometría > Propiedades / Paneles)."
PanelModelKind = Literal["shell", "plate", "membrane", "load_transfer_one_way", "load_transfer_two_way"]
DiaphragmKind = Literal["none", "rigid", "flexible"]
MeshTypeKind = Literal["delaunay", "coons", "automatic"]


def _work_define_thickness(
    s: Session,
    name: str,
    type: Literal["homogeneous", "ribbed"],
    thickness_m: float | None,
    slab_thickness_m: float | None,
    rib_depth_m: float | None,
    rib_width_m: float | None,
    rib_spacing_m: float | None,
    direction: Literal["x", "y"],
    material: str | None,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    lt_thk, lt_mat = om.IRobotLabelType.I_LT_PANEL_THICKNESS, om.IRobotLabelType.I_LT_MATERIAL
    if type == "homogeneous" and thickness_m is None:
        raise ToolError("type='homogeneous' requiere thickness_m > 0.")
    if type == "ribbed" and any(v is None for v in (slab_thickness_m, rib_depth_m, rib_width_m, rib_spacing_m)):
        raise ToolError("type='ribbed' requiere slab_thickness_m, rib_depth_m, rib_width_m y rib_spacing_m.")
    if material and not (labels.Exist(lt_mat, material) or labels.IsAvailable(lt_mat, material)):
        raise ToolError(f"No existe el material '{material}'. Consulta robot_list_materials con only_used=false.")
    exists = bool(labels.Exist(lt_thk, name))
    used_cnt = s.structure.Selections.CreateByLabel(om.IRobotObjectType.I_OT_PANEL, lt_thk, name).Count if exists else 0
    if exists and not overwrite:
        raise ToolError(f"El espesor '{name}' ya existe (paneles: {used_cnt}). Usa otro nombre u overwrite=true.")
    plan = {"action": "redefine" if exists else "create", "thickness": {"name": name, "type": type, "material": material}, "panels_affected": used_cnt}

    def apply() -> dict[str, Any]:
        lbl = labels.Get(lt_thk, name) if exists else labels.Create(lt_thk, name)
        td = om.IRobotThicknessData(lbl.Data)
        if material:
            td.MaterialName = material
        if type == "homogeneous":
            td.ThicknessType = om.IRobotThicknessType.I_TT_HOMOGENEOUS
            om.IRobotThicknessHomoData(td.Data).ThickConst = thickness_m
        else:
            tt_o = unverified("IRobotThicknessType.I_TT_ORTHOTROPIC", lambda: om.IRobotThicknessType.I_TT_ORTHOTROPIC, _PANEL_HINT)  # API: unverified
            tot_r = unverified("IRobotThicknessOrthoType.I_TOT_ONE_SIDED_UNIDIR_RIBS", lambda: om.IRobotThicknessOrthoType.I_TOT_ONE_SIDED_UNIDIR_RIBS, _PANEL_HINT)  # API: unverified
            todt = unverified(
                f"IRobotThicknessOrthoDirType.I_TODT_DIR_{direction.upper()}",
                lambda: getattr(om.IRobotThicknessOrthoDirType, f"I_TODT_DIR_{direction.upper()}"),  # API: unverified
                _PANEL_HINT,
            )
            td.ThicknessType = tt_o
            ortho = om.IRobotThicknessOrthoData(td.Data)
            ortho.Type = tot_r
            ortho.DirType = todt
            unverified("IRobotThicknessOrthoData.H", lambda: setattr(ortho, "H", slab_thickness_m), _PANEL_HINT)  # API: unverified
            unverified("IRobotThicknessOrthoData.HA", lambda: setattr(ortho, "HA", rib_depth_m), _PANEL_HINT)  # API: unverified
            unverified("IRobotThicknessOrthoData.A", lambda: setattr(ortho, "A", rib_spacing_m), _PANEL_HINT)  # API: unverified
            unverified("IRobotThicknessOrthoData.B", lambda: setattr(ortho, "B", rib_width_m), _PANEL_HINT)  # API: unverified
        labels.Store(lbl)
        return {"thickness_after": _thickness_info(s, labels.Get(lt_thk, name))}

    def rollback() -> list[str]:
        if not exists and labels.Exist(lt_thk, name):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_thk, name), _PANEL_HINT)  # API: unverified
            return [name]
        return []

    return _execute(
        s, tool="robot_define_thickness", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=used_cnt > 0, rollback=rollback
    )


async def robot_define_thickness(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la etiqueta de espesor, p. ej. 'LOSA_20'.")],
    type: Annotated[Literal["homogeneous", "ribbed"], Field(description="Tipo: homogeneous (losa maciza) o ribbed (nervada unidireccional).")] = "homogeneous",
    thickness_m: Annotated[float | None, Field(gt=0, description="Espesor en m (para type='homogeneous').")] = None,
    slab_thickness_m: Annotated[float | None, Field(gt=0, description="Espesor de capa superior en m (type='ribbed').")] = None,
    rib_depth_m: Annotated[float | None, Field(gt=0, description="Canto total o del nervio en m (type='ribbed').")] = None,
    rib_width_m: Annotated[float | None, Field(gt=0, description="Ancho de nervio en m (type='ribbed').")] = None,
    rib_spacing_m: Annotated[float | None, Field(gt=0, description="Separación entre ejes de nervios en m (type='ribbed').")] = None,
    direction: Annotated[Literal["x", "y"], Field(description="Dirección principal de nervios: x o y (type='ribbed').")] = "x",
    material: Annotated[str | None, Field(description="Material existente (robot_list_materials).")] = None,
    overwrite: Annotated[bool, Field(description="true = permite sobrescribir un espesor existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Define o redefine un espesor de panel uniforme u ortótropo nervado con material opcional."""
    return await on_robot(
        lambda s: _work_define_thickness(
            s, name, type, thickness_m, slab_thickness_m, rib_depth_m, rib_width_m, rib_spacing_m, direction, material, overwrite, dry_run, discard_results
        )
    )


def _panel_model_enums(om: Any, kind: PanelModelKind, diaphragm: DiaphragmKind) -> tuple[Any, Any, Any]:
    fe, lt, dp = om.IRobotPanelCalcModelFinElemType, om.IRobotPanelCalcModelLoadTransfer, om.IRobotPanelCalcModelDiaphragm
    fe_map = {
        "shell": ("IRobotPanelCalcModelFinElemType.I_PCMFET_SHELL", lambda: fe.I_PCMFET_SHELL),  # API: unverified
        "plate": ("IRobotPanelCalcModelFinElemType.I_PCMFET_PLATE", lambda: fe.I_PCMFET_PLATE),  # API: unverified
        "membrane": ("IRobotPanelCalcModelFinElemType.I_PCMFET_MEMBRANE", lambda: fe.I_PCMFET_MEMBRANE),  # API: unverified
        "load_transfer_one_way": ("IRobotPanelCalcModelFinElemType.I_PCMFET_NONE", lambda: fe.I_PCMFET_NONE),
        "load_transfer_two_way": ("IRobotPanelCalcModelFinElemType.I_PCMFET_NONE", lambda: fe.I_PCMFET_NONE),
    }
    lt_map = {
        "shell": ("IRobotPanelCalcModelLoadTransfer.I_PCMLT_FEM", lambda: lt.I_PCMLT_FEM),  # API: unverified
        "plate": ("IRobotPanelCalcModelLoadTransfer.I_PCMLT_FEM", lambda: lt.I_PCMLT_FEM),  # API: unverified
        "membrane": ("IRobotPanelCalcModelLoadTransfer.I_PCMLT_FEM", lambda: lt.I_PCMLT_FEM),  # API: unverified
        "load_transfer_one_way": ("IRobotPanelCalcModelLoadTransfer.I_PCMLT_SIMPLIFIED_ONE_WAY", lambda: lt.I_PCMLT_SIMPLIFIED_ONE_WAY),  # API: unverified
        "load_transfer_two_way": ("IRobotPanelCalcModelLoadTransfer.I_PCMLT_SIMPLIFIED_TWO_WAY", lambda: lt.I_PCMLT_SIMPLIFIED_TWO_WAY),
    }
    dp_map = {
        "none": ("IRobotPanelCalcModelDiaphragm.I_PCMD_NONE", lambda: dp.I_PCMD_NONE),
        "rigid": ("IRobotPanelCalcModelDiaphragm.I_PCMD_RIGID", lambda: dp.I_PCMD_RIGID),  # API: unverified
        "flexible": ("IRobotPanelCalcModelDiaphragm.I_PCMD_FLEXIBLE", lambda: dp.I_PCMD_FLEXIBLE),  # API: unverified
    }
    return unverified(*fe_map[kind], _PANEL_HINT), unverified(*lt_map[kind], _PANEL_HINT), unverified(*dp_map[diaphragm], _PANEL_HINT)


def _apply_panel_mesh(om: Any, panel: Any, element_size_m: float | None, mesh_type: MeshTypeKind | None) -> None:
    params = unverified("IRobotObjMesh.Params", lambda: panel.Mesh.Params, _PANEL_HINT)  # API: unverified
    surf = unverified("IRobotMeshParams.SurfaceParams", lambda: params.SurfaceParams, _PANEL_HINT)  # API: unverified
    if element_size_m is not None:
        mgt = unverified("IRobotMeshGenerationType.I_MGT_ELEMENT_SIZE", lambda: om.IRobotMeshGenerationType.I_MGT_ELEMENT_SIZE, _PANEL_HINT)  # API: unverified
        unverified("IRobotMeshGeneration.Type", lambda: setattr(surf.Generation, "Type", mgt), _PANEL_HINT)  # API: unverified
        unverified("IRobotMeshGeneration.ElementSize", lambda: setattr(surf.Generation, "ElementSize", element_size_m), _PANEL_HINT)  # API: unverified
    if mesh_type is not None:
        if mesh_type == "automatic":
            auto = unverified("IRobotMeshGenerationType.I_MGT_AUTOMATIC", lambda: om.IRobotMeshGenerationType.I_MGT_AUTOMATIC, _PANEL_HINT)  # API: unverified
            unverified("IRobotMeshGeneration.Type", lambda: setattr(surf.Generation, "Type", auto), _PANEL_HINT)  # API: unverified
        else:
            m_attr = "I_MMT_DELAUNAY" if mesh_type == "delaunay" else "I_MMT_COONS"
            mmt = unverified(f"IRobotMeshMethodType.{m_attr}", lambda: getattr(om.IRobotMeshMethodType, m_attr), _PANEL_HINT)  # API: unverified
            unverified("IRobotMeshMethod.Method", lambda: setattr(surf.Method, "Method", mmt), _PANEL_HINT)  # API: unverified


def _work_set_panel_model(
    s: Session,
    selection: str,
    model_kind: PanelModelKind | None,
    diaphragm: DiaphragmKind,
    model_name: str | None,
    element_size_m: float | None,
    mesh_type: MeshTypeKind | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    if model_kind is None and model_name is None and element_size_m is None and mesh_type is None:
        raise ToolError("Indica model_kind, model_name, element_size_m o mesh_type.")
    om, labels = s.om, s.structure.Labels
    lt_cm = om.IRobotLabelType.I_LT_PANEL_CALC_MODEL
    chosen, count, not_found = _resolve(s, om.IRobotObjectType.I_OT_PANEL, selection, "paneles")
    panel_nums = [int(chosen.Get(i)) for i in range(1, count + 1)]
    if model_kind is None and model_name and not labels.Exist(lt_cm, model_name):
        raise ToolError(f"No existe el modelo de cálculo '{model_name}'. Indica model_kind para crearlo.")
    lbl_name = model_name or (f"MCP_{model_kind.upper()}_{diaphragm.upper()}" if model_kind else None)
    fe_lt_dp = _panel_model_enums(om, model_kind, diaphragm) if model_kind else None
    plan = {
        "selection": canonical_selection(str(chosen.ToText())),
        "panels_count": count,
        "not_found": not_found,
        "model_label": lbl_name,
        "model_kind": model_kind,
        "diaphragm": diaphragm if model_kind else None,
        "element_size_m": element_size_m,
        "mesh_type": mesh_type,
    }
    saved_prev: dict[int, str | None] = {}

    def apply() -> dict[str, Any]:
        if model_kind and lbl_name and fe_lt_dp:
            fe_val, lt_val, dp_val = fe_lt_dp
            lbl = labels.Get(lt_cm, lbl_name) if labels.Exist(lt_cm, lbl_name) else labels.Create(lt_cm, lbl_name)
            cm = om.IRobotPanelCalcModelData(lbl.Data)
            cm.FinElemType, cm.LoadTransfer, cm.Diaphragm = fe_val, lt_val, dp_val
            labels.Store(lbl)
        for pn in panel_nums:
            panel = om.IRobotObjObject(s.structure.Objects.Get(pn))
            saved_prev[pn] = str(panel.GetLabelName(lt_cm)) if panel.HasLabel(lt_cm) else None
            if lbl_name:
                panel.SetLabel(lt_cm, lbl_name)
            if element_size_m is not None or mesh_type is not None:
                _apply_panel_mesh(om, panel, element_size_m, mesh_type)
            panel.Update()
        return {"updated_panels": len(panel_nums), "model_label": lbl_name}

    def rollback() -> list[int]:
        for pn, prev in saved_prev.items():
            panel = om.IRobotObjObject(s.structure.Objects.Get(pn))
            if prev:
                panel.SetLabel(lt_cm, prev)
            elif panel.HasLabel(lt_cm):
                panel.RemoveLabel(lt_cm)
            panel.Update()
        return list(saved_prev)

    return _execute(
        s, tool="robot_set_panel_model", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True, rollback=rollback
    )


async def robot_set_panel_model(
    selection: Annotated[str, Field(min_length=1, description="Paneles a configurar explícitamente, p. ej. '100' o '10to14'.")],
    model_kind: Annotated[PanelModelKind | None, Field(description="Tipo de modelo: shell | plate | membrane | load_transfer_one_way | load_transfer_two_way.")] = None,
    diaphragm: Annotated[DiaphragmKind, Field(description="Diafragma: none | rigid | flexible.")] = "none",
    model_name: Annotated[str | None, Field(min_length=1, max_length=40, description="Nombre de etiqueta de modelo de cálculo.")] = None,
    element_size_m: Annotated[float | None, Field(gt=0, description="Tamaño de elemento finito de malla en m.")] = None,
    mesh_type: Annotated[MeshTypeKind | None, Field(description="Método de mallado: delaunay | coons | automatic.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna modelo de cálculo (shell, plate, membrane, reparto) y opciones de malla a paneles."""
    return await on_robot(
        lambda s: _work_set_panel_model(s, selection, model_kind, diaphragm, model_name, element_size_m, mesh_type, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra espesores, modelos de cálculo y opciones de malla de panel."""
    mcp.tool(name="robot_define_thickness", title="Definir espesor de panel", annotations=OVERWRITE)(robot_define_thickness)
    mcp.tool(name="robot_set_panel_model", title="Configurar modelo y malla de panel", annotations=OVERWRITE)(robot_set_panel_model)
