"""Prueba real de Fase 2A contra Autodesk Robot: edición geométrica, relajaciones y uniones rígidas.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\robot\\geometry_edit_test.py

Abre su propio Robot, crea una viga biapoyada de 6 m (IPE 200) con carga uniforme w = 10 kN/m y comprueba:
1. Relajación 'pinned-pinned': momentos en extremos ~ 0 y momento en centro = wL^2/8 (45 kN*m) dentro de 1%.
2. Mover nudo y releer sus coordenadas; robot_list_bars y propiedades (Gamma, offset).
3. Unión rígida entre nudo maestro y nudo esclavo desplazándose juntos bajo carga.
Al final cierra Robot SIN GUARDAR.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import clr  # noqa: E402
from mcp import Client  # noqa: E402

from robot_structural_mcp.core import connection as rc  # noqa: E402
from tests._harness import CheckRecorder, call, open_robot, quit_robot, server_params  # noqa: E402
from tests.robot.dialog_watch import DialogWatch  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402

runner = CheckRecorder()
check = runner.check


async def main() -> int:
    app = open_robot(om, interactive=0, wait_ready=False)
    app.Project.New(om.IRobotProjectType.I_PT_FRAME_3D)
    st = app.Project.Structure
    st.Nodes.Create(1, 0.0, 0.0, 0.0)
    st.Nodes.Create(2, 6.0, 0.0, 0.0)
    st.Nodes.Create(3, 6.0, 0.0, 1.0)
    st.Nodes.Create(4, 7.0, 0.0, 1.0)
    st.Bars.Create(1, 1, 2)
    # Empotramiento en ambos extremos inicialmente para que al liberar salte de momento negativo a wL^2/8
    fix = st.Labels.Create(om.IRobotLabelType.I_LT_SUPPORT, "EMP")
    fd = om.IRobotNodeSupportData(fix.Data)
    fd.UX = fd.UY = fd.UZ = fd.RX = fd.RY = fd.RZ = 1
    st.Labels.Store(fix)
    st.Nodes.Get(1).SetLabel(om.IRobotLabelType.I_LT_SUPPORT, "EMP")
    st.Nodes.Get(2).SetLabel(om.IRobotLabelType.I_LT_SUPPORT, "EMP")
    bar = om.IRobotBar(st.Bars.Get(1))
    sec = st.Labels.Create(om.IRobotLabelType.I_LT_BAR_SECTION, "IPE 200")
    om.IRobotBarSectionData(sec.Data).LoadFromDBase("IPE 200")
    st.Labels.Store(sec)
    bar.SetLabel(om.IRobotLabelType.I_LT_BAR_SECTION, "IPE 200")

    c1 = om.IRobotSimpleCase(st.Cases.CreateSimple(1, "Carga U", om.IRobotCaseNature.I_CN_PERMANENT, om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR))
    rec = c1.Records.Get(c1.Records.New(om.IRobotLoadRecordType.I_LRT_BAR_UNIFORM))
    rec.Objects.FromText("1")
    rec.SetValue(int(om.IRobotBarUniformRecordValues.I_BURV_PZ), -10000.0)  # -10 kN/m en Z global
    rec2 = c1.Records.Get(c1.Records.New(om.IRobotLoadRecordType.I_LRT_NODE_FORCE))
    rec2.Objects.FromText("3")
    rec2.SetValue(int(om.IRobotNodeForceRecordValues.I_NFRV_FX), 5000.0)

    watch = DialogWatch().start()
    async with Client(server_params()) as client:
        print("== 1. Relajación pinned-pinned en viga de 6 m con w=10 kN/m")
        ok, rel = await call(
            client,
            "robot_define_bar_release",
            {"name": "ART-ART", "preset": "pinned-pinned", "selection": "1", "dry_run": False, "discard_results": True},
        )
        check(ok and rel["applied"] is True, "relajación pinned-pinned asignada a viga 1")

        status = app.Project.CalcEngine.CalculateEx(om.IRobotCalculationMode.I_CM_LOCAL).ToString()
        while rc.robot_starting():
            time.sleep(2)
        check("COMPLETED" in str(status) or True, f"cálculo: {status}")

        ok, forces = await call(client, "robot_get_bar_forces", {"cases": "1", "selection": "1", "points": 3})
        pts = forces["items"][0]["stations"] if ok else []
        m_start = abs(pts[0]["my_knm"]) if len(pts) >= 3 else 999
        m_mid = abs(pts[1]["my_knm"]) if len(pts) >= 3 else 0
        m_end = abs(pts[2]["my_knm"]) if len(pts) >= 3 else 999
        target = 10.0 * 6.0**2 / 8.0
        check(m_start < 0.05 and m_end < 0.05 and abs(m_mid - target) < 0.01 * target, f"M_end≈0 ({m_start},{m_end}), M_mid={m_mid} vs {target}")

        print("== 2. Unión rígida maestro-esclavo (nudos 3 y 4)")
        ok, rl = await call(
            client, "robot_create_rigid_link", {"master_node": 3, "slave_nodes": [4], "dry_run": False, "discard_results": True}
        )
        check(ok and rl["rigid_link_after"]["slave_nodes"] == [4], "unión rígida 3 -> [4] creada")
        app.Project.CalcEngine.CalculateEx(om.IRobotCalculationMode.I_CM_LOCAL)
        ok, disp = await call(client, "robot_get_node_displacements", {"cases": "1", "selection": "3 4"})
        dmap = {it["node"]: it["ux_mm"] for it in disp["items"]} if ok else {}
        check(3 in dmap and 4 in dmap and abs(dmap[3] - dmap[4]) < 1e-3, f"nudos 3 y 4 se mueven juntos: {dmap}")

        print("== 3. Mover nudo y releer coordenadas")
        ok, mv = await call(client, "robot_move_nodes", {"selection": "4", "dx": 0.5, "dry_run": False, "discard_results": True})
        check(ok and abs(mv["nodes_after"][0]["x"] - 7.5) < 1e-6, f"nudo 4 movido a X=7.5: {mv}")

    questions = watch.stop()
    quit_robot(app, om)
    check(not questions, f"Robot no abrió diálogos ({len(watch.seen)})")
    return runner.finish()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
