"""Análisis de pandeo global (Euler): creación de casos de pandeo y lectura de factores críticos (6.3)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import as_iface, unverified
from ...core.connection import on_robot
from ...core.formatting import enum_name, num
from ...core.guard import _delete_created, _execute, _free_numbers
from ...core.labels import generated_records
from ...core.schema import READ_ONLY, WRITE, DiscardResults, DryRun, Selection
from ...core.session import Session
from ..loads.edit_loads import _clone_record_to
from ..loads.models import NATURES, case_table
from ..results.common import _results

_BUCKLING_HINT = "Crea o consulta el caso de pandeo manualmente en Robot (Análisis > Tipos de análisis > Pandeo)."
_BUCKLING_METHODS = {"subspace": "I_BAM_SUBSPACE_ITERATION", "block_subspace": "I_BAM_BLOCK_SUBSPACE_ITERATION"}


def _read_buckling_params(om: Any, rcase: Any) -> dict[str, Any]:
    bp = om.IRobotBucklingAnalysisParams(rcase.GetAnalysisParams())
    return {
        "modes": int(bp.ModesCount),
        "method": enum_name(bp.Method),
        "iterations": int(bp.IterationsCount),
        "tolerance": float(bp.Tolerance),
        "sturm_verification": bool(bp.SturmVerification),
    }


def _work_create_buckling_case(
    s: Session,
    source_case: int,
    name: str | None,
    number: int | None,
    modes: int,
    method: Literal["subspace", "block_subspace"],
    iterations: int,
    tolerance: float,
    sturm_verification: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    cases_srv = s.structure.Cases
    table = case_table(s)
    if source_case not in table:
        raise ToolError(f"No existe el caso origen {source_case}.")
    src_name, src_kind = table[source_case]
    if src_kind != "SIMPLE":
        raise ToolError(f"El caso {source_case} ('{src_name}') es {src_kind}; solo se crean casos de pandeo desde un caso SIMPLE.")
    src_case = as_iface(cases_srv.Get(source_case), "IRobotCase", om)
    src_recs = as_iface(src_case, "IRobotSimpleCase", om).Records
    gen = generated_records(om, src_recs)
    user_recs = [as_iface(src_recs.Get(i), "IRobotLoadRecord", om) for i in range(1, int(src_recs.Count) + 1) if i not in gen]
    if not user_recs:
        raise ToolError(f"El caso origen {source_case} ('{src_name}') no tiene cargas para estudiar pandeo.")
    if number is not None and number in table:
        raise ToolError(f"Ya existe el caso {number} ('{table[number][0]}'). Usa otro número u omítelo.")
    chosen = number or _free_numbers(cases_srv, set())()
    chosen_name = name or f"Pandeo_{src_name}"
    plan = {
        "source_case": {"number": source_case, "name": src_name, "copied_records": len(user_recs)},
        "buckling_case": {"number": chosen, "name": chosen_name},
        "modes": modes,
        "method": method,
        "iterations": iterations,
        "tolerance": tolerance,
        "sturm_verification": sturm_verification,
    }
    created: list[int] = []

    def apply() -> dict[str, Any]:
        bc = cases_srv.CreateSimple(
            chosen, chosen_name, getattr(om.IRobotCaseNature, NATURES["PERMANENT"]), om.IRobotCaseAnalizeType.I_CAT_STATIC_BUCKLING
        )
        created.append(chosen)
        bp = om.IRobotBucklingAnalysisParams(bc.GetAnalysisParams())
        bp.ModesCount = int(modes)
        bp.Method = getattr(om.IRobotBucklingAnalysisMethod, _BUCKLING_METHODS[method])
        bp.IterationsCount = int(iterations)
        bp.Tolerance = float(tolerance)
        bp.SturmVerification = bool(sturm_verification)
        bc.SetAnalysisParams(bp)
        dst_recs = om.IRobotSimpleCase(bc).Records
        for rec in user_recs:
            _clone_record_to(s, rec, dst_recs, 1.0, None)
        return {"buckling_after": _read_buckling_params(om, cases_srv.Get(chosen)), "copied_records": int(dst_recs.Count)}

    return _execute(
        s,
        tool="robot_create_buckling_case",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_CASE, created),
    )


async def robot_create_buckling_case(
    source_case: Annotated[int, Field(ge=1, description="Caso simple origen cuyas cargas se usan para el análisis de pandeo.")],
    name: Annotated[str | None, Field(min_length=1, max_length=60, description="Nombre del caso de pandeo.")] = None,
    number: Annotated[int | None, Field(ge=1, description="Número de caso. Omitir = siguiente libre.")] = None,
    modes: Annotated[int, Field(ge=1, le=50, description="Número de modos de pandeo a calcular.")] = 4,
    method: Annotated[Literal["subspace", "block_subspace"], Field(description="Método iterativo de autovalores.")] = "subspace",
    iterations: Annotated[int, Field(ge=5, le=1000, description="Iteraciones máximas.")] = 40,
    tolerance: Annotated[float, Field(gt=0, le=0.1, description="Tolerancia de convergencia.")] = 1e-5,
    sturm_verification: Annotated[bool, Field(description="true = verificación de Sturm.")] = True,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea un caso de análisis de pandeo elástico (Euler global) copiando las cargas del caso simple indicado."""
    return await on_robot(
        lambda s: _work_create_buckling_case(s, source_case, name, number, modes, method, iterations, tolerance, sturm_verification, dry_run, discard_results)
    )


