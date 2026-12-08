"""Pruebas offline con cuentas a mano para engineering/section_props.py (Fase 3).

Uso:  .venv\\Scripts\\python.exe tests\\offline\\offline_section_props_test.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from robot_structural_mcp.engineering import section_props as sp  # noqa: E402


def assert_close(a: float, b: float, tol: float = 1e-6, label: str = "") -> None:
    if abs(a - b) > tol * max(1.0, abs(a), abs(b)):
        raise AssertionError(f"{label}: obtenido {a}, esperado {b}")


def test_ipe300_vs_catalogue() -> None:
    # IPE 300: h=300, b=150, tw=7.1, tf=10.7 mm (acuerdos r=15 mm ignorados)
    h, b, tw, tf = 0.300, 0.150, 0.0071, 0.0107
    p = sp.section_i(h, b, tw, tf, density=7850.0)
    hw = h - 2 * tf
    a_hand = 2 * b * tf + hw * tw
    iy_hand = (b * h**3 - (b - tw) * hw**3) / 12.0
    iz_hand = (2 * tf * b**3 + hw * tw**3) / 12.0
    wpl_y_hand = b * tf * (h - tf) + 0.25 * tw * hw**2
    wpl_z_hand = 0.5 * tf * b**2 + 0.25 * hw * tw**2
    it_hand = (2 * b * tf**3 + (h - tf) * tw**3) / 3.0

    assert_close(p["A"], a_hand, 1e-9, "IPE300 A")
    assert_close(p["Iy"], iy_hand, 1e-9, "IPE300 Iy")
    assert_close(p["Iz"], iz_hand, 1e-9, "IPE300 Iz")
    assert_close(p["Wpl_y"], wpl_y_hand, 1e-9, "IPE300 Wpl_y")
    assert_close(p["Wpl_z"], wpl_z_hand, 1e-9, "IPE300 Wpl_z")
    assert_close(p["It"], it_hand, 1e-9, "IPE300 It")

    # Comparación frente al catálogo EN 10034 (A=53.8 cm², Iy=8356 cm⁴): la falta de acuerdos explica < 5%
    a_cm2 = p["A"] * 1e4
    iy_cm4 = p["Iy"] * 1e8
    diff_a = abs(a_cm2 - 53.8) / 53.8 * 100.0
    diff_iy = abs(iy_cm4 - 8356.0) / 8356.0 * 100.0
    assert diff_a < 5.0 and diff_iy < 5.0
    print(f"   IPE300 sin acuerdos: A={a_cm2:.2f} cm2 (-{diff_a:.2f}% vs 53.8), Iy={iy_cm4:.1f} cm4 (-{diff_iy:.2f}% vs 8356)")


def test_rhs_and_chs() -> None:
    # RHS 200x100x8 (esquinas rectas)
    h, b, t = 0.200, 0.100, 0.008
    rhs = sp.section_box(h, b, t)
    hi, bi = h - 2 * t, b - 2 * t
    assert_close(rhs["A"], b * h - bi * hi, 1e-9, "RHS A")
    assert_close(rhs["Iy"], (b * h**3 - bi * hi**3) / 12.0, 1e-9, "RHS Iy")
    assert_close(rhs["Iz"], (h * b**3 - hi * bi**3) / 12.0, 1e-9, "RHS Iz")
    it_rhs_hand = 2.0 * t * ((b - t) * (h - t)) ** 2 / ((b - t) + (h - t))
    assert_close(rhs["It"], it_rhs_hand, 1e-9, "RHS It")

    # CHS 168.3x8
    d, tc = 0.1683, 0.008
    chs = sp.section_tube(d, tc)
    di = d - 2 * tc
    i_hand = math.pi * (d**4 - di**4) / 64.0
    assert_close(chs["A"], math.pi * (d**2 - di**2) / 4.0, 1e-9, "CHS A")
    assert_close(chs["Iy"], i_hand, 1e-9, "CHS Iy")
    assert_close(chs["It"], 2.0 * i_hand, 1e-9, "CHS It")
    assert_close(chs["Wpl_y"], (d**3 - di**3) / 6.0, 1e-9, "CHS Wpl")


def test_angle_and_upn() -> None:
    # L 100x100x10
    h, b, t = 0.100, 0.100, 0.010
    ang = sp.section_angle(h, b, t)
    a1, a2 = t * h, (b - t) * t
    a_tot = a1 + a2
    yc = (a1 * (t / 2) + a2 * (t + (b - t) / 2)) / a_tot
    zc = (a1 * (h / 2) + a2 * (t / 2)) / a_tot
    iy_hand = t * h**3 / 12 + a1 * (h / 2 - zc) ** 2 + (b - t) * t**3 / 12 + a2 * (t / 2 - zc) ** 2
    assert_close(ang["A"], a_tot, 1e-9, "L100 A")
    assert_close(ang["centroid"]["y"], yc, 1e-9, "L100 yc")
    assert_close(ang["Iy"], iy_hand, 1e-9, "L100 Iy")
    assert_close(ang["Iy"], ang["Iz"], 1e-9, "L100 simetria")
    assert_close(abs(ang["principal_angle_deg"]), 45.0, 1e-6, "L100 alpha=45deg")
    # L desigual 120x80x10 -> ángulo principal distinto de 45°
    uneq = sp.section_angle(0.120, 0.080, 0.010)
    assert uneq["Iu"] > uneq["Iy"] > uneq["Iz"] > uneq["Iv"]
    assert 0.0 < abs(uneq["principal_angle_deg"]) < 45.0

    # UPN 200 simplificado (caras paralelas h=200, b=75, tw=8.5, tf=11.5 mm)
    hu, bu, twu, tfu = 0.200, 0.075, 0.0085, 0.0115
    upn = sp.section_channel(hu, bu, twu, tfu)
    aw, af = twu * hu, (bu - twu) * tfu
    a_u = aw + 2 * af
    yc_u = (aw * twu / 2 + 2 * af * (twu + (bu - twu) / 2)) / a_u
    iy_u = twu * hu**3 / 12 + 2 * ((bu - twu) * tfu**3 / 12 + af * (hu / 2 - tfu / 2) ** 2)
    assert_close(upn["A"], a_u, 1e-9, "UPN200 A")
    assert_close(upn["centroid"]["y"], yc_u, 1e-9, "UPN200 yc")
    assert_close(upn["Iy"], iy_u, 1e-9, "UPN200 Iy")


def test_concrete_shapes_and_circle() -> None:
    # T hormigón: bf=600, hf=120, bw=300, h=600 mm
    bf, hf, bw, h = 0.600, 0.120, 0.300, 0.600
    tsec = sp.section_t(bf, hf, bw, h, density=2500.0)
    aw, af = bw * (h - hf), bf * hf
    zc = (aw * (h - hf) / 2 + af * (h - hf / 2)) / (aw + af)
    iy_t = bw * (h - hf) ** 3 / 12 + aw * ((h - hf) / 2 - zc) ** 2 + bf * hf**3 / 12 + af * (h - hf / 2 - zc) ** 2
    assert_close(tsec["A"], aw + af, 1e-9, "T A")
    assert_close(tsec["centroid"]["z"], zc, 1e-9, "T zc")
    assert_close(tsec["Iy"], iy_t, 1e-9, "T Iy")
    assert_close(tsec["mass_kg_m"], (aw + af) * 2500.0, 1e-9, "T mass")
    # Torsión T: alma 300x600 + 2 salientes 150x120 (Saint-Venant rectángulos macizos)
    def sv(w: float, d: float) -> float:
        a, c = max(w, d), min(w, d)
        r = c / a
        return a * c**3 * (1 / 3 - 0.21 * r * (1 - r**4 / 12))
    it_t_hand = sv(bw, h) + 2 * sv(0.5 * (bf - bw), hf)
    assert_close(tsec["It"], it_t_hand, 1e-9, "T It Saint-Venant")
    assert 3.75e-3 < tsec["It"] < 3.85e-3

    # L hormigón: bf=500, hf=120, bw=300, h=600 mm
    bfl = 0.500
    lsec = sp.section_l(bfl, hf, bw, h, side="right", density=2500.0)
    lsec_left = sp.section_l(bfl, hf, bw, h, side="left", density=2500.0)
    assert_close(lsec["A"], bw * (h - hf) + bfl * hf, 1e-9, "L A")
    assert_close(lsec["Iy"], lsec_left["Iy"], 1e-9, "L Iy simetria left/right")
    assert_close(lsec["Iz"], lsec_left["Iz"], 1e-9, "L Iz simetria left/right")
    assert_close(lsec["It"], sv(bw, h) + sv(bfl - bw, hf), 1e-9, "L It Saint-Venant")
    print(f"   T600x120x300x600 It={tsec['It']:.6e} m4, L500x120x300x600 It={lsec['It']:.6e} m4")

    # Círculo d = 400 mm: A = pi*d^2/4, I = pi*d^4/64
    d = 0.400
    circ = sp.section_circle(d)
    assert_close(circ["A"], math.pi * d**2 / 4.0, 1e-9, "Circ A")
    assert_close(circ["Iy"], math.pi * d**4 / 64.0, 1e-9, "Circ I")
    assert_close(circ["It"], math.pi * d**4 / 32.0, 1e-9, "Circ It")


def main() -> int:
    test_ipe300_vs_catalogue()
    test_rhs_and_chs()
    test_angle_and_upn()
    test_concrete_shapes_and_circle()
    print("offline_section_props_test: 4/4 correctas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
