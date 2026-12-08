"""Etiquetas de barra: relajaciones de extremo (articulaciones/muelles) y excentricidades rígidas."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import N_TO_KN, NM_TO_KNM, enum_name, num
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session

ReleasePreset = Literal["pinned-pinned", "fixed-pinned", "pinned-fixed"]
DofMode = Literal["fixed", "free", "elastic"]

_PROP_HINT = "Configura relajaciones o excentricidades manualmente en Robot (Geometría > Propiedades adicionales)."
_TRANS_DOFS = ("UX", "UY", "UZ")
_ROT_DOFS = ("RX", "RY", "RZ")
_ALL_DOFS = _TRANS_DOFS + _ROT_DOFS
_STIFF_ATTR = {"UX": "KX", "UY": "KY", "UZ": "KZ", "RX": "HX", "RY": "HY", "RZ": "HZ"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DofSpec(_Strict):
    mode: DofMode = Field(default="fixed", description="Estado del grado de libertad: fixed | free | elastic.")
    stiffness: float | None = Field(
        default=None,
        gt=0,
        description="Rigidez elástica para mode='elastic': kN/m para UX/UY/UZ o kN·m/rad para RX/RY/RZ.",
    )


class EndReleaseSpec(_Strict):
    UX: DofSpec = Field(default_factory=DofSpec)
    UY: DofSpec = Field(default_factory=DofSpec)
    UZ: DofSpec = Field(default_factory=DofSpec)
    RX: DofSpec = Field(default_factory=DofSpec)
    RY: DofSpec = Field(default_factory=DofSpec)
    RZ: DofSpec = Field(default_factory=DofSpec)


def _preset_release(preset: ReleasePreset) -> tuple[EndReleaseSpec, EndReleaseSpec]:
    pin = EndReleaseSpec(RY=DofSpec(mode="free"), RZ=DofSpec(mode="free"))
    fix = EndReleaseSpec()
    if preset == "pinned-pinned":
        return pin, pin.model_copy(deep=True)
    if preset == "fixed-pinned":
        return fix, pin
    return pin, fix


def _validate_release_pair(start: EndReleaseSpec, end: EndReleaseSpec) -> None:
    for side_name, spec in (("start", start), ("end", end)):
        for dof in _ALL_DOFS:
            d = getattr(spec, dof)
            if d.mode == "elastic" and d.stiffness is None:
                raise ToolError(f"El grado de libertad {side_name}.{dof} con mode='elastic' requiere stiffness > 0.")
            if d.mode != "elastic" and d.stiffness is not None:
                raise ToolError(f"stiffness solo se admite en {side_name}.{dof} cuando mode='elastic'.")
    free_trans = [d for d in _TRANS_DOFS if getattr(start, d).mode == "free" and getattr(end, d).mode == "free"]
    if free_trans:
        raise ToolError(
            f"Relajación inestable (mecanismo de traslación): {free_trans} queda libre en ambos extremos de la barra."
        )
    same_rot = (start.RY.mode == "free" and end.RY.mode == "free") or (start.RZ.mode == "free" and end.RZ.mode == "free")
    both_torsion = start.RX.mode == "free" and end.RX.mode == "free"
    if same_rot and both_torsion:
        raise ToolError(
            "Relajación inestable (mecanismo de rotación): la misma flexión (RY/RZ) y la torsión (RX) quedan "
            "libres en ambos extremos; la barra giraría sin coacción."
        )


def _release_val_enum(om: Any, mode: DofMode) -> Any:
    ev = om.IRobotBarEndReleaseValue
    return {"fixed": ev.I_BERV_NONE, "free": ev.I_BERV_STD, "elastic": ev.I_BERV_ELASTIC}[mode]


def _write_end_release(om: Any, end_data: Any, spec: EndReleaseSpec) -> None:
    for dof in _ALL_DOFS:
        d = getattr(spec, dof)
        setattr(end_data, dof, _release_val_enum(om, d.mode))
        if d.mode == "elastic" and d.stiffness is not None:
            scale = N_TO_KN if dof in _TRANS_DOFS else NM_TO_KNM
            setattr(end_data, _STIFF_ATTR[dof], d.stiffness / scale)


def _read_end_release(end_data: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for dof in _ALL_DOFS:
        state = enum_name(getattr(end_data, dof))
        if state in ("NONE", "FIXED", "STD"):
            out[dof] = "fixed" if state in ("NONE", "FIXED") else "free"
        elif state == "ELASTIC":
            scale = N_TO_KN if dof in _TRANS_DOFS else NM_TO_KNM
            out[dof] = {"mode": "elastic", "stiffness": num(float(getattr(end_data, _STIFF_ATTR[dof])) * scale, 4)}
        else:
            out[dof] = state
    return out


def _bars_using_label(s: Session, label_type: Any, name: str) -> list[int]:
    sel = s.structure.Selections.CreateByLabel(s.om.IRobotObjectType.I_OT_BAR, label_type, name)
    return [int(sel.Get(i)) for i in range(1, sel.Count + 1)]


def _resolve_bar_selection(s: Session, selection: str | None) -> list[int]:
    if selection is None:
        return []
    chosen, count, _ = _resolve(s, s.om.IRobotObjectType.I_OT_BAR, selection, "barras")
    return [int(chosen.Get(i)) for i in range(1, count + 1)]


def _work_define_bar_release(
    s: Session,
    name: str,
    preset: ReleasePreset | None,
    start: EndReleaseSpec | None,
    end: EndReleaseSpec | None,
    selection: str | None,
    reverse: bool,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    lt_rel = om.IRobotLabelType.I_LT_BAR_RELEASE
    if preset is not None and (start is not None or end is not None):
        raise ToolError("No mezcles preset con start/end manuales.")
    if preset is not None:
        start_spec, end_spec = _preset_release(preset)
    elif start is not None or end is not None:
        start_spec, end_spec = start or EndReleaseSpec(), end or EndReleaseSpec()
    else:
        raise ToolError("Indica preset ('pinned-pinned' | 'fixed-pinned' | 'pinned-fixed') o start/end.")
    _validate_release_pair(start_spec, end_spec)
    exists = bool(labels.Exist(lt_rel, name))
    used_bars = _bars_using_label(s, lt_rel, name) if exists else []
    if exists and not overwrite:
        raise ToolError(f"La relajación '{name}' ya existe (barras: {used_bars[:20]}). Usa otro nombre u overwrite=true.")
    bar_nums = _resolve_bar_selection(s, selection)
    plan: dict[str, Any] = {
        "action": "redefine" if exists else "create",
        "release": {"name": name, "preset": preset, "start": start_spec.model_dump(), "end": end_spec.model_dump()},
        "assign_to_bars": bar_nums,
        "bars_affected_by_redefine": used_bars,
    }
    saved_prev: dict[int, tuple[str | None, bool]] = {}

    def apply() -> dict[str, Any]:
        label = labels.Get(lt_rel, name) if exists else labels.Create(lt_rel, name)
        rel_data = om.IRobotBarReleaseData(label.Data)
        _write_end_release(om, rel_data.StartNode, start_spec)
        _write_end_release(om, rel_data.EndNode, end_spec)
        labels.Store(label)
        for bn in bar_nums:
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            saved_prev[bn] = (str(bar.GetLabelName(lt_rel)) if bar.HasLabel(lt_rel) else None, bool(bar.ReversedRelease))
            bar.SetLabel(lt_rel, name)
            if reverse:
                bar.ReversedRelease = True
        saved_lbl = om.IRobotBarReleaseData(labels.Get(lt_rel, name).Data)
        return {
            "release_after": {"name": name, "start": _read_end_release(saved_lbl.StartNode), "end": _read_end_release(saved_lbl.EndNode)},
            "assigned_bars": len(bar_nums),
        }

    def rollback() -> list[str]:
        reverted: list[str] = []
        for bn, (prev_name, prev_rev) in saved_prev.items():
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            if prev_name:
                bar.SetLabel(lt_rel, prev_name)
                bar.ReversedRelease = prev_rev
            else:
                bar.RemoveLabel(lt_rel)
            reverted.append(f"bar:{bn}")
        if not exists and labels.Exist(lt_rel, name):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_rel, name), _PROP_HINT)  # API: unverified
            reverted.append(f"label:{name}")
        return reverted

    return _execute(
        s, tool="robot_define_bar_release", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=bool(bar_nums or used_bars), rollback=rollback
    )


async def robot_define_bar_release(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la relajación, p. ej. 'ART-ART'.")],
    preset: Annotated[
        ReleasePreset | None, Field(description="Preselección habitual: 'pinned-pinned', 'fixed-pinned' o 'pinned-fixed'.")
    ] = None,
    start: Annotated[EndReleaseSpec | None, Field(description="Condiciones manuales en nudo inicial (UX..RZ).")] = None,
    end: Annotated[EndReleaseSpec | None, Field(description="Condiciones manuales en nudo final (UX..RZ).")] = None,
    selection: Annotated[str | None, Field(description="Opcional: barras a las que asignar inmediatamente la relajación (p. ej. '1 2').")] = None,
    reverse: Annotated[bool, Field(description="true = invierte inicio/fin al asignar la relajación a las barras.")] = False,
    overwrite: Annotated[bool, Field(description="true = permite sobrescribir una relajación existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o redefine una etiqueta de relajación (articulación/muelle) de barra y opcionalmente la asigna.

    Valida rigideces positivas en grados elásticos y rechaza combinaciones que vuelvan inestable la barra
    (traslación libre en ambos extremos o misma flexión + torsión RX libres en ambos extremos). Relee el resultado.
    """
    return await on_robot(
        lambda s: _work_define_bar_release(s, name, preset, start, end, selection, reverse, overwrite, dry_run, discard_results)
    )


