"""Pruebas en Robot real para Fase 2C: generación paramétrica e importación CSV/DXF.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\generate_import_test.py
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
FIXTURES = ROOT / "tests" / "fixtures"


async def main() -> int:
    app = open_robot(om, interactive=0, wait_ready=False)
    app.Project.New(om.IRobotProjectType.I_PT_FRAME_3D)
    try:
        async with Client(server_params()) as client:
            await wait_ready(client)
            ok, _ = await call(client, "robot_add_steel_sections", {"sections": ["HEA 200", "IPE 300"], "dry_run": False})
            check(ok, "cargar perfiles HEA 200 e IPE 300")

            ok, gen_res = await call(
                client,
                "robot_generate_structure",
                {
                    "type": "frame_3d",
                    "parameters": {"spans_x": [5.0, 6.0], "spans_y": [4.0], "storey_heights": [3.0, 3.0]},
                    "sections": {"column": "HEA 200", "beam": "IPE 300"},
                    "releases": {"beam": "pinned-pinned"},
                    "dry_run": False,
                },
            )
            check(ok and gen_res["created_nodes"] == 18 and gen_res["created_bars"] == 26, f"frame_3d generado en Robot: {gen_res}")

            ok, imp_res = await call(
                client,
                "robot_import_geometry",
                {
                    "path": str(FIXTURES / "import_nodes.csv"),
                    "bars_path": str(FIXTURES / "import_bars.csv"),
                    "dry_run": False,
                },
            )
            check(ok and imp_res["created_bars"] == 3, f"importación CSV aplicada en Robot: {imp_res}")
    finally:
        quit_robot(app, om)
    return runner.summary()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
