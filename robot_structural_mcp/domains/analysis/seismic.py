"""Creación y lectura de casos sísmicos y espectrales según la norma activa (6.2)."""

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
from ..loads.models import NATURES, case_table

_SEISMIC_HINT = "Crea o edita el caso sísmico manualmente en Robot (Análisis > Tipos de análisis > Nuevo > Sísmico / Espectral)."
_DIR_VECTORS = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}

_CODE_SCHEMAS: dict[str, dict[str, Any]] = {
    "EC8": {
        "required": ("ground_type", "ag_g", "q"),
        "valid": ("ground_type", "ag_g", "q", "spectrum_type", "importance_factor", "damping_pct", "direction_type"),
        "ground_types": ("A", "B", "C", "D", "E"),
        "spectrum_types": (1, 2),
    },
    "RPA": {
        "required": ("zone", "group", "site", "behavior_factor"),
        "valid": ("zone", "group", "site", "behavior_factor", "quality_coef"),
        "zones": ("I", "IIa", "IIb", "III"),
        "groups": ("1A", "1B", "2", "3"),
        "sites": ("S1", "S2", "S3", "S4"),
    },
    "PS92": {
        "required": ("zone", "site", "structure_type", "ag_g", "behavior_factor"),
        "valid": ("zone", "site", "structure_type", "ag_g", "behavior_factor", "topography"),
    },
    "SPECTRAL": {
        "required": ("points",),
        "valid": ("points", "damping_pct", "scale_factor"),
    },
}


def _detect_seismic_family(active_code: str, analysis_mode: str) -> str:
    if analysis_mode == "equivalent_static":
        raise ToolError(
            "Los parámetros COM del método sísmico estático equivalente (IRobotSELFSeismic*) no están expuestos en "
            "docs/api_inventory.md. Usa analysis_mode='seismic_code' (espectral por norma) o defínelo manualmente en Robot."
        )
    if analysis_mode == "spectral":
        return "SPECTRAL"
    up = active_code.upper()
    if "EC8" in up or "1998" in up or "EUROCODE 8" in up:
        return "EC8"
    if "RPA" in up:
        return "RPA"
    if "PS 92" in up or "PS92" in up:
        return "PS92"
    raise ToolError(
        f"La norma sísmica activa ('{active_code}') no tiene parámetros automáticos COM mapeados en la documentación "
        "(interfaces verificadas: EC8, RPA 2003, PS 92). Cambia la norma con robot_set_preferences, usa "
        "analysis_mode='spectral' con puntos (T, Sa), o define el caso en Robot manualmente."
    )


def _validate_code_params(family: str, params: dict[str, Any]) -> dict[str, Any]:
    schema = _CODE_SCHEMAS[family]
    valid = schema["valid"]
    bad = sorted(k for k in params if k not in valid)
    if bad:
        raise ToolError(f"Claves no válidas para {family}: {bad}. Claves válidas para {family}: {list(valid)}.")
    missing = [k for k in schema["required"] if k not in params]
    if missing:
        raise ToolError(f"Faltan parámetros obligatorios para {family}: {missing}. Claves válidas: {list(valid)}.")
    clean = dict(params)
    if family == "EC8":
        gt = str(clean["ground_type"]).strip().upper()
        if gt not in schema["ground_types"]:
            raise ToolError(f"ground_type '{gt}' no válido en EC8. Válidos: {list(schema['ground_types'])}.")
        st = int(clean.get("spectrum_type", 1))
        if st not in schema["spectrum_types"]:
            raise ToolError(f"spectrum_type '{st}' no válido en EC8. Válidos: [1, 2].")
        if float(clean["ag_g"]) <= 0 or float(clean["q"]) < 1.0 or float(clean.get("importance_factor", 1.0)) <= 0:
            raise ToolError("En EC8 debe cumplirse ag_g > 0, q >= 1.0 e importance_factor > 0.")
        clean["ground_type"], clean["spectrum_type"] = gt, st
    elif family == "RPA":
        if str(clean["zone"]) not in schema["zones"] or str(clean["group"]) not in schema["groups"] or str(clean["site"]) not in schema["sites"]:
            raise ToolError(f"En RPA: zone en {schema['zones']}, group en {schema['groups']}, site en {schema['sites']}.")
        if float(clean["behavior_factor"]) <= 0 or float(clean.get("quality_coef", 1.0)) <= 0:
            raise ToolError("En RPA, behavior_factor (R) y quality_coef (Q) deben ser positivos.")
    elif family == "PS92":
        if float(clean["ag_g"]) <= 0 or float(clean["behavior_factor"]) <= 0 or float(clean.get("topography", 1.0)) <= 0:
            raise ToolError("En PS92, ag_g, behavior_factor y topography deben ser positivos.")
    elif family == "SPECTRAL":
        pts = clean["points"]
        if not isinstance(pts, list) or len(pts) < 2 or any(not isinstance(p, (list, tuple)) or len(p) != 2 or float(p[0]) < 0 for p in pts):
            raise ToolError("En SPECTRAL, 'points' debe ser una lista de al menos 2 pares [T_s, Sa_g] con T_s >= 0.")
    return clean


