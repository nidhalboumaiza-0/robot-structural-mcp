"""Resultados EF en paneles (esfuerzos, desplazamientos, tensiones top/bottom, diseño) y cortes integrados (7.2)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.api import unverified
from ...core.connection import on_robot
from ...core.formatting import num, page, window
from ...core.geometry import GEO_TOL
from ...core.schema import READ_ONLY, Cases, Limit, Offset
from ...core.session import Session
from ...engineering.stress_cut import idw_interpolate, integrate_panel_cut, point_on_polygon_3d, sample_segment_3d
from ..geometry._poly import panel_contour_vertices, plane_basis
from .common import _cases, _results

Point3D = Annotated[list[float], Field(min_length=3, max_length=3)]

_FE_HINT = "Consulta los resultados EF o diagramas de corte directamente en Robot (Resultados > Mapas/Cortes en paneles)."
_LAYER_MAP = {
    "middle": "I_FLT_MIDDLE",
    "upper": "I_FLT_UPPER",
    "lower": "I_FLT_LOWER",
    "abs_max": "I_FLT_ABSOLUTE_MAXIMUM",
}


def _fe_params(s: Session, panel_num: int, case_num: int, layer: str, dir_x: tuple[float, float, float] | None) -> Any:
    om = s.om
    ct = unverified("IRobotComponentType.I_CT_FE_RESULT_PARAMS", lambda: om.IRobotComponentType.I_CT_FE_RESULT_PARAMS, _FE_HINT)  # API: unverified
    params = om.IRobotFeResultParams(s.app.CmpntFactory.Create(ct))
    params.Panel = int(panel_num)
    params.Case = int(case_num)
    flt_name = _LAYER_MAP[layer]
    flt = unverified(f"IRobotFeLayerType.{flt_name}", lambda: getattr(om.IRobotFeLayerType, flt_name), _FE_HINT)  # API: unverified
    params.Layer = flt
    if dir_x is not None:
        vec_t = unverified(
            "IRobotObjLocalXDirDefinitionType.I_OLXDDT_VECTOR",
            lambda: om.IRobotObjLocalXDirDefinitionType.I_OLXDDT_VECTOR,  # API: unverified
            _FE_HINT,
        )
        params.SetDirX(vec_t, float(dir_x[0]), float(dir_x[1]), float(dir_x[2]))
    return params


def _panel_basis(verts: list[tuple[float, float, float]], dir_x: tuple[float, float, float] | None) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    _, normal, _, _ = plane_basis(verts)
    dx, dy, dz = dir_x if dir_x is not None else ((1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0))
    dot_n = dx * normal[0] + dy * normal[1] + dz * normal[2]
    px, py, pz = dx - dot_n * normal[0], dy - dot_n * normal[1], dz - dot_n * normal[2]
    plen = math.sqrt(px * px + py * py + pz * pz)
    if plen <= 1e-9:
        px, py, pz = 0.0, 1.0, 0.0
        plen = 1.0
    u = (px / plen, py / plen, pz / plen)
    v = (
        normal[1] * u[2] - normal[2] * u[1],
        normal[2] * u[0] - normal[0] * u[2],
        normal[0] * u[1] - normal[1] * u[0],
    )
    return u, v, normal


def _panel_mesh_nodes(s: Session, panel_obj: Any, verts: list[tuple[float, float, float]]) -> list[tuple[int, int, tuple[float, float, float]]]:
    """Devuelve [(element_id, node_id, (x,y,z))] pertenecientes al panel."""
    samples: list[tuple[int, int, tuple[float, float, float]]] = []
    seen_nodes: set[int] = set()
    # Intentar leer malla asignada al panel (IRobotObjPartMain.FiniteElems)
    try:
        fe_text = str(unverified("IRobotObjPartMain.FiniteElems", lambda: panel_obj.Main.FiniteElems, _FE_HINT) or "")  # API: unverified
    except Exception:
        fe_text = ""
    if fe_text.strip():
        try:
            fe_sel = s.structure.Selections.Create(s.om.IRobotObjectType.I_OT_FINITE_ELEMENT)  # API: unverified
            fe_sel.FromText(fe_text)
            fe_srv = s.structure.FiniteElems
            nodes_srv = s.structure.Nodes
            for i in range(1, int(fe_sel.Count) + 1):
                fe_id = int(fe_sel.Get(i))
                fe = s.om.IRobotFiniteElement(fe_srv.Get(fe_id))
                fnodes = fe.Nodes
                for j in range(1, int(fnodes.Count) + 1):
                    nid = int(fnodes.Get(j))
                    if nid in seen_nodes:
                        continue
                    seen_nodes.add(nid)
                    nd = s.om.IRobotNode(nodes_srv.Get(nid))
                    samples.append((fe_id, nid, (float(nd.X), float(nd.Y), float(nd.Z))))
        except Exception:
            samples.clear()
            seen_nodes.clear()

    if samples:
        return samples

    # Respaldo geométrico: nudos del modelo contenidos dentro/borde del contorno del panel
    xs, ys, zs = [p[0] for p in verts], [p[1] for p in verts], [p[2] for p in verts]
    bx0, bx1 = min(xs) - GEO_TOL, max(xs) + GEO_TOL
    by0, by1 = min(ys) - GEO_TOL, max(ys) + GEO_TOL
    bz0, bz1 = min(zs) - GEO_TOL, max(zs) + GEO_TOL
    all_nodes = s.structure.Nodes.GetAll()
    for i in range(1, int(all_nodes.Count) + 1):
        nd = s.om.IRobotNode(all_nodes.Get(i))
        pt = (float(nd.X), float(nd.Y), float(nd.Z))
        if not (bx0 <= pt[0] <= bx1 and by0 <= pt[1] <= by1 and bz0 <= pt[2] <= bz1):
            continue
        ok, _ = point_on_polygon_3d(pt, verts, GEO_TOL)
        if ok:
            samples.append((0, int(nd.Number), pt))
    return samples


def _read_fe_sample(
    s: Session,
    fe_srv: Any,
    params: Any,
    panel_num: int,
    eid: int,
    nid: int,
    layer: str,
    *,
    include_stresses: bool,
    include_reinforcement: bool,
) -> dict[str, Any]:
    om = s.om
    params.Element = int(eid)
    params.Node = int(nid)
    det = fe_srv.Detailed(params)
    out: dict[str, Any] = {
        "MXX": float(det.MXX) / 1e3, "MYY": float(det.MYY) / 1e3, "MXY": float(det.MXY) / 1e3,
        "NXX": float(det.NXX) / 1e3, "NYY": float(det.NYY) / 1e3, "NXY": float(det.NXY) / 1e3,
        "QXX": float(det.QXX) / 1e3, "QYY": float(det.QYY) / 1e3,
        "UX": float(det.UXX) * 1e3, "UY": float(det.UYY) * 1e3, "WNORM": float(det.WNorm) * 1e3,
        "SXX": float(det.SXX) / 1e6, "SYY": float(det.SYY) / 1e6, "SXY": float(det.SXY) / 1e6,
    }
    try:
        prn = fe_srv.Principal(params)
        out["UGX"], out["UGY"], out["UGZ"] = float(prn.UGX) * 1e3, float(prn.UGY) * 1e3, float(prn.UGZ) * 1e3
    except Exception:
        pass
    try:
        cpx = fe_srv.Complex(params)
        out["MXX_TOP"], out["MXX_BOTTOM"] = float(cpx.MXX_TOP) / 1e3, float(cpx.MXX_BOTTOM) / 1e3
        out["MYY_TOP"], out["MYY_BOTTOM"] = float(cpx.MYY_TOP) / 1e3, float(cpx.MYY_BOTTOM) / 1e3
    except Exception:
        pass
    if include_stresses:
        orig_layer = params.Layer
        for tag, flt_name in (("TOP", "I_FLT_UPPER"), ("BOTTOM", "I_FLT_LOWER")):
            try:
                params.Layer = unverified(f"IRobotFeLayerType.{flt_name}", lambda n=flt_name: getattr(om.IRobotFeLayerType, n), _FE_HINT)  # API: unverified
                sd = fe_srv.Detailed(params)
                out[f"SXX_{tag}"], out[f"SYY_{tag}"], out[f"SXY_{tag}"] = float(sd.SXX) / 1e6, float(sd.SYY) / 1e6, float(sd.SXY) / 1e6
            except Exception:
                pass
        params.Layer = orig_layer
    if include_reinforcement:
        try:
            rf = fe_srv.Reinforcement(eid or panel_num, nid)
            if not bool(rf.CalcError):
                out["AX_TOP"], out["AX_BOTTOM"] = float(rf.AX_TOP) * 1e4, float(rf.AX_BOTTOM) * 1e4
                out["AY_TOP"], out["AY_BOTTOM"] = float(rf.AY_TOP) * 1e4, float(rf.AY_BOTTOM) * 1e4
        except Exception:
            pass
    _ = layer
    return out


def _panel_extremes(rows: list[tuple[int, int, tuple[float, float, float], dict[str, Any]]]) -> dict[str, Any]:
    if not rows:
        return {}
    keys = [k for k in rows[0][3] if isinstance(rows[0][3][k], (int, float))]
    out: dict[str, Any] = {}
    for k in keys:
        best_hi = max(rows, key=lambda r: r[3][k])
        best_lo = min(rows, key=lambda r: r[3][k])
        digits = 4 if k.startswith(("U", "W")) else 3
        out[k] = {
            "max": {"value": num(best_hi[3][k], digits), "node": best_hi[1], "element": best_hi[0], "xyz": [num(c, 4) for c in best_hi[2]]},
            "min": {"value": num(best_lo[3][k], digits), "node": best_lo[1], "element": best_lo[0], "xyz": [num(c, 4) for c in best_lo[2]]},
        }
    return out


def _work_panel_results(
    s: Session,
    cases: str,
    selection: str | None,
    points: list[Point3D] | None,
    layer: str,
    local_dir_x: tuple[float, float, float] | None,
    include_stresses: bool,
    include_reinforcement: bool,
    limit: int,
    offset: Offset,
) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases, strict=True)
    panel_sel = s.select(s.om.IRobotObjectType.I_OT_PANEL, selection)
    total = int(panel_sel.Count)
    if total == 0:
        raise ToolError("No hay paneles en la selección; consulta robot_list_panels.")

    objs = s.structure.Objects
    panel_geoms: dict[int, tuple[Any, list[tuple[float, float, float]]]] = {}
    for i in range(1, total + 1):
        pnum = int(panel_sel.Get(i))
        pobj = s.om.IRobotObjObject(objs.Get(pnum))
        verts = panel_contour_vertices(pobj, s.om)
        if len(verts) >= 3:
            panel_geoms[pnum] = (pobj, verts)

    # Validar que todos los puntos solicitados están en alguno de los paneles seleccionados
    pt_targets: list[tuple[tuple[float, float, float], int]] = []
    if points:
        for pt in points:
            t3 = (float(pt[0]), float(pt[1]), float(pt[2]))
            host = next((pid for pid, (_, vs) in panel_geoms.items() if point_on_polygon_3d(t3, vs, GEO_TOL)[0]), None)
            if host is None:
                raise ToolError(f"El punto {list(t3)} no pertenece a ningún panel seleccionado (tolerancia {GEO_TOL} m).")
            pt_targets.append((t3, host))

    fe_srv = res.FiniteElems
    indexes = window(total, offset, limit)
    paged_ids = [int(panel_sel.Get(i)) for i in indexes]
    for _, host_pid in pt_targets:
        if host_pid not in paged_ids:
            paged_ids.append(host_pid)

    panel_entries: list[dict[str, Any]] = []
    field_by_panel_case: dict[tuple[int, int], list[tuple[tuple[float, float, float], dict[str, float]]]] = {}
    for pid in paged_ids:
        if pid not in panel_geoms:
            continue
        pobj, verts = panel_geoms[pid]
        mesh_nodes = _panel_mesh_nodes(s, pobj, verts)
        if not mesh_nodes:
            raise ToolError(f"El panel {pid} no tiene malla de elementos finitos o nudos calculados.")
        u_ax, v_ax, n_ax = _panel_basis(verts, local_dir_x)
        by_case = []
        for c in case_list:
            cid = c["number"]
            params = _fe_params(s, pid, cid, layer, local_dir_x)
            samples = [
                (eid, nid, xyz, _read_fe_sample(s, fe_srv, params, pid, eid, nid, layer, include_stresses=include_stresses, include_reinforcement=include_reinforcement))
                for eid, nid, xyz in mesh_nodes
            ]
            field_by_panel_case[(pid, cid)] = [(xyz, {k: float(v) for k, v in d.items() if isinstance(v, (int, float))}) for _, _, xyz, d in samples]
            by_case.append({"case": cid, "extremes": _panel_extremes(samples)})
        panel_entries.append(
            {
                "panel": pid,
                "nodes_sampled": len(mesh_nodes),
                "coordinate_system": {
                    "type": "panel_local_custom" if local_dir_x else "panel_local",
                    "local_x": [num(x, 4) for x in u_ax],
                    "local_y": [num(x, 4) for x in v_ax],
                    "normal": [num(x, 4) for x in n_ax],
                    "layer": layer,
                },
                "by_case": by_case,
            }
        )

    at_points = []
    for t3, host_pid in pt_targets:
        pt_cases = []
        for c in case_list:
            cid = c["number"]
            interp = idw_interpolate(t3, field_by_panel_case[(host_pid, cid)])
            pt_cases.append({"case": cid, "values": {k: num(v, 4 if k.startswith(("U", "W")) else 3) for k, v in interp.items()}})
        at_points.append({"point": [num(x, 4) for x in t3], "panel": host_pid, "by_case": pt_cases})

    return {
        "results_status": status,
        "cases": case_list,
        "units": {"moments": "kN·m/m", "forces": "kN/m", "stresses": "MPa", "displacements": "mm", "reinforcement": "cm²/m"},
        **page(total, offset, limit, panel_entries[: len(indexes)]),
        **({"at_points": at_points} if at_points else {}),
    }


async def robot_get_panel_results(
    cases: Cases,
    selection: Annotated[str | None, Field(description="Paneles: '100', '1to10'. Omitir = todos.")] = None,
    points: Annotated[list[Point3D] | None, Field(description="Puntos 3D [x, y, z] sobre el panel donde interpolar resultados EF.")] = None,
    layer: Annotated[Literal["middle", "upper", "lower", "abs_max"], Field(description="Capa EF de evaluación.")] = "middle",
    local_dir_x: Annotated[tuple[float, float, float] | None, Field(description="Vector opcional para eje local x del resultado FE.")] = None,
    include_stresses: Annotated[bool, Field(description="true = incluye tensiones en caras superior (upper) e inferior (lower).")] = True,
    include_reinforcement: Annotated[bool, Field(description="true = intenta leer armadura teórica FE si fue calculada.")] = False,
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Resultados EF completos en paneles (momentos, axiles, cortantes, desplazamientos, tensiones top/bottom y diseño) con ubicación por panel y puntos concretos."""
    return await on_robot(
        lambda s: _work_panel_results(s, cases, selection, points, layer, local_dir_x, include_stresses, include_reinforcement, limit, offset)
    )


