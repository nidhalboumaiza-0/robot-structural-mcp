"""Cálculos puros geotécnicos y estructurales para zapatas aisladas rectangulares (EC7 + EC2 §6.4)."""

from __future__ import annotations

import math
from typing import Any, Literal

from .ec2 import ec2_beam_bending, ec2_materials


def _ec7_bearing_capacity(
    mode: Literal["ec7_drained", "ec7_undrained"],
    b_eff: float,
    l_eff: float,
    h_tot_kn: float,
    v_tot_kn: float,
    soil: dict[str, float],
) -> float:
    """Capacidad portante de diseño q_Rd (kPa) según EN 1997-1 Anexo D.3/D.4 (simplificado)."""
    gamma_s = float(soil.get("gamma_soil_kn_m3", 18.0))
    df = float(soil.get("df_m", 0.5))
    q_overburden = gamma_s * df
    a_eff = max(1e-6, b_eff * l_eff)
    gamma_rv = float(soil.get("gamma_rv", 1.4))

    if mode == "ec7_undrained":
        cu = float(soil.get("cu_kpa", 100.0))
        cu_d = cu / gamma_rv
        sc = 1.0 + 0.2 * (b_eff / max(1e-6, l_eff))
        ratio = min(1.0, abs(h_tot_kn) / max(1e-6, a_eff * cu_d))
        ic = max(0.0, 0.5 * (1.0 + math.sqrt(max(0.0, 1.0 - ratio))))
        return (math.pi + 2.0) * cu_d * sc * ic + q_overburden

    phi_deg = float(soil.get("phi_deg", 30.0))
    c_kpa = float(soil.get("c_kpa", 0.0))
    phi = math.radians(phi_deg)
    nq = math.exp(math.pi * math.tan(phi)) * (math.tan(math.pi / 4.0 + phi / 2.0) ** 2)
    nc = (nq - 1.0) / math.tan(phi) if phi > 1e-4 else (math.pi + 2.0)
    ng = 2.0 * (nq - 1.0) * math.tan(phi)
    sq = 1.0 + (b_eff / max(1e-6, l_eff)) * math.sin(phi)
    sc = (sq * nq - 1.0) / max(1e-6, nq - 1.0) if nq > 1.01 else (1.0 + 0.2 * b_eff / max(1e-6, l_eff))
    sg = max(0.6, 1.0 - 0.3 * (b_eff / max(1e-6, l_eff)))
    m_exp = (2.0 + b_eff / max(1e-6, l_eff)) / (1.0 + b_eff / max(1e-6, l_eff))
    den = max(1e-6, v_tot_kn + a_eff * c_kpa / max(1e-4, math.tan(phi)) if phi > 1e-4 else v_tot_kn)
    iq = max(0.0, 1.0 - abs(h_tot_kn) / den) ** m_exp
    ig = max(0.0, 1.0 - abs(h_tot_kn) / den) ** (m_exp + 1.0)
    ic = iq - (1.0 - iq) / max(1e-6, nc * math.tan(phi)) if phi > 1e-4 else 1.0
    q_ult = c_kpa * nc * sc * ic + q_overburden * nq * sq * iq + 0.5 * gamma_s * b_eff * ng * sg * ig
    return q_ult / gamma_rv


