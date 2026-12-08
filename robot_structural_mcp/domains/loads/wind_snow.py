"""Generación/aplicación de cargas climáticas de viento y nieve EN 1991 (y sonda SnowWindEngine) (5.6)."""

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
from ...engineering.climatic import duopitch_roof_cpe, en1991_snow_load, en1991_wind_qp, wall_cpe_zones
from .models import NATURES, PanelUniformLoad, case_table
from .panel_loads import prepare_surface_uniform

_CLIMATIC_HINT = "El generador automático 3D de viento/nieve según EN 1991 no está expuesto en COM para edificios 3D; usa python_en1991."


def _try_robot_snow_wind_2d(s: Session, is_wind: bool, is_snow: bool, envelope: str, bay_spacing: float, total_depth: float) -> list[int]:
    """Solo modelos 2D: intenta IRobotCaseServer.SnowWindEngine (no disponible en modelos 3D)."""
    proj_type = enum_name(s.structure.Type)
    if "2D" not in proj_type:
        raise ToolError(
            f"SnowWindEngine solo genera cargas climáticas en pórticos 2D (modelo actual: {proj_type}). Usa method='python_en1991'."
        )
    engine = unverified("IRobotCaseServer.SnowWindEngine", lambda: s.structure.Cases.SnowWindEngine, _CLIMATIC_HINT)  # API: unverified
    params = unverified("IRobotSnowWindEngine.Params", lambda: engine.Params, _CLIMATIC_HINT)  # API: unverified
    unverified("IRobotSnowWindParams.Envelope", lambda: setattr(params, "Envelope", envelope), _CLIMATIC_HINT)  # API: unverified
    unverified("IRobotSnowWindParams.BaySpacing", lambda: setattr(params, "BaySpacing", float(bay_spacing)), _CLIMATIC_HINT)  # API: unverified
    unverified("IRobotSnowWindParams.TotalDepth", lambda: setattr(params, "TotalDepth", float(total_depth)), _CLIMATIC_HINT)  # API: unverified
    unverified("IRobotSnowWindParams.IsWind", lambda: setattr(params, "IsWind", bool(is_wind)), _CLIMATIC_HINT)  # API: unverified
    unverified("IRobotSnowWindParams.IsSnow", lambda: setattr(params, "IsSnow", bool(is_snow)), _CLIMATIC_HINT)  # API: unverified
    gen = unverified("IRobotSnowWindEngine.Generate", lambda: engine.Generate(), _CLIMATIC_HINT)  # API: unverified
    return [int(gen.Get(i)) for i in range(1, int(gen.Count) + 1)]


