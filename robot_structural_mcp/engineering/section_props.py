"""Cálculo geométrico exacto de secciones transversales en unidades SI (m, m², m³, m⁴, kg/m)."""

from __future__ import annotations

import math
from typing import Any

_VALID_ERR = "Todas las dimensiones deben ser positivas (> 0)."


def _check_pos(*vals: float) -> None:
    if any(float(v) <= 0.0 for v in vals):
        raise ValueError(_VALID_ERR)


def _plastic_modulus(intervals: list[tuple[float, float, float]], total_area: float, span: float) -> float:
    lo, hi = 0.0, span
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        below = sum(w * max(0.0, min(b, mid) - a) for a, b, w in intervals)
        if below < 0.5 * total_area:
            lo = mid
        else:
            hi = mid
    pna = 0.5 * (lo + hi)
    wpl = 0.0
    for a, b, w in intervals:
        if a < pna < b:
            wpl += w * 0.5 * ((pna - a) ** 2 + (b - pna) ** 2)
        else:
            wpl += w * (b - a) * abs(0.5 * (a + b) - pna)
    return wpl


def _rects_props(
    rects: list[tuple[float, float, float, float]],
    b_total: float,
    h_total: float,
    it_val: float,
    it_formula: str,
    shape: str,
    density: float,
    *,
    include_principal: bool = False,
    note: str | None = None,
) -> dict[str, Any]:
    areas = [(y1 - y0) * (z1 - z0) for y0, y1, z0, z1 in rects]
    area = sum(areas)
    yc = sum(a * 0.5 * (y0 + y1) for a, (y0, y1, _, _) in zip(areas, rects)) / area
    zc = sum(a * 0.5 * (z0 + z1) for a, (_, _, z0, z1) in zip(areas, rects)) / area

    iy = sum((y1 - y0) * (z1 - z0) ** 3 / 12.0 + a * (0.5 * (z0 + z1) - zc) ** 2 for a, (y0, y1, z0, z1) in zip(areas, rects))
    iz = sum((z1 - z0) * (y1 - y0) ** 3 / 12.0 + a * (0.5 * (y0 + y1) - yc) ** 2 for a, (y0, y1, z0, z1) in zip(areas, rects))
    iyz = sum(a * (0.5 * (y0 + y1) - yc) * (0.5 * (z0 + z1) - zc) for a, (y0, y1, z0, z1) in zip(areas, rects))

    wel_y = iy / max(zc, h_total - zc)
    wel_z = iz / max(yc, b_total - yc)
    wpl_y = _plastic_modulus([(z0, z1, y1 - y0) for y0, y1, z0, z1 in rects], area, h_total)
    wpl_z = _plastic_modulus([(y0, y1, z1 - z0) for y0, y1, z0, z1 in rects], area, b_total)

    out: dict[str, Any] = {
        "shape": shape,
        "A": area,
        "Iy": iy,
        "Iz": iz,
        "Wel_y": wel_y,
        "Wel_z": wel_z,
        "Wpl_y": wpl_y,
        "Wpl_z": wpl_z,
        "It": it_val,
        "It_formula": it_formula,
        "centroid": {"y": yc, "z": zc},
        "mass_kg_m": area * density,
    }
    if include_principal:
        i_avg = 0.5 * (iy + iz)
        radius = math.hypot(0.5 * (iy - iz), iyz)
        out["Iyz"] = iyz
        out["Iu"] = i_avg + radius
        out["Iv"] = max(0.0, i_avg - radius)
        out["principal_angle_deg"] = math.degrees(0.5 * math.atan2(-2.0 * iyz, iy - iz))
    if note:
        out["note"] = note
    return out


def section_i(h: float, b: float, tw: float, tf: float, density: float = 7850.0) -> dict[str, Any]:
    """Sección en I/H doblemente simétrica (sin radios de acuerdo en la unión alma-ala)."""
    _check_pos(h, b, tw, tf)
    if 2.0 * tf >= h:
        raise ValueError("El espesor de las alas (2*tf) debe ser menor que el canto total h.")
    if tw >= b:
        raise ValueError("El espesor del alma tw debe ser menor que el ancho de ala b.")
    y0, y1 = 0.5 * (b - tw), 0.5 * (b + tw)
    rects = [(0.0, b, 0.0, tf), (y0, y1, tf, h - tf), (0.0, b, h - tf, h)]
    it_val = (2.0 * b * tf**3 + (h - tf) * tw**3) / 3.0
    formula = "It = (2*b*tf^3 + (h - tf)*tw^3) / 3 (pared delgada abierta sin acuerdos)"
    return _rects_props(
        rects, b, h, it_val, formula, "I", density,
        note="Radios de acuerdo r ignorados (en perfiles laminados IPE/HEA reduce A e Iy ~3-5%).",
    )


