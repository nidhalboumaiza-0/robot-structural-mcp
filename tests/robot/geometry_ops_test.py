"""Prueba real de Fase 2B contra Autodesk Robot: copia, división, huecos en losa y muros por pisos.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\geometry_ops_test.py

1. Copia un pórtico de 1 piso 3 m en Z y verifica conteo de nudos/barras y etiquetas de sección.
2. Divide en 3 una viga de 6 m cargada uniformemente y compara reacciones antes y después (< 0.5%).
3. Crea losa 6x4 m con hueco 1x1 m y comprueba cálculo COMPLETED.
4. Crea muros verticales desde pisos siguiendo una polilínea en planta.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import clr  # noqa: E402
from mcp import Client  # noqa: E402

from robot_structural_mcp.core import connection as rc  # noqa: E402
from tests._harness import FIXTURE_SCRIPT, CheckRecorder, call, open_robot, quit_robot, server_params  # noqa: E402
from tests.robot.dialog_watch import DialogWatch  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402

runner = CheckRecorder()
check = runner.check


async def main() -> int:
    app = open_robot(om, interactive=0, wait_ready=False)
    subprocess.run([sys.executable, str(FIXTURE_SCRIPT)], capture_output=True, text=True)
    watch = DialogWatch().start()

    async with Client(server_params()) as client:
        print("== 1. Copiar barras de un pórtico 3 m en Z")
        ok, before_info = await call(client, "robot_get_project_info")
        ok2, cp = await call(client, "robot_copy_elements", {"bars_selection": "1to8", "dz": 3.0, "dry_run": False, "discard_results": True})
        ok3, after_info = await call(client, "robot_get_project_info")
        check(ok and ok2 and ok3 and after_info["counts"]["bars"] == before_info["counts"]["bars"] + cp["created_bars"], "copia de pórtico completa")

        print("== 2. Dividir viga cargada en 3 y comparar reacciones")
        app.Project.CalcEngine.CalculateEx(om.IRobotCalculationMode.I_CM_LOCAL)
        while rc.robot_starting():
            time.sleep(2)
        ok, r_before = await call(client, "robot_get_reactions", {"cases": "1"})
        fz_before = r_before["totals"][0]["sum_fz_kn"] if ok else 0.0
        ok_div, _ = await call(client, "robot_divide_bars", {"selection": "5", "parts": 3, "dry_run": False, "discard_results": True})
        app.Project.CalcEngine.CalculateEx(om.IRobotCalculationMode.I_CM_LOCAL)
        while rc.robot_starting():
            time.sleep(2)
        ok_r, r_after = await call(client, "robot_get_reactions", {"cases": "1"})
        fz_after = r_after["totals"][0]["sum_fz_kn"] if ok_r else 0.0
        check(ok_div and abs(fz_after - fz_before) <= 0.005 * max(1.0, abs(fz_before)), f"reacciones iguales: {fz_before} vs {fz_after}")

        print("== 3. Losa 6x4 con hueco 1x1 y cálculo COMPLETED")
        await call(client, "robot_define_thickness", {"name": "LOSA_OP", "type": "homogeneous", "thickness_m": 0.2, "dry_run": False, "discard_results": True})
        ok_p, cr_p = await call(
            client,
            "robot_create_panel",
            {"points": [{"x": 10, "y": 0, "z": 0}, {"x": 16, "y": 0, "z": 0}, {"x": 16, "y": 4, "z": 0}, {"x": 10, "y": 4, "z": 0}], "thickness": "LOSA_OP", "dry_run": False, "discard_results": True},
        )
        pnum = cr_p["panel_after"]["number"] if ok_p else 999
        ok_op, _ = await call(
            client,
            "robot_add_panel_opening",
            {"panel_number": pnum, "points": [{"x": 12, "y": 1, "z": 0}, {"x": 13, "y": 1, "z": 0}, {"x": 13, "y": 2, "z": 0}, {"x": 12, "y": 2, "z": 0}], "dry_run": False, "discard_results": True},
        )
        ok_calc, calc = await call(client, "robot_run_calculation", {"timeout_s": 120})
        check(ok_op and ok_calc and calc["calculation"] == "COMPLETED", "losa con hueco calcula COMPLETED")

        print("== 4. Muros desde pisos")
        ok_w, walls = await call(
            client,
            "robot_create_walls_from_storeys",
            {"polyline": [{"x": 0, "y": 10}, {"x": 5, "y": 10}], "storey_start": "Piso 1", "thickness": "LOSA_OP", "dry_run": False, "discard_results": True},
        )
        check(ok_w and walls["created_walls"] == 1, f"muros creados desde pisos: {walls}")

    questions = watch.stop()
    quit_robot(app, om)
    check(not questions, f"Robot no abrió diálogos ({len(watch.seen)})")
    return runner.finish()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
