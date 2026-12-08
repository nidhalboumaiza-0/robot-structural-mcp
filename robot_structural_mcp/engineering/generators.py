"""Generadores geométricos puros de estructuras típicas (sin COM ni MCP)."""

from __future__ import annotations

import math
from typing import Any, Literal

TrussKind = Literal["pratt", "howe", "warren", "warren_vertical"]


def _pos_list(values: list[float], name: str) -> list[float]:
    if not values or any(v <= 0 for v in values):
        raise ValueError(f"{name} debe contener al menos un valor positivo (> 0).")
    acc = [0.0]
    for v in values:
        acc.append(round(acc[-1] + float(v), 6))
    return acc


def _pos_float(value: float, name: str) -> float:
    if float(value) <= 0:
        raise ValueError(f"{name} debe ser > 0.")
    return float(value)


class _Builder:
    def __init__(self) -> None:
        self.nodes: list[tuple[float, float, float]] = []
        self.bars: list[dict[str, Any]] = []
        self.supports: list[int] = []
        self._node_idx: dict[tuple[float, float, float], int] = {}
        self._edges: set[tuple[int, int]] = set()
        self._sup_set: set[int] = set()

    def node(self, x: float, y: float, z: float, support: bool = False) -> int:
        pt = (round(float(x), 6), round(float(y), 6), round(float(z), 6))
        if pt not in self._node_idx:
            self._node_idx[pt] = len(self.nodes)
            self.nodes.append(pt)
        idx = self._node_idx[pt]
        if support and idx not in self._sup_set:
            self._sup_set.add(idx)
            self.supports.append(idx)
        return idx

    def bar(self, a: int, b: int, role: str) -> None:
        if a == b:
            return
        edge = (min(a, b), max(a, b))
        if edge not in self._edges:
            self._edges.add(edge)
            self.bars.append({"start": a, "end": b, "role": role})

    def result(self, panels: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {"nodes": self.nodes, "bars": self.bars, "supports": self.supports}
        if panels is not None:
            out["panels"] = panels
        return out


def generate_frame_3d(spans_x: list[float], spans_y: list[float], storey_heights: list[float]) -> dict[str, Any]:
    """Genera un pórtico espacial regular de nudos, pilares y vigas."""
    xs = _pos_list(spans_x, "spans_x")
    ys = _pos_list(spans_y, "spans_y")
    zs = _pos_list(storey_heights, "storey_heights")
    b = _Builder()
    grid: dict[tuple[int, int, int], int] = {}
    for k, z in enumerate(zs):
        for j, y in enumerate(ys):
            for i, x in enumerate(xs):
                grid[(i, j, k)] = b.node(x, y, z, support=(k == 0))
    nx, ny, nz = len(xs), len(ys), len(zs)
    for k in range(nz - 1):
        for j in range(ny):
            for i in range(nx):
                b.bar(grid[(i, j, k)], grid[(i, j, k + 1)], "column")
    for k in range(1, nz):
        for j in range(ny):
            for i in range(nx - 1):
                b.bar(grid[(i, j, k)], grid[(i + 1, j, k)], "beam")
        for i in range(nx):
            for j in range(ny - 1):
                b.bar(grid[(i, j, k)], grid[(i, j + 1, k)], "beam")
    return b.result()


def _merge_fractions(fracs: list[float], tol: float = 1e-4) -> list[float]:
    out: list[float] = []
    for f in sorted(fracs):
        if not out or abs(f - out[-1]) > tol:
            out.append(f)
    return out


def generate_portal_frame(
    span: float,
    eaves_height: float,
    bay_spacing: float,
    n_bays: int,
    ridge_height: float | None = None,
    roof_pitch_deg: float | None = None,
    purlin_spacing: float | None = None,
    wall_rail_spacing: float | None = None,
    haunch_length: float | None = None,
) -> dict[str, Any]:
    """Genera una nave industrial de pórticos a dos aguas con correas, carriles y cartelas opcionales."""
    span = _pos_float(span, "span")
    eaves = _pos_float(eaves_height, "eaves_height")
    bay = _pos_float(bay_spacing, "bay_spacing")
    if int(n_bays) < 1:
        raise ValueError("n_bays debe ser >= 1.")
    n_bays = int(n_bays)
    if (ridge_height is None) == (roof_pitch_deg is None):
        raise ValueError("Indica exactamente uno de: ridge_height o roof_pitch_deg.")
    if roof_pitch_deg is not None:
        if not (0.0 < float(roof_pitch_deg) < 89.0):
            raise ValueError("roof_pitch_deg debe estar entre 0 y 89 grados.")
        ridge = eaves + (span / 2.0) * math.tan(math.radians(float(roof_pitch_deg)))
    else:
        assert ridge_height is not None
        ridge = _pos_float(ridge_height, "ridge_height")
    if ridge <= eaves:
        raise ValueError("ridge_height debe ser mayor que eaves_height en un pórtico a dos aguas.")

    col_fracs = [0.0, 1.0]
    if wall_rail_spacing is not None:
        ws = _pos_float(wall_rail_spacing, "wall_rail_spacing")
        n_rail = max(1, math.ceil(eaves / ws))
        col_fracs = [k / n_rail for k in range(n_rail + 1)]

    raf_fracs = [0.0, 1.0]
    purlin_fracs: list[float] = []
    if haunch_length is not None:
        hl = _pos_float(haunch_length, "haunch_length")
        if hl >= span / 2.0:
            raise ValueError("haunch_length debe ser menor que la semiluz (span / 2).")
        raf_fracs.append(hl / (span / 2.0))
    if purlin_spacing is not None:
        ps = _pos_float(purlin_spacing, "purlin_spacing")
        rafter_len = math.hypot(span / 2.0, ridge - eaves)
        n_pur = max(1, math.ceil(rafter_len / ps))
        purlin_fracs = [k / n_pur for k in range(1, n_pur + 1)]
        raf_fracs.extend(purlin_fracs)
    raf_fracs = _merge_fractions(raf_fracs)

    b = _Builder()
    frame_nodes: list[dict[str, list[int]]] = []
    for j in range(n_bays + 1):
        y = j * bay
        left_col = [b.node(0.0, y, t * eaves, support=(t == 0.0)) for t in col_fracs]
        right_col = [b.node(span, y, t * eaves, support=(t == 0.0)) for t in col_fracs]
        for u, v in zip(left_col, left_col[1:]):
            b.bar(u, v, "column")
        for u, v in zip(right_col, right_col[1:]):
            b.bar(u, v, "column")

        left_raf = [b.node(t * (span / 2.0), y, eaves + t * (ridge - eaves)) for t in raf_fracs]
        right_raf = [b.node(span - t * (span / 2.0), y, eaves + t * (ridge - eaves)) for t in raf_fracs]
        for u, v in zip(left_raf, left_raf[1:]):
            b.bar(u, v, "rafter")
        for u, v in zip(right_raf, right_raf[1:]):
            b.bar(u, v, "rafter")
        frame_nodes.append({"lc": left_col, "rc": right_col, "lr": left_raf, "rr": right_raf})

    for j in range(n_bays):
        cur, nxt = frame_nodes[j], frame_nodes[j + 1]
        for idx in range(1, len(col_fracs) - 1):
            b.bar(cur["lc"][idx], nxt["lc"][idx], "wall_rail")
            b.bar(cur["rc"][idx], nxt["rc"][idx], "wall_rail")
        b.bar(cur["lc"][-1], nxt["lc"][-1], "beam")
        b.bar(cur["rc"][-1], nxt["rc"][-1], "beam")
        if purlin_fracs:
            for pf in purlin_fracs:
                idx = min(range(len(raf_fracs)), key=lambda m: abs(raf_fracs[m] - pf))
                b.bar(cur["lr"][idx], nxt["lr"][idx], "purlin")
                if abs(raf_fracs[idx] - 1.0) > 1e-4:
                    b.bar(cur["rr"][idx], nxt["rr"][idx], "purlin")
        else:
            b.bar(cur["lr"][-1], nxt["lr"][-1], "beam")
    return b.result()


def generate_truss(
    truss_type: TrussKind,
    span: float,
    height: float,
    n_panels: int,
    roof_slope: float = 0.0,
) -> dict[str, Any]:
    """Genera una cercha plana en el plano XZ (Pratt, Howe, Warren o Warren con montantes)."""
    span = _pos_float(span, "span")
    height = _pos_float(height, "height")
    n = int(n_panels)
    if n < 2:
        raise ValueError("n_panels debe ser >= 2.")
    slope = float(roof_slope)
    if not (0.0 <= slope < 60.0):
        raise ValueError("roof_slope debe estar en [0, 60) grados.")
    tan_s = math.tan(math.radians(slope))
    dx = span / n

    def top_z(x: float) -> float:
        return height + min(x, span - x) * tan_s

    b = _Builder()
    bot = [b.node(i * dx, 0.0, 0.0, support=(i in (0, n))) for i in range(n + 1)]
    if truss_type in ("pratt", "howe"):
        top = {i: b.node(i * dx, 0.0, top_z(i * dx)) for i in range(1, n)}
        for i in range(n):
            b.bar(bot[i], bot[i + 1], "chord_bottom")
        for i in range(1, n - 1):
            b.bar(top[i], top[i + 1], "chord_top")
        for i in range(1, n):
            b.bar(bot[i], top[i], "vertical")
        b.bar(bot[0], top[1], "diagonal")
        b.bar(top[n - 1], bot[n], "diagonal")
        for i in range(1, n - 1):
            left_half = i < n / 2.0
            down_to_mid = left_half if truss_type == "pratt" else not left_half
            b.bar(top[i], bot[i + 1], "diagonal") if down_to_mid else b.bar(bot[i], top[i + 1], "diagonal")
        return b.result()

    if truss_type == "warren":
        top_w = [b.node((i + 0.5) * dx, 0.0, top_z((i + 0.5) * dx)) for i in range(n)]
        for i in range(n):
            b.bar(bot[i], bot[i + 1], "chord_bottom")
        for i in range(n - 1):
            b.bar(top_w[i], top_w[i + 1], "chord_top")
        for i in range(n):
            b.bar(bot[i], top_w[i], "diagonal")
            b.bar(top_w[i], bot[i + 1], "diagonal")
        return b.result()

    if truss_type == "warren_vertical":
        mid = [b.node((i + 0.5) * dx, 0.0, 0.0) for i in range(n)]
        top_v = [b.node((i + 0.5) * dx, 0.0, top_z((i + 0.5) * dx)) for i in range(n)]
        for i in range(n):
            b.bar(bot[i], mid[i], "chord_bottom")
            b.bar(mid[i], bot[i + 1], "chord_bottom")
            b.bar(mid[i], top_v[i], "vertical")
            b.bar(bot[i], top_v[i], "diagonal")
            b.bar(top_v[i], bot[i + 1], "diagonal")
        for i in range(n - 1):
            b.bar(top_v[i], top_v[i + 1], "chord_top")
        return b.result()

    raise ValueError(f"Tipo de cercha no soportado: '{truss_type}'.")


def _parse_grid_line(spec: str, nx: int, ny: int) -> tuple[str, int]:
    cleaned = spec.strip().upper().replace("=", ":")
    parts = cleaned.split(":")
    if len(parts) != 2 or parts[0] not in ("X", "Y") or not parts[1].isdigit():
        raise ValueError(f"Eje de muro inválido '{spec}'. Usa formato 'X:0' o 'Y:1'.")
    idx = int(parts[1])
    limit = nx if parts[0] == "X" else ny
    if idx < 0 or idx >= limit:
        raise ValueError(f"Índice de eje '{spec}' fuera de rango [0, {limit - 1}].")
    return parts[0], idx


def generate_building(
    spans_x: list[float],
    spans_y: list[float],
    storey_heights: list[float],
    slab_thickness: str | None = None,
    wall_grid_lines: list[str] | None = None,
    wall_thickness: str | None = None,
) -> dict[str, Any]:
    """Genera un edificio completo (pórtico 3D + losas por planta y muros por ejes opcionales)."""
    out = generate_frame_3d(spans_x, spans_y, storey_heights)
    xs = _pos_list(spans_x, "spans_x")
    ys = _pos_list(spans_y, "spans_y")
    zs = _pos_list(storey_heights, "storey_heights")
    panels: list[dict[str, Any]] = []
    if slab_thickness is not None:
        for k in range(1, len(zs)):
            for i in range(len(xs) - 1):
                for j in range(len(ys) - 1):
                    verts = [(xs[i], ys[j], zs[k]), (xs[i + 1], ys[j], zs[k]), (xs[i + 1], ys[j + 1], zs[k]), (xs[i], ys[j + 1], zs[k])]
                    panels.append({"vertices": verts, "role": "slab", "thickness": slab_thickness, "storey": k})
    if wall_grid_lines:
        if not wall_thickness:
            raise ValueError("wall_grid_lines requiere indicar wall_thickness.")
        for spec in wall_grid_lines:
            axis, idx = _parse_grid_line(spec, len(xs), len(ys))
            for k in range(len(zs) - 1):
                if axis == "X":
                    x = xs[idx]
                    for j in range(len(ys) - 1):
                        verts = [(x, ys[j], zs[k]), (x, ys[j + 1], zs[k]), (x, ys[j + 1], zs[k + 1]), (x, ys[j], zs[k + 1])]
                        panels.append({"vertices": verts, "role": "wall", "thickness": wall_thickness, "storey": k + 1})
                else:
                    y = ys[idx]
                    for i in range(len(xs) - 1):
                        verts = [(xs[i], y, zs[k]), (xs[i + 1], y, zs[k]), (xs[i + 1], y, zs[k + 1]), (xs[i], y, zs[k + 1])]
                        panels.append({"vertices": verts, "role": "wall", "thickness": wall_thickness, "storey": k + 1})
    out["panels"] = panels
    return out
