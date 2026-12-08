"""Prueba real de flecha absoluta (11 estaciones) contra Robot: voladizo y viga biapoyada.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\deflection_test.py

Abre su propio Robot, crea un voladizo de 3 m con carga puntual en la punta y una viga
biapoyada de 6 m con carga uniforme, calcula y verifica:
- Voladizo: |flecha absoluta − PL³/(3EI)| ≤ 2 % en x_uz_absolute = 1.0.
- Viga biapoyada: flecha absoluta = flecha respecto a la cuerda.
Al final cierra Robot sin guardar.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import clr  # noqa: E402
from mcp import Client, StdioServerParameters  # noqa: E402

from robot_structural_mcp import robot_com as rc  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402

checks: list[tuple[bool, str]] = []


def check(ok: bool, text: str) -> bool:
    checks.append((bool(ok), text))
    print(("   [OK] " if ok else "   [FALLO] ") + text)
    return bool(ok)


async def call(client: Client, name: str, args: dict | None = None) -> tuple[bool, object]:
    result = await client.call_tool(name, args or {})
    text = "".join(getattr(block, "text", "") for block in result.content)
    try:
        return not result.is_error, json.loads(text)
    except ValueError:
        return not result.is_error, text


async def main() -> int:  # noqa: C901
    if rc.robot_process_count() != 0:
        sys.exit("Hay un Robot abierto. Ciérralo: esta prueba abre el suyo y lo cierra sin guardar.")
    app = rc.create_application(om)
    app.Visible = 1
    app.Interactive = 1
    while rc.robot_starting():
        time.sleep(2)

    params = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT))
    try:
        async with Client(params) as client:
            ok, out = await call(client, "robot_new_project", {"structure_type": "FRAME_3D", "dry_run": False, "discard_current": True})
            check(ok, "proyecto FRAME_3D creado")

            await call(
                client,
                "robot_create_nodes",
                {
                    "nodes": [
                        {"x": 0.0, "y": 0.0, "z": 3.0},  # 1: empotramiento del voladizo
                        {"x": 3.0, "y": 0.0, "z": 3.0},  # 2: punta libre del voladizo (L = 3 m)
                        {"x": 0.0, "y": 4.0, "z": 3.0},  # 3: apoyo izq. viga biapoyada
                        {"x": 6.0, "y": 4.0, "z": 3.0},  # 4: apoyo der. viga biapoyada (L = 6 m)
                    ],
                    "dry_run": False,
                },
            )
            await call(client, "robot_define_support", {"name": "Emp", "ux": True, "uy": True, "uz": True, "rx": True, "ry": True, "rz": True, "dry_run": False})
            await call(client, "robot_define_support", {"name": "Art", "ux": True, "uy": True, "uz": True, "rx": True, "ry": False, "rz": False, "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "1", "support": "Emp", "dry_run": False})
            await call(client, "robot_assign_support", {"selection": "3 4", "support": "Art", "dry_run": False})

            await call(
                client,
                "robot_define_concrete_section",
                {"name": "V30x50", "kind": "beam", "b_cm": 30, "h_cm": 50, "dry_run": False},
            )
            await call(
                client,
                "robot_create_bars",
                {
                    "bars": [
                        {"start_node": 1, "end_node": 2, "section": "V30x50"},
                        {"start_node": 3, "end_node": 4, "section": "V30x50"},
                    ],
                    "dry_run": False,
                },
            )
            await call(client, "robot_create_load_case", {"name": "Punta", "nature": "LIVE", "number": 1, "dry_run": False})
            await call(
                client,
                "robot_add_loads",
                {
                    "case": 1,
                    "loads": [
                        {"type": "node_force", "nodes": "2", "fz_kn": -50.0},
                        {"type": "bar_uniform", "bars": "2", "pz_kn_m": -10.0},
                    ],
                    "dry_run": False,
                },
            )
            ok, calc = await call(client, "robot_run_calculation", {})
            check(ok and calc.get("calculation") == "COMPLETED", f"cálculo: {calc}")

            # Calcular PL^3 / (3EI) usando el E e I reales de Robot
            ok_sec, secs = await call(client, "robot_list_sections", {})
            ok_mat, mats = await call(client, "robot_list_materials", {})
            sec = next(s for s in secs["items"] if s["name"] == "V30x50") if ok_sec else {}
            mat = next(m for m in mats["items"] if m["name"] == sec.get("material")) if ok_mat else {}
            e_pa = float(mat["e_mpa"]) * 1e6
            i_m4 = float(sec["iy_cm4"]) * 1e-8
            theory_mm = (50_000.0 * (3.0**3) / (3.0 * e_pa * i_m4)) * 1e3

            ok_c, chord = await call(client, "robot_get_bar_deflections", {"cases": "1", "reference": "chord"})
            ok_a, absolute = await call(client, "robot_get_bar_deflections", {"cases": "1", "reference": "absolute"})
            check(ok_c and ok_a, "lectura de flechas chord y absolute")

            by_bar_c = {item["bar"]: item["by_case"][0] for item in chord["items"]} if ok_c else {}
            by_bar_a = {item["bar"]: item["by_case"][0] for item in absolute["items"]} if ok_a else {}

            cant_abs = by_bar_a.get(1, {})
            rel_err = abs(cant_abs.get("uz_mm", 0.0) - theory_mm) / theory_mm
            check(
                rel_err <= 0.02 and cant_abs.get("x_uz_absolute") == 1.0,
                f"voladizo: absolute={cant_abs.get('uz_mm')} mm ≈ PL³/3EI={theory_mm:.3f} mm (err={rel_err:.2%}, x={cant_abs.get('x_uz_absolute')})",
            )

            beam_c = by_bar_c.get(2, {}).get("uz_mm", -1.0)
            beam_a = by_bar_a.get(2, {}).get("uz_mm", -2.0)
            check(abs(beam_a - beam_c) <= 0.02 * max(beam_c, 1e-6), f"viga biapoyada: absolute ({beam_a} mm) = chord ({beam_c} mm)")
    finally:
        app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
        app = None
        time.sleep(6)

    failed = [text for ok, text in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} comprobaciones correctas")
    for text in failed:
        print("   FALLO:", text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
