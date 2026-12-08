"""Cargas avanzadas sobre barras: puntuales (fuerza/momento), trapezoidales, momentos repartidos y térmicas."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ...core.api import unverified
from ...core.guard import _resolve
from ...core.session import Session, canonical_selection
from .models import BarMomentLoad, BarPointLoad, BarThermalLoad, BarTrapezoidLoad

_BAR_HINT = "Define la carga sobre barra manualmente en Robot (Cargas > Definición de cargas > Barra)."


def _bar_lengths(s: Session, targets: Any) -> list[tuple[int, float]]:
    om = s.om
    col = s.structure.Bars.GetMany(targets)
    return [(int(bar.Number), float(bar.Length)) for i in range(1, col.Count + 1) for bar in (om.IRobotBar(col.Get(i)),)]


def _validate_x_on_bars(s: Session, targets: Any, values: list[float], relative: bool, label: str) -> None:
    if relative:
        bad = [v for v in values if v < 0.0 or v > 1.0]
        if bad:
            raise ToolError(f"La posición relativa {label} debe estar entre 0 y 1 (recibido {bad}).")
        return
    for bn, length in _bar_lengths(s, targets):
        for val in values:
            if val < 0.0 or val > length + 1e-6:
                raise ToolError(f"La posición {label}={val} m queda fuera de la barra {bn} (longitud {length:.4f} m).")


def prepare_bar_point(
    s: Session, records: Any, load: BarPointLoad, record_writer: Callable[..., Callable[[], None]]
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga puntual (fuerza y/o momento concentrado) en barras."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    fcv = om.IRobotBarForceConcentrateRecordValues
    values = {
        fcv.I_BFCRV_FX: load.fx_kn,
        fcv.I_BFCRV_FY: load.fy_kn,
        fcv.I_BFCRV_FZ: load.fz_kn,
        fcv.I_BFCRV_CX: load.mx_knm,
        fcv.I_BFCRV_CY: load.my_knm,
        fcv.I_BFCRV_CZ: load.mz_knm,
    }
    if not any(values.values()):
        raise ToolError("Una carga 'bar_point' tiene todas sus fuerzas y momentos en cero.")
    targets, count, not_found = _resolve(s, ot.I_OT_BAR, load.bars, "barras")
    _validate_x_on_bars(s, targets, [load.x], load.relative, "x")
    scaled: dict[Any, float] = {k: v * 1e3 for k, v in values.items() if v}
    scaled[fcv.I_BFCRV_X] = float(load.x)
    scaled[fcv.I_BFCRV_REL] = 1.0 if load.relative else 0.0
    if load.local:
        scaled[fcv.I_BFCRV_LOCAL] = 1.0
    desc = {**load.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}
    write_rec = record_writer(records, kinds.I_LRT_BAR_FORCE_CONCENTRATED, scaled, targets)

    def write() -> int:
        write_rec()
        return 1

    return desc, write


def prepare_bar_trapezoid(
    s: Session, records: Any, load: BarTrapezoidLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga trapezoidal (2 puntos) sobre barras."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    if load.x2 <= load.x1:
        raise ToolError(f"En 'bar_trapezoid' debe cumplirse x2 > x1 (recibido x1={load.x1}, x2={load.x2}).")
    comps = (load.px1_kn_m, load.py1_kn_m, load.pz1_kn_m, load.px2_kn_m, load.py2_kn_m, load.pz2_kn_m)
    if not any(comps):
        raise ToolError("Una carga 'bar_trapezoid' tiene todas sus intensidades en cero.")
    targets, count, not_found = _resolve(s, ot.I_OT_BAR, load.bars, "barras")
    _validate_x_on_bars(s, targets, [load.x1, load.x2], load.relative, "x1/x2")
    desc = {**load.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}

    def write() -> int:
        rec = records.Get(records.New(kinds.I_LRT_BAR_TRAPEZOIDALE))
        trap = om.IRobotLoadRecordBarTrapezoidal(rec)
        trap.SetPoint(1, load.px1_kn_m * 1e3, load.py1_kn_m * 1e3, load.pz1_kn_m * 1e3, float(load.x1))
        trap.SetPoint(2, load.px2_kn_m * 1e3, load.py2_kn_m * 1e3, load.pz2_kn_m * 1e3, float(load.x2))
        btrv = unverified("IRobotBarTrapezoidaleRecordValues", lambda: om.IRobotBarTrapezoidaleRecordValues, _BAR_HINT)  # API: unverified
        if load.relative:
            rel_id = unverified("IRobotBarTrapezoidaleRecordValues.I_BTRV_RELATIVE", lambda: btrv.I_BTRV_RELATIVE, _BAR_HINT)  # API: unverified
            rec.SetValue(int(rel_id), 1.0)
        if load.local:
            loc_id = unverified("IRobotBarTrapezoidaleRecordValues.I_BTRV_LOCAL", lambda: btrv.I_BTRV_LOCAL, _BAR_HINT)  # API: unverified
            rec.SetValue(int(loc_id), 1.0)
        if load.projected:
            proj_id = unverified("IRobotBarTrapezoidaleRecordValues.I_BTRV_PROJECTION", lambda: btrv.I_BTRV_PROJECTION, _BAR_HINT)  # API: unverified
            rec.SetValue(int(proj_id), 1.0)
        rec.Objects.Add(targets)
        return 1

    return desc, write


def prepare_bar_moment(
    s: Session, records: Any, load: BarMomentLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara momento repartido uniforme en barras (kN·m/m)."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    if not any((load.mx_knm_m, load.my_knm_m, load.mz_knm_m)):
        raise ToolError("Una carga 'bar_moment' tiene todas sus componentes en cero.")
    targets, count, not_found = _resolve(s, ot.I_OT_BAR, load.bars, "barras")
    desc = {**load.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}

    def write() -> int:
        bmd = unverified("IRobotBarMomentDistributedRecordValues", lambda: om.IRobotBarMomentDistributedRecordValues, _BAR_HINT)  # API: unverified
        vals: dict[Any, float] = {}
        for attr, val in (("I_BMDRV_MX", load.mx_knm_m), ("I_BMDRV_MY", load.my_knm_m), ("I_BMDRV_MZ", load.mz_knm_m)):
            if val:
                vid = unverified(f"IRobotBarMomentDistributedRecordValues.{attr}", lambda a=attr: getattr(bmd, a), _BAR_HINT)  # API: unverified
                vals[vid] = val * 1e3
        if load.local:
            loc_id = unverified("IRobotBarMomentDistributedRecordValues.I_BMDRV_LOCAL", lambda: bmd.I_BMDRV_LOCAL, _BAR_HINT)  # API: unverified
            vals[loc_id] = 1.0
        rec = records.Get(records.New(kinds.I_LRT_BAR_MOMENT_DISTRIBUTED))
        for k, v in vals.items():
            rec.SetValue(int(k), v)
        rec.Objects.Add(targets)
        return 1

    return desc, write


def prepare_bar_thermal(
    s: Session, records: Any, load: BarThermalLoad
) -> tuple[dict[str, Any], Callable[[], int]]:
    """Prepara carga térmica uniforme y por gradiente en sección de barras (°C)."""
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    if not any((load.dt_c, load.dty_c, load.dtz_c)):
        raise ToolError("Una carga 'bar_thermal' tiene ΔT, ΔTy y ΔTz en cero.")
    targets, count, not_found = _resolve(s, ot.I_OT_BAR, load.bars, "barras")
    desc = {**load.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": count, "not_found": not_found}

    def write() -> int:
        btr = unverified("IRobotBarThermalRecordValues", lambda: om.IRobotBarThermalRecordValues, _BAR_HINT)  # API: unverified
        vals: dict[Any, float] = {}
        for attr, val in (("I_BTRV_TX", load.dt_c), ("I_BTRV_TY", load.dty_c), ("I_BTRV_TZ", load.dtz_c)):
            if val:
                vid = unverified(f"IRobotBarThermalRecordValues.{attr}", lambda a=attr: getattr(btr, a), _BAR_HINT)  # API: unverified
                vals[vid] = float(val)
        rec = records.Get(records.New(kinds.I_LRT_BAR_THERMAL))
        for k, v in vals.items():
            rec.SetValue(int(k), v)
        rec.Objects.Add(targets)
        return 1

    return desc, write
