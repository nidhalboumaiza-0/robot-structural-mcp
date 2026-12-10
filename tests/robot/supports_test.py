"""Pruebas en Robot real para Fase 4: apoyos elásticos, inclinados, losa Winkler y retirada.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\supports_test.py
"""

from __future__ import annotations

import asyncio
import math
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
            # 1. Pilar con resorte KZ = 10000 kN/m y carga P = 100 kN -> UZ = F/k = 10 mm
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200"], "dry_run": False})
            await call(client, "robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 3}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 1, "end_node": 2, "section": "HEA 200"}], "dry_run": False})
            await call(client, "robot_define_support", {"name": "KZ10000", "ux": True, "uy": True, "uz": False, "rx": True, "ry": True, "rz": True, "kz_kn_m": 10000.0, "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "1", "support": "KZ10000", "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "node_force", "nodes": "2", "fz_kn": -100.0}], "dry_run": False})
            ok, calc = await call(client, "robot_run_calculation", {})
            check(ok, f"cálculo con resorte KZ: {calc}")
            ok_d, disp = await call(client, "robot_get_node_displacements", {"cases": "1", "selection": "1"})
            uz_mm = abs(disp["items"][0]["uz_mm"]) if ok_d and disp.get("items") else 0.0
            check(abs(uz_mm - 10.0) <= 0.1, f"asiento resorte UZ = {uz_mm:.3f} mm (esperado 10.0 mm ± 1%)")

            # 2. Apoyo inclinado 30°: nudo 3 articulado sobre plano inclinado beta=30° con carga vertical 100 kN
            await call(client, "robot_create_nodes", {"nodes": [{"x": 10, "y": 0, "z": 0}, {"x": 10, "y": 0, "z": 3}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 3, "end_node": 4, "section": "HEA 200"}], "dry_run": False})
            await call(client, "robot_define_support", {"name": "INC30", "ux": False, "uy": True, "uz": True, "rx": False, "ry": False, "rz": False, "beta_deg": 30.0, "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "3", "support": "INC30", "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "node_force", "nodes": "4", "fz_kn": -100.0}], "dry_run": False})
            await call(client, "robot_run_calculation", {})
            ok_r, reac = await call(client, "robot_get_reactions", {"cases": "1", "selection": "3"})
            r0 = reac["items"][0] if ok_r and reac.get("items") else {}
            angle = math.degrees(math.atan2(abs(r0.get("fx_kn", 0.0)), abs(r0.get("fz_kn", 1e-9))))
            check(abs(angle - 30.0) <= 1.0, f"reacción apoyo inclinado {angle:.2f}° (esperado 30°)")

            # 3. Losa 6x6 m espesor 0.20 m sobre terreno elástico Kz = 30000 kN/m³ con q = 10 kPa -> w = 0.333 mm
            await call(client, "robot_define_elastic_ground", {"name": "W30K", "kz_kn_m3": 30000.0, "thickness_cm": 20.0, "dry_run": False})
            await call(client, "robot_create_panel", {"points": [{"x": 20, "y": 0, "z": 0}, {"x": 26, "y": 0, "z": 0}, {"x": 26, "y": 6, "z": 0}, {"x": 20, "y": 6, "z": 0}], "thickness": "W30K", "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "panel_uniform", "panels": "100", "pz_kn_m2": -10.0}], "dry_run": False})
            ok_c, calc2 = await call(client, "robot_run_calculation", {})
            check(ok_c and calc2.get("status") == "AVAILABLE", f"losa Winkler calculada: {calc2}")

            # 4. Retirar apoyo de un nudo y releer
            await call(client, "robot_remove_support", {"nodes_selection": "3", "dry_run": False, "discard_results": True})
            ok_n, nlist = await call(client, "robot_list_nodes", {"selection": "3"})
            check(ok_n and nlist["items"][0].get("support") is None, f"nudo 3 sin apoyo tras retirar: {nlist}")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