def _work_cut_forces(
    s: Session,
    panel: int,
    start: Point3D,
    end: Point3D,
    cases: str,
    samples: int,
) -> dict[str, Any]:
    res, status = _results(s)
    case_list = _cases(s, cases, strict=True)
    if not s.structure.Objects.Exist(panel):
        raise ToolError(f"No existe el panel {panel}. Consulta robot_list_panels.")
    pobj = s.om.IRobotObjObject(s.structure.Objects.Get(panel))
    verts = panel_contour_vertices(pobj, s.om)
    if len(verts) < 3:
        raise ToolError(f"El panel {panel} no tiene contorno válido.")
    p1, p2 = (float(start[0]), float(start[1]), float(start[2])), (float(end[0]), float(end[1]), float(end[2]))
    ok1, d1 = point_on_polygon_3d(p1, verts, GEO_TOL)
    ok2, d2 = point_on_polygon_3d(p2, verts, GEO_TOL)
    if not ok1 or not ok2:
        raise ToolError(f"Los puntos de corte deben pertenecer al panel {panel} (desviaciones {num(d1, 4)} m, {num(d2, 4)} m; tol={GEO_TOL} m).")
    pts, s_vals, length = sample_segment_3d(p1, p2, samples)
    if length <= GEO_TOL:
        raise ToolError("Los extremos de la línea de corte coinciden (longitud nula).")
    mesh_nodes = _panel_mesh_nodes(s, pobj, verts)
    if not mesh_nodes:
        raise ToolError(f"El panel {panel} no tiene malla de elementos finitos o nudos calculados.")
    u_ax, v_ax, n_ax = _panel_basis(verts, None)
    dvec = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    cut_local = (
        dvec[0] * u_ax[0] + dvec[1] * u_ax[1] + dvec[2] * u_ax[2],
        dvec[0] * v_ax[0] + dvec[1] * v_ax[1] + dvec[2] * v_ax[2],
    )

    fe_srv = res.FiniteElems
    by_case = []
    for c in case_list:
        cid = c["number"]
        params = _fe_params(s, panel, cid, "middle", None)
        fe_samples = [
            (xyz, {k: float(v) for k, v in _read_fe_sample(s, fe_srv, params, panel, eid, nid, "middle", include_stresses=False, include_reinforcement=False).items() if k in ("NXX", "NYY", "NXY", "QXX", "QYY", "MXX", "MYY", "MXY")})
            for eid, nid, xyz in mesh_nodes
        ]
        line_vals = [idw_interpolate(pt, fe_samples) for pt in pts]
        by_case.append({"case": cid, **integrate_panel_cut(s_vals, line_vals, cut_local)})

    return {
        "results_status": status,
        "method": "python_fe_line_integration",
        "api_limitation": (
            "IRobotFeResultServer.Reduced solo admite cortes predefinidos (IRobotFeResultReducedCutPosition) y "
            "PanelCuts gestiona cortes gráficos; la integración entre dos puntos arbitrarios se calcula en Python sobre los resultados FE locales."
        ),
        "panel": panel,
        "coordinate_system": {"type": "panel_local", "local_x": [num(x, 4) for x in u_ax], "local_y": [num(x, 4) for x in v_ax], "normal": [num(x, 4) for x in n_ax]},
        "cut": {"start": list(p1), "end": list(p2), "length_m": num(length, 4), "samples": samples},
        "by_case": by_case,
    }


async def robot_get_cut_forces(
    panel: Annotated[int, Field(ge=1, description="Número de panel o muro donde realizar el corte.")],
    start: Annotated[Point3D, Field(description="Punto inicial [x, y, z] del corte sobre el panel (m).")],
    end: Annotated[Point3D, Field(description="Punto final [x, y, z] del corte sobre el panel (m).")],
    cases: Cases,
    samples: Annotated[int, Field(ge=5, le=101, description="Puntos de integración por trapecios a lo largo del corte.")] = 21,
) -> dict[str, Any]:
    """Integra esfuerzos FE (N, V en el plano, V transversal, M fuera del plano, M torsor y M en el plano) a lo largo de una línea de corte."""
    return await on_robot(lambda s: _work_cut_forces(s, panel, start, end, cases, samples))


def register_panel_results(mcp: MCPServer) -> None:
    """Registra robot_get_panel_results y robot_get_cut_forces."""
    mcp.tool(name="robot_get_panel_results", title="Resultados EF detallados en paneles", annotations=READ_ONLY)(robot_get_panel_results)
    mcp.tool(name="robot_get_cut_forces", title="Esfuerzos reducidos integrados en corte de panel", annotations=READ_ONLY)(robot_get_cut_forces)