def _find_modal_case(s: Session, modal_case: int | None) -> int:
    table = case_table(s)
    if modal_case is not None:
        if modal_case not in table:
            raise ToolError(f"No existe el caso modal {modal_case}.")
        c = s.structure.Cases.Get(modal_case)
        if enum_name(c.AnalizeType) != "DYNAMIC_MODAL":
            raise ToolError(f"El caso {modal_case} ('{table[modal_case][0]}') es {enum_name(c.AnalizeType)}, no modal.")
        return modal_case
    modals = [n for n in table if enum_name(s.structure.Cases.Get(n).AnalizeType) == "DYNAMIC_MODAL"]
    if not modals:
        raise ToolError("No existe ningún caso modal en el modelo. Crea uno primero con robot_create_modal_case.")
    return modals[0]


def _set_point(om: Any, target: Any, vec: tuple[float, float, float]) -> None:
    if hasattr(target, "Direction") and target.Direction is not None:
        try:
            target.Direction.Set(*vec)
            return
        except Exception:
            pass
    pt = unverified("RobotGeoPoint3D", lambda: om.RobotGeoPoint3D(), _SEISMIC_HINT)  # API: unverified
    pt.Set(*vec)
    target.Direction = pt


def _apply_ec8(om: Any, rcase: Any, p: dict[str, Any], axis: str) -> None:
    sp = om.IRobotSeismicAnalysis_EC8_Params(rcase.GetAnalysisParams())
    gt_enum = unverified(
        "IRobotSeismicAnalysis_EC8_GroundType",
        lambda: getattr(om.IRobotSeismicAnalysis_EC8_GroundType, f"I_EC8_GT_{p['ground_type']}"),
        _SEISMIC_HINT,
    )  # API: unverified
    st_enum = unverified(
        "IRobotSeismicAnalysis_EC8_SpectrumType",
        lambda: getattr(om.IRobotSeismicAnalysis_EC8_SpectrumType, f"I_EC8_ST_TYPE_{p['spectrum_type']}"),
        _SEISMIC_HINT,
    )  # API: unverified
    sp.GroundType = gt_enum
    sp.SpectrumType = st_enum
    sp.Ag = float(p["ag_g"]) * float(p.get("importance_factor", 1.0)) * 9.81
    sp.BehaviorFactor = float(p["q"])
    dt_name = "I_SADT_VERTICAL" if axis == "Z" else "I_SADT_HORIZONTAL"
    if hasattr(om, "IRobotSeismicAnalysisDirectionType"):
        sp.DirectionType = unverified(
            f"IRobotSeismicAnalysisDirectionType.{dt_name}",
            lambda d=dt_name: getattr(om.IRobotSeismicAnalysisDirectionType, d),
            _SEISMIC_HINT,
        )  # API: unverified
    _set_point(om, sp, _DIR_VECTORS[axis])
    rcase.SetAnalysisParams(sp)


def _apply_rpa(om: Any, rcase: Any, p: dict[str, Any], axis: str) -> None:
    sp = om.IRobotSeismicAnalysis_RPA_2003_Params(rcase.GetAnalysisParams())
    sp.Zone = unverified("IRobotSeismicAnalysis_RPA_2003_ZoneType", lambda: getattr(om.IRobotSeismicAnalysis_RPA_2003_ZoneType, f"I_RPA2003_ZT_{p['zone']}"), _SEISMIC_HINT)  # API: unverified
    sp.Usage = unverified("IRobotSeismicAnalysis_RPA_2003_UsageType", lambda: getattr(om.IRobotSeismicAnalysis_RPA_2003_UsageType, f"I_RPA2003_UT_{p['group']}"), _SEISMIC_HINT)  # API: unverified
    sp.Site = unverified("IRobotSeismicAnalysis_RPA_2003_SiteType", lambda: getattr(om.IRobotSeismicAnalysis_RPA_2003_SiteType, f"I_RPA2003_ST_{p['site']}"), _SEISMIC_HINT)  # API: unverified
    sp.BehaviorFactor = float(p["behavior_factor"])
    sp.QualityCoef = float(p.get("quality_coef", 1.0))
    _set_point(om, sp, _DIR_VECTORS[axis])
    rcase.SetAnalysisParams(sp)


