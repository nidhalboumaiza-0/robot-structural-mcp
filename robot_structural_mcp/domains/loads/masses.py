"""Conversión de cargas a masas modales y definición directa de masas nodales y lineales (5.5)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute, _free_numbers, _resolve
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session, canonical_selection
from .models import NATURES, case_table

_MASS_HINT = "Configura conversión de cargas a masas o masas nodales/lineales manualmente en Robot (Cargas > Conversión carga-masa / Masas)."
_ACT_AXIS = {"X": 0.0, "Y": 1.0, "Z": 2.0}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MassConversionItem(_Strict):
    case: int = Field(ge=1, description="Número del caso simple origen cuyas cargas se convierten a masa.")
    factor: float = Field(gt=0, description="Factor de participación de carga a masa (ej. 1.0 para G, 0.3 para Q).")
    load_direction: Literal["-Z", "+Z", "-X", "+X", "-Y", "+Y"] = Field(
        default="-Z", description="Sentido de las cargas que se convierten en masa."
    )


class NodeMassItem(_Strict):
    type: Literal["node_mass"]
    nodes: str = Field(description="Nudos con masa concentrada: '1to4'.")
    mx_t: float = Field(default=0.0, ge=0, description="Masa traslacional X en toneladas (t).")
    my_t: float = Field(default=0.0, ge=0, description="Masa traslacional Y en toneladas (t).")
    mz_t: float = Field(default=0.0, ge=0, description="Masa traslacional Z en toneladas (t).")


class BarMassItem(_Strict):
    type: Literal["bar_mass"]
    bars: str = Field(description="Barras con masa uniforme: '1to8'.")
    px_t_m: float = Field(default=0.0, ge=0, description="Masa lineal X en t/m.")
    py_t_m: float = Field(default=0.0, ge=0, description="Masa lineal Y en t/m.")
    pz_t_m: float = Field(default=0.0, ge=0, description="Masa lineal Z en t/m.")
    local: bool = False


MassIn = Annotated[Union[NodeMassItem, BarMassItem], Field(discriminator="type")]


def _mass_case_records(s: Session, case_num: int = -1) -> Any:
    om = s.om
    cases = s.structure.Cases
    if case_num >= 1:
        if not cases.Exist(case_num):
            raise ToolError(f"No existe el caso {case_num}.")
        return om.IRobotSimpleCase(cases.Get(case_num)).Records
    return unverified(
        "IRobotCaseServer.Get(-1)",
        lambda: om.IRobotSimpleCase(cases.Get(-1)).Records,
        _MASS_HINT,
    )  # API: unverified


def read_mass_case_summary(s: Session) -> dict[str, Any]:
    """Resumen de conversiones carga->masa y masas añadidas en el caso interno de masas (-1)."""
    om = s.om
    try:
        records = om.IRobotSimpleCase(s.structure.Cases.Get(-1)).Records
    except Exception:
        return {"available": False, "conversions": [], "direct_masses": []}
    marv = getattr(om, "IRobotMassActivationRecordValues", None)
    conversions: list[dict[str, Any]] = []
    direct: list[dict[str, Any]] = []
    for idx in range(1, int(records.Count) + 1):
        rec = records.Get(idx)
        kind = enum_name(rec.Type)
        if kind == "MASS_ACTIVATION" and marv is not None:
            dirs = [
                axis
                for axis, attr in (("X", "I_MARV_INPUT_DIR_X"), ("Y", "I_MARV_INPUT_DIR_Y"), ("Z", "I_MARV_INPUT_DIR_Z"))
                if float(rec.GetValue(int(getattr(marv, attr)))) > 0.5
            ]
            conversions.append(
                {
                    "index": idx,
                    "source_case": int(round(float(rec.GetValue(int(marv.I_MARV_CASE_NUM))))),
                    "factor": num(float(rec.GetValue(int(marv.I_MARV_FACTOR))), 4),
                    "mass_directions": dirs,
                }
            )
        elif kind in ("NODE_FORCE_MASS", "BAR_UNIFORM_MASS"):
            direct.append({"index": idx, "type": kind, "objects": canonical_selection(str(rec.Objects.ToText())) or None})
    return {"available": True, "conversions": conversions, "direct_masses": direct}


def _work_convert_loads_to_masses(
    s: Session,
    conversions: list[MassConversionItem],
    mass_directions: list[Literal["X", "Y", "Z"]],
    create_modal_case: bool,
    modal_modes: int,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    table = case_table(s)
    for item in conversions:
        if item.case not in table:
            raise ToolError(f"No existe el caso origen {item.case}.")
        if table[item.case][1] != "SIMPLE":
            raise ToolError(f"El caso {item.case} ('{table[item.case][0]}') es combinación; convierte solo casos simples.")
    active_dirs = sorted(set(mass_directions))
    has_modal = any(an == "DYNAMIC_MODAL" for (_, _), rc in [(table[n], s.structure.Cases.Get(n)) for n in table] for an in (enum_name(rc.AnalizeType),))
    modal_num = None
    if create_modal_case and not has_modal:
        modal_num = _free_numbers(s.structure.Cases, set())()
    rec_mngr = _mass_case_records(s, -1)
    before = int(rec_mngr.Count)
    plan: dict[str, Any] = {
        "mass_case": -1,
        "mass_directions": active_dirs,
        "conversions": [
            {"case": it.case, "case_name": table[it.case][0], "factor": it.factor, "load_direction": it.load_direction}
            for it in conversions
        ],
        "will_create_modal_case": modal_num,
    }
    created_modal: list[int] = []

    def apply() -> dict[str, Any]:
        if modal_num is not None:
            mc = s.structure.Cases.CreateSimple(
                modal_num,
                "Modal",
                getattr(om.IRobotCaseNature, NATURES["ACCIDENTAL"]),
                om.IRobotCaseAnalizeType.I_CAT_DYNAMIC_MODAL,
            )
            created_modal.append(modal_num)
            try:
                params = om.IRobotModalAnalysisParams(mc.GetAnalysisParams())
                params.ModesCount = int(modal_modes)
                mc.SetAnalysisParams(params)
            except Exception:
                pass
        marv = om.IRobotMassActivationRecordValues
        kinds = om.IRobotLoadRecordType
        for it in conversions:
            rec = rec_mngr.Get(rec_mngr.New(kinds.I_LRT_MASS_ACTIVATION))
            rec.SetValue(int(marv.I_MARV_INPUT_DIR_X), 1.0 if "X" in active_dirs else 0.0)
            rec.SetValue(int(marv.I_MARV_INPUT_DIR_Y), 1.0 if "Y" in active_dirs else 0.0)
            rec.SetValue(int(marv.I_MARV_INPUT_DIR_Z), 1.0 if "Z" in active_dirs else 0.0)
            rec.SetValue(int(marv.I_MARV_FACTOR), float(it.factor))
            rec.SetValue(int(marv.I_MARV_CASE_NUM), float(it.case))
            rec.SetValue(int(marv.I_MARV_ACTIVATION_DIR), _ACT_AXIS[it.load_direction[1]])
            rec.SetValue(int(marv.I_MARV_SIGN), 1.0 if it.load_direction[0] == "+" else -1.0)
        summary = read_mass_case_summary(s)
        return {"mass_records_after": int(rec_mngr.Count), "mass_case_summary": summary, "modal_case_created": created_modal or None}

    def rollback() -> list[Any]:
        removed: list[Any] = []
        for idx in range(int(rec_mngr.Count), before, -1):
            rec_mngr.Delete(idx)
            removed.append(idx)
        if created_modal:
            removed.extend(_delete_created(s, om.IRobotObjectType.I_OT_CASE, created_modal))
        return removed

    return _execute(
        s,
        tool="robot_convert_loads_to_masses",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        rollback=rollback,
    )


async def robot_convert_loads_to_masses(
    conversions: Annotated[list[MassConversionItem], Field(min_length=1, max_length=30, description="Lista de {case, factor, load_direction} a convertir en masa.")],
    mass_directions: Annotated[list[Literal["X", "Y", "Z"]], Field(min_length=1, max_length=3, description="Direcciones activas de masa dinámica.")] = ["X", "Y", "Z"],  # noqa: B006
    create_modal_case: Annotated[bool, Field(description="true = crea un caso de análisis modal si no existe ninguno.")] = False,
    modal_modes: Annotated[int, Field(ge=1, le=200, description="Número de modos si se crea caso modal.")] = 12,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Configura la conversión de cargas estáticas a masas modales (I_LRT_MASS_ACTIVATION en caso -1)."""
    return await on_robot(
        lambda s: _work_convert_loads_to_masses(s, conversions, mass_directions, create_modal_case, modal_modes, dry_run, discard_results)
    )