def _work_define_bar_offset(
    s: Session,
    name: str,
    coordinate_system: Literal["local", "global"],
    start_ux: float,
    start_uy: float,
    start_uz: float,
    end_ux: float,
    end_uy: float,
    end_uz: float,
    selection: str | None,
    reverse: bool,
    overwrite: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om, labels = s.om, s.structure.Labels
    lt_off = om.IRobotLabelType.I_LT_BAR_OFFSET
    exists = bool(labels.Exist(lt_off, name))
    used_bars = _bars_using_label(s, lt_off, name) if exists else []
    if exists and not overwrite:
        raise ToolError(f"La excentricidad '{name}' ya existe (barras: {used_bars[:20]}). Usa otro nombre u overwrite=true.")
    gcs = (
        unverified("IRobotGeoCoordinateSystem.I_GCS_LOCAL", lambda: om.IRobotGeoCoordinateSystem.I_GCS_LOCAL, _PROP_HINT)  # API: unverified
        if coordinate_system == "local"
        else unverified("IRobotGeoCoordinateSystem.I_GCS_GLOBAL", lambda: om.IRobotGeoCoordinateSystem.I_GCS_GLOBAL, _PROP_HINT)  # API: unverified
    )
    bar_nums = _resolve_bar_selection(s, selection)
    plan: dict[str, Any] = {
        "action": "redefine" if exists else "create",
        "offset": {"name": name, "coordinate_system": coordinate_system, "start": [start_ux, start_uy, start_uz], "end": [end_ux, end_uy, end_uz]},
        "assign_to_bars": bar_nums,
    }
    saved_prev: dict[int, tuple[str | None, bool]] = {}

    def apply() -> dict[str, Any]:
        label = labels.Get(lt_off, name) if exists else labels.Create(lt_off, name)
        off = om.IRobotBarOffsetData(label.Data)
        off.CoordinateSystem = gcs
        off.Start.UX, off.Start.UY, off.Start.UZ = start_ux, start_uy, start_uz
        off.End.UX, off.End.UY, off.End.UZ = end_ux, end_uy, end_uz
        labels.Store(label)
        for bn in bar_nums:
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            saved_prev[bn] = (str(bar.GetLabelName(lt_off)) if bar.HasLabel(lt_off) else None, bool(bar.ReversedOffset))
            bar.SetOffset(name, reverse)
        got = om.IRobotBarOffsetData(labels.Get(lt_off, name).Data)
        return {
            "offset_after": {
                "name": name,
                "coordinate_system": enum_name(got.CoordinateSystem),
                "start": [num(got.Start.UX), num(got.Start.UY), num(got.Start.UZ)],
                "end": [num(got.End.UX), num(got.End.UY), num(got.End.UZ)],
            },
            "assigned_bars": len(bar_nums),
        }

    def rollback() -> list[str]:
        reverted: list[str] = []
        for bn, (prev_name, prev_rev) in saved_prev.items():
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            if prev_name:
                bar.SetOffset(prev_name, prev_rev)
            else:
                bar.RemoveLabel(lt_off)
            reverted.append(f"bar:{bn}")
        if not exists and labels.Exist(lt_off, name):
            unverified("IRobotLabelServer.Delete", lambda: labels.Delete(lt_off, name), _PROP_HINT)  # API: unverified
            reverted.append(f"label:{name}")
        return reverted

    return _execute(
        s, tool="robot_define_bar_offset", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=bool(bar_nums or used_bars), rollback=rollback
    )


async def robot_define_bar_offset(
    name: Annotated[str, Field(min_length=1, max_length=40, description="Nombre de la excentricidad, p. ej. 'OFF_COL'.")],
    coordinate_system: Annotated[Literal["local", "global"], Field(description="Sistema de referencia del desplazamiento: local o global.")] = "local",
    start_ux: Annotated[float, Field(description="Desplazamiento rígido inicial UX en m.")] = 0.0,
    start_uy: Annotated[float, Field(description="Desplazamiento rígido inicial UY en m.")] = 0.0,
    start_uz: Annotated[float, Field(description="Desplazamiento rígido inicial UZ en m.")] = 0.0,
    end_ux: Annotated[float, Field(description="Desplazamiento rígido final UX en m.")] = 0.0,
    end_uy: Annotated[float, Field(description="Desplazamiento rígido final UY en m.")] = 0.0,
    end_uz: Annotated[float, Field(description="Desplazamiento rígido final UZ en m.")] = 0.0,
    selection: Annotated[str | None, Field(description="Opcional: barras a las que asignar inmediatamente la excentricidad.")] = None,
    reverse: Annotated[bool, Field(description="true = invierte el offset entre extremos.")] = False,
    overwrite: Annotated[bool, Field(description="true = permite sobrescribir un offset existente.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o redefine una etiqueta de excentricidad rígida de barra (offsets en m) y opcionalmente la asigna."""
    return await on_robot(
        lambda s: _work_define_bar_offset(
            s, name, coordinate_system, start_ux, start_uy, start_uz, end_ux, end_uy, end_uz, selection, reverse, overwrite, dry_run, discard_results
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra las herramientas de etiquetas de relajación y excentricidad de barra."""
    mcp.tool(name="robot_define_bar_release", title="Definir o asignar relajación de barra", annotations=OVERWRITE)(robot_define_bar_release)
    mcp.tool(name="robot_define_bar_offset", title="Definir o asignar excentricidad de barra", annotations=OVERWRITE)(robot_define_bar_offset)
