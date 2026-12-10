"""Pruebas en Robot real para Fase 5B: copia ×1.35, conversión a masas modales y auditoría contra reacciones.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\loads_b_test.py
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
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200"], "dry_run": False})
            await call(
                client,
                "robot_create_nodes",
                {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 3}, {"x": 5, "y": 0, "z": 0}, {"x": 5, "y": 0, "z": 3}], "dry_run": False},
            )
            await call(
                client,
                "robot_create_bars",
                {"bars": [{"start_node": 1, "end_node": 2, "section": "HEA 200"}, {"start_node": 3, "end_node": 4, "section": "HEA 200"}, {"start_node": 2, "end_node": 4, "section": "HEA 200"}], "dry_run": False},
            )
            await call(client, "robot_assign_support", {"selection": "1 3", "support": "Fixed", "dry_run": False})
            await call(client, "robot_create_load_case", {"name": "G", "nature": "PERMANENT", "number": 1, "dry_run": False})
            await call(client, "robot_create_load_case", {"name": "Q", "nature": "LIVE", "number": 2, "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "bar_uniform", "bars": "3", "pz_kn_m": -20.0}], "dry_run": False})  # 100 kN
            await call(client, "robot_add_loads", {"case": 2, "loads": [{"type": "bar_uniform", "bars": "3", "pz_kn_m": -10.0}], "dry_run": False})  # 50 kN

            # 1. Copiar G a caso 3 × 1.35 y comparar reacciones
            await call(client, "robot_copy_loads", {"source_case": 1, "target_case": 3, "target_name": "1.35G", "factor": 1.35, "dry_run": False})
            # 2. Convertir G*1.0 + Q*0.3 a masas modales ((100 + 0.3*50)/9.81 = 11.72 t)
            await call(
                client,
                "robot_convert_loads_to_masses",
                {"conversions": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 0.3}], "create_modal_case": True, "dry_run": False},
            )
            await call(client, "robot_run_calculation", {})
            ok_r, reac = await call(client, "robot_get_reactions", {"cases": "1 3"})
            by_c = {r["case"]: r["sum_fz_kn"] for r in reac["totals"]} if ok_r else {}
            check(abs(by_c.get(3, 0.0) - 1.35 * by_c.get(1, 0.0)) <= 0.5, f"reacción caso 3 ({by_c.get(3)}) = 1.35 × caso 1 ({by_c.get(1)})")

            ok_m, mod = await call(client, "robot_get_modal_results", {"max_modes": 6})
            expected_mass_t = 115.0 / 9.81
            total_mass = mod.get("total_mass_t", {}).get("x", 0.0) if ok_m else 0.0
            check(abs(total_mass - expected_mass_t) <= 0.5, f"masa modal total {total_mass:.2f} t vs {expected_mass_t:.2f} t")

            ok_a, aud = await call(client, "robot_audit_loads", {"cases": "1 2 3"})
            aud_by = {c["case"]: c["sum_fz_kn"] for c in aud["cases"]} if ok_a else {}
            check(abs(abs(aud_by.get(1, 0.0)) - by_c.get(1, 0.0)) <= 0.5, f"auditoría caso 1 ({aud_by.get(1)}) coincide con reacción ({by_c.get(1)})")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
