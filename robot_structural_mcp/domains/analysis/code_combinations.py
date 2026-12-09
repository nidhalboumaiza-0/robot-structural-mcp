"""Generación automática de combinaciones normativas de Robot según naturalezas (6.4)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session

_CMB_HINT = (
    "Genera las combinaciones normativas manualmente en Robot (Cargas > Combinaciones automáticas) "
    "o usa robot_create_combinations / robot_create_nec_combinations para crearlas manualmente."
)
_SET_TO_CBT = {
    "ULS": ("I_CBT_ULS",),
    "SLS": ("I_CBT_SLS",),
    "ACCIDENTAL": ("I_CBT_ACC", "I_CBT_ACCIDENTAL"),
    "SEISMIC": ("I_CBT_SEISMIC", "I_CBT_ACC"),
}
_VALID_NATURES = frozenset({"PERMANENT", "LIVE", "EXPLOATATION", "WIND", "SNOW", "SEISMIC", "ACCIDENTAL", "TEMPERATURE"})
_NON_LOAD_ANALYSES = frozenset({"DYNAMIC_MODAL", "STATIC_BUCKLING"})


def _read_combinations(s: Session) -> list[dict[str, Any]]:
    om = s.om
    col = s.structure.Cases.GetAll()
    names: dict[int, str] = {}
    all_cases: list[Any] = []
    for i in range(1, col.Count + 1):
        c = om.IRobotCase(col.Get(i))
        names[int(c.Number)] = str(c.Name)
        all_cases.append(c)
    out: list[dict[str, Any]] = []
    for c in all_cases:
        kind = enum_name(c.Type)
        if kind not in ("COMBINATION", "CODE_COMBINATION"):
            continue
        cmb = om.IRobotCaseCombination(c)
        factors = [
            {"case": int(cf.CaseNumber), "case_name": names.get(int(cf.CaseNumber), ""), "factor": num(float(cf.Factor), 4)}
            for j in range(1, cmb.CaseFactors.Count + 1)
            for cf in (cmb.CaseFactors.Get(j),)
        ]
        out.append(
            {
                "number": int(c.Number),
                "name": str(c.Name),
                "kind": "code_combination" if kind == "CODE_COMBINATION" else "combination",
                "type": enum_name(cmb.CombinationType),
                "nature": enum_name(c.Nature),
                "factors": factors,
                "_type_raw": cmb.CombinationType,
                "_nature_raw": c.Nature,
                "_analize_raw": c.AnalizeType,
            }
        )
    return out


def _strip_private(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in item.items() if not k.startswith("_")} for item in items]


def _check_case_natures(s: Session) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    om = s.om
    col = s.structure.Cases.GetAll()
    missing_nature: list[dict[str, Any]] = []
    valid_simple: list[dict[str, Any]] = []
    for i in range(1, col.Count + 1):
        c = om.IRobotCase(col.Get(i))
        if enum_name(c.Type) != "SIMPLE":
            continue
        an = enum_name(c.AnalizeType)
        if an in _NON_LOAD_ANALYSES:
            continue
        nat = enum_name(c.Nature)
        entry = {"number": int(c.Number), "name": str(c.Name), "nature": nat, "analysis": an}
        if nat not in _VALID_NATURES:
            missing_nature.append(entry)
        else:
            valid_simple.append(entry)
    return valid_simple, missing_nature


def _configure_cmb_params(om: Any, gen_params: Any, sets: list[str], generation_mode: str) -> None:
    if hasattr(gen_params, "Simplified"):
        gen_params.Simplified = generation_mode == "simplified"
    gt_enum = getattr(om, "IRobotCodeCmbGenerationType", None)
    if gt_enum is not None:
        gt_name = "I_CCGT_SIMPLIFIED" if generation_mode == "simplified" else "I_CCGT_FULL"
        gt_val = unverified(f"IRobotCodeCmbGenerationType.{gt_name}", lambda: getattr(gt_enum, gt_name), _CMB_HINT)  # API: unverified
        gen_params.GenType = gt_val
    cbt = om.IRobotCombinationType
    for s_key, attrs in _SET_TO_CBT.items():
        enabled = s_key in sets
        for attr in attrs:
            if hasattr(cbt, attr):
                cbt_val = getattr(cbt, attr)
                gen_params.SelectCombinationType(cbt_val, enabled)
                break


def _work_generate_code_combinations(
    s: Session,
    sets: list[Literal["ULS", "SLS", "ACCIDENTAL", "SEISMIC"]],
    generation_mode: Literal["full", "simplified"],
    replace_existing: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    if not sets:
        raise ToolError("Indica al menos un conjunto en 'sets' (ULS, SLS, ACCIDENTAL o SEISMIC).")
    uniq_sets = list(dict.fromkeys(sets))
    valid_simple, missing_nature = _check_case_natures(s)
    if missing_nature:
        bad_txt = ", ".join(f"{c['number']} ('{c['name']}': {c['nature']})" for c in missing_nature)
        raise ToolError(
            f"Hay casos simples sin naturaleza definida: {bad_txt}. Asigna una naturaleza válida "
            "(PERMANENT, LIVE, WIND, SNOW, SEISMIC, ACCIDENTAL) en Robot o créalos con robot_create_load_case."
        )
    if not valid_simple:
        raise ToolError("No hay casos simples de carga con naturaleza definida para generar combinaciones.")
    ct_cmb = unverified("IRobotCodeType.I_CT_CODE_COMBINATIONS", lambda: om.IRobotCodeType.I_CT_CODE_COMBINATIONS, _CMB_HINT)  # API: unverified
    active_code = str(unverified("IRobotProjectPreferences.GetActiveCode", lambda: s.project.Preferences.GetActiveCode(ct_cmb), _CMB_HINT) or "")  # API: unverified
    before_combos = _read_combinations(s)
    manual_before = [c for c in before_combos if c["kind"] == "combination"]
    code_before = [c for c in before_combos if c["kind"] == "code_combination"]
    plan = {
        "active_combinations_code": active_code,
        "sets": uniq_sets,
        "generation_mode": generation_mode,
        "replace_existing": replace_existing,
        "simple_cases_used": len(valid_simple),
        "existing_manual_combinations": len(manual_before),
        "existing_code_combinations": len(code_before),
    }

    deleted_snapshot: list[dict[str, Any]] = []
    before_nums = {c["number"] for c in before_combos}

    def apply() -> dict[str, Any]:
        cases_srv = s.structure.Cases
        cmb_srv = unverified("IRobotCaseServer.CodeCombinations", lambda: cases_srv.CodeCombinations, _CMB_HINT)  # API: unverified
        if replace_existing and before_combos:
            deleted_snapshot.extend(before_combos)
            _delete_created(s, om.IRobotObjectType.I_OT_CASE, [item["number"] for item in before_combos])
        gen_params = unverified("CodeCombinations.GenerationParams", lambda: cmb_srv.GenerationParams, _CMB_HINT)  # API: unverified
        _configure_cmb_params(om, gen_params, uniq_sets, generation_mode)
        unverified("CodeCombinations.Generate", lambda: cmb_srv.Generate(), _CMB_HINT)  # API: unverified
        after_combos = _read_combinations(s)
        kept = 0 if replace_existing else len(manual_before)
        generated_items = [c for c in after_combos if c["number"] not in before_nums or c["kind"] == "code_combination"]
        return {
            "active_combinations_code": active_code,
            "existing_manual_kept": kept,
            "generated_count": len(generated_items),
            "total_combinations_after": len(after_combos),
            "combinations": _strip_private(after_combos),
        }

    def rollback() -> list[str]:
        cases_srv = s.structure.Cases
        notes: list[str] = []
        to_del = [item["number"] for item in _read_combinations(s) if (replace_existing or item["number"] not in before_nums) and cases_srv.Exist(item["number"])]
        if to_del:
            _delete_created(s, om.IRobotObjectType.I_OT_CASE, to_del)
        for old in deleted_snapshot:
            if not cases_srv.Exist(old["number"]) and old["kind"] == "combination":
                restored = cases_srv.CreateCombination(old["number"], old["name"], old["_type_raw"], old["_nature_raw"], old["_analize_raw"])
                for f in old["factors"]:
                    restored.CaseFactors.New(f["case"], f["factor"])
                notes.append(f"Restaurada combinación manual {old['number']}")
        return notes

    return _execute(
        s,
        tool="robot_generate_code_combinations",
        dry_run=dry_run,
        discard_results=discard_results,
        affects_results=bool(replace_existing and before_combos),
        plan=plan,
        apply=apply,
        rollback=rollback,
    )


async def robot_generate_code_combinations(
    sets: Annotated[
        list[Literal["ULS", "SLS", "ACCIDENTAL", "SEISMIC"]],
        Field(description="Estados límite a generar: ULS (ELU), SLS (ELS), ACCIDENTAL y/o SEISMIC."),
    ] = ["ULS", "SLS"],  # noqa: B006
    generation_mode: Annotated[
        Literal["full", "simplified"],
        Field(description="full = combinaciones normativas completas; simplified = modo simplificado de Robot."),
    ] = "full",
    replace_existing: Annotated[
        bool,
        Field(description="true = borra las combinaciones manuales/automáticas previas antes de generar; false = conserva las manuales."),
    ] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Genera las combinaciones automáticas de Robot según la norma activa y lee sus factores.

    Exige que todos los casos de carga estáticos tengan naturaleza definida (PERMANENT, LIVE, WIND,
    SNOW, SEISMIC…). Con replace_existing=false conserva las combinaciones manuales existentes.
    Si la versión de Robot no expone el generador automático por COM, indica usar robot_create_combinations.
    """
    return await on_robot(
        lambda s: _work_generate_code_combinations(s, sets, generation_mode, replace_existing, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de combinaciones automáticas por normativa."""
    mcp.tool(name="robot_generate_code_combinations", title="Generar combinaciones automáticas por norma", annotations=WRITE)(
        robot_generate_code_combinations
    )