def _apply_ps92(om: Any, rcase: Any, p: dict[str, Any], axis: str) -> None:
    sp = om.IRobotSeismicAnalysis_PS_92_2008_Params(rcase.GetAnalysisParams())
    sp.ZoneType = unverified("IRobotSeismicAnalysis_PS_92_2008_ZoneType", lambda: getattr(om.IRobotSeismicAnalysis_PS_92_2008_ZoneType, f"I_PS92_2008_ZT_{p['zone']}"), _SEISMIC_HINT)  # API: unverified
    sp.Site = unverified("IRobotSeismicAnalysis_PS_92_2008_SiteType", lambda: getattr(om.IRobotSeismicAnalysis_PS_92_2008_SiteType, f"I_PS92_2008_ST_{p['site']}"), _SEISMIC_HINT)  # API: unverified
    sp.StructureType = unverified("IRobotSeismicAnalysis_PS_92_2008_StructureType", lambda: getattr(om.IRobotSeismicAnalysis_PS_92_2008_StructureType, str(p["structure_type"])), _SEISMIC_HINT)  # API: unverified
    sp.Ag = float(p["ag_g"]) * 9.81
    sp.BehaviorFactor = float(p["behavior_factor"])
    sp.Topography = float(p.get("topography", 1.0))
    _set_point(om, sp, _DIR_VECTORS[axis])
    rcase.SetAnalysisParams(sp)


def _apply_spectral(om: Any, rcase: Any, p: dict[str, Any], axis: str) -> None:
    sp = om.IRobotSpectralAnalysisParams(rcase.GetAnalysisParams())
    _set_point(om, sp, _DIR_VECTORS[axis])
    spec = sp.Spectrum
    pts_col = unverified("IRobotSpectralAnalysisSpectrum.Points", lambda: spec.Points, _SEISMIC_HINT)  # API: unverified
    for t_s, sa_g in p["points"]:
        unverified("IRobotSpectralAnalysisPointsCollection.Add", lambda t=float(t_s), a=float(sa_g): pts_col.Add(t, a), _SEISMIC_HINT)  # API: unverified
    rcase.SetAnalysisParams(sp)


def _set_combinations_and_ecc(
    om: Any, rcase: Any, modal_rcase: Any, mode_comb: str, dir_comb: str, ecc_pct: float | None
) -> dict[str, Any]:
    info: dict[str, Any] = {"mode_combination": mode_comb, "direction_combination": dir_comb}
    sp = rcase.GetAnalysisParams()
    ex = getattr(sp, "ExcitationDir", None)
    if ex is not None:
        unverified("IRobotDynamicAnalysisExcitationDirection.ModeCombination", lambda: setattr(ex, "ModeCombination", mode_comb), _SEISMIC_HINT)  # API: unverified
        if dir_comb in ("SRSS", "10_PCT"):
            unverified("IRobotDynamicAnalysisExcitationDirection.DirectionCombination", lambda: setattr(ex, "DirectionCombination", dir_comb), _SEISMIC_HINT)  # API: unverified
    if ecc_pct is not None and ecc_pct > 0:
        mp = om.IRobotModalAnalysisParams(modal_rcase.GetAnalysisParams())
        me = mp.MassEccentricities
        unverified("IRobotMassEccentricities.Set", lambda: me.Set(True, float(ecc_pct) / 100.0, float(ecc_pct) / 100.0), _SEISMIC_HINT)  # API: unverified
        modal_rcase.SetAnalysisParams(mp)
        info["accidental_eccentricity_pct"] = ecc_pct
    return info


