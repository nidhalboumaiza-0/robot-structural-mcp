"""Asignación directa de propiedades de barras: ángulo Gamma, etiquetas y comportamiento axial/cable."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import N_TO_KN, PA_TO_MPA, enum_name, num
from ...core.guard import _execute, _resolve
from ...core.schema import OVERWRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection

BarBehaviour = Literal["standard", "truss", "tension_only", "compression_only", "cable"]
CableParamKind = Literal["stress_mpa", "force_kn", "length_m", "dl_relative", "dl_m"]
_PROP_HINT = "Configura estas propiedades manualmente en Robot (Geometría > Propiedades adicionales)."


def _cable_enum(om: Any, kind: CableParamKind) -> tuple[Any, float]:
    cp = om.IRobotBarCableAssemblingParamType
    return {
        "stress_mpa": (cp.I_BCAPT_STRESSES_SIGMA, 1.0 / PA_TO_MPA),
        "force_kn": (cp.I_BCAPT_FORCE_FO, 1.0 / N_TO_KN),
        "length_m": (cp.I_BCAPT_LENGTH_L, 1.0),
        "dl_relative": (cp.I_BCAPT_ELONGATION_DL_RELATIVE, 1.0),
        "dl_m": (cp.I_BCAPT_ELONGATION_DL, 1.0),
    }[kind]


def _tension_enum(om: Any, behaviour: BarBehaviour) -> Any:
    btc = om.IRobotBarTensionCompression
    specs = {
        "tension_only": ("IRobotBarTensionCompression.I_BTC_TENSION", lambda: btc.I_BTC_TENSION),  # API: unverified
        "compression_only": ("IRobotBarTensionCompression.I_BTC_COMPRESSION", lambda: btc.I_BTC_COMPRESSION),  # API: unverified
    }
    if behaviour in specs:
        member, getter = specs[behaviour]
        return unverified(member, getter, _PROP_HINT)
    return unverified("IRobotBarTensionCompression.I_BTC_NONE", lambda: btc.I_BTC_NONE, _PROP_HINT)  # API: unverified


def _bar_snapshot(om: Any, bar: Any) -> tuple[float, str | None, str | None, str | None, bool, Any]:
    lt = om.IRobotLabelType
    return (
        float(bar.Gamma),
        str(bar.GetLabelName(lt.I_LT_BAR_RELEASE)) if bar.HasLabel(lt.I_LT_BAR_RELEASE) else None,
        str(bar.GetLabelName(lt.I_LT_BAR_OFFSET)) if bar.HasLabel(lt.I_LT_BAR_OFFSET) else None,
        str(bar.GetLabelName(lt.I_LT_BAR_CABLE)) if bar.HasLabel(lt.I_LT_BAR_CABLE) else None,
        bool(bar.TrussBar),
        bar.TensionCompression,
    )


def _bar_readback(om: Any, bn: int, bar: Any) -> dict[str, Any]:
    lt = om.IRobotLabelType
    return {
        "number": bn,
        "gamma_deg": num(bar.Gamma, 2),
        "release": str(bar.GetLabelName(lt.I_LT_BAR_RELEASE)) if bar.HasLabel(lt.I_LT_BAR_RELEASE) else None,
        "offset": str(bar.GetLabelName(lt.I_LT_BAR_OFFSET)) if bar.HasLabel(lt.I_LT_BAR_OFFSET) else None,
        "tension_compression": enum_name(bar.TensionCompression),
        "truss_bar": bool(bar.TrussBar),
        "cable": str(bar.GetLabelName(lt.I_LT_BAR_CABLE)) if bar.HasLabel(lt.I_LT_BAR_CABLE) else None,
    }


def _apply_bar_change(
    s: Session,
    bar: Any,
    gamma_deg: float | None,
    release: str | None,
    remove_release: bool,
    offset: str | None,
    remove_offset: bool,
    behaviour: BarBehaviour | None,
    cable_name: str | None,
) -> None:
    lt = s.om.IRobotLabelType
    if gamma_deg is not None:
        bar.Gamma = gamma_deg
    if remove_release:
        bar.RemoveLabel(lt.I_LT_BAR_RELEASE)
    elif release is not None:
        bar.SetLabel(lt.I_LT_BAR_RELEASE, release)
    if remove_offset:
        bar.RemoveLabel(lt.I_LT_BAR_OFFSET)
    elif offset is not None:
        bar.SetOffset(offset, False)
    if behaviour is not None:
        bar.TrussBar = behaviour == "truss"
        bar.TensionCompression = _tension_enum(s.om, behaviour)
        if behaviour == "cable" and cable_name is not None:
            bar.SetLabel(lt.I_LT_BAR_CABLE, cable_name)
        elif bar.HasLabel(lt.I_LT_BAR_CABLE):
            bar.RemoveLabel(lt.I_LT_BAR_CABLE)


def _ensure_cable_label(om: Any, labels: Any, name: str, cable_param: CableParamKind, cable_value: float) -> None:
    lt_cab = om.IRobotLabelType.I_LT_BAR_CABLE
    cp_enum, scale = _cable_enum(om, cable_param)
    lbl = labels.Get(lt_cab, name) if labels.Exist(lt_cab, name) else labels.Create(lt_cab, name)
    cdata = om.IRobotBarCableData(lbl.Data)
    cdata.AssemblingParam = cp_enum
    cdata.AssemblingParamValue = cable_value * scale
    labels.Store(lbl)


def _work_set_bar_properties(
    s: Session,
    selection: str,
    gamma_deg: float | None,
    release: str | None,
    remove_release: bool,
    offset: str | None,
    remove_offset: bool,
    behaviour: BarBehaviour | None,
    cable_param: CableParamKind | None,
    cable_value: float | None,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    if all(v is None for v in (gamma_deg, release, offset, behaviour)) and not (remove_release or remove_offset):
        raise ToolError("Indica al menos una propiedad: gamma_deg, release, offset o behaviour.")
    om, labels = s.om, s.structure.Labels
    lt = om.IRobotLabelType
    if release and not labels.Exist(lt.I_LT_BAR_RELEASE, release):
        raise ToolError(f"No existe la relajación '{release}'. Créala antes con robot_define_bar_release.")
    if offset and not labels.Exist(lt.I_LT_BAR_OFFSET, offset):
        raise ToolError(f"No existe la excentricidad '{offset}'. Créala antes con robot_define_bar_offset.")
    if behaviour == "cable" and (cable_param is None or cable_value is None):
        raise ToolError("behaviour='cable' exige indicar cable_param y cable_value (parámetro de montaje del cable).")
    chosen, count, not_found = _resolve(s, om.IRobotObjectType.I_OT_BAR, selection, "barras")
    bar_nums = [int(chosen.Get(i)) for i in range(1, count + 1)]
    cable_label = f"MCP_CABLE_{cable_param}_{num(cable_value, 4)}" if behaviour == "cable" and cable_value is not None else None
    changes = {
        k: v
        for k, v in (
            ("gamma_deg", gamma_deg),
            ("release", None if remove_release else release),
            ("remove_release", True if remove_release else None),
            ("offset", None if remove_offset else offset),
            ("remove_offset", True if remove_offset else None),
            ("behaviour", behaviour),
            ("cable_param", cable_param),
            ("cable_value", cable_value),
        )
        if v is not None
    }
    plan = {"selection": canonical_selection(str(chosen.ToText())), "bars_count": count, "not_found": not_found, "changes": changes}
    saved_bars: dict[int, tuple[float, str | None, str | None, str | None, bool, Any]] = {}

    def apply() -> dict[str, Any]:
        if behaviour == "cable" and cable_label and cable_param and cable_value is not None:
            _ensure_cable_label(om, labels, cable_label, cable_param, cable_value)
        sample = []
        for bn in bar_nums:
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            saved_bars[bn] = _bar_snapshot(om, bar)
            _apply_bar_change(s, bar, gamma_deg, release, remove_release, offset, remove_offset, behaviour, cable_label)
            if len(sample) < 20:
                sample.append(_bar_readback(om, bn, om.IRobotBar(s.structure.Bars.Get(bn))))
        return {"updated_bars": len(bar_nums), "bars_after_sample": sample}

    def rollback() -> list[int]:
        reverted = []
        for bn, (g, rel, off, cab, tr, tc) in saved_bars.items():
            bar = om.IRobotBar(s.structure.Bars.Get(bn))
            bar.Gamma, bar.TrussBar, bar.TensionCompression = g, tr, tc
            for lbl_type, prev in ((lt.I_LT_BAR_RELEASE, rel), (lt.I_LT_BAR_OFFSET, off), (lt.I_LT_BAR_CABLE, cab)):
                if prev:
                    bar.SetLabel(lbl_type, prev)
                elif bar.HasLabel(lbl_type):
                    bar.RemoveLabel(lbl_type)
            reverted.append(bn)
        return reverted

    return _execute(
        s, tool="robot_set_bar_properties", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, affects_results=True, rollback=rollback
    )


async def robot_set_bar_properties(
    selection: Annotated[str, Field(min_length=1, description="Barras a modificar, p. ej. '1to6' o '4 8'. No admite 'todos'.")],
    gamma_deg: Annotated[float | None, Field(description="Ángulo de giro local Gamma en grados.")] = None,
    release: Annotated[str | None, Field(description="Nombre de relajación existente (robot_define_bar_release) a asignar.")] = None,
    remove_release: Annotated[bool, Field(description="true = elimina la relajación actual de las barras.")] = False,
    offset: Annotated[str | None, Field(description="Nombre de excentricidad existente (robot_define_bar_offset) a asignar.")] = None,
    remove_offset: Annotated[bool, Field(description="true = elimina la excentricidad actual de las barras.")] = False,
    behaviour: Annotated[
        BarBehaviour | None,
        Field(description="Comportamiento estructural: standard, truss, tension_only, compression_only o cable."),
    ] = None,
    cable_param: Annotated[
        CableParamKind | None,
        Field(description="Solo para behaviour='cable': stress_mpa | force_kn | length_m | dl_relative | dl_m."),
    ] = None,
    cable_value: Annotated[float | None, Field(gt=0, description="Valor del parámetro de montaje del cable en MPa, kN o m.")] = None,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Asigna ángulo Gamma, relajación, excentricidad o comportamiento axial (solo tracción/compresión, cable, celosía) a barras."""
    return await on_robot(
        lambda s: _work_set_bar_properties(
            s, selection, gamma_deg, release, remove_release, offset, remove_offset, behaviour, cable_param, cable_value, dry_run, discard_results
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de propiedades generales de barra."""
    mcp.tool(name="robot_set_bar_properties", title="Configurar propiedades de barra", annotations=OVERWRITE)(robot_set_bar_properties)
