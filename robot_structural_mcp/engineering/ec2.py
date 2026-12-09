"""Cálculos puros de hormigón armado según Eurocódigo 2 (EN 1992-1-1:2004)."""

from __future__ import annotations

import math
from typing import Any

ES_MPA = 200_000.0
EPS_CU3 = 0.0035


def ec2_materials(fck_mpa: float, fyk_mpa: float, *, alpha_cc: float = 1.0, gamma_c: float = 1.5, gamma_s: float = 1.15) -> dict[str, float]:
    """Resistencias de cálculo EC2 §3.1.6–§3.2.7: fcd, fyd, fctm, λ y η del bloque rectangular."""
    if fck_mpa <= 0 or fyk_mpa <= 0 or gamma_c <= 0 or gamma_s <= 0 or alpha_cc <= 0:
        raise ValueError("fck, fyk, alpha_cc, gamma_c y gamma_s deben ser positivos.")
    fcd = alpha_cc * fck_mpa / gamma_c
    fyd = fyk_mpa / gamma_s
    fctm = 0.30 * (fck_mpa ** (2.0 / 3.0)) if fck_mpa <= 50.0 else 2.12 * math.log(1.0 + (fck_mpa + 8.0) / 10.0)
    lam = 0.8 if fck_mpa <= 50.0 else max(0.5, 0.8 - (fck_mpa - 50.0) / 400.0)
    eta = 1.0 if fck_mpa <= 50.0 else max(0.5, 1.0 - (fck_mpa - 50.0) / 200.0)
    return {"fcd": fcd, "fyd": fyd, "fctm": fctm, "lambda": lam, "eta": eta}


def _rect_block_steel(
    m_nmm: float,
    b_mm: float,
    d_mm: float,
    d_prime_mm: float,
    fcd: float,
    fyd: float,
    lam: float,
    eta: float,
) -> tuple[float, float]:
    """Armadura de tracción As y compresión As' (mm²) con bloque rectangular EC2."""
    if m_nmm <= 0:
        return 0.0, 0.0
    eps_yd = fyd / ES_MPA
    x_lim = (EPS_CU3 / (EPS_CU3 + eps_yd)) * d_mm
    y_lim = lam * x_lim
    m_lim = eta * fcd * b_mm * y_lim * (d_mm - 0.5 * y_lim)
    if m_nmm <= m_lim:
        mu = m_nmm / (b_mm * d_mm * d_mm * eta * fcd)
        y = d_mm * (1.0 - math.sqrt(max(0.0, 1.0 - 2.0 * mu)))
        z = d_mm - 0.5 * y
        return m_nmm / (fyd * z), 0.0
    z_lim = d_mm - 0.5 * y_lim
    as_bal = m_lim / (fyd * z_lim)
    lever_comp = max(1e-3, d_mm - d_prime_mm)
    as_comp = (m_nmm - m_lim) / (fyd * lever_comp)
    return as_bal + as_comp, as_comp


