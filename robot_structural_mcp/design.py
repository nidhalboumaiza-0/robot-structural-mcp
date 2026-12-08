"""Cuantías de acero requeridas en vigas y columnas rectangulares de hormigón según ACI 318-19. Solo lectura.

Robot da los esfuerzos de las combinaciones; aquí se dimensiona a mano, como en una hoja de cálculo:
  Vigas     flexión simple (bloque de Whitney, φ = 0.9), As mín §9.6.1.2, ρ máx 0.025 §18.6.3.1
  Columnas  flexocompresión por compatibilidad de deformaciones, φ según §21.2.2, biaxial por el
            contorno lineal Mx/φMnx + My/φMny ≤ 1 (conservador), ρ entre 1 % y 6 % (§18.7.4.1)
  Cortante  Vc = (0.17·√f'c + Nu/(6·Ag))·b·d (§22.5.5.1), φ = 0.75, Vs ≤ 0.66·√f'c·b·d
Unidades internas: N, mm, MPa. No hace diseño por capacidad (cortante por momentos probables,
columna fuerte-viga débil) ni esbeltez: son pasos del ingeniero sobre estos resultados.
"""

from __future__ import annotations

import math
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from .results import _check_budget, _cases, _results
from .core.connection import on_robot
from .core.formatting import enum_name, num, page, window
from .core.geometry import is_column
from .core.labels import section_item
from .core.schema import READ_ONLY, Cases, Limit, Offset, SectionFilter, Selection, StoreyFilter, StructuralTypeFilter
from .core.session import Session, bar_selection
from .engineering.aci318 import RHO_MAX_BEAM, RHO_MAX_COLUMN, beam_steel, column_utilization, required_rho, shear_steel
from .engineering.spectral import ForceVec, beam_spectral_bounds, column_spectral_demands, split_station_forces


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_check_rc_members", title="Cuantías de vigas y columnas (ACI 318-19)", annotations=READ_ONLY)
    async def robot_check_rc_members(
        cases: Cases,
        fc_mpa: Annotated[float, Field(ge=17, le=80, description="Resistencia del hormigón f'c en MPa (dato del proyecto).")],
        fy_mpa: Annotated[float, Field(ge=240, le=550, description="Fluencia del acero longitudinal fy en MPa (dato del proyecto).")],
        fyt_mpa: Annotated[float | None, Field(ge=240, le=550, description="Fluencia de los estribos. Omitir = fy.")] = None,
        cover_cm: Annotated[float, Field(gt=2, le=15, description="Distancia de la cara al centro de las barras longitudinales (cm).")] = 6.0,
        bars_per_face: Annotated[int, Field(ge=2, le=8, description="Barras por cara en columnas (3 = 8 barras en total).")] = 3,
        selection: Selection = None,
        section: SectionFilter = None,
        storey: StoreyFilter = None,
        structural_type: StructuralTypeFilter = None,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        """Acero longitudinal y transversal requerido en vigas y columnas rectangulares de hormigón (ACI 318-19).

        Pasa las combinaciones últimas (ULS), p. ej. las de robot_create_nec_combinations; un caso
        espectral suelto no sirve (sus esfuerzos no tienen signo). En combinaciones que incluyen casos
        espectrales (DYNAMIC_SPECTRAL), descompone cada estación en parte estática + |factor|·|espectral|
        y evalúa las 8 combinaciones de signo (±P, ±My, ±Mz) en columnas y el peor signo de momento y
        cortante en vigas. Devuelve {results_status, cases, materials, summary:{checked, failing,
        skipped}, total, count, offset, has_more, next_offset?, items:[…]}. Viga: {bar, kind:'BEAM',
        section, b_cm, h_cm, d_cm, flexure:{mu_neg_knm, mu_pos_knm, as_top_cm2, as_bottom_cm2,
        as_min_cm2, rho_top, rho_bottom}, shear:{vu_kn, phi_vc_kn, av_s_cm2_m, av_s_min_cm2_m}, ok,
        problems}. Columna: {bar, kind:'COLUMN', section, b_cm, h_cm, governs:{case, x, pu_kn, muy_knm,
        muz_knm, signs?}, rho_required, as_required_cm2, shear_y, shear_z, ok, problems}. As_top/bottom:
        la mayor entre la requerida y la mínima. av_s en cm²/m (área de todas las ramas por metro).
        Momentos en los nudos (no a la cara del apoyo: conservador). Secciones no rectangulares o no
        de hormigón (p. ej. dobles T prefabricadas) se omiten en 'skipped'. Una barra sin tipo
        estructural se clasifica por su geometría (kind_from_geometry: más vertical que horizontal,
        > 45°, es columna; ≤ 45°, viga). No incluye diseño por capacidad ni esbeltez.
        """
        fyt = fyt_mpa or fy_mpa
        cover = cover_cm * 10

        def work(s: Session) -> dict[str, Any]:
            om = s.om
            res, status = _results(s)
            case_list = _cases(s, cases, strict=True)
            cases_server = s.structure.Cases
            case_plans: list[tuple[int, list[tuple[int, float]] | None, list[tuple[int, float]] | None]] = []
            source_cases: set[int] = set()
            for c in case_list:
                num_c = c["number"]
                robot_case = cases_server.Get(num_c)
                if enum_name(robot_case.Type) == "COMBINATION":
                    mngr = om.IRobotCaseCombination(robot_case).CaseFactors
                    non_spec: list[tuple[int, float]] = []
                    spec: list[tuple[int, float]] = []
                    for j in range(1, mngr.Count + 1):
                        cf = mngr.Get(j)
                        sub_num = int(cf.CaseNumber)
                        factor = float(cf.Factor)
                        sub_type = enum_name(cases_server.Get(sub_num).AnalizeType) if cases_server.Exist(sub_num) else ""
                        if sub_type == "DYNAMIC_SPECTRAL":
                            spec.append((sub_num, factor))
                        else:
                            non_spec.append((sub_num, factor))
                    if spec:
                        case_plans.append((num_c, non_spec, spec))
                        source_cases.update(n for n, _ in non_spec)
                        source_cases.update(n for n, _ in spec)
                        continue
                case_plans.append((num_c, None, None))
                source_cases.add(num_c)

            col = s.structure.Bars.GetMany(bar_selection(s, selection, section, storey, structural_type))
            total = col.Count
            indexes = window(total, offset, limit)
            _check_budget(len(indexes), len(source_cases) * 5, "barras")
            forces = res.Bars.Forces
            force_cache: dict[tuple[int, int, float], ForceVec] = {}

            def read_vec(bar_num: int, case_num: int, x: float) -> ForceVec:
                key = (bar_num, case_num, x)
                if key not in force_cache:
                    f = forces.Value(bar_num, case_num, x)
                    force_cache[key] = (float(f.FX), float(f.FY), float(f.FZ), float(f.MY) * 1e3, float(f.MZ) * 1e3)
                return force_cache[key]

            lt = om.IRobotLabelType.I_LT_BAR_SECTION
            sections: dict[str, dict[str, Any]] = {}
            items, skipped, failing = [], [], 0
            for i in indexes:
                bar = om.IRobotBar(col.Get(i))
                kind = enum_name(bar.StructuralType)
                guessed = kind not in ("BEAM", "COLUMN")
                if guessed:  # barra sin tipo estructural (p. ej. creada por la API): > 45° = columna
                    a, z = (om.IRobotNode(s.structure.Nodes.Get(n)) for n in (bar.StartNode, bar.EndNode))
                    kind = "COLUMN" if is_column((a.X, a.Y, a.Z), (z.X, z.Y, z.Z)) else "BEAM"
                name = str(bar.GetLabelName(lt)) if bar.HasLabel(lt) else None
                if name and name not in sections:
                    sections[name] = section_item(s, s.structure.Labels.Get(lt, name))
                info = sections.get(name or "", {})
                if info.get("shape") not in ("CONCR_BEAM_RECT", "CONCR_COL_R"):
                    skipped.append({"bar": bar.Number, "kind": kind, "section": name, "shape": info.get("shape")})
                    continue
                b, h = info["b_cm"] * 10, info["h_cm"] * 10
                d = h - cover
                stations = (0.0, 0.25, 0.5, 0.75, 1.0) if kind == "BEAM" else (0.0, 1.0)
                item: dict[str, Any] = {"bar": bar.Number, "kind": kind, "section": name, "b_cm": info["b_cm"], "h_cm": info["h_cm"]}
                if guessed:
                    item["kind_from_geometry"] = True
                problems: list[str] = []
                if kind == "BEAM":
                    mu_pos, mu_neg, n_abs_max = 0.0, 0.0, 0.0
                    worst_vz, worst_vz_case, worst_vz_nu = -1.0, case_plans[0][0], 0.0
                    for combo_num, non_spec, spec in case_plans:
                        for x in stations:
                            if spec is None:
                                n, _, vz, my, _ = read_vec(bar.Number, combo_num, x)
                                mu_pos = max(mu_pos, my)
                                mu_neg = max(mu_neg, -my)
                                n_abs_max = max(n_abs_max, abs(n))
                                if abs(vz) > worst_vz:
                                    worst_vz, worst_vz_case, worst_vz_nu = abs(vz), combo_num, n
                            else:
                                st, eq = split_station_forces(
                                    [(factor, read_vec(bar.Number, cid, x)) for cid, factor in (non_spec or [])],
                                    [(factor, read_vec(bar.Number, cid, x)) for cid, factor in spec],
                                )
                                bounds = beam_spectral_bounds(st, eq)
                                mu_pos = max(mu_pos, bounds["my_max"])
                                mu_neg = max(mu_neg, -bounds["my_min"])
                                n_abs_max = max(n_abs_max, bounds["n_abs_max"])
                                if bounds["vz_max"] > worst_vz:
                                    worst_vz = bounds["vz_max"]
                                    worst_vz_case = combo_num
                                    worst_vz_nu = bounds["n_min_shear"]
                    as_min = max(0.25 * math.sqrt(fc_mpa), 1.4) / fy_mpa * b * d
                    flexure: dict[str, Any] = {"mu_neg_knm": num(mu_neg / 1e6, 2), "mu_pos_knm": num(mu_pos / 1e6, 2), "as_min_cm2": num(as_min / 100, 2)}
                    for face, mu in (("top", mu_neg), ("bottom", mu_pos)):
                        steel = beam_steel(mu, b, d, fc_mpa, fy_mpa)
                        if steel is None:
                            problems.append(f"flexión {'negativa' if face == 'top' else 'positiva'}: la sección no alcanza, aumenta el canto")
                            flexure[f"as_{face}_cm2"] = flexure[f"rho_{face}"] = None
                            continue
                        steel = max(steel, as_min)
                        rho = steel / (b * d)
                        flexure[f"as_{face}_cm2"], flexure[f"rho_{face}"] = num(steel / 100, 2), num(rho, 4)
                        if rho > RHO_MAX_BEAM:
                            problems.append(f"ρ {face} = {rho:.3%} > 2.5 % (§18.6.3.1)")
                    if n_abs_max > 0.1 * fc_mpa * b * h:
                        problems.append("axial > 0.1·f'c·Ag: dimensiónala como columna (§18.6.1)")
                    shear = shear_steel(worst_vz, worst_vz_nu, b, h, d, fc_mpa, fyt)
                    item.update(d_cm=num(d / 10, 2), flexure=flexure)
                    item["shear"] = {
                        "vu_kn": num(worst_vz / 1e3, 2),
                        "case": worst_vz_case,
                        "phi_vc_kn": num(0.75 * shear["vc"] / 1e3, 2),
                        "av_s_cm2_m": num(shear["av_s"] * 10, 3),
                        "av_s_min_cm2_m": num(shear["av_s_min"] * 10, 3),
                    }
                    if not shear["ok"]:
                        problems.append("cortante: Vs > 0.66·√f'c·b·d, aumenta la sección")
                else:
                    demand_rows: list[tuple[int, float, float, float, float, str | None]] = []
                    shear_rows: list[tuple[int, float, float, float]] = []
                    for combo_num, non_spec, spec in case_plans:
                        for x in stations:
                            if spec is None:
                                n, vy, vz, my, mz = read_vec(bar.Number, combo_num, x)
                                demand_rows.append((combo_num, x, n, my, mz, None))
                                shear_rows.append((combo_num, n, abs(vy), abs(vz)))
                            else:
                                st, eq = split_station_forces(
                                    [(factor, read_vec(bar.Number, cid, x)) for cid, factor in (non_spec or [])],
                                    [(factor, read_vec(bar.Number, cid, x)) for cid, factor in spec],
                                )
                                for p, my, mz, signs in column_spectral_demands(st, eq):
                                    demand_rows.append((combo_num, x, p, my, mz, signs))
                                bounds = beam_spectral_bounds(st, eq)
                                shear_rows.append((combo_num, bounds["n_min_shear"], bounds["vy_max"], bounds["vz_max"]))
                    demands = [(r[2], r[3], r[4]) for r in demand_rows]
                    rho = required_rho(demands, b, h, cover, bars_per_face, fc_mpa, fy_mpa)
                    use, index = column_utilization(demands, b, h, cover, rho or RHO_MAX_COLUMN, bars_per_face, fc_mpa, fy_mpa)
                    governs = demand_rows[index]
                    governs_out: dict[str, Any] = {
                        "case": governs[0],
                        "x": governs[1],
                        "pu_kn": num(governs[2] / 1e3, 2),
                        "muy_knm": num(governs[3] / 1e6, 2),
                        "muz_knm": num(governs[4] / 1e6, 2),
                    }
                    if governs[5] is not None:
                        governs_out["signs"] = governs[5]
                    item["governs"] = governs_out
                    item["rho_required"] = num(rho, 4) if rho else None
                    item["as_required_cm2"] = num(rho * b * h / 100, 2) if rho else None
                    if rho is None:
                        problems.append(f"ni con ρ = 6 % resiste (utilización {use:.2f}): aumenta la sección")
                    for axis, column, depth, width in (("shear_z", 3, h, b), ("shear_y", 2, b, h)):
                        worst = max(shear_rows, key=lambda r: r[column])
                        shear = shear_steel(worst[column], worst[1], width, depth, depth - cover, fc_mpa, fyt)
                        item[axis] = {"vu_kn": num(worst[column] / 1e3, 2), "case": worst[0], "av_s_cm2_m": num(shear["av_s"] * 10, 3), "av_s_min_cm2_m": num(shear["av_s_min"] * 10, 3)}
                        if not shear["ok"]:
                            problems.append(f"cortante ({axis[-1]}): Vs > 0.66·√f'c·b·d, aumenta la sección")
                item["ok"] = not problems
                item["problems"] = problems
                failing += bool(problems)
                items.append(item)
            out = page(total, offset, limit, items)
            summary = {"checked": len(items), "failing": failing, "skipped": skipped}
            materials = {"fc_mpa": fc_mpa, "fy_mpa": fy_mpa, "fyt_mpa": fyt, "cover_cm": cover_cm, "bars_per_face": bars_per_face}
            return {"results_status": status, "cases": case_list, "materials": materials, "summary": summary, **out}

        return await on_robot(work)
