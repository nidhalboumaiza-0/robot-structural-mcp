"""Herramientas de solo lectura del dominio de geometría: nudos, barras, paneles y pisos."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ...core.api import as_iface, unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num, page, window
from ...core.schema import READ_ONLY, Limit, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from ...core.session import Session, bar_selection
from ._poly import panel_openings_map


def _label_name(obj: Any, label_type: Any) -> str | None:
    return str(obj.GetLabelName(label_type)) if obj.HasLabel(label_type) else None


def _work_list_nodes(s: Session, selection: Selection, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    col = s.structure.Nodes.GetMany(s.select(om.IRobotObjectType.I_OT_NODE, selection))
    total = col.Count
    items = []
    for i in window(total, offset, limit):
        node = om.IRobotNode(col.Get(i))
        item: dict[str, Any] = {"number": node.Number, "x": num(node.X), "y": num(node.Y), "z": num(node.Z)}
        support = _label_name(node, om.IRobotLabelType.I_LT_SUPPORT)
        if support:
            item["support"] = support
        items.append(item)
    return page(total, offset, limit, items)


async def robot_list_nodes(
    selection: Selection = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista nudos con coordenadas globales (m) y el apoyo asignado, si tienen.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, x, y, z, support?}]}.
    Para ver solo los nudos apoyados usa robot_list_supports, que da la selección por tipo de apoyo.
    No filtra por piso (Robot no asigna nudos a pisos): usa la cota z o robot_list_bars(storey=…).
    """
    return await on_robot(lambda s: _work_list_nodes(s, selection, limit, offset))


def _work_list_bars(
    s: Session,
    selection: Selection,
    section: SectionFilter,
    storey: StoreyFilter,
    structural_type: StructuralTypeFilter,
    limit: Limit,
    offset: Offset,
) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType
    col = s.structure.Bars.GetMany(bar_selection(s, selection, section, storey, structural_type))
    total = col.Count
    items = []
    for i in window(total, offset, limit):
        bar = om.IRobotBar(col.Get(i))
        item: dict[str, Any] = {
            "number": bar.Number,
            "start_node": bar.StartNode,
            "end_node": bar.EndNode,
            "length_m": num(bar.Length, 4),
            "structural_type": enum_name(bar.StructuralType),
            "gamma_deg": num(float(bar.Gamma), 2),
            "tension_compression": enum_name(bar.TensionCompression),
            "truss_bar": bool(bar.TrussBar),
        }
        if str(bar.Name):
            item["name"] = str(bar.Name)
        for key, label_type in (
            ("section", lt.I_LT_BAR_SECTION),
            ("material", lt.I_LT_BAR_MATERIAL),
            ("release", lt.I_LT_BAR_RELEASE),
            ("offset", lt.I_LT_BAR_OFFSET),
            ("cable", lt.I_LT_BAR_CABLE),
        ):
            name = _label_name(bar, label_type)
            if name:
                item[key] = name
        items.append(item)
    return page(total, offset, limit, items)


