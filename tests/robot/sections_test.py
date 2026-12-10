"""Pruebas en Robot real para Fase 3: secciones paramétricas, formas de hormigón, madera, variable y rangos.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\sections_test.py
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
            for args in (
                {"name": "ST_I", "shape": "i", "h_mm": 300, "b_mm": 150, "tw_mm": 7.1, "tf_mm": 10.7, "dry_run": False},
                {"name": "ST_BOX", "shape": "box", "h_mm": 200, "b_mm": 100, "t_mm": 8.0, "dry_run": False},
                {"name": "ST_TUBE", "shape": "tube", "d_mm": 168.3, "t_mm": 8.0, "dry_run": False},
                {"name": "ST_CH", "shape": "channel", "h_mm": 200, "b_mm": 75, "tw_mm": 8.5, "tf_mm": 11.5, "dry_run": False},
                {"name": "ST_ANG", "shape": "angle", "h_mm": 100, "b_mm": 100, "t_mm": 10.0, "dry_run": False},
            ):
                ok, res = await call(client, "robot_define_steel_section", args)
                diffs = res.get("diff_vs_computed_pct", {}) if ok else {}
                check(
                    ok and all(abs(diffs.get(k, 99.0)) < 2.0 for k in ("area_cm2", "iy_cm4", "iz_cm4")),
                    f"sección metálica {args['name']} <= 2%: {diffs}",
                )

            for args in (
                {"name": "RC_T", "shape": "t", "bf_cm": 60, "hf_cm": 12, "bw_cm": 30, "h_cm": 60, "dry_run": False},
                {"name": "RC_L", "shape": "l", "bf_cm": 50, "hf_cm": 12, "bw_cm": 30, "h_cm": 60, "dry_run": False},
                {"name": "RC_CIRC", "shape": "circular", "d_cm": 40, "dry_run": False},
            ):
                ok, res = await call(client, "robot_define_concrete_shape", args)
                check(ok and res["applied"], f"sección hormigón {args['name']}: {res}")

            ok, tim = await call(client, "robot_define_timber_section", {"name": "TIM_14x28", "b_cm": 14, "h_cm": 28, "dry_run": False})
            check(ok and tim["applied"], f"sección madera creada: {tim}")

            ok, tap = await call(
                client,
                "robot_define_tapered_section",
                {"name": "TAP_I", "shape": "i", "h_start_mm": 300, "b_start_mm": 180, "tw_start_mm": 8, "tf_start_mm": 12, "h_end_mm": 600, "b_end_mm": 180, "tw_end_mm": 8, "tf_end_mm": 12, "dry_run": False},
            )
            check(ok and tap["applied"], f"sección variable creada: {tap}")

            ok, r1 = await call(client, "robot_add_steel_sections", {"range": "HEA 100..HEA 400", "dry_run": False})
            ok2, r2 = await call(client, "robot_add_steel_sections", {"range": "HEA 100..HEA 400", "dry_run": False})
            check(ok and ok2 and len(r1.get("added", [])) > 0 and r2.get("added") == [] and set(r1["added"]) <= set(r2.get("skipped", [])), "rango HEA 100..HEA 400 sin duplicados")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
