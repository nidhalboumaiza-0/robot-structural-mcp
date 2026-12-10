"""Pruebas en Robot real para Fase 8A: dimensionamiento acero EC3 (RDimServer) y losa HA (ConcrReinfEngine).

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\design_robot_test.py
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
            await call(client, "robot_set_preferences", {"steel_code": "EC3", "rc_theoretical_code": "EN 1992-1-1", "dry_run": False})
            # 1. Viga biapoyada IPE 300 de 6 m con 10 kN/m ELU: M_Ed = 45 kN·m -> EC3 S235 M_c,Rd = 628.4 cm3 * 235 MPa = 147.67 kN·m -> ratio = 0.305
            await call(client, "robot_add_steel_sections", {"range": "IPE 180..IPE 330", "dry_run": False})
            await call(client, "robot_create_nodes", {"nodes": [{"x": 0.0, "y": 0.0, "z": 0.0}, {"x": 6.0, "y": 0.0, "z": 0.0}], "dry_run": False})
            await call(client, "robot_create_bars", {"bars": [{"start_node": 1, "end_node": 2, "section": "IPE 300"}], "dry_run": False})
            await call(client, "robot_define_support", {"name": "PIN", "ux": True, "uy": True, "uz": True, "rx": True, "ry": False, "rz": True, "nodes": "1", "dry_run": False})
            await call(client, "robot_define_support", {"name": "ROLLER", "ux": False, "uy": True, "uz": True, "rx": True, "ry": False, "rz": True, "nodes": "2", "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "Q10", "nature": "LIVE", "load_type": "bar_uniform", "pz": -10.0, "selection": "1", "dry_run": False})

            # 2. Losa 6x6 m e=0.20 m biapoyada en 4 bordes, q=10 kPa -> M_centro = 15.91 kN·m/m -> As_bot ~ 15.91e3 / (0.152 * 434.8e6) = 2.41 cm2/m
            await call(client, "robot_define_thickness", {"name": "LOSA20", "thickness_cm": 20.0, "material": "C25/30", "dry_run": False})
            await call(client, "robot_create_panel", {"contour": [[10, 0, 0], [16, 0, 0], [16, 6, 0], [10, 6, 0]], "thickness": "LOSA20", "dry_run": False})
            await call(client, "robot_set_panel_model", {"panels": "1", "kind": "shell", "element_size_m": 0.5, "dry_run": False})
            await call(client, "robot_define_edge_support", {"name": "BORDES", "panel": 1, "edge": "all", "ux": True, "uy": True, "uz": True, "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "Q10", "load_type": "panel_uniform", "pz": -10.0, "selection": "1", "dry_run": False})

            ok, _ = await call(client, "robot_run_calculation", {"dry_run": False})
            check(ok, "cálculo FEM completado")

            await call(client, "robot_define_steel_member_type", {"name": "VIGA6", "buckling_coef_y": 1.0, "buckling_coef_z": 1.0, "ltb_enabled": False, "selection": "1", "dry_run": False})
            ok_v, ver = await call(client, "robot_run_steel_design", {"mode": "verify", "targets": "members", "selection": "1", "uls_cases": "1"})
            ratio = ver["items"][0]["ratio"]
            check(ok_v and abs(ratio - 0.305) / 0.305 <= 0.05, f"IPE 300 EC3 S235 ratio={ratio} (~0.305 ±5%)")

            await call(client, "robot_create_steel_design_group", {"group_no": 1, "bars": "1", "sections_family": "IPE", "dry_run": False})
            ok_s, sz = await call(client, "robot_run_steel_design", {"mode": "size", "targets": "groups", "selection": "1", "uls_cases": "1", "apply_sizing": False})
            check(ok_s and sz["items"][0]["proposed_section"] in ("IPE 200", "IPE 220"), f"perfil óptimo más ligero: {sz['items'][0]['proposed_section']}")

            ok_rc, rc_out = await call(client, "robot_run_rc_design", {"targets": "panels", "panels": "1", "uls_cases": "1"})
            ax_bot = rc_out["panels"]["items"][0]["maxima"]["ax_bottom_cm2_m"]["value"]
            check(ok_rc and abs(ax_bot - 2.41) / 2.41 <= 0.15, f"losa 6x6 m As_bot centro={ax_bot} cm2/m (~2.41 ±15%)")
    finally:
        quit_robot(app, om)
    return runner.summary("design_robot_test")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