async def robot_list_bars(
    selection: Selection = None,
    section: SectionFilter = None,
    storey: StoreyFilter = None,
    structural_type: StructuralTypeFilter = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista barras con sus nudos, longitud (m), sección, material, tipo estructural y propiedades.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, name?, start_node,
    end_node, length_m, section?, material?, structural_type, gamma_deg, tension_compression,
    truss_bar, release?, offset?, cable?}]}.
    Los filtros selection, section, storey y structural_type se combinan con AND. En una
    columna, start_node es normalmente el nudo inferior: compruébalo con la cota z de los nudos.
    """
    return await on_robot(lambda s: _work_list_bars(s, selection, section, storey, structural_type, limit, offset))


def _panel_mesh_size(panel: Any) -> float | None:
    hint = "Consulta la malla del panel manualmente en Robot."
    is_meshed = int(unverified("IRobotObjObject.Main.Attribs.Meshed", lambda: panel.Main.Attribs.Meshed, hint))
    if not is_meshed:
        return None
    params = unverified("IRobotObjMesh.Params", lambda: panel.Mesh.Params, hint)
    surf = unverified("IRobotMeshParams.SurfaceParams", lambda: params.SurfaceParams, hint)
    size = float(unverified("IRobotMeshGeneration.ElementSize", lambda: surf.Generation.ElementSize, hint))
    return num(size, 4) if size > 0 else None


def _work_list_panels(s: Session, selection: Selection, limit: Limit, offset: Offset) -> dict[str, Any]:
    om = s.om
    lt = om.IRobotLabelType
    col = s.structure.Objects.GetMany(s.select(om.IRobotObjectType.I_OT_PANEL, selection))
    openings_err: str | None = None
    try:
        openings = panel_openings_map(s)
    except Exception as exc:
        openings = {}
        openings_err = str(exc)
    total = col.Count
    items = []
    for i in window(total, offset, limit):
        panel = as_iface(col.Get(i), "IRobotObjObject", om)
        p_num = int(panel.Number)
        item: dict[str, Any] = {"number": p_num, "structural_type": enum_name(panel.StructuralType)}
        warnings: dict[str, str] = {}
        if str(panel.Name):
            item["name"] = str(panel.Name)
        if panel.HasLabel(lt.I_LT_PANEL_THICKNESS):
            try:
                thickness = as_iface(panel.GetLabel(lt.I_LT_PANEL_THICKNESS), "IRobotLabel", om)
                data = as_iface(thickness.Data, "IRobotThicknessData", om)
                item["thickness"] = str(thickness.Name)
                if enum_name(data.ThicknessType) == "HOMOGENEOUS":
                    item["thickness_cm"] = num(om.IRobotThicknessHomoData(data.Data).ThickConst * 100, 2)
                if str(data.MaterialName):
                    item["material"] = str(data.MaterialName)
            except Exception as exc:
                warnings["thickness"] = str(exc)
        try:
            if panel.HasLabel(lt.I_LT_PANEL_CALC_MODEL):
                model = as_iface(panel.GetLabel(lt.I_LT_PANEL_CALC_MODEL), "IRobotLabel", om)
                calc = as_iface(model.Data, "IRobotPanelCalcModelData", om)
                item["calc_model"] = {
                    "name": str(model.Name),
                    "finite_elements": enum_name(calc.FinElemType) == "SHELL",
                    "load_transfer": enum_name(calc.LoadTransfer),
                    "diaphragm": enum_name(calc.Diaphragm),
                }
                item["model"] = str(model.Name)
            else:
                item["model"] = None
        except Exception as exc:
            item["model"] = None
            warnings["model"] = str(exc)
        if openings_err is not None:
            item["openings"] = []
            warnings["openings"] = openings_err
        else:
            item["openings"] = openings.get(p_num, [])
        try:
            msize = _panel_mesh_size(panel)
            if msize is not None:
                item["mesh_size_m"] = msize
        except Exception as exc:
            warnings["mesh"] = str(exc)
        if warnings:
            item["warnings"] = warnings
        items.append(item)
    return page(total, offset, limit, items)


async def robot_list_panels(
    selection: Selection = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Lista paneles (losas y muros) con su espesor asignado, material, modelo, malla y huecos.

    Devuelve {total, count, offset, has_more, next_offset?, items:[{number, name?, structural_type,
    thickness?, thickness_cm?, material?, model, calc_model?:{name, finite_elements, load_transfer,
    diaphragm}, openings:[{number, vertices}], mesh_size_m?}]}. thickness es el nombre de la etiqueta
    de espesor; thickness_cm solo aparece en espesores homogéneos constantes.
    """
    return await on_robot(lambda s: _work_list_panels(s, selection, limit, offset))


def _work_list_storeys(s: Session) -> dict[str, Any]:
    mngr = s.structure.Storeys
    items = []
    for i in range(1, mngr.Count + 1):
        st = as_iface(mngr.Get(i), "IRobotStorey", s.om)
        items.append(
            {
                "name": str(st.Name),
                "bottom_level_m": num(st.Level, 4),
                "height_m": num(st.Height, 4),
                "top_level_m": num(st.TopLevel, 4),
            }
        )
    items.sort(key=lambda it: it["bottom_level_m"])
    return {"total": len(items), "items": items}


async def robot_list_storeys() -> dict[str, Any]:
    """Lista los pisos (storeys) definidos: nombre, nivel inferior, altura y nivel superior, en m.

    Devuelve {total, items:[{name, bottom_level_m, height_m, top_level_m}]} de abajo hacia arriba.
    Si total=0 el modelo no tiene pisos y Robot no generará tablas de derivas por piso.
    """
    return await on_robot(_work_list_storeys)


def register_read(mcp: MCPServer) -> None:
    """Registra las herramientas de solo lectura de geometría."""
    mcp.tool(name="robot_list_nodes", title="Listar nudos", annotations=READ_ONLY)(robot_list_nodes)
    mcp.tool(name="robot_list_bars", title="Listar barras (vigas y columnas)", annotations=READ_ONLY)(robot_list_bars)
    mcp.tool(name="robot_list_panels", title="Listar paneles (losas y muros)", annotations=READ_ONLY)(robot_list_panels)
    mcp.tool(name="robot_list_storeys", title="Listar pisos", annotations=READ_ONLY)(robot_list_storeys)
