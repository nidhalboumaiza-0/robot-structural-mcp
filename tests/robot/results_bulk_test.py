"""Pruebas en Robot real para Fase 7A: consulta masiva (>10.000 valores), envolvente 100+ combinaciones y CSV.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\results_bulk_test.py
"""

from __future__ import annotations

import csv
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
    app.Project.New(om.IRobotProjectType.I_PT_FRAME_3D)
    try:
        async with Client(server_params()) as client:
            await wait_ready(client)
            await call(
                client,
                "robot_generate_structure",
                {
                    "template": "frame_3d",
                    "x_spans": [5.0, 5.0, 5.0],
                    "y_spans": [4.0, 4.0],
                    "z_storeys": [3.5, 3.0, 3.0],
                    "section": "HEA 200",
                    "dry_run": False,
                },
            )
            await call(client, "robot_add_loads", {"case_name": "DL", "nature": "PERMANENT", "load_type": "self_weight", "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "LL", "nature": "LIVE", "load_type": "bar_uniform", "pz": -5.0, "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "WX", "nature": "WIND", "load_type": "bar_uniform", "px": 2.0, "dry_run": False})
            await call(client, "robot_add_loads", {"case_name": "WY", "nature": "WIND", "load_type": "bar_uniform", "py": 2.0, "dry_run": False})
            # 105 combinaciones para envolvente a gran escala
            combos = [
                {
                    "name": f"C{k}",
                    "type": "ULS",
                    "factors": [
                        {"case": 1, "factor": 1.2 + 0.01 * (k % 5)},
                        {"case": 2, "factor": 1.0 + 0.05 * (k % 7)},
                        {"case": 3, "factor": 0.4 * ((k % 3) - 1)},
                        {"case": 4, "factor": 0.4 * (((k + 1) % 3) - 1)},
                    ],
                }
                for k in range(1, 106)
            ]
            await call(client, "robot_create_combinations", {"combinations": combos, "dry_run": False})
            ok, calc = await call(client, "robot_run_calculation", {"dry_run": False})
            check(ok, f"cálculo completado: {calc.get('status')}")

            ok, bulk = await call(
                client,
                "robot_query_results",
                {"object_type": "bars", "case_filter": "ULS", "points": 3, "limit": 50000},
            )
            val_count = len(bulk.get("rows", [])) * 6
            check(ok and val_count >= 10000, f"robot_query_results devolvió {val_count} valores en 1 llamada (method={bulk.get('method')})")

            ok, env = await call(
                client,
                "robot_get_envelope",
                {"object_type": "bars", "case_filter": "ULS", "selection": "1 2 3", "quantities": ["MY"], "points": 3},
            )
            check(ok and env.get("cases_evaluated") == 105 and len(env.get("items", [])) == 3, "envolvente evaluó las 105 combinaciones")
            # Contrastar 3 barras contra lectura directa de la combinación gobernante
            for item in env.get("items", []):
                bid = item["object"]
                gov_case = item["envelopes"]["MY"]["max"]["case"]
                gov_val = item["envelopes"]["MY"]["max"]["value"]
                ok_d, manual = await call(
                    client, "robot_get_bar_forces", {"cases": str(gov_case), "selection": str(bid), "points": 3}
                )
                manual_max = max(st["my_knm"] for st in manual["items"][0]["by_case"][0]["stations"])
                check(ok_d and abs(gov_val - manual_max) < 1e-2, f"barra {bid}: envolvente {gov_val} == manual {manual_max} (caso {gov_case})")

            with tempfile.TemporaryDirectory() as td:
                ok_e, exp = await call(
                    client,
                    "robot_export_results",
                    {"filename": "bulk_forces", "data": bulk, "format": "csv", "delimiter": ";", "output_dir": td},
                )
                with Path(exp["path"]).open("r", encoding="utf-8-sig") as fh:
                    rows = list(csv.reader(fh, delimiter=";"))
                check(ok_e and len(rows) == len(bulk["rows"]) + 1, f"CSV exportado con {len(rows) - 1} filas de datos")
    finally:
        quit_robot(app, om)
    return runner.summary("results_bulk_test")


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