def footing_bearing_check(
    n_kn: float,
    mx_knm: float,
    my_knm: float,
    hx_kn: float,
    hy_kn: float,
    b_m: float,
    l_m: float,
    h_m: float,
    *,
    bearing_mode: Literal["allowable", "ec7_drained", "ec7_undrained"] = "allowable",
    q_adm_kpa: float = 200.0,
    soil: dict[str, float] | None = None,
    df_m: float = 0.0,
    gamma_concrete: float = 25.0,
    gamma_soil: float = 18.0,
    friction_deg: float = 25.0,
    gamma_rh: float = 1.1,
) -> dict[str, Any]:
    """Presión bajo zapata rectangular, área efectiva Meyerhof, vuelco y deslizamiento."""
    if b_m <= 0 or l_m <= 0 or h_m <= 0:
        raise ValueError("Las dimensiones B, L y h deben ser positivas.")
    soil_cfg = soil or {}
    w_conc = b_m * l_m * h_m * gamma_concrete
    w_soil = max(0.0, df_m - h_m) * b_m * l_m * gamma_soil
    n_tot = n_kn + w_conc + w_soil
    if n_tot <= 0:
        return {
            "passes": False,
            "pressure_shape": "uplift_total",
            "n_total_kn": n_tot,
            "sigma_max_kpa": 0.0,
            "sigma_min_kpa": 0.0,
            "sigma_eff_kpa": 0.0,
        }
    my_base = abs(my_knm) + abs(hx_kn) * h_m
    mx_base = abs(mx_knm) + abs(hy_kn) * h_m
    ex = my_base / n_tot
    ey = mx_base / n_tot
    b_eff = b_m - 2.0 * ex
    l_eff = l_m - 2.0 * ey
    if b_eff <= 1e-6 or l_eff <= 1e-6:
        return {
            "passes": False,
            "pressure_shape": "overturning",
            "ex_m": ex,
            "ey_m": ey,
            "b_eff_m": max(0.0, b_eff),
            "l_eff_m": max(0.0, l_eff),
            "sigma_max_kpa": float("inf"),
            "sigma_min_kpa": 0.0,
            "sigma_eff_kpa": float("inf"),
        }

    area = b_m * l_m
    sigma_eff = n_tot / (b_eff * l_eff)
    core_ratio = (6.0 * ex / b_m) + (6.0 * ey / l_m)
    if core_ratio <= 1.0 + 1e-9:
        shape = "trapezoidal"
        sigma_max = (n_tot / area) * (1.0 + core_ratio)
        sigma_min = max(0.0, (n_tot / area) * (1.0 - core_ratio))
    elif ey < 1e-9 and ex <= b_m / 2.0:
        shape = "triangular"
        sigma_max = (2.0 * n_tot) / (3.0 * l_m * (0.5 * b_m - ex))
        sigma_min = 0.0
    elif ex < 1e-9 and ey <= l_m / 2.0:
        shape = "triangular"
        sigma_max = (2.0 * n_tot) / (3.0 * b_m * (0.5 * l_m - ey))
        sigma_min = 0.0
    else:
        shape = "triangular_meyerhof"
        sigma_max = sigma_eff
        sigma_min = 0.0

    h_res = math.hypot(hx_kn, hy_kn)
    if bearing_mode == "allowable":
        q_lim = float(q_adm_kpa)
        bearing_check_stress = sigma_max
    else:
        q_lim = _ec7_bearing_capacity(bearing_mode, min(b_eff, l_eff), max(b_eff, l_eff), h_res, n_tot, soil_cfg)
        bearing_check_stress = sigma_eff

    r_slide = n_tot * math.tan(math.radians(friction_deg)) / gamma_rh
    sliding_ok = h_res <= 1e-9 or r_slide >= h_res
    ot_x = (n_tot * 0.5 * b_m / my_base) if my_base > 1e-9 else 999.0
    ot_y = (n_tot * 0.5 * l_m / mx_base) if mx_base > 1e-9 else 999.0
    ot_sf = min(ot_x, ot_y)
    overturning_ok = ot_sf >= 1.5
    bearing_ok = bearing_check_stress <= q_lim
    return {
        "n_total_kn": n_tot,
        "ex_m": ex,
        "ey_m": ey,
        "b_eff_m": b_eff,
        "l_eff_m": l_eff,
        "pressure_shape": shape,
        "sigma_max_kpa": sigma_max,
        "sigma_min_kpa": sigma_min,
        "sigma_eff_kpa": sigma_eff,
        "q_limit_kpa": q_lim,
        "bearing_utilization": bearing_check_stress / max(1e-6, q_lim),
        "bearing_passes": bearing_ok,
        "sliding_resistance_kn": r_slide,
        "sliding_passes": sliding_ok,
        "overturning_sf": ot_sf,
        "overturning_passes": overturning_ok,
        "passes": bearing_ok and sliding_ok and overturning_ok,
    }