def section_box(h: float, b: float, tw: float, tf: float | None = None, density: float = 7850.0) -> dict[str, Any]:
    """Sección cajón hueca rectangular (RHS/SHS de paredes rectas, sin radios exteriores)."""
    tf_eff = tw if tf is None else tf
    _check_pos(h, b, tw, tf_eff)
    if 2.0 * tf_eff >= h or 2.0 * tw >= b:
        raise ValueError("Los espesores duplicados deben ser menores que las dimensiones exteriores.")
    bi, hi = b - 2.0 * tw, h - 2.0 * tf_eff
    area = b * h - bi * hi
    iy = (b * h**3 - bi * hi**3) / 12.0
    iz = (h * b**3 - hi * bi**3) / 12.0
    bm, hm = b - tw, h - tf_eff
    it_val = 2.0 * (bm * hm) ** 2 / (hm / tw + bm / tf_eff)
    formula = "It = 2*((b - tw)*(h - tf))^2 / ((h - tf)/tw + (b - tw)/tf) (Bredt-Batho)"
    return {
        "shape": "BOX",
        "A": area,
        "Iy": iy,
        "Iz": iz,
        "Wel_y": iy / (0.5 * h),
        "Wel_z": iz / (0.5 * b),
        "Wpl_y": 0.25 * (b * h**2 - bi * hi**2),
        "Wpl_z": 0.25 * (h * b**2 - hi * bi**2),
        "It": it_val,
        "It_formula": formula,
        "centroid": {"y": 0.5 * b, "z": 0.5 * h},
        "mass_kg_m": area * density,
        "note": "Esquinas rectas (sin radios exteriores).",
    }


def section_tube(d: float, t: float, density: float = 7850.0) -> dict[str, Any]:
    """Tubo circular hueco (CHS): propiedades exactas analíticas."""
    _check_pos(d, t)
    if 2.0 * t >= d:
        raise ValueError("El doble del espesor (2*t) debe ser menor que el diámetro d.")
    di = d - 2.0 * t
    area = math.pi * (d**2 - di**2) / 4.0
    i_val = math.pi * (d**4 - di**4) / 64.0
    return {
        "shape": "TUBE",
        "A": area,
        "Iy": i_val,
        "Iz": i_val,
        "Wel_y": i_val / (0.5 * d),
        "Wel_z": i_val / (0.5 * d),
        "Wpl_y": (d**3 - di**3) / 6.0,
        "Wpl_z": (d**3 - di**3) / 6.0,
        "It": 2.0 * i_val,
        "It_formula": "It = pi*(d^4 - di^4)/32 (torsión exacta de Saint-Venant)",
        "centroid": {"y": 0.5 * d, "z": 0.5 * d},
        "mass_kg_m": area * density,
    }


def section_angle(h: float, b: float, tw: float, tf: float | None = None, density: float = 7850.0) -> dict[str, Any]:
    """Angular L de alas iguales o desiguales con ejes geométricos y principales."""
    tf_eff = tw if tf is None else tf
    _check_pos(h, b, tw, tf_eff)
    if tw >= b or tf_eff >= h:
        raise ValueError("El espesor de cada ala debe ser menor que la longitud perpendicular.")
    rects = [(0.0, tw, 0.0, h), (tw, b, 0.0, tf_eff)]
    it_val = ((h - 0.5 * tf_eff) * tw**3 + (b - 0.5 * tw) * tf_eff**3) / 3.0
    formula = "It = ((h - tf/2)*tw^3 + (b - tw/2)*tf^3) / 3 (pared delgada abierta sin acuerdos)"
    return _rects_props(
        rects, b, h, it_val, formula, "ANGLE", density, include_principal=True,
        note="Ejes Iy/Iz paralelos a las alas; Iu/Iv y principal_angle_deg corresponden a ejes principales.",
    )