def _first_buckling_case(s: Session) -> int | None:
    col = s.structure.Cases.GetAll()
    for i in range(1, int(col.Count) + 1):
        c = as_iface(col.Get(i), "IRobotCase", s.om)
        if enum_name(c.Type) == "SIMPLE" and enum_name(c.AnalizeType) == "STATIC_BUCKLING":
            return int(c.Number)
    return None


def _read_crit_factor(res: Any, case_num: int, mode: int) -> float | None:
    try:
        buck_srv = res.Bars.Buckling
        fn = getattr(buck_srv, "CriticalCoef", None)
        if fn is not None:
            return float(fn(case_num, mode))
    except Exception:
        pass
    try:
        ev = res.Advanced.Eigenvalues.Value(case_num, mode)
        for attr in ("CriticalCoef", "EigenValue", "Coefficient", "Value"):
            val = getattr(ev, attr, None)
            if val is not None:
                return float(val)
    except Exception:
        pass
    return None


def _work_buckling_results(s: Session, case: int | None, selection: Selection, max_modes: int) -> dict[str, Any]:
    om = s.om
    res, status = _results(s)
    srv = s.structure.Cases
    chosen = case if case is not None else _first_buckling_case(s)
    if chosen is None:
        raise ToolError("El modelo no tiene ningún caso de análisis de pandeo.")
    if not srv.Exist(chosen):
        raise ToolError(f"No existe el caso {chosen}.")
    rc = as_iface(srv.Get(chosen), "IRobotCase", om)
    if enum_name(rc.AnalizeType) != "STATIC_BUCKLING":
        raise ToolError(f"El caso {chosen} ('{rc.Name}') es de tipo {enum_name(rc.AnalizeType)}, no STATIC_BUCKLING.")
    count = int(as_iface(rc, "IRobotSimpleCase", om).ModesCount)
    if count <= 0:
        raise ToolError(f"El caso de pandeo {chosen} no tiene modos calculados.")
    modes: list[dict[str, Any]] = []
    for mode in range(1, min(count, max_modes) + 1):
        cf = unverified("IRobotBarBucklingServer.CriticalCoef", lambda c=chosen, m=mode: _read_crit_factor(res, c, m), _BUCKLING_HINT)
        modes.append({"mode": mode, "critical_factor": num(cf, 4) if cf is not None else None})
    bar_lengths: list[dict[str, Any]] = []
    try:
        bcol = s.structure.Bars.GetMany(s.select(om.IRobotObjectType.I_OT_BAR, selection))
        buck_srv = res.Bars.Buckling
        for i in range(1, min(int(bcol.Count), 50) + 1):
            b = om.IRobotBar(bcol.Get(i))
            bnum = int(b.Number)
            fn_ev = getattr(buck_srv, "EigenValue", None) or getattr(buck_srv, "Value", None)
            if fn_ev is None:
                break
            bdata = fn_ev(bnum, chosen, 1)
            bar_lengths.append(
                {
                    "bar": bnum,
                    "length_m": num(float(b.Length), 4),
                    "buck_length_y_m": num(float(bdata.BuckLengthY), 4) if getattr(bdata, "BuckLengthY", None) is not None else None,
                    "buck_length_z_m": num(float(bdata.BuckLengthZ), 4) if getattr(bdata, "BuckLengthZ", None) is not None else None,
                    "slenderness_y": num(float(bdata.SlendY), 2) if getattr(bdata, "SlendY", None) is not None else None,
                    "slenderness_z": num(float(bdata.SlendZ), 2) if getattr(bdata, "SlendZ", None) is not None else None,
                }
            )
    except Exception:
        pass
    return {"results_status": status, "case": chosen, "name": str(rc.Name), "modes_count": count, "modes": modes, "bars_mode_1": bar_lengths}


async def robot_get_buckling_results(
    case: Annotated[int | None, Field(ge=1, description="Número del caso de pandeo. Omitir = primer caso STATIC_BUCKLING.")] = None,
    selection: Selection = None,
    max_modes: Annotated[int, Field(ge=1, le=50, description="Máximo de modos a listar.")] = 10,
) -> dict[str, Any]:
    """Lee los factores críticos de pandeo por modo (λ_cr) y longitudes de pandeo por barra si están disponibles."""
    return await on_robot(lambda s: _work_buckling_results(s, case, selection, max_modes))


def register_read(mcp: MCPServer) -> None:
    """Registra la lectura de resultados de pandeo."""
    mcp.tool(name="robot_get_buckling_results", title="Resultados de pandeo crítico", annotations=READ_ONLY)(robot_get_buckling_results)


def register_write(mcp: MCPServer) -> None:
    """Registra la creación de casos de pandeo."""
    mcp.tool(name="robot_create_buckling_case", title="Crear caso de pandeo", annotations=WRITE)(robot_create_buckling_case)
