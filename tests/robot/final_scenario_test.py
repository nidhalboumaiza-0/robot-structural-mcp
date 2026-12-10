"""Escenario final E2E (9.4): edificio HA 2 vanos x 3 pisos completo solo por herramientas MCP.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\final_scenario_test.py
NO ejecutar en portátil sin Autodesk Robot.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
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
    try:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            async with Client(server_params()) as client:
                await wait_ready(client)
                ok_new, _ = await call(client, "robot_new_project", {"structure_type": "BUILDING", "dry_run": False})
                check(ok_new, "proyecto BUILDING creado por MCP")
                await call(client, "robot_set_preferences", {"codes": {"rc_theoretical": "EN 1992-1-1:2004", "seismic": "EN 1998-1:2004", "combinations": "EN 1990:2002"}, "dry_run": False})
                await call(client, "robot_define_material", {"name": "C25/30", "from_database": "C25/30", "dry_run": False})
                await call(client, "robot_define_concrete_section", {"name": "P40x40", "kind": "column", "b_cm": 40, "h_cm": 40, "dry_run": False})
                await call(client, "robot_define_concrete_section", {"name": "V30x50", "kind": "beam", "b_cm": 30, "h_cm": 50, "dry_run": False})
                await call(client, "robot_define_thickness", {"name": "LOSA_20", "thickness_m": 0.20, "material": "C25/30", "dry_run": False})
                ok_gen, gen = await call(
                    client,
                    "robot_generate_structure",
                    {"type": "building", "parameters": {"spans_x": [6.0, 6.0], "spans_y": [5.0, 5.0], "storey_heights": [3.0, 3.0, 3.0], "slab_thickness": "LOSA_20"}, "sections": {"column": "P40x40", "beam": "V30x50"}, "support": "Fixed", "dry_run": False},
                )
                check(ok_gen and gen.get("created_panels", 0) >= 3, "edificio 2 vanos x 3 pisos con losas generado")
                await call(client, "robot_create_load_case", {"name": "G", "nature": "PERMANENT", "number": 1, "dry_run": False})
                await call(client, "robot_create_load_case", {"name": "Q", "nature": "LIVE", "number": 2, "dry_run": False})
                await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "self_weight", "factor": 1.0}], "dry_run": False})
                await call(client, "robot_add_loads", {"case": 2, "loads": [{"type": "panel_uniform", "panels": "1to3", "pz_kn_m2": -2.5}], "dry_run": False})
                await call(
                    client,
                    "robot_apply_wind_snow",
                    {"v_b0_m_s": 24.0, "terrain": "II", "building_height_m": 9.0, "building_depth_m": 10.0, "roof_pitch_deg": 0.0, "wind_theta_deg": 0, "wind_zones": {"H": "1to3"}, "dry_run": False},
                )
                await call(client, "robot_create_modal_case", {"number": 5, "modes": 12, "mass_conversions": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 0.3}], "dry_run": False})
                ok_s, seis = await call(client, "robot_create_seismic_cases", {"modal_case": 5, "directions": ["X", "Y"], "code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0}, "dry_run": False})
                check(ok_s, "casos sísmicos EC8 X/Y creados")
                ok_cmb, cmbs = await call(client, "robot_generate_code_combinations", {"sets": ["ULS", "SLS"], "dry_run": False})
                check(ok_cmb, "combinaciones automáticas EC0 generadas")
                ok_calc, _ = await call(client, "robot_run_calculation", {"dry_run": False})
                check(ok_calc, "cálculo completo ejecutado")
                await call(client, "robot_save_project", {"path": str(out_dir / "edificio_final.rtd"), "dry_run": False})
                all_cmbs = cmbs.get("combinations", []) if isinstance(cmbs, dict) else []
                uls_str = " ".join(str(c["number"]) for c in all_cmbs if c.get("type") == "ULS") or "1"
                sls_str = " ".join(str(c["number"]) for c in all_cmbs if c.get("type") == "SLS") or "1"
                ok_ec2, _ = await call(client, "robot_check_ec2_members", {"cases": uls_str, "limit": 5})
                sx_id = seis["cases_after"][0]["case"] if ok_s else 6
                ok_ec8, _ = await call(client, "robot_check_ec8_drifts", {"cases": str(sx_id), "q_d": 3.0, "nu": 0.5, "gravity_case": 1})
                ok_ft, _ = await call(client, "robot_design_footings", {"sls_cases": sls_str, "uls_cases": uls_str, "q_adm_kpa": 250.0})
                check(ok_ec2 and ok_ec8 and ok_ft, "verificaciones EC2, EC8 derivas y zapatas ejecutadas")
                ok_cap, cap = await call(client, "robot_capture_view", {"projection": "3d_xyz", "title": "Edificio HA 3 pisos"})
                ok_rep, rep = await call(client, "robot_generate_report", {"language": "fr", "overwrite": True})
                check(ok_cap and ok_rep and Path(rep["path"]).exists(), f"captura e informe generados: {rep.get('path')}")
        return runner.finish()
    finally:
        quit_robot(app, om)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
