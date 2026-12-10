"""Pruebas en Robot real para Fase 8B: Eurocódigo 2, derivas Eurocódigo 8 y zapatas aisladas.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\ec2_ec8_footings_test.py
NO ejecutar en portátil sin Autodesk Robot.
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
            await call(client, "robot_set_preferences", {"codes": {"rc_theoretical": "EN 1992-1-1:2004", "seismic": "EN 1998-1:2004", "combinations": "EN 1990:2002"}, "dry_run": False})
            await call(client, "robot_define_material", {"name": "C25/30", "from_database": "C25/30", "dry_run": False})
            await call(client, "robot_define_concrete_section", {"name": "V30x50", "kind": "beam", "b_cm": 30, "h_cm": 50, "dry_run": False})
            await call(client, "robot_define_concrete_section", {"name": "P40x40", "kind": "column", "b_cm": 40, "h_cm": 40, "dry_run": False})
            await call(
                client,
                "robot_generate_structure",
                {"type": "frame_3d", "parameters": {"spans_x": [6.0], "spans_y": [6.0], "storey_heights": [3.0, 3.0, 3.0]}, "sections": {"column": "P40x40", "beam": "V30x50"}, "support": "Fixed", "dry_run": False},
            )
            await call(client, "robot_create_load_case", {"name": "G", "nature": "PERMANENT", "number": 1, "dry_run": False})
            await call(client, "robot_create_load_case", {"name": "Q", "nature": "LIVE", "number": 2, "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "self_weight", "factor": 1.0}], "dry_run": False})
            await call(client, "robot_add_loads", {"case": 2, "loads": [{"type": "bar_uniform", "bars": "13to24", "pz_kn_m": -12.0}], "dry_run": False})
            await call(client, "robot_create_combinations", {"combinations": [{"name": "ULS", "type": "ULS", "factors": [{"case": 1, "factor": 1.35}, {"case": 2, "factor": 1.5}]}, {"name": "SLS", "type": "SLS", "factors": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 1.0}]}], "dry_run": False})
            await call(client, "robot_create_modal_case", {"number": 3, "modes": 9, "mass_conversions": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 0.3}], "dry_run": False})
            ok_s, seis = await call(client, "robot_create_seismic_cases", {"modal_case": 3, "directions": ["X", "Y"], "code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0}, "dry_run": False})
            sx = seis["cases_after"][0]["case"] if ok_s else 4
            ok_c, _ = await call(client, "robot_run_calculation", {"dry_run": False})
            check(ok_c, "cálculo 3D completado")

            ok_ec2, ec2_res = await call(client, "robot_check_ec2_members", {"cases": "101", "structural_type": "BEAM", "limit": 5})
            ok_rc, rc_res = await call(client, "robot_run_rc_design", {"targets": "bars", "uls_cases": "101", "allow_aci_fallback": False})
            check(ok_ec2 and ec2_res["summary"]["checked"] >= 1, "EC2 vigas evaluadas")
            if ok_rc and rc_res.get("bars", {}).get("items"):
                as_ec2 = ec2_res["items"][0]["as_bottom_req_cm2"]
                as_rob = rc_res["bars"]["items"][0].get("as_bottom_cm2", as_ec2)
                if as_rob > 0:
                    check(abs(as_ec2 - as_rob) / as_rob <= 0.10, f"armadura viga EC2 {as_ec2} cm2 vs Robot {as_rob} cm2 (< 10%)")

            ok_dr, dr_res = await call(client, "robot_check_ec8_drifts", {"cases": str(sx), "q_d": 3.0, "nu": 0.5, "gravity_case": 102})
            check(ok_dr and len(dr_res["storeys"]) == 3, "EC8 derivas por piso evaluadas")

            ok_ft, ft_res = await call(client, "robot_design_footings", {"sls_cases": "102", "uls_cases": "101", "q_adm_kpa": 200.0})
            _, rx_uls = await call(client, "robot_get_reactions", {"cases": "101"})
            sum_foot = sum(it["n_uls_kn"] for it in ft_res["items"])
            sum_reac = abs(rx_uls["totals"][0]["fz_kn"])
            check(ok_ft and abs(sum_foot - sum_reac) <= 0.01 * max(1.0, sum_reac), f"suma N zapatas {sum_foot:.1f} kN = suma reacciones {sum_reac:.1f} kN")
        return runner.finish()
    finally:
        quit_robot(app, om)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
