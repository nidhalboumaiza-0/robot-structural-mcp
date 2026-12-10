"""Creación y configuración de casos de análisis modal (6.1)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute, _free_numbers
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session
from ..loads.masses import MassConversionItem, _mass_case_records, read_mass_case_summary
from ..loads.models import NATURES, case_table

_MODAL_HINT = "Configura el análisis modal manualmente en Robot (Análisis > Tipos de análisis > Modal)."

_MODAL_METHODS = {
    "block_subspace": "I_MAA_BLOCK_SUBSPACE_ITERATION",
    "subspace": "I_MAA_SUBSPACE_ITERATION",
    "lanczos": "I_MAA_LANCZOS",
    "base_reduction": "I_MAA_BASE_REDUCTION",
    "pcg_ritz": "I_MAA_PCG_RITZ",
    "pcg": "I_MAA_PCG",
}

_MASS_MATRICES = {
    "consistent": "I_MAMMT_CONSISTENT",
    "lumped_with_rotations": "I_MAMMT_LUMPED_WITH_ROTATIONS",
    "lumped": "I_MAMMT_LUMPED",
}

_ACT_AXIS = {"X": 0.0, "Y": 1.0, "Z": 2.0}


def _read_modal_params(om: Any, rcase: Any) -> dict[str, Any]:
    sc = om.IRobotSimpleCase(rcase)
    params = om.IRobotModalAnalysisParams(sc.GetAnalysisParams())
    mm_raw = enum_name(unverified("IRobotModalAnalysisParams.MassMatrix", lambda: params.MassMatrix, _MODAL_HINT))
    return {
        "modes": int(params.ModesCount),
        "mass_participation_pct": num(float(params.MassParticipation), 2),
        "method": enum_name(params.Method),
        "mass_matrix": mm_raw,
        "disregard_density": bool(params.DisregardDensity),
        "sturm_verification": bool(params.SturmVerification),
        "tolerance": float(params.Tolerance),
        "iterations": int(params.IterationsCount),
        "damping": num(float(params.Damping), 4),
    }


def _work_create_modal_case(
    s: Session,
    name: str,
    number: int | None,
    modes: int,
    target_mass_participation_pct: float | None,
    method: Literal["lanczos", "subspace", "block_subspace", "base_reduction", "pcg_ritz", "pcg"],
    mass_matrix: Literal["lumped", "lumped_with_rotations", "consistent"],
    disregard_density: bool,
    sturm_verification: bool,
    tolerance: float,
    iterations: int,
    damping_ratio: float | None,
    mass_conversions: list[MassConversionItem] | None,
    mass_directions: list[Literal["X", "Y", "Z"]],
    allow_density_only: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    cases_srv = s.structure.Cases
    table = case_table(s)
    editing = False
    if number is not None and number in table:
        existing = cases_srv.Get(number)
        if table[number][1] != "SIMPLE" or enum_name(existing.AnalizeType) != "DYNAMIC_MODAL":
            raise ToolError(f"El caso {number} ('{table[number][0]}') ya existe y no es modal ({enum_name(existing.AnalizeType)}).")
        editing = True
        chosen = number
    else:
        chosen = number or _free_numbers(cases_srv, set())()
    if mass_conversions:
        for item in mass_conversions:
            if item.case not in table or table[item.case][1] != "SIMPLE":
                raise ToolError(f"El caso origen {item.case} de mass_conversions no existe o es una combinación.")
    mass_summary = read_mass_case_summary(s)
    has_converted = bool(mass_summary["conversions"] or mass_summary["direct_masses"])
    if not mass_conversions and not has_converted:
        if not mass_summary["available"]:
            raise ToolError("No se puede acceder al caso de masas (-1) para verificar masas modales.")
        if disregard_density or not allow_density_only:
            raise ToolError(
                "No hay masas ni conversiones carga->masa en el modelo (-1). "
                "Ejecuta robot_convert_loads_to_masses / robot_add_masses o pásalas en mass_conversions "
                "(o allow_density_only=true si solo usas peso propio)."
            )

    active_dirs = sorted(set(mass_directions))
    plan: dict[str, Any] = {
        "action": "edit" if editing else "create",
        "case": {"number": chosen, "name": name},
        "modes": modes,
        "target_mass_participation_pct": target_mass_participation_pct,
        "method": method,
        "mass_matrix": mass_matrix,
        "disregard_density": disregard_density,
        "sturm_verification": sturm_verification,
        "tolerance": tolerance,
        "iterations": iterations,
        "mass_conversions": [m.model_dump() for m in mass_conversions] if mass_conversions else None,
        "existing_mass_case": mass_summary,
    }
    created_cases: list[int] = []
    old_snap: dict[str, Any] | None = None
    if editing:
        old_rc = cases_srv.Get(chosen)
        old_snap = {"name": str(old_rc.Name), "params": _read_modal_params(om, old_rc)}
    mass_before = int(_mass_case_records(s, -1).Count) if mass_conversions else 0

    def _apply_params(rcase: Any) -> None:
        sc = om.IRobotSimpleCase(rcase)
        params = om.IRobotModalAnalysisParams(sc.GetAnalysisParams())
        params.ModesCount = int(modes)
        if target_mass_participation_pct is not None:
            params.MassParticipation = float(target_mass_participation_pct)
        params.Method = getattr(om.IRobotModalAnalysisAlgorithm, _MODAL_METHODS[method])
        mm_attr = _MASS_MATRICES[mass_matrix]
        mm_val = unverified(f"IRobotModalAnalysisMassMatrixType.{mm_attr}", lambda: getattr(om.IRobotModalAnalysisMassMatrixType, mm_attr), _MODAL_HINT)
        unverified("IRobotModalAnalysisParams.MassMatrix", lambda: setattr(params, "MassMatrix", mm_val), _MODAL_HINT)
        try:
            mode_enum = unverified("IRobotModalAnalysisMode.I_MAM_MODAL", lambda: om.IRobotModalAnalysisMode.I_MAM_MODAL, _MODAL_HINT)
            params.Mode = mode_enum
        except ToolError:
            pass
        params.DisregardDensity = bool(disregard_density)
        params.SturmVerification = bool(sturm_verification)
        params.Tolerance = float(tolerance)
        params.IterationsCount = int(iterations)
        if damping_ratio is not None:
            params.IncludeDampingInCalculations = True
            params.Damping = float(damping_ratio)
        sc.SetAnalysisParams(params)

    def apply() -> dict[str, Any]:
        if editing:
            rcase = cases_srv.Get(chosen)
        else:
            rcase = cases_srv.CreateSimple(
                chosen, name, getattr(om.IRobotCaseNature, NATURES["ACCIDENTAL"]), om.IRobotCaseAnalizeType.I_CAT_DYNAMIC_MODAL
            )
            created_cases.append(chosen)
        _apply_params(rcase)
        if mass_conversions:
            rec_mngr = _mass_case_records(s, -1)
            marv = om.IRobotMassActivationRecordValues
            kinds = om.IRobotLoadRecordType
            for it in mass_conversions:
                rec = rec_mngr.Get(rec_mngr.New(kinds.I_LRT_MASS_ACTIVATION))
                rec.SetValue(int(marv.I_MARV_INPUT_DIR_X), 1.0 if "X" in active_dirs else 0.0)
                rec.SetValue(int(marv.I_MARV_INPUT_DIR_Y), 1.0 if "Y" in active_dirs else 0.0)
                rec.SetValue(int(marv.I_MARV_INPUT_DIR_Z), 1.0 if "Z" in active_dirs else 0.0)
                rec.SetValue(int(marv.I_MARV_FACTOR), float(it.factor))
                rec.SetValue(int(marv.I_MARV_CASE_NUM), float(it.case))
                rec.SetValue(int(marv.I_MARV_ACTIVATION_DIR), _ACT_AXIS[it.load_direction[1]])
                rec.SetValue(int(marv.I_MARV_SIGN), 1.0 if it.load_direction[0] == "+" else -1.0)
        return {"modal_after": _read_modal_params(om, cases_srv.Get(chosen)), "mass_case": read_mass_case_summary(s)}

    def rollback() -> list[Any]:
        out: list[Any] = []
        if mass_conversions:
            rec_mngr = _mass_case_records(s, -1)
            for idx in range(int(rec_mngr.Count), mass_before, -1):
                rec_mngr.Delete(idx)
                out.append(f"mass:{idx}")
        if created_cases:
            out.extend(_delete_created(s, om.IRobotObjectType.I_OT_CASE, created_cases))
        elif editing and old_snap is not None:
            rc = om.IRobotSimpleCase(cases_srv.Get(chosen))
            p = om.IRobotModalAnalysisParams(rc.GetAnalysisParams())
            p.ModesCount = old_snap["params"]["modes"]
            p.Tolerance = old_snap["params"]["tolerance"]
            p.IterationsCount = old_snap["params"]["iterations"]
            rc.SetAnalysisParams(p)
            out.append(chosen)
        return out

    return _execute(
        s, tool="robot_create_modal_case", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply, rollback=rollback
    )


async def robot_create_modal_case(
    name: Annotated[str, Field(min_length=1, max_length=60, description="Nombre del caso modal.")] = "Modal",
    number: Annotated[int | None, Field(ge=1, description="Número de caso; si ya existe como modal, lo actualiza.")] = None,
    modes: Annotated[int, Field(ge=1, le=200, description="Número máximo de modos a calcular.")] = 12,
    target_mass_participation_pct: Annotated[
        float | None, Field(gt=0, le=100, description="Participación de masa objetivo en % (ej. 90.0 para NEC/EC8).")
    ] = None,
    method: Annotated[
        Literal["lanczos", "subspace", "block_subspace", "base_reduction", "pcg_ritz", "pcg"],
        Field(description="Algoritmo de autovalores (lanczos recomendado para modelos grandes)."),
    ] = "lanczos",
    mass_matrix: Annotated[
        Literal["lumped", "lumped_with_rotations", "consistent"],
        Field(description="Matriz de masas: concentrada sin/con rotaciones o consistente."),
    ] = "lumped",
    disregard_density: Annotated[bool, Field(description="true = ignorar densidad del material (solo usar masas convertidas/añadidas).")] = False,
    sturm_verification: Annotated[bool, Field(description="true = verificar secuencia de Sturm (detecta modos perdidos).")] = True,
    tolerance: Annotated[float, Field(gt=0, le=0.1, description="Tolerancia de convergencia de autovalores.")] = 1e-5,
    iterations: Annotated[int, Field(ge=5, le=1000, description="Número máximo de iteraciones del algoritmo.")] = 40,
    damping_ratio: Annotated[float | None, Field(ge=0, le=1.0, description="Amortiguamiento modal opcional (ej. 0.05).")] = None,
    mass_conversions: Annotated[list[MassConversionItem] | None, Field(description="Conversiones carga->masa opcionales a añadir al caso -1.")] = None,
    mass_directions: Annotated[list[Literal["X", "Y", "Z"]], Field(min_length=1, max_length=3, description="Direcciones activas de masa si se pasan mass_conversions.")] = ["X", "Y", "Z"],  # noqa: B006
    allow_density_only: Annotated[bool, Field(description="true = permitir crear caso modal sin conversiones si solo se usa densidad propia.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea o edita un caso de análisis modal (modos, participación %, método, matriz de masas y masas activas)."""
    return await on_robot(
        lambda s: _work_create_modal_case(
            s, name, number, modes, target_mass_participation_pct, method, mass_matrix, disregard_density,
            sturm_verification, tolerance, iterations, damping_ratio, mass_conversions, mass_directions,
            allow_density_only, dry_run, discard_results,
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de creación/edición de caso modal."""
    mcp.tool(name="robot_create_modal_case", title="Crear o editar caso modal", annotations=WRITE)(robot_create_modal_case)
