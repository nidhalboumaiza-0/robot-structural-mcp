"""Herramienta MCP de generación paramétrica de estructuras 3D (pórticos, naves, cerchas y edificios)."""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import KG_TO_T, num
from ...core.guard import _delete_created, _execute, _free_numbers
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session
from ...engineering.generators import TrussKind, generate_building, generate_frame_3d, generate_portal_frame, generate_truss
from ._batch_build import apply_nodes_and_bars, plan_nodes_and_bars, section_steel_mass_kg_m, validate_model_labels
from .bar_labels import ReleasePreset, _preset_release, _write_end_release
from .edit_ops import Point3D

StructureKind = Literal["frame_3d", "portal_frame", "truss", "building"]
_GEN_HINT = "Crea o edita la estructura manualmente en Robot."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Frame3DParams(_Strict):
    spans_x: list[float] = Field(min_length=1, description="Luces entre ejes X en m.")
    spans_y: list[float] = Field(min_length=1, description="Luces entre ejes Y en m.")
    storey_heights: list[float] = Field(min_length=1, description="Alturas de cada piso en m.")


class PortalFrameParams(_Strict):
    span: float = Field(gt=0, description="Luz total del pórtico en m.")
    eaves_height: float = Field(gt=0, description="Altura de alero en m.")
    bay_spacing: float = Field(gt=0, description="Separación entre pórticos (vano longitudinal) en m.")
    n_bays: int = Field(ge=1, le=50, description="Número de vanos longitudinales.")
    ridge_height: float | None = Field(default=None, gt=0, description="Altura de cumbrera en m (alternativa a roof_pitch_deg).")
    roof_pitch_deg: float | None = Field(default=None, gt=0, lt=89, description="Pendiente de cubierta en grados.")
    purlin_spacing: float | None = Field(default=None, gt=0, description="Separación máxima entre correas de cubierta en m.")
    wall_rail_spacing: float | None = Field(default=None, gt=0, description="Separación máxima entre correas laterales de fachada en m.")
    haunch_length: float | None = Field(default=None, gt=0, description="Longitud horizontal de cartela desde el alero en m.")


class TrussParams(_Strict):
    type: TrussKind = Field(description="Tipo de cercha: pratt | howe | warren | warren_vertical.")
    span: float = Field(gt=0, description="Luz total en m.")
    height: float = Field(gt=0, description="Canto de la cercha en m.")
    n_panels: int = Field(ge=2, le=80, description="Número de paneles/módulos.")
    roof_slope: float = Field(default=0.0, ge=0.0, lt=60.0, description="Pendiente superior en grados (0 = paralela).")


class BuildingParams(_Strict):
    spans_x: list[float] = Field(min_length=1, description="Luces entre ejes X en m.")
    spans_y: list[float] = Field(min_length=1, description="Luces entre ejes Y en m.")
    storey_heights: list[float] = Field(min_length=1, description="Alturas de cada piso en m.")
    slab_thickness: str | None = Field(default=None, description="Espesor existente para losas de piso.")
    wall_grid_lines: list[str] | None = Field(default=None, description="Ejes con muros, p. ej. ['X:0', 'Y:2'].")
    wall_thickness: str | None = Field(default=None, description="Espesor existente para los muros indicados.")


def _build_raw_spec(kind: StructureKind, parameters: dict[str, Any]) -> dict[str, Any]:
    try:
        if kind == "frame_3d":
            p = Frame3DParams.model_validate(parameters)
            return generate_frame_3d(p.spans_x, p.spans_y, p.storey_heights)
        if kind == "portal_frame":
            p = PortalFrameParams.model_validate(parameters)
            return generate_portal_frame(**p.model_dump())
        if kind == "truss":
            p = TrussParams.model_validate(parameters)
            return generate_truss(p.type, p.span, p.height, p.n_panels, p.roof_slope)
        p = BuildingParams.model_validate(parameters)
        return generate_building(**p.model_dump())
    except (ValidationError, ValueError) as exc:
        raise ToolError(f"Parámetros inválidos para '{kind}': {exc}") from exc


def _ensure_release_label(s: Session, preset: ReleasePreset, created_labels: list[tuple[Any, str]]) -> str:
    om, labels = s.om, s.structure.Labels
    lt_rel = om.IRobotLabelType.I_LT_BAR_RELEASE
    name = f"GEN_{preset.upper().replace('-', '_')}"
    if labels.Exist(lt_rel, name):
        return name
    lbl = labels.Create(lt_rel, name)
    data = om.IRobotBarReleaseData(lbl.Data)
    start_spec, end_spec = _preset_release(preset)
    _write_end_release(om, data.StartNode, start_spec)
    _write_end_release(om, data.EndNode, end_spec)
    labels.Store(lbl)
    if not labels.Exist(lt_rel, name):
        raise ToolError(f"Robot no creó la relajación '{name}'.")
    created_labels.append((lt_rel, name))
    return name


