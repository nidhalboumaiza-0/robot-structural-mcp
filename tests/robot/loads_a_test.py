"""Pruebas en Robot real para Fase 5A: claddings/bardages y cargas avanzadas en barras, paneles y nudos.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\loads_a_test.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import clr  # noqa: E402
from mcp import Client  # noqa: E402

from robot_structural_mcp.core import connection as rc  # noqa: E402
from tests._harness import CheckRecorder, call, open_robot, quit_robot, server_params, wait_ready  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402

runner = CheckRecorder()
check = runner.check


async def main() -> int:
    app = open_robot(om, interactive=0, wait_ready=False)
    app.Project.New(om.IRobotProjectType.I_PT_SHELL)
    try:
        async with Client(server_params()) as client:
            await wait_ready(client)
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200"], "dry_run": False})
            # 1. Dos vanos con 3 vigas paralelas a Y (x=0, 2, 5; y=0..4) + cladding 1-way X + q=-5 kN/m²
            await call(
                client,
                "robot_create_nodes",
                {
                    "nodes": [
                        {"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 4, "z": 0},
                        {"x": 2, "y": 0, "z": 0}, {"x": 2, "y": 4, "z": 0},
                        {"x": 5, "y": 0, "z": 0}, {"x": 5, "y": 4, "z": 0},
                    ],
                    "dry_run": False,
                },
            )
            await call(
                client,
                "robot_create_bars",
                {
                    "bars": [
                        {"start_node": 1, "end_node": 2, "section": "HEA 200"},
                        {"start_node": 3, "end_node": 4, "section": "HEA 200"},
                        {"start_node": 5, "end_node": 6, "section": "HEA 200"},
                    ],
                    "dry_run": False,
                },
            )
            await call(client, "robot_assign_support", {"selection": "1to6", "support": "Fixed", "dry_run": False})
            ok_c, clad = await call(client, "robot_create_cladding", {"nodes": [1, 5, 6, 2], "direction": "one_way_x", "dry_run": False})
            check(ok_c and clad.get("applied"), f"crear cladding 1-way X: {clad}")
            clad_num = clad["cladding_after"]["number"]
            ok_l, load_out = await call(
                client,
                "robot_add_loads",
                {"case": 1, "loads": [{"type": "panel_uniform", "panels": str(clad_num), "pz_kn_m2": -5.0}], "dry_run": False},
            )
            check(ok_l and load_out.get("applied"), f"carga sobre cladding {clad_num}: {load_out}")
            await call(client, "robot_run_calculation", {})
            ok_r, reac = await call(client, "robot_get_reactions", {"cases": "1"})
            fz_tot = reac["totals"][0]["sum_fz_kn"] if ok_r and reac.get("totals") else 0.0
            check(abs(fz_tot - 100.0) <= 2.0, f"reacción vertical total cladding = {fz_tot:.2f} kN (esperado ~100 kN)")

            # 2. Cargas avanzadas en barra y desplazamiento impuesto
            await call(
                client,
                "robot_add_loads",
                {
                    "case": 1,
                    "loads": [
                        {"type": "bar_point", "bars": "1", "x": 0.5, "fz_kn": -10.0},
                        {"type": "bar_trapezoid", "bars": "2", "x1": 0.0, "x2": 1.0, "pz1_kn_m": -2.0, "pz2_kn_m": -6.0},
                        {"type": "bar_thermal", "bars": "3", "dt_c": 20.0},
                    ],
                    "dry_run": False,
                    "discard_results": True,
                },
            )
            ok_lst, lst = await call(client, "robot_list_loads", {"case": 1})
            check(ok_lst and lst["total"] >= 4, f"robot_list_loads enumera cargas nuevas: total={lst.get('total')}")

            # 3. Muro 1 m ancho x 3 m alto con agua hasta 2 m (gamma=10): empuje = gamma*h^2/2 = 20 kN/m
            await call(client, "robot_create_load_case", {"name": "Agua2m", "nature": "PERMANENT", "number": 2, "dry_run": False})
            await call(client, "robot_define_thickness", {"name": "W20", "thickness_cm": 20.0, "material": "C25", "dry_run": False})
            ok_w, wall = await call(
                client,
                "robot_create_panel",
                {"points": [{"x": 10, "y": 0, "z": 0}, {"x": 11, "y": 0, "z": 0}, {"x": 11, "y": 0, "z": 3}, {"x": 10, "y": 0, "z": 3}], "thickness": "W20", "dry_run": False},
            )
            wall_id = wall["panel_number"] if ok_w else 0
            await call(client, "robot_assign_line_support", {"panel_edges": [{"panel": wall_id, "edge": 1}], "support": "Fixed", "dry_run": False})
            ok_h, h_res = await call(
                client,
                "robot_add_loads",
                {"case": 2, "loads": [{"type": "panel_hydrostatic", "panels": str(wall_id), "fluid_level_z_m": 2.0, "gamma_kn_m3": 10.0}], "dry_run": False, "discard_results": True},
            )
            check(ok_h and h_res.get("applied"), f"carga hidrostática parcial muro 3m/2m: {h_res}")
            await call(client, "robot_run_calculation", {})
            ok_hr, hr = await call(client, "robot_get_reactions", {"cases": "2"})
            fy_tot = abs(hr["totals"][0]["sum_fy_kn"]) if ok_hr and hr.get("totals") else 0.0
            check(abs(fy_tot - 20.0) <= 0.4, f"empuje hidrostático parcial = {fy_tot:.2f} kN/m (esperado 20.0 ± 2%)")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
