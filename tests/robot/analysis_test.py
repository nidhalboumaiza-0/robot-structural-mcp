"""Pruebas en Robot real para Fase 6A: modal vs voladizo, pandeo de Euler, P-Delta y robot_check_model.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\analysis_test.py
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
from robot_structural_mcp.engineering.dynamics import cantilever_first_frequency, euler_critical_load  # noqa: E402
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
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200"], "dry_run": False})
            # 1. Voladizo HEA 200 L = 4 m (masa propia): Iy = 3692 cm4, m ~ 42.3 kg/m
            await call(client, "robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 4}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 1, "end_node": 2, "section": "HEA 200"}], "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "1", "support": "Fixed", "dry_run": False})
            ok_m, _ = await call(client, "robot_create_modal_case", {"modes": 4, "mass_matrix": "lumped", "allow_density_only": True, "dry_run": False})
            check(ok_m, "caso modal creado")

            # 2. Columna articulada HEA 200 L = 5 m con N = 100 kN -> lambda_cr * 100 ≈ Pcr(Iz=1336 cm4)
            await call(client, "robot_create_nodes", {"nodes": [{"x": 6, "y": 0, "z": 0}, {"x": 6, "y": 0, "z": 5}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 3, "end_node": 4, "section": "HEA 200"}], "dry_run": False})
            await call(client, "robot_define_support", {"name": "PIN", "ux": True, "uy": True, "uz": True, "rx": True, "ry": False, "rz": False, "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "3", "support": "PIN", "dry_run": False})
            await call(client, "robot_define_support", {"name": "TOP", "ux": True, "uy": True, "uz": False, "rx": False, "ry": False, "rz": False, "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "4", "support": "TOP", "dry_run": False})
            await call(client, "robot_create_load_case", {"name": "Axial", "nature": "PERMANENT", "number": 1, "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "node_force", "nodes": "4", "fz_kn": -100.0}], "dry_run": False})
            ok_b, buck = await call(client, "robot_create_buckling_case", {"source_case": 1, "modes": 2, "dry_run": False})
            check(ok_b, "caso de pandeo creado")
            await call(client, "robot_set_case_analysis", {"case": 1, "analysis": "p_delta", "load_steps": 5, "dry_run": False})

            await call(client, "robot_run_calculation", {})
            ok_mr, mr = await call(client, "robot_get_modal_results", {})
            t1_hand = cantilever_first_frequency(210.0, 1336.0, 42.3, 4.0)["period_s"]  # eje débil Iz -> modo 1
            t2_hand = cantilever_first_frequency(210.0, 3692.0, 42.3, 4.0)["period_s"]  # eje fuerte Iy -> modo 2
            modes_list = mr.get("modes", []) if ok_mr else []
            t1_robot = modes_list[0]["period_s"] if len(modes_list) >= 1 else 0.0
            t2_robot = modes_list[1]["period_s"] if len(modes_list) >= 2 else 0.0
            check(abs(t1_robot - t1_hand) <= 0.03 * t1_hand, f"T1 (eje débil Iz) Robot={t1_robot:.4f}s vs mano={t1_hand:.4f}s (±3%)")
            check(abs(t2_robot - t2_hand) <= 0.03 * t2_hand, f"T2 (eje fuerte Iy) Robot={t2_robot:.4f}s vs mano={t2_hand:.4f}s (±3%)")

            ok_br, br = await call(client, "robot_get_buckling_results", {"case": buck["buckling_case"]["number"]})
            pcr_hand = euler_critical_load(210.0, 1336.0, 5.0, k_factor=1.0)["p_cr_kn"]
            pcr_robot = (br["modes"][0]["critical_factor"] or 0.0) * 100.0 if ok_br and br.get("modes") else 0.0
            check(abs(pcr_robot - pcr_hand) <= 0.03 * pcr_hand, f"Pcr Robot={pcr_robot:.1f} kN vs Euler={pcr_hand:.1f} kN (±3%)")

            # 3. Plantar nudo libre y barra sin sección -> robot_check_model los detecta
            await call(client, "robot_create_nodes", {"nodes": [{"x": 20, "y": 20, "z": 0}, {"x": 25, "y": 20, "z": 0}], "dry_run": False, "discard_results": True})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 5, "end_node": 6}], "dry_run": False})
            await call(client, "robot_create_nodes", {"nodes": [{"x": 30, "y": 30, "z": 0}], "dry_run": False})
            ok_chk, chk = await call(client, "robot_check_model", {})
            errs = {e["check"] for e in chk["errors"]} if ok_chk else set()
            check("free_nodes" in errs and "bars_without_section" in errs, f"check_model detectó {errs}")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