def footing_structural_design(
    n_uls_kn: float,
    mx_uls_knm: float,
    my_uls_knm: float,
    hx_uls_kn: float,
    hy_uls_kn: float,
    b_m: float,
    l_m: float,
    h_m: float,
    *,
    cx_m: float = 0.40,
    cy_m: float = 0.40,
    cover_m: float = 0.075,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    beta_punching: float = 1.15,
) -> dict[str, Any]:
    """Flexión en cara del pilar y punzonamiento EC2 §6.4 en perímetro u1 a 2d."""
    d_m = h_m - cover_m
    if d_m <= 0.05:
        raise ValueError("El canto útil d = h - cover debe ser > 0.05 m.")
    d_mm = d_m * 1000.0
    ex = (abs(my_uls_knm) + abs(hx_uls_kn) * h_m) / max(1e-6, abs(n_uls_kn))
    ey = (abs(mx_uls_knm) + abs(hy_uls_kn) * h_m) / max(1e-6, abs(n_uls_kn))
    q_avg = abs(n_uls_kn) / (b_m * l_m)
    lx = max(0.0, 0.5 * (b_m - cx_m))
    ly = max(0.0, 0.5 * (l_m - cy_m))
    q_edge_x = q_avg * (1.0 + min(3.0, 6.0 * ex / b_m))
    q_edge_y = q_avg * (1.0 + min(3.0, 6.0 * ey / l_m))
    m_x_knm = 0.5 * (0.5 * (q_avg + q_edge_x)) * l_m * lx * lx
    m_y_knm = 0.5 * (0.5 * (q_avg + q_edge_y)) * b_m * ly * ly

    fx = ec2_beam_bending(m_x_knm, l_m * 1000.0, h_m * 1000.0, d_mm, fck_mpa=fck_mpa, fyk_mpa=fyk_mpa)
    fy = ec2_beam_bending(m_y_knm, b_m * 1000.0, h_m * 1000.0, d_mm, fck_mpa=fck_mpa, fyk_mpa=fyk_mpa)
    as_x_cm2, as_y_cm2 = fx["as_req_cm2"], fy["as_req_cm2"]

    u1_m = 2.0 * (cx_m + cy_m) + 2.0 * math.pi * (2.0 * d_m)
    a_in = min(b_m * l_m, cx_m * cy_m + 2.0 * (cx_m + cy_m) * (2.0 * d_m) + math.pi * ((2.0 * d_m) ** 2))
    v_ed_kn = beta_punching * max(0.0, n_uls_kn * (1.0 - a_in / (b_m * l_m)))
    rho_x = min(0.02, (as_x_cm2 * 100.0) / (l_m * 1000.0 * d_mm))
    rho_y = min(0.02, (as_y_cm2 * 100.0) / (b_m * 1000.0 * d_mm))
    rho_l = math.sqrt(max(1e-6, rho_x * rho_y))
    k = min(2.0, 1.0 + math.sqrt(200.0 / d_mm))
    v_min = 0.035 * (k ** 1.5) * math.sqrt(fck_mpa)
    v_rd_c_mpa = max(0.12 * k * ((100.0 * rho_l * fck_mpa) ** (1.0 / 3.0)), v_min)
    v_ed_stress = (v_ed_kn * 1e3) / max(1e-6, u1_m * 1000.0 * d_mm)
    v_rd_c_kn = v_rd_c_mpa * (u1_m * 1000.0) * d_mm / 1e3
    mats = ec2_materials(fck_mpa, fyk_mpa)
    u0_m = 2.0 * (cx_m + cy_m)
    nu = 0.6 * (1.0 - fck_mpa / 250.0)
    v_rd_max_mpa = 0.5 * nu * mats["fcd"]
    v_ed_u0_mpa = (beta_punching * max(0.0, n_uls_kn) * 1e3) / max(1e-6, u0_m * 1000.0 * d_mm)
    punching_ok = v_ed_stress <= v_rd_c_mpa and v_ed_u0_mpa <= v_rd_max_mpa
    return {
        "m_x_knm": m_x_knm,
        "m_y_knm": m_y_knm,
        "as_x_cm2": as_x_cm2,
        "as_y_cm2": as_y_cm2,
        "as_x_cm2_m": as_x_cm2 / l_m,
        "as_y_cm2_m": as_y_cm2 / b_m,
        "u1_m": u1_m,
        "v_ed_punching_kn": v_ed_kn,
        "v_rd_c_kn": v_rd_c_kn,
        "v_ed_mpa": v_ed_stress,
        "v_rd_c_mpa": v_rd_c_mpa,
        "punching_utilization": v_ed_stress / max(1e-6, v_rd_c_mpa),
        "punching_passes": punching_ok,
    }