def _work_add_masses(
    s: Session, masses: list[MassIn], target_case: int, dry_run: bool, discard_results: bool
) -> dict[str, Any]:
    om = s.om
    ot, kinds = om.IRobotObjectType, om.IRobotLoadRecordType
    if target_case == 0 or target_case < -1:
        raise ToolError("target_case debe ser -1 (caso global de masas modales) o el número ≥ 1 de un caso simple.")
    rec_mngr = _mass_case_records(s, target_case)
    prepared = []
    for item in masses:
        if isinstance(item, NodeMassItem):
            if not any((item.mx_t, item.my_t, item.mz_t)):
                raise ToolError("Una masa nodal ('node_mass') tiene todas sus componentes en cero.")
            targets, cnt, missing = _resolve(s, ot.I_OT_NODE, item.nodes, "nudos")
            desc = {**item.model_dump(exclude={"nodes"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": cnt, "not_found": missing}
            prepared.append((desc, "node", targets, item))
        else:
            if not any((item.px_t_m, item.py_t_m, item.pz_t_m)):
                raise ToolError("Una masa lineal en barra ('bar_mass') tiene todas sus componentes en cero.")
            targets, cnt, missing = _resolve(s, ot.I_OT_BAR, item.bars, "barras")
            desc = {**item.model_dump(exclude={"bars"}), "objects": canonical_selection(str(targets.ToText())), "objects_count": cnt, "not_found": missing}
            prepared.append((desc, "bar", targets, item))
    before = int(rec_mngr.Count)
    plan = {"target_case": target_case, "records_before": before, "masses": [d for d, *_ in prepared]}

    def apply() -> dict[str, Any]:
        for _, kind_tag, targets, item in prepared:
            if kind_tag == "node":
                assert isinstance(item, NodeMassItem)
                nfrv = unverified("IRobotNodeForceRecordValues", lambda: om.IRobotNodeForceRecordValues, _MASS_HINT)  # API: unverified
                rec = rec_mngr.Get(rec_mngr.New(kinds.I_LRT_NODE_FORCE_MASS))
                for attr, val in (("I_NFRV_FX", item.mx_t), ("I_NFRV_FY", item.my_t), ("I_NFRV_FZ", item.mz_t)):
                    if val:
                        rec.SetValue(int(getattr(nfrv, attr)), val * 1e3)
                rec.Objects.Add(targets)
            else:
                assert isinstance(item, BarMassItem)
                burv = unverified("IRobotBarUniformRecordValues", lambda: om.IRobotBarUniformRecordValues, _MASS_HINT)  # API: unverified
                rec = rec_mngr.Get(rec_mngr.New(kinds.I_LRT_BAR_UNIFORM_MASS))
                for attr, val in (("I_BURV_PX", item.px_t_m), ("I_BURV_PY", item.py_t_m), ("I_BURV_PZ", item.pz_t_m)):
                    if val:
                        rec.SetValue(int(getattr(burv, attr)), val * 1e3)
                if item.local:
                    rec.SetValue(int(burv.I_BURV_LOCAL), 1.0)
                rec.Objects.Add(targets)
        return {"records_after": int(rec_mngr.Count), "mass_case_summary": read_mass_case_summary(s)}

    def rollback() -> list[int]:
        removed = []
        for idx in range(int(rec_mngr.Count), before, -1):
            rec_mngr.Delete(idx)
            removed.append(idx)
        return removed

    return _execute(s, tool="robot_add_masses", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback)


async def robot_add_masses(
    masses: Annotated[list[MassIn], Field(min_length=1, max_length=50, description="Masas nodales (t) o uniformes en barras (t/m).")],
    target_case: Annotated[int, Field(description="-1 = caso interno de masas modales (por defecto), o número de caso simple.")] = -1,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Añade masas concentradas en nudos (t) y masas lineales en barras (t/m) para análisis modal/sísmico."""
    return await on_robot(lambda s: _work_add_masses(s, masses, target_case, dry_run, discard_results))


def register_write(mcp: MCPServer) -> None:
    """Registra herramientas de conversión a masas y masas directas."""
    mcp.tool(name="robot_convert_loads_to_masses", title="Convertir cargas a masas modales", annotations=WRITE)(robot_convert_loads_to_masses)
    mcp.tool(name="robot_add_masses", title="Añadir masas nodales o lineales", annotations=WRITE)(robot_add_masses)