def ec2_beam_bending(
    m_ed_knm: float,
    bw_mm: float,
    h_mm: float,
    d_mm: float,
    *,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    bf_mm: float | None = None,
    hf_mm: float = 0.0,
    alpha_cc: float = 1.0,
    gamma_c: float = 1.5,
    gamma_s: float = 1.15,
    d_prime_mm: float | None = None,
) -> dict[str, Any]:
    """Armadura longitudinal de flexión en vigas rectangulares o en T (EC2 §3.1.7, §9.2.1.1)."""
    if bw_mm <= 0 or h_mm <= 0 or not 0 < d_mm < h_mm:
        raise ValueError("Dimensiones de viga no válidas (debe cumplirse 0 < d < h y bw > 0).")
    mats = ec2_materials(fck_mpa, fyk_mpa, alpha_cc=alpha_cc, gamma_c=gamma_c, gamma_s=gamma_s)
    fcd, fyd, fctm, lam, eta = mats["fcd"], mats["fyd"], mats["fctm"], mats["lambda"], mats["eta"]
    d_p = d_prime_mm if d_prime_mm is not None else max(25.0, h_mm - d_mm)
    is_t = bf_mm is not None and bf_mm > bw_mm and hf_mm > 0
    bf = float(bf_mm) if is_t and bf_mm is not None else bw_mm
    hf = min(float(hf_mm), d_mm) if is_t else 0.0
    m_nmm = abs(m_ed_knm) * 1e6
    section_mode = "rectangular"
    if is_t and m_nmm > 0:
        m_flange_cap = eta * fcd * bf * hf * (d_mm - 0.5 * hf)
        if m_nmm <= m_flange_cap:
            as_calc, as_comp = _rect_block_steel(m_nmm, bf, d_mm, d_p, fcd, fyd, lam, eta)
            section_mode = "T_na_in_flange"
        else:
            fc_out = eta * fcd * (bf - bw_mm) * hf
            m_out = fc_out * (d_mm - 0.5 * hf)
            as_web, as_comp = _rect_block_steel(m_nmm - m_out, bw_mm, d_mm, d_p, fcd, fyd, lam, eta)
            as_calc = fc_out / fyd + as_web
            section_mode = "T_na_in_web"
    else:
        as_calc, as_comp = _rect_block_steel(m_nmm, bw_mm, d_mm, d_p, fcd, fyd, lam, eta)

    ac_mm2 = bw_mm * h_mm + ((bf - bw_mm) * hf if is_t else 0.0)
    as_min = max(0.26 * (fctm / fyk_mpa) * bw_mm * d_mm, 0.0013 * bw_mm * d_mm)
    as_max = 0.04 * ac_mm2
    as_req = max(as_calc, as_min) if m_nmm > 0 else as_min
    return {
        "section_mode": section_mode,
        "fcd_mpa": fcd,
        "fyd_mpa": fyd,
        "as_calc_cm2": as_calc / 100.0,
        "as_comp_cm2": as_comp / 100.0,
        "as_min_cm2": as_min / 100.0,
        "as_max_cm2": as_max / 100.0,
        "as_req_cm2": as_req / 100.0,
        "exceeds_as_max": (as_req + as_comp) > as_max,
    }


def ec2_shear(
    v_ed_kn: float,
    bw_mm: float,
    d_mm: float,
    as_long_mm2: float,
    *,
    n_ed_kn: float = 0.0,
    ac_mm2: float | None = None,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    alpha_cc: float = 1.0,
    gamma_c: float = 1.5,
    gamma_s: float = 1.15,
    cot_theta: float | None = None,
) -> dict[str, Any]:
    """Cortante EC2 §6.2.2–§6.2.3: VRd,c, VRd,max, inclinación de biela cot θ ∈ [1, 2.5] y Asw/s."""
    if bw_mm <= 0 or d_mm <= 0:
        raise ValueError("bw_mm y d_mm deben ser positivos.")
    mats = ec2_materials(fck_mpa, fyk_mpa, alpha_cc=alpha_cc, gamma_c=gamma_c, gamma_s=gamma_s)
    fcd, fyd = mats["fcd"], mats["fyd"]
    k = min(2.0, 1.0 + math.sqrt(200.0 / d_mm))
    rho_l = min(0.02, max(0.0, as_long_mm2) / (bw_mm * d_mm))
    area = ac_mm2 if ac_mm2 and ac_mm2 > 0 else (bw_mm * d_mm / 0.9)
    sigma_cp = min(0.2 * fcd, max(0.0, n_ed_kn * 1e3 / area))
    c_rd_c = 0.18 / gamma_c
    v_min = 0.035 * (k ** 1.5) * math.sqrt(fck_mpa)
    v_rd_c_mpa = max(c_rd_c * k * ((100.0 * rho_l * fck_mpa) ** (1.0 / 3.0)) + 0.15 * sigma_cp, v_min + 0.15 * sigma_cp)
    v_rd_c_kn = v_rd_c_mpa * bw_mm * d_mm / 1e3

    z = 0.9 * d_mm
    nu1 = 0.6 * (1.0 - fck_mpa / 250.0)
    alpha_cw = 1.0
    v_abs_kn = abs(v_ed_kn)
    v_rd_max_lim = alpha_cw * bw_mm * z * nu1 * fcd / 2.0 / 1e3  # cot θ = 1.0 -> tan θ = 1.0

    if cot_theta is not None:
        if not 1.0 <= cot_theta <= 2.5:
            raise ValueError("cot_theta debe estar en [1.0, 2.5] (EC2 §6.2.3).")
        cot = float(cot_theta)
    else:
        c_val = (alpha_cw * bw_mm * z * nu1 * fcd) / max(1e-6, v_abs_kn * 1e3)
        if c_val >= 2.9:  # 2.5 + 1/2.5 = 2.9
            cot = 2.5
        elif c_val < 2.0:
            cot = 1.0
        else:
            cot = min(2.5, max(1.0, 0.5 * (c_val + math.sqrt(max(0.0, c_val * c_val - 4.0)))))
    v_rd_max_kn = alpha_cw * bw_mm * z * nu1 * fcd / (cot + 1.0 / cot) / 1e3

    rho_w_min = 0.08 * math.sqrt(fck_mpa) / fyk_mpa
    asw_s_min = rho_w_min * bw_mm  # mm2/mm
    asw_s_calc = 0.0 if v_abs_kn <= v_rd_c_kn else (v_abs_kn * 1e3) / (z * fyd * cot)
    asw_s_req = max(asw_s_calc, asw_s_min)
    return {
        "v_rd_c_kn": v_rd_c_kn,
        "v_rd_max_kn": v_rd_max_kn,
        "v_rd_max_cot1_kn": v_rd_max_lim,
        "cot_theta": cot,
        "asw_s_calc_cm2_m": asw_s_calc * 10.0,
        "asw_s_min_cm2_m": asw_s_min * 10.0,
        "asw_s_req_cm2_m": asw_s_req * 10.0,
        "needs_calculated_links": v_abs_kn > v_rd_c_kn,
        "ok": v_abs_kn <= v_rd_max_lim,
    }


