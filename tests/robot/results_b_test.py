"""Pruebas en Robot real para Fase 7B: tensiones IPE 300, losa 6x6 m, corte en muro y forma modal.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\results_b_test.py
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
    app.Project.New(om.IRobotProjectType.I_PT_FRAME_3D)
    try:
        async with Client(server_params()) as client:
            await wait_ready(client)
            # 1. Viga biapoyada IPE 300 de 6 m con 10 kN/m -> Mmax = 45 kN·m -> Smax = 45/557 = 80.79 MPa
            await call(client, "robot_add_steel_sections", {"sections": ["IPE 300"], "dry_run": False})
            await call(client, "robot_create_nodes", {"nodes": [{"x": 0.0, "y": 0.0, "z": 0.0}, {"x": 6.0, "y": 0.0, "z": 0.0}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 1, "end_node": 2, "section": "IPE 300"}], "dry_run": False})
            await call(client, "robot_define_support", {"name": "PIN", "ux": True, "uy": True, "uz": True, "rx": True, "ry": False, "rz": True, "nodes": "1", "dry_run": False})
            await call(client, "robot_define_support", {"name": "ROLLER", "ux": False, "uy": True, "uz": True, "rx": True, "ry": False, "rz": True, "nodes": "2", "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "Q10", "nature": "LIVE", "load_type": "bar_uniform", "pz": -10.0, "selection": "1", "dry_run": False})

            # 2. Losa 6x6 m e=0.20 m biapoyada en 4 bordes, q=10 kPa (placa Timoshenko alpha=0.0442 para nu=0.2 -> Mxx_centro = 15.91 kN·m/m)
            await call(client, "robot_define_thickness", {"name": "LOSA20", "thickness_cm": 20.0, "material": "C25/30", "dry_run": False})
            await call(client, "robot_create_panel", {"contour": [[10, 0, 0], [16, 0, 0], [16, 6, 0], [10, 6, 0]], "thickness": "LOSA20", "dry_run": False})
            await call(client, "robot_set_panel_model", {"panels": "1", "kind": "shell", "element_size_m": 0.5, "dry_run": False})
            await call(client, "robot_define_edge_support", {"name": "BORDES", "panel": 1, "edge": "all", "ux": True, "uy": True, "uz": True, "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "Q10", "load_type": "panel_uniform", "pz": -10.0, "selection": "1", "dry_run": False})

            # 3. Muro vertical 4x3 m cargado con 50 kN/m lineal en coronación (total 200 kN)
            await call(client, "robot_create_walls_from_storeys", {"polyline": [[20, 0], [24, 0]], "levels": [0.0, 3.0], "thickness": "LOSA20", "dry_run": False})
            await call(client, "robot_define_edge_support", {"name": "BASE_MURO", "panel": 2, "edge": "bottom", "ux": True, "uy": True, "uz": True, "rx": True, "ry": True, "rz": True, "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "WALL50", "nature": "LIVE", "load_type": "linear_on_edge", "panel": 2, "edge": "top", "fz": -50.0, "dry_run": False})

            # 4. Voladizo HEA 200 de 4 m para modo 1
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200"], "dry_run": False})
            await call(
                client,
                "robot_create_nodes",
                {"nodes": [{"x": 30, "y": 0, "z": 0}, {"x": 30, "y": 0, "z": 1}, {"x": 30, "y": 0, "z": 2}, {"x": 30, "y": 0, "z": 3}, {"x": 30, "y": 0, "z": 4}], "dry_run": False},
            )
            await call(
                client,
                "robot_create_bars",
                {"bars": [{"start_node": 10 + i, "end_node": 11 + i, "section": "HEA 200"} for i in range(4)], "dry_run": False},
            )
            await call(client, "robot_create_modal_case", {"modes": 2, "allow_density_only": True, "dry_run": False})
            ok, _ = await call(client, "robot_run_calculation", {"dry_run": False})
            check(ok, "cálculo completado")

            ok, bs = await call(client, "robot_get_bar_stresses", {"cases": "1", "selection": "1", "points": 3})
            mid_smax = bs["items"][0]["by_case"][0]["stations"][1]["analytic_stresses_mpa"]["sigma_max_mpa"]
            check(ok and abs(mid_smax - 80.8) / 80.8 <= 0.02, f"IPE 300 centro: Smax={mid_smax} MPa (~80.8 MPa ±2%)")

            ok, pr = await call(client, "robot_get_panel_results", {"cases": "1", "selection": "1", "points": [[13.0, 3.0, 0.0]]})
            mxx_c = abs(pr["at_points"][0]["by_case"][0]["values"]["MXX"])
            # Tabla Timoshenko losa cuadrada simplemente apoyada (nu=0.2): Mxx = 0.0442 * q * L^2 = 15.91 kN·m/m
            check(ok and abs(mxx_c - 15.91) / 15.91 <= 0.10, f"losa 6x6 m centro Mxx={mxx_c} kN·m/m (~15.91 ±10%)")

            ok, cf = await call(client, "robot_get_cut_forces", {"panel": 2, "start": [20.0, 0.0, 1.5], "end": [24.0, 0.0, 1.5], "cases": "2", "samples": 25})
            n_wall = abs(cf["by_case"][0]["normal_n_kn"])
            check(ok and abs(n_wall - 200.0) / 200.0 <= 0.02, f"corte muro N={n_wall} kN (~200 kN ±2%)")

            ok, ms = await call(client, "robot_get_mode_shapes", {"modes": [1]})
            tip = ms["items"][-1]["modes"]["1"]
            peak = max(abs(tip["ux"]), abs(tip["uy"]))
            check(ok and peak >= 0.99, f"modo 1 voladizo: desplazamiento máximo en coronación={peak}")
    finally:
        quit_robot(app, om)
    return runner.summary("results_b_test")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
