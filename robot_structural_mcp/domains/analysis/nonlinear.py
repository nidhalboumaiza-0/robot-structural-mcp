"""Configuración de análisis estático lineal, P-Delta y no lineal geométrico en casos (6.3)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name
from ...core.guard import _execute
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session
from ..loads.models import case_table

_NL_HINT = "Configura el tipo de análisis no lineal o P-Delta manualmente en Robot (Análisis > Tipos de análisis)."

_NL_ALGOS = {
    "incremental": "I_NAAT_INCREMENTAL_METHOD",
    "direct_iteration": "I_NAAT_DIRECT_ITERATION_METHOD",
    "arc_length": "I_NAAT_ARC_LENGTH_METHOD",
    "predictor_corrector": "I_NAAT_PREDICTOR_CORRECTOR_METHOD",
}


def _read_nonlinear_params(om: Any, rcase: Any) -> dict[str, Any]:
    an_type = enum_name(rcase.AnalizeType)
    out: dict[str, Any] = {"analysis_type": an_type}
    if "NONLINEAR" in an_type:
        if enum_name(rcase.Type) == "COMBINATION":
            nl = om.IRobotNonlinearAnalysisParams(om.IRobotCaseCombination(rcase).GetAnalysisParams())
        else:
            nl = om.IRobotNonlinearAnalysisParams(om.IRobotSimpleCase(rcase).GetAnalysisParams())
        out.update(
            {
                "p_delta": bool(nl.PDelta),
                "large_displacements": bool(nl.Stiff),
                "algorithm": enum_name(nl.Algorithm),
                "load_steps": int(nl.LoadIncrementNumber),
                "max_iterations": int(nl.MaximumIterationNumberForOneIncrement),
                "displacement_tolerance": float(nl.DisplacementsRelativeCodeTolerance),
                "force_tolerance": float(nl.ResidualForcesRelativeCodeTolerance),
                "matrix_update_each_iter": bool(nl.MatrixUpdateAfterEachIteration),
            }
        )
    return out


def _work_set_case_analysis(
    s: Session,
    case: int,
    analysis: Literal["linear", "p_delta", "nonlinear"],
    load_steps: int,
    max_iterations: int,
    displacement_tolerance: float,
    force_tolerance: float,
    large_displacements: bool,
    algorithm: Literal["incremental", "direct_iteration", "arc_length", "predictor_corrector"],
    matrix_update_each_iter: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    table = case_table(s)
    if case not in table:
        raise ToolError(f"No existe el caso {case}. Consulta robot_list_load_cases.")
    cname, ckind = table[case]
    if ckind not in ("SIMPLE", "COMBINATION"):
        raise ToolError(f"El caso {case} ('{cname}') es '{ckind}'; solo admite casos SIMPLE o COMBINATION.")
    rcase = s.structure.Cases.Get(case)
    cur_type = enum_name(rcase.AnalizeType)
    if ckind == "SIMPLE" and cur_type not in ("STATIC_LINEAR", "STATIC_NONLINEAR"):
        raise ToolError(f"El caso {case} ('{cname}') es de tipo {cur_type}; no se puede convertir a {analysis}.")
    before_state = _read_nonlinear_params(om, rcase)
    old_analize_val = rcase.AnalizeType
    plan: dict[str, Any] = {
        "case": {"number": case, "name": cname, "kind": ckind},
        "before": before_state,
        "target_analysis": analysis,
        "params": None
        if analysis == "linear"
        else {
            "p_delta": analysis == "p_delta" or large_displacements,
            "large_displacements": large_displacements,
            "algorithm": algorithm,
            "load_steps": load_steps,
            "max_iterations": max_iterations,
            "displacement_tolerance": displacement_tolerance,
            "force_tolerance": force_tolerance,
            "matrix_update_each_iter": matrix_update_each_iter,
        },
    }

    def apply() -> dict[str, Any]:
        cat = om.IRobotCaseAnalizeType
        if analysis == "linear":
            if ckind == "SIMPLE":
                rcase.AnalizeType = cat.I_CAT_STATIC_LINEAR
            else:
                lin_cmb = unverified("IRobotCaseAnalizeType.I_CAT_COMB", lambda: cat.I_CAT_COMB, _NL_HINT)
                rcase.AnalizeType = lin_cmb
        else:
            if ckind == "SIMPLE":
                rcase.AnalizeType = cat.I_CAT_STATIC_NONLINEAR
                tc = om.IRobotSimpleCase(rcase)
                nl = om.IRobotNonlinearAnalysisParams(tc.GetAnalysisParams())
            else:
                nl_cmb = unverified("IRobotCaseAnalizeType.I_CAT_COMB_NONLINEAR", lambda: cat.I_CAT_COMB_NONLINEAR, _NL_HINT)
                rcase.AnalizeType = nl_cmb
                tc = om.IRobotCaseCombination(rcase)
                nl = om.IRobotNonlinearAnalysisParams(tc.GetAnalysisParams())
            nl.PDelta = (analysis == "p_delta") or bool(large_displacements)
            nl.Stiff = bool(large_displacements)
            nl.Algorithm = getattr(om.IRobotNonlinearAnalysisAlgorithmType, _NL_ALGOS[algorithm])
            nl.LoadIncrementNumber = int(load_steps)
            nl.MaximumIterationNumberForOneIncrement = int(max_iterations)
            nl.DisplacementsRelativeCodeTolerance = float(displacement_tolerance)
            nl.ResidualForcesRelativeCodeTolerance = float(force_tolerance)
            nl.MatrixUpdateAfterEachIteration = bool(matrix_update_each_iter)
            if ckind == "SIMPLE":
                om.IRobotSimpleCase(rcase).SetAnalysisParams(nl)
            else:
                om.IRobotCaseCombination(rcase).SetAnalysisParams(nl)
        return {"after": _read_nonlinear_params(om, cases_get(s, case))}

    def rollback() -> list[int]:
        rcase.AnalizeType = old_analize_val
        if "p_delta" in before_state:
            if ckind == "SIMPLE":
                tc = om.IRobotSimpleCase(rcase)
                nl = om.IRobotNonlinearAnalysisParams(tc.GetAnalysisParams())
            else:
                tc = om.IRobotCaseCombination(rcase)
                nl = om.IRobotNonlinearAnalysisParams(tc.GetAnalysisParams())
            nl.PDelta = before_state["p_delta"]
            nl.Stiff = before_state["large_displacements"]
            nl.LoadIncrementNumber = before_state["load_steps"]
            nl.MaximumIterationNumberForOneIncrement = before_state["max_iterations"]
            if ckind == "SIMPLE":
                om.IRobotSimpleCase(rcase).SetAnalysisParams(nl)
            else:
                om.IRobotCaseCombination(rcase).SetAnalysisParams(nl)
        return [case]

    return _execute(
        s, tool="robot_set_case_analysis", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback
    )


def cases_get(s: Session, case: int) -> Any:
    return s.structure.Cases.Get(case)


async def robot_set_case_analysis(
    case: Annotated[int, Field(ge=1, description="Número de caso simple o combinación.")],
    analysis: Annotated[Literal["linear", "p_delta", "nonlinear"], Field(description="Tipo de análisis estático.")],
    load_steps: Annotated[int, Field(ge=1, le=500, description="Número de incrementos de carga (LoadIncrementNumber).")] = 5,
    max_iterations: Annotated[int, Field(ge=5, le=1000, description="Iteraciones máximas por incremento.")] = 40,
    displacement_tolerance: Annotated[float, Field(gt=0, le=0.1, description="Tolerancia relativa de desplazamientos.")] = 1e-4,
    force_tolerance: Annotated[float, Field(gt=0, le=0.1, description="Tolerancia relativa de fuerzas residuales.")] = 1e-4,
    large_displacements: Annotated[bool, Field(description="true = activa actualización de rigidez geométrica para grandes desplazamientos.")] = False,
    algorithm: Annotated[
        Literal["incremental", "direct_iteration", "arc_length", "predictor_corrector"],
        Field(description="Método de resolución no lineal."),
    ] = "incremental",
    matrix_update_each_iter: Annotated[bool, Field(description="true = actualiza matriz de rigidez en cada iteración (Newton completo).")] = True,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Configura un caso simple o combinación en análisis lineal, P-Delta o no lineal con sus parámetros."""
    return await on_robot(
        lambda s: _work_set_case_analysis(
            s, case, analysis, load_steps, max_iterations, displacement_tolerance, force_tolerance,
            large_displacements, algorithm, matrix_update_each_iter, dry_run, discard_results,
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de configuración de análisis P-Delta/no lineal."""
    mcp.tool(name="robot_set_case_analysis", title="Configurar análisis lineal, P-Delta o no lineal", annotations=WRITE)(robot_set_case_analysis)