def size_footing(
    sls: tuple[float, float, float, float, float],
    uls: tuple[float, float, float, float, float],
    *,
    cx_m: float = 0.40,
    cy_m: float = 0.40,
    bearing_mode: Literal["allowable", "ec7_drained", "ec7_undrained"] = "allowable",
    q_adm_kpa: float = 200.0,
    soil: dict[str, float] | None = None,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    cover_m: float = 0.075,
    df_m: float = 0.0,
    step_m: float = 0.05,
    max_b_m: float = 8.0,
) -> dict[str, Any]:
    """Busca las dimensiones mínimas (B, L con paso 0.05 m; h suficiente por punzonamiento)."""
    n_s, mx_s, my_s, hx_s, hy_s = sls
    n_u, mx_u, my_u, hx_u, hy_u = uls
    h0 = round(max(0.35, max(cx_m, cy_m), max(0.35, math.sqrt(max(1.0, n_s) / 2500.0))) / step_m) * step_m
    start_b = round(max(cx_m + 0.3, math.sqrt(max(1.0, n_s) / max(50.0, q_adm_kpa))) / step_m) * step_m
    ratio = max(0.5, min(2.0, cy_m / max(0.1, cx_m)))

    h = h0
    while h <= 2.0:
        b = start_b
        while b <= max_b_m:
            len_y = max(cy_m + 0.3, round((b * ratio) / step_m) * step_m)
            geo = footing_bearing_check(
                n_s, mx_s, my_s, hx_s, hy_s, b, len_y, h,
                bearing_mode=bearing_mode, q_adm_kpa=q_adm_kpa, soil=soil, df_m=df_m,
            )
            if geo["passes"]:
                strc = footing_structural_design(
                    n_u, mx_u, my_u, hx_u, hy_u, b, len_y, h,
                    cx_m=cx_m, cy_m=cy_m, cover_m=cover_m, fck_mpa=fck_mpa, fyk_mpa=fyk_mpa,
                )
                if strc["punching_passes"]:
                    return {"B_m": round(b, 3), "L_m": round(len_y, 3), "h_m": round(h, 3), **geo, **strc, "passes": True}
                break  # aumenta h para punzonamiento antes de agrandar aún más en planta
            b += step_m
        h += step_m

    b, len_y, h = max_b_m, max_b_m, 1.5
    geo = footing_bearing_check(n_s, mx_s, my_s, hx_s, hy_s, b, len_y, h, bearing_mode=bearing_mode, q_adm_kpa=q_adm_kpa, soil=soil, df_m=df_m)
    strc = footing_structural_design(n_u, mx_u, my_u, hx_u, hy_u, b, len_y, h, cx_m=cx_m, cy_m=cy_m, cover_m=cover_m, fck_mpa=fck_mpa, fyk_mpa=fyk_mpa)
    return {"B_m": b, "L_m": len_y, "h_m": h, **geo, **strc, "passes": False}