def section_channel(h: float, b: float, tw: float, tf: float, density: float = 7850.0) -> dict[str, Any]:
    """Perfil en U (canal de caras paralelas, sin acuerdos ni inclinación)."""
    _check_pos(h, b, tw, tf)
    if 2.0 * tf >= h or tw >= b:
        raise ValueError("Espesores incompatibles con h y b en sección U.")
    rects = [(0.0, tw, 0.0, h), (tw, b, 0.0, tf), (tw, b, h - tf, h)]
    it_val = (2.0 * (b - 0.5 * tw) * tf**3 + (h - tf) * tw**3) / 3.0
    formula = "It = (2*(b - tw/2)*tf^3 + (h - tf)*tw^3) / 3 (pared delgada abierta)"
    return _rects_props(rects, b, h, it_val, formula, "CHANNEL", density)


def _rect_it(w: float, d: float) -> float:
    a, c = max(w, d), min(w, d)
    r = c / a
    return a * c**3 * (1.0 / 3.0 - 0.21 * r * (1.0 - r**4 / 12.0))


def section_rect(b: float, h: float, density: float = 2500.0) -> dict[str, Any]:
    """Sección rectangular maciza (hormigón o madera)."""
    _check_pos(b, h)
    it_val = _rect_it(b, h)
    formula = "It = a*c^3*(1/3 - 0.21*(c/a)*(1 - (c/a)^4/12)) (Saint-Venant macizo)"
    return _rects_props([(0.0, b, 0.0, h)], b, h, it_val, formula, "RECT", density)


def section_circle(d: float, density: float = 2500.0) -> dict[str, Any]:
    """Sección circular maciza."""
    _check_pos(d)
    area = math.pi * d**2 / 4.0
    i_val = math.pi * d**4 / 64.0
    return {
        "shape": "CIRCLE",
        "A": area,
        "Iy": i_val,
        "Iz": i_val,
        "Wel_y": math.pi * d**3 / 32.0,
        "Wel_z": math.pi * d**3 / 32.0,
        "Wpl_y": d**3 / 6.0,
        "Wpl_z": d**3 / 6.0,
        "It": 2.0 * i_val,
        "It_formula": "It = pi*d^4/32 (torsión exacta de Saint-Venant)",
        "centroid": {"y": 0.5 * d, "z": 0.5 * d},
        "mass_kg_m": area * density,
    }


def section_t(bf: float, hf: float, bw: float, h: float, density: float = 2500.0) -> dict[str, Any]:
    """Sección en T simétrica (alma completa bw×h + dos alas salientes ((bf-bw)/2)×hf); torsión Saint-Venant maciza."""
    _check_pos(bf, hf, bw, h)
    if hf >= h:
        raise ValueError("El canto del ala hf debe ser menor que la altura total h.")
    if bw >= bf:
        raise ValueError("El ancho del alma bw debe ser menor que el ancho del ala bf.")
    y0, y1 = 0.5 * (bf - bw), 0.5 * (bf + bw)
    rects = [(y0, y1, 0.0, h - hf), (0.0, bf, h - hf, h)]
    it_val = _rect_it(bw, h) + 2.0 * _rect_it(0.5 * (bf - bw), hf)
    formula = "It = It_rect(bw, h) + 2*It_rect((bf - bw)/2, hf) (rectángulo mayor + salientes de Saint-Venant)"
    return _rects_props(rects, bf, h, it_val, formula, "T", density)


def section_l(bf: float, hf: float, bw: float, h: float, side: str = "right", density: float = 2500.0) -> dict[str, Any]:
    """Sección de hormigón en L (alma completa bw×h + ala saliente (bf-bw)×hf); torsión Saint-Venant maciza."""
    _check_pos(bf, hf, bw, h)
    if hf >= h:
        raise ValueError("El canto del ala hf debe ser menor que la altura total h.")
    if bw >= bf:
        raise ValueError("El ancho del alma bw debe ser menor que el ancho total bf.")
    if side not in ("left", "right"):
        raise ValueError("side debe ser 'left' o 'right'.")
    if side == "right":
        rects = [(0.0, bw, 0.0, h - hf), (0.0, bf, h - hf, h)]
    else:
        rects = [(bf - bw, bf, 0.0, h - hf), (0.0, bf, h - hf, h)]
    it_val = _rect_it(bw, h) + _rect_it(bf - bw, hf)
    formula = "It = It_rect(bw, h) + It_rect(bf - bw, hf) (rectángulo mayor + saliente de Saint-Venant)"
    return _rects_props(rects, bf, h, it_val, formula, "L", density, include_principal=True)
