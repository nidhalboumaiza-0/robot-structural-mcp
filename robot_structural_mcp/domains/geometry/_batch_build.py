"""Helpers compartidos de validación, fusión de nudos y creación por lotes de geometría."""

from __future__ import annotations

import math
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import unverified
from ...core.formatting import num
from ...core.guard import _free_numbers
from ...core.session import Session
from ._copy_helpers import all_node_coords as _all_node_coords
from ._copy_helpers import find_coincident as _find_coincident

_BATCH_HINT = "Crea o edita los elementos manualmente en Robot."


def existing_bar_edges(s: Session) -> dict[tuple[int, int], int]:
    """Mapa (min_nudo, max_nudo) -> número de barra de todas las barras actuales del modelo."""
    om = s.om
    col = s.structure.Bars.GetAll()
    edges: dict[tuple[int, int], int] = {}
    for i in range(1, col.Count + 1):
        bar = om.IRobotBar(col.Get(i))
        a, b = int(bar.StartNode), int(bar.EndNode)
        edges[(min(a, b), max(a, b))] = int(bar.Number)
    return edges


def validate_model_labels(
    s: Session,
    sections: set[str],
    materials: set[str] | None = None,
    thicknesses: set[str] | None = None,
    support: str | None = None,
) -> None:
    """Valida que secciones, materiales, espesores y apoyo referenciados existan en Robot."""
    lt = s.om.IRobotLabelType
    labels = s.structure.Labels
    for sec in sorted(sections):
        if not labels.Exist(lt.I_LT_BAR_SECTION, sec):
            raise ToolError(
                f"No existe la sección '{sec}'. Cárgala antes con robot_add_steel_sections "
                "o créala con robot_define_concrete_section."
            )
    for mat in sorted(materials or ()):
        if not (labels.Exist(lt.I_LT_MATERIAL, mat) or labels.IsAvailable(lt.I_LT_MATERIAL, mat)):
            raise ToolError(f"No existe el material '{mat}'. Consulta robot_list_materials o créalo con robot_define_material.")
    for thk in sorted(thicknesses or ()):
        if not labels.Exist(lt.I_LT_PANEL_THICKNESS, thk):
            raise ToolError(f"No existe el espesor '{thk}'. Créalo antes con robot_define_thickness.")
    if support and not labels.Exist(lt.I_LT_SUPPORT, support):
        raise ToolError(f"No existe el apoyo '{support}'. Consulta robot_list_supports.")


def section_steel_mass_kg_m(s: Session, sec_name: str | None) -> float | None:
    """Masa lineal aproximada (kg/m) de una sección metálica existente, o None si no aplica."""
    if not sec_name:
        return None
    om, labels = s.om, s.structure.Labels
    lt_sec, lt_mat = om.IRobotLabelType.I_LT_BAR_SECTION, om.IRobotLabelType.I_LT_MATERIAL
    if not labels.Exist(lt_sec, sec_name):
        return None
    data = om.IRobotBarSectionData(labels.Get(lt_sec, sec_name).Data)
    if bool(getattr(data, "IsConcrete", False)):
        return None
    area_m2 = float(data.GetValue(om.IRobotBarSectionDataValue.I_BSDV_AX))
    if area_m2 <= 0:
        return None
    mat_name = str(getattr(data, "MaterialName", "") or "")
    density = 7850.0
    if mat_name and (labels.Exist(lt_mat, mat_name) or labels.IsAvailable(lt_mat, mat_name)):
        try:
            ro = float(om.IRobotMaterialData(labels.Get(lt_mat, mat_name).Data).RO)
            if ro > 0:
                density = ro / 9.81
        except Exception:
            pass
    return area_m2 * density


