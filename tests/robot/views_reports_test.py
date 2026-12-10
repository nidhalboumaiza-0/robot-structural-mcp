"""Pruebas en Robot real para Fase 9A: vistas, reset_view, captura PNG, nota PrintEngine RTF e informe DOCX/HTML.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\views_reports_test.py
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
from tests._harness import FIXTURE_SCRIPT, CheckRecorder, call, open_robot, quit_robot, server_params, wait_ready  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402

runner = CheckRecorder()
check = runner.check


async def main() -> int:
    app = open_robot(om, interactive=1, wait_ready=True)
    try:
        import subprocess

        subprocess.run([sys.executable, str(FIXTURE_SCRIPT)], check=True)
        vm = app.Project.ViewMngr
        vm.CreateTable(om.IRobotTableType.I_TT_BARS, om.IRobotTableDataType.I_TDT_DEFAULT)

        async with Client(server_params()) as client:
            await wait_ready(client)
            await call(client, "robot_run_calculation", {"dry_run": False})
            await call(client, "robot_set_view", {"projection": "xz", "diagrams": ["MY"], "cases": "1"})

            with tempfile.TemporaryDirectory() as td:
                ok_b, cap_before = await call(client, "robot_capture_view", {"filename": "before_reset", "output_dir": td})
                check(ok_b and Path(cap_before["path"]).stat().st_size > 10_240, "captura antes de reset PNG > 10 kB")

                ok_r, reset_res = await call(client, "robot_reset_view", {})
                check(ok_r and reset_res.get("reset") is True, f"robot_reset_view: {reset_res.get('completed')}")
                view = om.IRobotView(vm.GetView(1))
                check("3DXYZ" in str(view.Projection), f"proyección restablecida a 3D XYZ ({view.Projection})")

                ok_a, cap_after = await call(client, "robot_capture_view", {"filename": "after_reset", "output_dir": td})
                check(ok_a and Path(cap_after["path"]).stat().st_size > 10_240, "captura después de reset PNG > 10 kB")

                ok_n, note = await call(client, "robot_export_calc_note", {"filename": "nota_robot", "format": "rtf", "output_dir": td})
                rtf_path = Path(note.get("path", ""))
                check(ok_n and rtf_path.exists() and rtf_path.stat().st_size > 500, f"nota PrintEngine RTF creada ({rtf_path.stat().st_size if rtf_path.exists() else 0} B)")

                ok_g, rep = await call(
                    client,
                    "robot_generate_report",
                    {"filename": "rapport_final", "language": "fr", "image_paths": [cap_after["path"]], "output_dir": td},
                )
                rep_path = Path(rep.get("path", ""))
                check(ok_g and rep_path.exists() and rep.get("images_embedded", 0) >= 1 and len(rep.get("table_of_contents", [])) == 10, f"informe {rep.get('format')} generado con índice e imagen")
    finally:
        quit_robot(app, om)
    return runner.summary("views_reports_test")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