def _create_panel_item(s: Session, item: dict[str, Any], created_panels: list[int]) -> None:
    om, srv = s.om, s.structure.Objects
    lt_thk = om.IRobotLabelType.I_LT_PANEL_THICKNESS
    pid = item["number"]
    arr = om.IRobotPointsArray(s.app.CmpntFactory.Create(om.IRobotComponentType.I_CT_POINTS_ARRAY))
    arr.SetSize(len(item["vertices"]))
    for idx, (vx, vy, vz) in enumerate(item["vertices"], start=1):
        arr.Set(idx, vx, vy, vz)
    srv.CreateContour(pid, arr)
    if not srv.Exist(pid):
        raise ToolError(f"Robot no creó el panel generado {pid}.")
    created_panels.append(pid)
    pobj = om.IRobotObjObject(srv.Get(pid))
    member = "I_OST_WALL" if item["role"] == "wall" else "I_OST_SLAB"
    pobj.StructuralType = unverified(
        f"IRobotObjectStructuralType.{member}", lambda m=member: getattr(om.IRobotObjectStructuralType, m), _GEN_HINT  # API: unverified
    )
    unverified("IRobotObjObject.Main.Attribs.Meshed", lambda: setattr(pobj.Main.Attribs, "Meshed", 1), _GEN_HINT)  # API: unverified
    pobj.SetLabel(lt_thk, item["thickness"])
    pobj.Initialize()
    pobj.Update()


def _summarize_plan(
    s: Session,
    kind: StructureKind,
    plan_nb: dict[str, Any],
    panels_to_create: list[dict[str, Any]],
    sections: dict[str, str],
    support: str | None,
    support_nodes: list[int],
    releases: dict[str, ReleasePreset],
) -> dict[str, Any]:
    bars_by_role: dict[str, int] = defaultdict(int)
    len_by_role: dict[str, float] = defaultdict(float)
    mass_cache = {role: section_steel_mass_kg_m(s, sec) for role, sec in sections.items()}
    weight_by_role: dict[str, float] = defaultdict(float)
    for br in plan_nb["bars_to_create"]:
        role = br["role"]
        bars_by_role[role] += 1
        len_by_role[role] += br["length_m"]
        kg_m = mass_cache.get(role)
        if kg_m is not None:
            weight_by_role[role] += br["length_m"] * kg_m

    panels_by_role: dict[str, int] = defaultdict(int)
    for pn in panels_to_create:
        panels_by_role[pn["role"]] += 1

    wt_out = {role: num(wt, 2) for role, wt in sorted(weight_by_role.items())}
    total_wt = num(sum(weight_by_role.values()), 2)
    return {
        "structure_type": kind,
        "counts_by_role": {
            "nodes": len(plan_nb["nodes_to_create"]),
            "bars": dict(sorted(bars_by_role.items())),
            "panels": dict(sorted(panels_by_role.items())),
        },
        "total_nodes": len(plan_nb["nodes_to_create"]),
        "total_bars": len(plan_nb["bars_to_create"]),
        "total_panels": len(panels_to_create),
        "reused_nodes": plan_nb["reused_nodes"],
        "reused_bars": plan_nb["reused_bars"],
        "length_by_role_m": {role: num(length, 3) for role, length in sorted(len_by_role.items())},
        "estimated_steel_weight_kg": wt_out,
        "total_steel_weight_kg": total_wt,
        "total_steel_weight_t": num(total_wt * KG_TO_T, 4),
        "supports": {"label": support, "nodes": len(support_nodes)} if support else None,
        "releases": dict(releases) if releases else None,
    }