def plan_nodes_and_bars(
    s: Session,
    raw_nodes: list[tuple[Any, float, float, float]],
    raw_bars: list[dict[str, Any]],
    merge_existing: bool,
) -> dict[str, Any]:
    """Resuelve nudos coincidentes (GEO_TOL) y solapes de barras contra el modelo actual."""
    coords = _all_node_coords(s)
    take_n = _free_numbers(s.structure.Nodes, set(coords))
    take_b = _free_numbers(s.structure.Bars, set())
    edges = existing_bar_edges(s)

    node_map: dict[Any, int] = {}
    nodes_to_create: list[dict[str, Any]] = []
    reused_nodes = 0
    for ref_id, x, y, z in raw_nodes:
        pt = (float(x), float(y), float(z))
        hit = _find_coincident(coords, pt)
        if hit is not None:
            node_map[ref_id] = hit
            reused_nodes += 1
        else:
            nid = take_n()
            coords[nid] = pt
            node_map[ref_id] = nid
            nodes_to_create.append({"number": nid, "x": num(x), "y": num(y), "z": num(z)})

    bars_to_create: list[dict[str, Any]] = []
    reused_bars = 0
    for rb in raw_bars:
        u, v = node_map[rb["start"]], node_map[rb["end"]]
        if u == v:
            continue
        edge = (min(u, v), max(u, v))
        if edge in edges:
            if not merge_existing:
                raise ToolError(
                    f"La barra propuesta entre nudos {u} y {v} solapa la barra existente {edges[edge]}. "
                    "Usa merge_existing=true para reutilizarla o desplaza el modelo."
                )
            reused_bars += 1
            continue
        bid = take_b()
        edges[edge] = bid
        bars_to_create.append(
            {
                **rb,
                "number": bid,
                "start_node": u,
                "end_node": v,
                "length_m": num(math.dist(coords[u], coords[v]), 4),
            }
        )
    return {
        "node_map": node_map,
        "nodes_to_create": nodes_to_create,
        "bars_to_create": bars_to_create,
        "reused_nodes": reused_nodes,
        "reused_bars": reused_bars,
    }


def apply_nodes_and_bars(
    s: Session,
    nodes_to_create: list[dict[str, Any]],
    bars_to_create: list[dict[str, Any]],
    created_nodes: list[int],
    created_bars: list[int],
    rel_labels: dict[str, str] | None = None,
) -> None:
    """Crea nudos y barras en Robot verificando existencia y etiquetas tras escribir."""
    om, st = s.om, s.structure
    lt = om.IRobotLabelType
    for nd in nodes_to_create:
        st.Nodes.Create(nd["number"], nd["x"], nd["y"], nd["z"])
        if st.Nodes.Exist(nd["number"]):
            created_nodes.append(nd["number"])
    if len(created_nodes) != len(nodes_to_create):
        raise ToolError(f"Robot creó {len(created_nodes)} de {len(nodes_to_create)} nudos.")

    for br in bars_to_create:
        st.Bars.Create(br["number"], br["start_node"], br["end_node"])
        if st.Bars.Exist(br["number"]):
            created_bars.append(br["number"])
        bar = om.IRobotBar(st.Bars.Get(br["number"]))
        if br.get("section"):
            bar.SetLabel(lt.I_LT_BAR_SECTION, br["section"])
        if br.get("material"):
            bar.SetLabel(lt.I_LT_BAR_MATERIAL, br["material"])
        if br.get("gamma") is not None:
            bar.Gamma = float(br["gamma"])
        if br.get("structural_role") in ("column", "beam"):
            member = "I_OST_COLUMN" if br["structural_role"] == "column" else "I_OST_BEAM"
            stype = unverified(f"IRobotObjectStructuralType.{member}", lambda m=member: getattr(om.IRobotObjectStructuralType, m), _BATCH_HINT)  # API: unverified
            bar.StructuralType = stype
        rel_name = (rel_labels or {}).get(br.get("role", ""))
        if rel_name:
            bar.SetLabel(lt.I_LT_BAR_RELEASE, rel_name)
    if len(created_bars) != len(bars_to_create):
        raise ToolError(f"Robot creó {len(created_bars)} de {len(bars_to_create)} barras.")
    for br in bars_to_create:
        bar = om.IRobotBar(st.Bars.Get(br["number"]))
        if br.get("section") and (not bar.HasLabel(lt.I_LT_BAR_SECTION) or str(bar.GetLabelName(lt.I_LT_BAR_SECTION)) != br["section"]):
            raise ToolError(f"La barra {br['number']} no conservó la sección '{br['section']}'.")