def _read_created_seismic(s: Session, nums_axes: list[tuple[int, str, str]]) -> dict[str, Any]:
    res = s.structure.Results
    avail = bool(res.Available)
    items = []
    for cnum, axis, cname in nums_axes:
        c = s.structure.Cases.Get(cnum)
        entry: dict[str, Any] = {
            "case": cnum,
            "name": str(c.Name) or cname,
            "direction": axis,
            "analysis": enum_name(c.AnalizeType),
            "nature": enum_name(c.Nature),
        }
        if avail:
            tot = res.Nodes.Reactions.Sum(cnum)
            entry["base_shear_kn"] = {
                "fx_kn": num(abs(float(tot.FX)) / 1e3, 2),
                "fy_kn": num(abs(float(tot.FY)) / 1e3, 2),
                "fz_kn": num(abs(float(tot.FZ)) / 1e3, 2),
            }
        else:
            entry["base_shear_kn"] = None
        items.append(entry)
    return {"cases_after": items, "results_available": avail}


def _create_direction_combos(
    om: Any, cases_srv: Any, created_dir_cases: list[tuple[int, str, str]], direction_combination: str, created_all: list[int]
) -> list[dict[str, Any]]:
    if direction_combination != "NEWMARK_100_30" or len(created_dir_cases) < 2:
        return []
    take = _free_numbers(cases_srv, set(created_all))
    combos_out: list[dict[str, Any]] = []
    c_map = {ax: cid for cid, ax, _ in created_dir_cases if ax in ("X", "Y")}
    if "X" not in c_map or "Y" not in c_map:
        return []
    cx, cy = c_map["X"], c_map["Y"]
    pairs = [(cx, 1.0, cy, 0.3), (cx, 1.0, cy, -0.3), (cy, 1.0, cx, 0.3), (cy, 1.0, cx, -0.3)]
    cbt = getattr(om.IRobotCombinationType, "I_CBT_ACC", getattr(om.IRobotCombinationType, "I_CBT_ULS"))
    nat = getattr(om.IRobotCaseNature, NATURES["SEISMIC"])
    cat_comb = om.IRobotCaseAnalizeType.I_CAT_COMB
    for i, (c1, f1, c2, f2) in enumerate(pairs, 1):
        cnum = take()
        cname = f"Newmark_{i}"
        cmb = cases_srv.CreateCombination(cnum, cname, cbt, nat, cat_comb)
        cmb.CaseFactors.New(c1, f1)
        cmb.CaseFactors.New(c2, f2)
        created_all.append(cnum)
        combos_out.append({"case": cnum, "name": cname, "factors": [{"case": c1, "factor": f1}, {"case": c2, "factor": f2}]})
    return combos_out


def _work_create_seismic_cases(
    s: Session,
    modal_case: int | None,
    directions: list[Literal["X", "Y", "Z"]],
    code_params: dict[str, Any],
    analysis_mode: Literal["seismic_code", "spectral", "equivalent_static"],
    mode_combination: Literal["CQC", "SRSS", "10_PCT", "DOUBLE_SUM"],
    direction_combination: Literal["NONE", "SRSS", "NEWMARK_100_30", "10_PCT"],
    accidental_eccentricity_pct: float | None,
    number_start: int | None,
    prefix: str,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    cases_srv = s.structure.Cases
    m_num = _find_modal_case(s, modal_case)
    if not directions:
        raise ToolError("Indica al menos una dirección en 'directions' (X, Y o Z).")
    dirs = list(dict.fromkeys(directions))
    ct_seis = unverified("IRobotCodeType.I_CT_SEISMIC_LOADS", lambda: om.IRobotCodeType.I_CT_SEISMIC_LOADS, _SEISMIC_HINT)  # API: unverified
    active_code = str(unverified("IRobotProjectPreferences.GetActiveCode", lambda: s.project.Preferences.GetActiveCode(ct_seis), _SEISMIC_HINT) or "")  # API: unverified
    family = _detect_seismic_family(active_code, analysis_mode)
    clean_params = _validate_code_params(family, code_params)
    table = case_table(s)
    reserved: set[int] = set()
    take = _free_numbers(cases_srv, reserved)
    planned: list[tuple[int, str, str]] = []
    for idx, ax in enumerate(dirs):
        cnum = (number_start + idx) if number_start is not None else take()
        if cnum in table:
            raise ToolError(f"Ya existe el caso {cnum} ('{table[cnum][0]}').")
        planned.append((cnum, ax, f"{prefix}_{ax}"))
    plan = {
        "active_seismic_code": active_code,
        "code_family": family,
        "analysis_mode": analysis_mode,
        "modal_case": m_num,
        "cases_to_create": [{"number": n, "direction": ax, "name": nm} for n, ax, nm in planned],
        "code_params": clean_params,
        "mode_combination": mode_combination,
        "direction_combination": direction_combination,
        "accidental_eccentricity_pct": accidental_eccentricity_pct,
    }
    created_nums: list[int] = []

    def apply() -> dict[str, Any]:
        cat_name = "I_CAT_DYNAMIC_SPECTRAL" if family == "SPECTRAL" else "I_CAT_DYNAMIC_SEISMIC"
        an_cat = unverified(f"IRobotCaseAnalizeType.{cat_name}", lambda: getattr(om.IRobotCaseAnalizeType, cat_name), _SEISMIC_HINT)  # API: unverified
        seis_nat = getattr(om.IRobotCaseNature, NATURES["SEISMIC"])
        modal_rcase = cases_srv.Get(m_num)
        for cnum, ax, cname in planned:
            rc = cases_srv.CreateSimple(cnum, cname, seis_nat, an_cat)
            created_nums.append(cnum)
            if family == "EC8":
                _apply_ec8(om, rc, clean_params, ax)
            elif family == "RPA":
                _apply_rpa(om, rc, clean_params, ax)
            elif family == "PS92":
                _apply_ps92(om, rc, clean_params, ax)
            else:
                _apply_spectral(om, rc, clean_params, ax)
            _set_combinations_and_ecc(om, rc, modal_rcase, mode_combination, direction_combination, accidental_eccentricity_pct)
        dir_combos = _create_direction_combos(om, cases_srv, planned, direction_combination, created_nums)
        out = _read_created_seismic(s, planned)
        if dir_combos:
            out["direction_combinations"] = dir_combos
        return out

    return _execute(
        s,
        tool="robot_create_seismic_cases",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_CASE, created_nums),
    )