def _work_apply_wind_snow(
    s: Session,
    v_b0_m_s: float | None,
    terrain: Literal["0", "I", "II", "III", "IV"],
    building_height_m: float,
    building_depth_m: float,
    roof_pitch_deg: float,
    wind_theta_deg: Literal[0, 90],
    wind_zones: dict[str, str] | None,
    s_k_kn_m2: float | None,
    snow_roof_panels: str | None,
    c_e: float,
    c_t: float,
    c_dir: float,
    c_season: float,
    wind_case_name: str,
    snow_case_name: str,
    method: Literal["python_en1991", "robot_generator"],
    envelope_2d: str | None,
    bay_spacing_m: float,
    total_depth_m: float,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    om = s.om
    if method == "robot_generator":
        plan = {"method": "robot_generator", "envelope": envelope_2d or "", "bay_spacing_m": bay_spacing_m, "total_depth_m": total_depth_m}

        def apply_gen() -> dict[str, Any]:
            created = _try_robot_snow_wind_2d(
                s, v_b0_m_s is not None, s_k_kn_m2 is not None, envelope_2d or "", bay_spacing_m, total_depth_m
            )
            return {"method": "robot_generator", "created_cases": created}

        return _execute(s, tool="robot_apply_wind_snow", dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply_gen)

    if not wind_zones and not snow_roof_panels:
        raise ToolError("Indica 'wind_zones' y/o 'snow_roof_panels' para aplicar presiones EN 1991.")
    if wind_zones and v_b0_m_s is None:
        raise ToolError("Indica v_b0_m_s (velocidad básica del viento en m/s) para calcular presiones de viento.")
    if snow_roof_panels and s_k_kn_m2 is None:
        raise ToolError("Indica s_k_kn_m2 (nieve característica en el suelo en kN/m²) para aplicar nieve.")

    wind_info: dict[str, Any] | None = None
    zone_loads: list[tuple[str, str, float, PanelUniformLoad]] = []
    if wind_zones and v_b0_m_s is not None:
        qp_data = en1991_wind_qp(v_b0_m_s, terrain, building_height_m, c_dir=c_dir, c_season=c_season)
        qp = qp_data["q_p_kn_m2"]
        cpes = {**wall_cpe_zones(building_height_m, building_depth_m), **duopitch_roof_cpe(roof_pitch_deg, wind_theta_deg)}
        for zone_raw, panels_sel in wind_zones.items():
            zone = zone_raw.strip()
            if zone not in cpes:
                raise ToolError(f"Zona EN 1991 desconocida '{zone}'. Disponibles: {sorted(cpes)}.")
            p_kn_m2 = num(qp * cpes[zone], 4)
            # Presión positiva empuja hacia el interior (-local Z sobre paneles); succión tira hacia fuera (+local Z).
            pz_local = -p_kn_m2
            zone_loads.append((zone, panels_sel, cpes[zone], PanelUniformLoad(type="panel_uniform", panels=panels_sel, pz_kn_m2=pz_local, local=True)))
        wind_info = {**qp_data, "zone_cpe": {z: cpes[z] for z in wind_zones}}

    snow_info: dict[str, Any] | None = None
    snow_load_obj: PanelUniformLoad | None = None
    if snow_roof_panels and s_k_kn_m2 is not None:
        snow_info = en1991_snow_load(s_k_kn_m2, roof_pitch_deg, c_e=c_e, c_t=c_t)
        snow_load_obj = PanelUniformLoad(type="panel_uniform", panels=snow_roof_panels, pz_kn_m2=-snow_info["s_kn_m2"], local=False)

    table = case_table(s)
    used_names = {name.strip().lower() for name, _ in table.values()}
    take_num = _free_numbers(s.structure.Cases, set())
    wind_case_num = take_num() if wind_zones else None
    snow_case_num = take_num() if snow_roof_panels else None
    if wind_case_num is not None and wind_case_name.strip().lower() in used_names:
        raise ToolError(f"Ya existe un caso llamado '{wind_case_name}'. Cambia wind_case_name.")
    if snow_case_num is not None and snow_case_name.strip().lower() in used_names:
        raise ToolError(f"Ya existe un caso llamado '{snow_case_name}'. Cambia snow_case_name.")

    # Pre-validación de paneles / claddings antes de crear casos
    dummy_case = next((n for n, (_, t) in table.items() if t == "SIMPLE"), None)
    if dummy_case is not None:
        dummy_recs = om.IRobotSimpleCase(s.structure.Cases.Get(dummy_case)).Records
        for _, _, _, load_model in zone_loads:
            prepare_surface_uniform(s, dummy_recs, load_model)
        if snow_load_obj is not None:
            prepare_surface_uniform(s, dummy_recs, snow_load_obj)

    plan = {
        "method": "python_en1991",
        "wind": {
            "case": {"number": wind_case_num, "name": wind_case_name, "nature": "WIND"},
            **wind_info,
            "zones": [{"zone": z, "panels": p, "cpe": cpe, "pressure_kn_m2": num(-ld.pz_kn_m2, 4)} for z, p, cpe, ld in zone_loads],
        }
        if wind_info
        else None,
        "snow": {
            "case": {"number": snow_case_num, "name": snow_case_name, "nature": "SNOW"},
            **snow_info,
            "panels": snow_roof_panels,
        }
        if snow_info
        else None,
    }
    created_cases: list[int] = []

    def apply() -> dict[str, Any]:
        cases_srv = s.structure.Cases
        created_summary: list[dict[str, Any]] = []
        if wind_case_num is not None:
            wc = cases_srv.CreateSimple(wind_case_num, wind_case_name, getattr(om.IRobotCaseNature, NATURES["WIND"]), om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR)
            created_cases.append(wind_case_num)
            recs = om.IRobotSimpleCase(wc).Records
            n_recs = 0
            for _, _, _, ld in zone_loads:
                _, wr = prepare_surface_uniform(s, recs, ld)
                n_recs += wr()
            created_summary.append({"case": wind_case_num, "name": wind_case_name, "nature": "WIND", "records": n_recs})
        if snow_case_num is not None and snow_load_obj is not None:
            sc = cases_srv.CreateSimple(snow_case_num, snow_case_name, getattr(om.IRobotCaseNature, NATURES["SNOW"]), om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR)
            created_cases.append(snow_case_num)
            recs = om.IRobotSimpleCase(sc).Records
            _, wr = prepare_surface_uniform(s, recs, snow_load_obj)
            created_summary.append({"case": snow_case_num, "name": snow_case_name, "nature": "SNOW", "records": wr()})
        return {"method": "python_en1991", "created_cases": created_summary}

    return _execute(
        s,
        tool="robot_apply_wind_snow",
        dry_run=dry_run,
        discard_results=discard_results,
        plan=plan,
        apply=apply,
        rollback=lambda: _delete_created(s, om.IRobotObjectType.I_OT_CASE, created_cases),
    )


async def robot_apply_wind_snow(
    v_b0_m_s: Annotated[float | None, Field(gt=0, description="Velocidad básica fundamental del viento v_b0 en m/s (EN 1991-1-4).")] = None,
    terrain: Annotated[Literal["0", "I", "II", "III", "IV"], Field(description="Categoría de terreno EN 1991-1-4 Tabla 4.1.")] = "II",
    building_height_m: Annotated[float, Field(gt=0, description="Altura total h del edificio en m (cota de referencia z).")] = 10.0,
    building_depth_m: Annotated[float, Field(gt=0, description="Fondo d del edificio paralelo al viento en m (para h/d en muros).")] = 10.0,
    roof_pitch_deg: Annotated[float, Field(ge=-45, le=75, description="Pendiente de cubierta a dos aguas α en grados.")] = 15.0,
    wind_theta_deg: Annotated[Literal[0, 90], Field(description="Dirección de viento sobre cubierta a dos aguas: 0° o 90°.")] = 0,
    wind_zones: Annotated[dict[str, str] | None, Field(description="Mapa {zona_EC1: selección paneles/claddings}, p. ej. {'D':'10', 'E':'11', 'H':'12'}.")] = None,
    s_k_kn_m2: Annotated[float | None, Field(ge=0, description="Carga característica de nieve s_k en el suelo (kN/m², EN 1991-1-3).")] = None,
    snow_roof_panels: Annotated[str | None, Field(description="Paneles o revestimientos de cubierta bajo carga de nieve.")] = None,
    c_e: Annotated[float, Field(gt=0, description="Coeficiente de exposición a la nieve Ce.")] = 1.0,
    c_t: Annotated[float, Field(gt=0, description="Coeficiente térmico de nieve Ct.")] = 1.0,
    c_dir: Annotated[float, Field(gt=0, description="Factor direccional del viento c_dir.")] = 1.0,
    c_season: Annotated[float, Field(gt=0, description="Factor estacional del viento c_season.")] = 1.0,
    wind_case_name: Annotated[str, Field(min_length=1, max_length=60, description="Nombre del caso de viento a crear.")] = "Viento_EC1",
    snow_case_name: Annotated[str, Field(min_length=1, max_length=60, description="Nombre del caso de nieve a crear.")] = "Nieve_EC1",
    method: Annotated[Literal["python_en1991", "robot_generator"], Field(description="python_en1991 (3D EC1 por zonas) o robot_generator (solo pórticos 2D).")] = "python_en1991",
    envelope_2d: Annotated[str | None, Field(description="Envolvente de barras solo si method='robot_generator'.")] = None,
    bay_spacing_m: Annotated[float, Field(gt=0, description="Separación entre pórticos 2D si method='robot_generator'.")] = 5.0,
    total_depth_m: Annotated[float, Field(gt=0, description="Longitud total de nave 2D si method='robot_generator'.")] = 20.0,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Calcula y aplica presiones de viento (EN 1991-1-4) y nieve (EN 1991-1-3) creando casos WIND y SNOW."""
    return await on_robot(
        lambda s: _work_apply_wind_snow(
            s, v_b0_m_s, terrain, building_height_m, building_depth_m, roof_pitch_deg, wind_theta_deg, wind_zones,
            s_k_kn_m2, snow_roof_panels, c_e, c_t, c_dir, c_season, wind_case_name, snow_case_name, method,
            envelope_2d, bay_spacing_m, total_depth_m, dry_run, discard_results,
        )
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de viento y nieve EN 1991."""
    mcp.tool(name="robot_apply_wind_snow", title="Generar cargas de viento y nieve EN 1991", annotations=WRITE)(robot_apply_wind_snow)