def _work_generate_structure(
    s: Session,
    kind: StructureKind,
    parameters: dict[str, Any],
    origin: Point3D | None,
    sections: dict[str, str] | None,
    support: str | None,
    releases: dict[str, ReleasePreset] | None,
    merge_existing: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    spec = _build_raw_spec(kind, parameters)
    secs = dict(sections or {})
    rels = dict(releases or {})
    raw_panels = list(spec.get("panels", []))
    thks = {p["thickness"] for p in raw_panels if p.get("thickness")}
    validate_model_labels(s, set(secs.values()), thicknesses=thks, support=support)

    ox, oy, oz = (origin.x, origin.y, origin.z) if origin else (0.0, 0.0, 0.0)
    raw_nodes = [(idx, pt[0] + ox, pt[1] + oy, pt[2] + oz) for idx, pt in enumerate(spec["nodes"])]
    raw_bars = [
        {
            "start": br["start"],
            "end": br["end"],
            "role": br["role"],
            "structural_role": br["role"] if br["role"] in ("column", "beam") else None,
            "section": secs.get(br["role"]),
        }
        for br in spec["bars"]
    ]
    plan_nb = plan_nodes_and_bars(s, raw_nodes, raw_bars, merge_existing=merge_existing)
    support_nodes = [plan_nb["node_map"][idx] for idx in spec["supports"]]
    take_p = _free_numbers(s.structure.Objects, set())
    panels_to_create = [
        {
            "number": take_p(),
            "role": pn["role"],
            "thickness": pn["thickness"],
            "vertices": [[num(vx + ox), num(vy + oy), num(vz + oz)] for vx, vy, vz in pn["vertices"]],
        }
        for pn in raw_panels
    ]
    summary = _summarize_plan(s, kind, plan_nb, panels_to_create, secs, support, support_nodes, rels)

    created_nodes, created_bars, created_panels = [], [], []
    created_labels: list[tuple[Any, str]] = []
    saved_supports: list[tuple[int, str | None]] = []

    def apply() -> dict[str, Any]:
        rel_labels = {role: _ensure_release_label(s, preset, created_labels) for role, preset in rels.items()}
        apply_nodes_and_bars(s, plan_nb["nodes_to_create"], plan_nb["bars_to_create"], created_nodes, created_bars, rel_labels)
        lt_sup = s.om.IRobotLabelType.I_LT_SUPPORT
        if support:
            for nid in support_nodes:
                nd = s.om.IRobotNode(s.structure.Nodes.Get(nid))
                saved_supports.append((nid, str(nd.GetLabelName(lt_sup)) if nd.HasLabel(lt_sup) else None))
                nd.SetLabel(lt_sup, support)
                if not nd.HasLabel(lt_sup) or str(nd.GetLabelName(lt_sup)) != support:
                    raise ToolError(f"El nudo {nid} no conservó el apoyo '{support}'.")
        for pitem in panels_to_create:
            _create_panel_item(s, pitem, created_panels)
        return {
            "created_nodes": len(created_nodes),
            "created_bars": len(created_bars),
            "created_panels": len(created_panels),
            "assigned_supports": len(saved_supports),
        }

    def rollback() -> list[Any]:
        om = s.om
        lt_sup = om.IRobotLabelType.I_LT_SUPPORT
        reverted: list[Any] = []
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_PANEL, created_panels))
        for nid, old_sup in reversed(saved_supports):
            if s.structure.Nodes.Exist(nid):
                nd = om.IRobotNode(s.structure.Nodes.Get(nid))
                nd.SetLabel(lt_sup, old_sup) if old_sup else nd.RemoveLabel(lt_sup)
                reverted.append(f"support:{nid}")
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_BAR, created_bars))
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_NODE, created_nodes))
        for ltype, lname in reversed(created_labels):
            if s.structure.Labels.Exist(ltype, lname):
                s.structure.Labels.Delete(ltype, lname)
                reverted.append(f"label:{lname}")
        return reverted

    changed = bool(plan_nb["nodes_to_create"] or plan_nb["bars_to_create"] or panels_to_create or (support and support_nodes))
    return _execute(
        s, tool="robot_generate_structure", dry_run=dry_run, discard_results=discard_results,
        plan=summary, apply=apply, affects_results=changed, rollback=rollback,
    )


async def robot_generate_structure(
    type: Annotated[StructureKind, Field(description="Tipo de estructura: frame_3d | portal_frame | truss | building.")],
    parameters: Annotated[dict[str, Any], Field(description="Parámetros propios del tipo elegido (spans_x/spans_y/storey_heights, span/eaves_height/..., etc.).")],
    origin: Annotated[Point3D | None, Field(description="Origen global (x, y, z) en m. Omitir = (0, 0, 0).")] = None,
    sections: Annotated[dict[str, str] | None, Field(description="Sección existente por rol, p. ej. {'column':'HEA 200', 'beam':'IPE 300'}.")] = None,
    support: Annotated[str | None, Field(description="Nombre de apoyo existente para los nudos de base.")] = None,
    releases: Annotated[dict[str, ReleasePreset] | None, Field(description="Relajación preset por rol: pinned-pinned | fixed-pinned | pinned-fixed.")] = None,
    merge_existing: Annotated[bool, Field(description="true = reutiliza barras existentes en el mismo par de nudos; false = rechaza solapes.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Genera pórticos 3D, naves industriales, cerchas o edificios completos en un único lote."""
    return await on_robot(
        lambda s: _work_generate_structure(s, type, parameters, origin, sections, support, releases, merge_existing, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta paramétrica de generación de estructuras."""
    mcp.tool(name="robot_generate_structure", title="Generar estructura paramétrica", annotations=WRITE)(robot_generate_structure)