async def robot_create_seismic_cases(
    code_params: Annotated[dict[str, Any], Field(description="Diccionario con parámetros de la norma sísmica activa (EC8: ground_type, ag_g, q, spectrum_type…; RPA: zone, group, site, behavior_factor…; PS92: zone, site, structure_type, ag_g, behavior_factor; SPECTRAL: points).")],
    modal_case: Annotated[int | None, Field(ge=1, description="Número del caso modal base. Omitir = primer caso modal del proyecto.")] = None,
    directions: Annotated[list[Literal["X", "Y", "Z"]], Field(description="Direcciones sísmicas a crear (ej. ['X', 'Y']).")] = ["X", "Y"],  # noqa: B006
    analysis_mode: Annotated[Literal["seismic_code", "spectral", "equivalent_static"], Field(description="seismic_code = norma activa en Robot; spectral = espectro definido por puntos.")] = "seismic_code",
    mode_combination: Annotated[Literal["CQC", "SRSS", "10_PCT", "DOUBLE_SUM"], Field(description="Combinación modal (CQC o SRSS).")] = "CQC",
    direction_combination: Annotated[Literal["NONE", "SRSS", "NEWMARK_100_30", "10_PCT"], Field(description="Combinación direccional entre sismos X e Y.")] = "NONE",
    accidental_eccentricity_pct: Annotated[float | None, Field(ge=0, le=20, description="Excentricidad accidental en % de la dimensión de planta (ej. 5.0).")] = None,
    number_start: Annotated[int | None, Field(ge=1, description="Número inicial de caso. Omitir = libre.")] = None,
    prefix: Annotated[str, Field(min_length=1, max_length=30, description="Prefijo para el nombre de los casos creados.")] = "Sismo",
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Crea casos sísmicos (según la norma sísmica activa en Robot) o espectrales desde un caso modal.

    Valida todas las claves de code_params frente a la norma activa (y lista las válidas en caso de error),
    configura CQC/SRSS, excentricidad accidental y combinaciones Newmark opcionales, y lee de vuelta
    los casos creados y su cortante basal si hay resultados.
    """
    return await on_robot(
        lambda s: _work_create_seismic_cases(
            s, modal_case, directions, code_params, analysis_mode, mode_combination, direction_combination,
            accidental_eccentricity_pct, number_start, prefix, dry_run, discard_results,
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de creación de casos sísmicos."""
    mcp.tool(name="robot_create_seismic_cases", title="Crear casos sísmicos o espectrales", annotations=WRITE)(robot_create_seismic_cases)