def _uniaxial_moment_capacity(
    n_ed_n: float,
    b_mm: float,
    h_mm: float,
    cover_mm: float,
    as_total_mm2: float,
    fcd: float,
    fyd: float,
    lam: float,
    eta: float,
) -> float:
    """Momento resistente uniaxial M_Rd(N_Ed) con armadura simétrica repartida en 3 capas."""
    d_p = cover_mm
    d = h_mm - cover_mm
    half = 0.5 * h_mm
    # 3 capas simétricas (3/8 arriba, 2/8 centro, 3/8 abajo)
    layers = [(d_p, 0.375 * as_total_mm2), (half, 0.25 * as_total_mm2), (d, 0.375 * as_total_mm2)]
    eps_yd = fyd / ES_MPA

    def nm_for_x(x: float) -> tuple[float, float]:
        y = max(0.0, min(h_mm, lam * x))
        fc = eta * fcd * b_mm * y
        mc = fc * (half - 0.5 * y)
        fs_sum, ms_sum = 0.0, 0.0
        for ys, a_s in layers:
            eps = EPS_CU3 * (1.0 - ys / x) if x > 1e-6 else -eps_yd
            sigma = max(-fyd, min(fyd, ES_MPA * eps))
            f_s = sigma * a_s
            fs_sum += f_s
            ms_sum += f_s * (half - ys)
        return fc + fs_sum, abs(mc + ms_sum)

    lo, hi = 1e-3, 3.0 * h_mm
    for _ in range(55):
        mid = 0.5 * (lo + hi)
        n_c, _ = nm_for_x(mid)
        if n_c < n_ed_n:
            lo = mid
        else:
            hi = mid
    _, m_cap = nm_for_x(0.5 * (lo + hi))
    return m_cap


def _ec2_biaxial_exponent(n_rel: float) -> float:
    """Exponente a de EC2 §5.8.9 Tabla 5.1 por N_Ed / N_Rd ∈ [0.1, 1.0]."""
    if n_rel <= 0.1:
        return 1.0
    if n_rel <= 0.7:
        return 1.0 + 0.5 * (n_rel - 0.1) / 0.6
    if n_rel < 1.0:
        return 1.5 + 0.5 * (n_rel - 0.7) / 0.3
    return 2.0


