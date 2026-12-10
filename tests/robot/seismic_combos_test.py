"""Pruebas en Robot real para Fase 6B: sismo EC8 desde modal y combinaciones automáticas EC0.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\seismic_combos_test.py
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
from robot_structural_mcp.engineering.seismic import ec8_lateral_base_shear  # noqa: E402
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
            await call(client, "robot_set_preferences", {"codes": {"seismic": "EN 1998-1:2004", "combinations": "EN 1990:2002"}, "dry_run": False})
            await call(client, "robot_add_steel_sections", {"sections": ["HEA 200", "IPE 300"], "dry_run": False})
            await call(
                client,
                "robot_generate_structure",
                {"type": "frame_3d", "parameters": {"spans_x": [6.0], "spans_y": [6.0], "storey_heights": [3.0, 3.0, 3.0]}, "sections": {"column": "HEA 200", "beam": "IPE 300"}, "support": "Fixed", "dry_run": False},
            )
            await call(client, "robot_create_load_case", {"name": "G", "nature": "PERMANENT", "number": 1, "dry_run": False})
            await call(client, "robot_create_load_case", {"name": "Q", "nature": "LIVE", "number": 2, "dry_run": False})
            await call(client, "robot_add_loads", {"case": 1, "loads": [{"type": "bar_uniform", "bars": "1to24", "pz_kn_m": -15.0}], "dry_run": False})
            await call(client, "robot_add_loads", {"case": 2, "loads": [{"type": "bar_uniform", "bars": "1to24", "pz_kn_m": -10.0}], "dry_run": False})
            await call(client, "robot_create_modal_case", {"number": 3, "modes": 9, "mass_conversions": [{"case": 1, "factor": 1.0}, {"case": 2, "factor": 0.3}], "dry_run": False})

            ok_s, seis = await call(
                client,
                "robot_create_seismic_cases",
                {"modal_case": 3, "directions": ["X", "Y"], "code_params": {"ground_type": "C", "ag_g": 0.15, "q": 3.0, "spectrum_type": 1}, "mode_combination": "CQC", "dry_run": False},
            )
            check(ok_s and len(seis["cases_after"]) == 2, f"casos sísmicos X/Y creados: {seis}")
            sx = seis["cases_after"][0]["case"]
            sy = seis["cases_after"][1]["case"]

            ok_c, _ = await call(client, "robot_run_calculation", {"dry_run": False})
            check(ok_c, "cálculo modal + sísmico completado")

            _, mod = await call(client, "robot_get_modal_results", {"case": 3, "max_modes": 6})
            t1_x = mod["modes"][0]["period_s"]
            m_tot = mod["total_mass_kg"]["x"] / 1000.0
            hand = ec8_lateral_base_shear(t1_x, m_tot, ground_type="C", spectrum_type=1, ag_g=0.15, q=3.0, lam=0.85)
            _, rx = await call(client, "robot_get_reactions", {"cases": f"{sx} {sy}"})
            vx_robot = abs(rx["totals"][0]["fx_kn"])
            # Diferencia esperada frente al método de fuerzas laterales: Fb = Sd(T1)*m*lambda es uniemodal con lambda=0.85,
            # mientras el análisis modal espectral CQC suma masas efectivas de todos los modos en X.
            diff_pct = abs(vx_robot - hand["base_shear_kn"]) / hand["base_shear_kn"] * 100.0
            check(diff_pct <= 20.0, f"cortante basal X={vx_robot:.1f} kN vs lateral {hand['base_shear_kn']:.1f} kN (diff={diff_pct:.1f}%)")

            ok_cb, cmbs = await call(client, "robot_generate_code_combinations", {"sets": ["ULS", "SLS"], "replace_existing": False, "dry_run": False, "discard_results": True})
            check(ok_cb and cmbs["generated_count"] >= 2, f"combinaciones automáticas EC0 generadas: {cmbs.get('generated_count')}")
            has_uls = any(
                {f["case"]: round(f["factor"], 2) for f in c["factors"]} == {1: 1.35, 2: 1.5}
                for c in cmbs["combinations"]
            )
            has_sls = any(
                {f["case"]: round(f["factor"], 2) for f in c["factors"]} == {1: 1.0, 2: 1.0}
                for c in cmbs["combinations"]
            )
            check(has_uls and has_sls, "combinaciones EC0 contienen 1.35G+1.5Q y G+Q")
        return runner.finish()
    finally:
        quit_robot(app, om)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
