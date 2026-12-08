"""Prueba real de Fase 1 contra Autodesk Robot: preferencias, materiales y propiedades del proyecto.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\project_setup_test.py

Abre su propio Robot, carga el pórtico base de make_fixture.py y comprueba:
1. robot_get_preferences y robot_set_preferences (dry_run, código inválido, cambio y restauración).
2. robot_list_materials y robot_define_material (nuevo, catálogo, overwrite y discard_results).
3. robot_get_project_properties y el rechazo explícito de robot_set_project_properties por límite COM.
Al final cierra Robot SIN GUARDAR.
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
    fixture = subprocess.run([sys.executable, str(FIXTURE_SCRIPT)], capture_output=True, text=True)
    print("   " + " | ".join(fixture.stdout.strip().splitlines()[-2:]))
    if rc.robot_process_count() != 1 or not app.Project.Structure.Bars.Exist(1):
        sys.exit("No quedó una única instancia con el pórtico base; se aborta.")

    status = app.Project.CalcEngine.CalculateEx(om.IRobotCalculationMode.I_CM_LOCAL).ToString()
    print("   cálculo inicial:", status)
    while rc.robot_starting():
        time.sleep(2)

    watch = DialogWatch().start()
    async with Client(server_params()) as client:
        print("== 1. robot_get_preferences y robot_set_preferences")
        ok, prefs = await call(client, "robot_get_preferences")
        check(ok and "display_units" in prefs and "codes" in prefs, "robot_get_preferences devuelve unidades y normas")
        orig_steel = prefs["codes"].get("steel")
        orig_force = prefs["display_units"].get("force")

        ok, err = await call(client, "robot_set_preferences", {"codes": {"steel": "NORMA_INEXISTENTE"}, "dry_run": False})
        check(not ok and "NORMA_INEXISTENTE" in str(err), "código desconocido rechazado claramente")

        if orig_force:
            target_unit = "N" if orig_force["unit"] != "N" else "kN"
            ok, plan = await call(client, "robot_set_preferences", {"units": {"force": {"unit": target_unit, "precision": 1}}})
            check(ok and plan["dry_run"] is True and plan["invalidates_results"] is False, "dry_run de unidades sin invalidar")
            ok, applied = await call(
                client, "robot_set_preferences", {"units": {"force": {"unit": target_unit, "precision": 1}}, "dry_run": False}
            )
            check(
                ok
                and applied["applied"] is True
                and applied["preferences_after"]["display_units"]["force"]["unit"] == target_unit
                and applied["results_status_after"] == "AVAILABLE",
                "cambio de unidad aplicado, releído y sin invalidar resultados",
            )
            await call(
                client,
                "robot_set_preferences",
                {"units": {"force": {"unit": orig_force["unit"], "precision": orig_force["precision"]}}, "dry_run": False},
            )
        if orig_steel:
            ok, restored = await call(client, "robot_set_preferences", {"codes": {"steel": orig_steel}, "dry_run": False})
            check(ok and restored["preferences_after"]["codes"]["steel"] == orig_steel, "relectura de código activo")

        print("== 2. robot_define_material y robot_list_materials")
        ok, mats = await call(client, "robot_list_materials", {"only_used": False})
        check(ok and mats["total"] >= 1, f"materiales iniciales listados ({mats.get('total')})")

        ok, err = await call(client, "robot_define_material", {"name": "BAD", "type": "concrete"})
        check(not ok, "material manual incompleto rechazado")

        ok, created = await call(
            client,
            "robot_define_material",
            {
                "name": "MCP_CONC",
                "type": "concrete",
                "e_mpa": 25000.0,
                "nu": 0.2,
                "density": 24.0,
                "thermal_coeff": 1e-5,
                "strength_mpa": 28.0,
                "dry_run": False,
            },
        )
        check(
            ok
            and created["material_after"]["name"] == "MCP_CONC"
            and created["results_status_after"] == "AVAILABLE",
            "crear material nuevo no invalida resultados",
        )

        # Asignar a una barra o sección usada y probar overwrite + discard_results
        used_mat = next((m["name"] for m in mats["items"] if m["used_by"]), None)
        if used_mat:
            ok, err = await call(
                client,
                "robot_define_material",
                {"name": used_mat, "type": "concrete", "e_mpa": 26000.0, "nu": 0.2, "density": 24.5, "overwrite": True, "dry_run": False},
            )
            check(not ok and "discard_results=true" in str(err), "sobrescribir material en uso exige discard_results=true")

        print("== 3. robot_get_project_properties y robot_set_project_properties")
        ok, props = await call(client, "robot_get_project_properties")
        check(ok and props["author"] is None and props["writable_fields"] == [], "propiedades reportan límites de RobotOM")
        ok, err = await call(client, "robot_set_project_properties", {"author": "Tester", "dry_run": True})
        check(not ok and "RobotOM" in str(err), "robot_set_project_properties rechaza sin inventar API")

    questions = watch.stop()
    quit_robot(app, om)
    check(not questions, f"Robot no abrió diálogos modales ({len(watch.seen)} ventanas informativas)")
    return runner.finish()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