def ec2_column_interaction(
    n_ed_kn: float,
    m_edy_knm: float,
    m_edz_knm: float,
    b_mm: float,
    h_mm: float,
    cover_mm: float,
    as_total_mm2: float,
    *,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    alpha_cc: float = 1.0,
    gamma_c: float = 1.5,
    gamma_s: float = 1.15,
) -> dict[str, Any]:
    """Verificación biaxial de pilar rectangular por el método del contorno de carga EC2 §5.8.9."""
    mats = ec2_materials(fck_mpa, fyk_mpa, alpha_cc=alpha_cc, gamma_c=gamma_c, gamma_s=gamma_s)
    fcd, fyd, lam, eta = mats["fcd"], mats["fyd"], mats["lambda"], mats["eta"]
    ac = b_mm * h_mm
    n_rd_n = ac * fcd + as_total_mm2 * fyd
    n_t_n = -as_total_mm2 * fyd
    n_n = n_ed_kn * 1e3
    if n_n >= n_rd_n:
        return {"utilization": n_n / max(1e-6, n_rd_n), "passes": False, "exponent_a": 2.0, "m_rdy_knm": 0.0, "m_rdz_knm": 0.0}
    if n_n < n_t_n:
        return {"utilization": abs(n_n) / max(1e-6, abs(n_t_n)), "passes": False, "exponent_a": 1.0, "m_rdy_knm": 0.0, "m_rdz_knm": 0.0}
    m_rdy = _uniaxial_moment_capacity(n_n, b_mm, h_mm, cover_mm, as_total_mm2, fcd, fyd, lam, eta)
    m_rdz = _uniaxial_moment_capacity(n_n, h_mm, b_mm, cover_mm, as_total_mm2, fcd, fyd, lam, eta)
    n_rel = max(0.0, n_n / n_rd_n)
    a_exp = _ec2_biaxial_exponent(n_rel)
    ry = (abs(m_edy_knm) * 1e6) / max(1.0, m_rdy)
    rz = (abs(m_edz_knm) * 1e6) / max(1.0, m_rdz)
    biaxial = (ry ** a_exp + rz ** a_exp) ** (1.0 / a_exp)
    return {
        "utilization": biaxial,
        "passes": biaxial <= 1.0,
        "exponent_a": a_exp,
        "n_rd_kn": n_rd_n / 1e3,
        "m_rdy_knm": m_rdy / 1e6,
        "m_rdz_knm": m_rdz / 1e6,
    }


def ec2_column_required_steel(
    demands: list[tuple[float, float, float]],
    b_mm: float,
    h_mm: float,
    cover_mm: float,
    *,
    fck_mpa: float = 25.0,
    fyk_mpa: float = 500.0,
    alpha_cc: float = 1.0,
) -> tuple[float | None, int]:
    """Busca la cuantía longitudinal mínima (mm²) que cumple EC2 §5.8.9 y §9.5.2 para todas las demandas (N kN, My kN·m, Mz kN·m)."""
    mats = ec2_materials(fck_mpa, fyk_mpa, alpha_cc=alpha_cc)
    n_max_n = max(max(d[0] for d in demands) * 1e3, 0.0)
    as_min = max(0.10 * n_max_n / mats["fyd"], 0.002 * b_mm * h_mm)
    as_max = 0.04 * b_mm * h_mm

    def _worst(as_mm2: float) -> tuple[float, int]:
        worst_u, worst_i = -1.0, 0
        for idx, (n, my, mz) in enumerate(demands):
            u = ec2_column_interaction(n, my, mz, b_mm, h_mm, cover_mm, as_mm2, fck_mpa=fck_mpa, fyk_mpa=fyk_mpa, alpha_cc=alpha_cc)["utilization"]
            if u > worst_u:
                worst_u, worst_i = u, idx
        return worst_u, worst_i

    u_min, i_min = _worst(as_min)
    if u_min <= 1.0:
        return as_min, i_min
    u_max, i_max = _worst(as_max)
    if u_max > 1.0:
        return None, i_max
    lo, hi = as_min, as_max
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        if _worst(mid)[0] <= 1.0:
            hi = mid
        else:
            lo = mid
    return hi, _worst(hi)[1]


def ec2_column_slenderness(
    length_m: float,
    h_mm: float,
    n_ed_kn: float,
    b_mm: float,
    *,
    fck_mpa: float = 25.0,
    effective_length_factor: float = 1.0,
    a_coef: float = 0.7,
    b_coef: float = 1.1,
    c_coef: float = 0.7,
) -> dict[str, Any]:
    """Comprobación de esbeltez EC2 §5.8.3.1: λ = l0/i frente a λlim = 20·A·B·C / √n."""
    if length_m <= 0 or h_mm <= 0 or b_mm <= 0 or effective_length_factor <= 0:
        raise ValueError("Longitud, dimensiones y factor k deben ser positivos.")
    fcd = fck_mpa / 1.5
    l0_mm = effective_length_factor * length_m * 1000.0
    i_mm = h_mm / math.sqrt(12.0)
    lam = l0_mm / i_mm
    n_rel = max(0.05, (abs(n_ed_kn) * 1e3) / (b_mm * h_mm * fcd))
    lam_lim = (20.0 * a_coef * b_coef * c_coef) / math.sqrt(n_rel)
    return {
        "lambda": lam,
        "lambda_lim": lam_lim,
        "n_rel": n_rel,
        "second_order_required": lam > lam_lim,
    }
