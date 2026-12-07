"""Prueba de perfiles laminados y de proyectos: crear, nombrar, guardar y abrir.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\steel_project_test.py

Abre su propio Robot, crea con las herramientas MCP un proyecto nombrado en una carpeta nueva,
carga perfiles IPE y HEA del catálogo, los asigna a una barra, guarda, crea otro proyecto,
vuelve a abrir el primero y comprueba que los perfiles siguen ahí. Al final cierra Robot sin
guardar y borra la carpeta temporal. Se niega a empezar si ya hay un Robot abierto.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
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
    folder = Path(tempfile.gettempdir()) / "robot_mcp_steel_test"
    shutil.rmtree(folder, ignore_errors=True)
    first = folder / "Nave" / "nave_acero.rtd"
    second = folder / "Nave" / "otro.rtd"
    third = folder / "Nave" / "tercero.rtd"

    params = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT))
    async with Client(params) as client:
        print("== proyecto nuevo con nombre")
        ok, out = await call(client, "robot_new_project", {"structure_type": "FRAME_3D", "path": str(first)})
        check(not ok and "create_folder" in str(out), "carpeta inexistente sin create_folder: rechazado")
        ok, out = await call(client, "robot_new_project", {"structure_type": "FRAME_3D", "path": str(first), "create_folder": True})
        check(ok and out["applied"] is False and not first.exists(), "ensayo: no crea nada")
        args = {"structure_type": "FRAME_3D", "path": str(first), "create_folder": True, "dry_run": False, "discard_current": True}
        ok, out = await call(client, "robot_new_project", args)
        check(ok and first.is_file() and out["project_after"]["type"] == "FRAME_3D", f"proyecto creado y guardado: {str(out)[:200]}")
        ok, out = await call(client, "robot_new_project", {**args, "path": str(third), "discard_current": False})
        check(not ok and "discard_current" in str(out), "reemplazar un proyecto abierto sin discard_current: rechazado")

        print("== catálogos de perfiles")
        ok, out = await call(client, "robot_list_section_databases", {"count_sections": True})
        check(ok and out["total"] >= 1, f"bases activas: {[d['name'] for d in out.get('items', [])] if ok else out}")
        ok, out = await call(client, "robot_list_catalog_sections", {"family_filter": "IPE", "limit": 5})
        check(ok and out["total"] > 0, f"familia IPE: {[i['name'] for i in out.get('items', [])] if ok else out}")
        ipe = out["items"][0]["name"] if ok and out["items"] else "IPE 200"
        ok, out = await call(client, "robot_list_catalog_sections", {"family_filter": "HEA", "limit": 1})
        hea = out["items"][0]["name"] if ok and out["items"] else "HEA 200"
        ok, out = await call(client, "robot_add_steel_sections", {"sections": ["IPE 9999"]})
        check(not ok and "parecidos" in str(out), "perfil inexistente: rechazado con sugerencias")
        ok, out = await call(client, "robot_add_steel_sections", {"sections": [ipe.replace(" ", ""), hea], "dry_run": False})
        loaded = out.get("loaded", []) if ok else []
        check(ok and len(loaded) == 2 and all(x["area_cm2"] > 0 for x in loaded), f"perfiles cargados: {loaded}")
        ok, out = await call(client, "robot_add_steel_sections", {"sections": [ipe], "dry_run": False})
        check(ok and out["already_in_project"] == [ipe] and out["loaded"] == [], "volver a cargar: no duplica")

        print("== usar el perfil y guardar")
        await call(client, "robot_create_nodes", {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 6, "y": 0, "z": 0}], "dry_run": False})
        ok, out = await call(client, "robot_create_bars", {"bars": [{"start_node": 1, "end_node": 2, "section": ipe}], "dry_run": False})
        check(ok and out.get("created") == 1, f"barra con {ipe}")
        ok, out = await call(client, "robot_save_project", {"dry_run": False})
        check(ok, "guardado")

        print("== otro proyecto y volver a abrir el primero")
        ok, out = await call(client, "robot_new_project", {"structure_type": "SHELL", "path": str(second), "dry_run": False, "discard_current": True})
        check(ok and second.is_file(), "segundo proyecto creado")
        ok, out = await call(client, "robot_open_project", {"path": str(first), "dry_run": False, "discard_current": True})
        check(ok and Path(out["project_after"]["file"]).resolve() == first.resolve(), "primer proyecto abierto")
        ok, out = await call(client, "robot_list_sections", {})
        check(ok and ipe in [s["name"] for s in out["items"]], f"{ipe} sigue asignado tras reabrir")
        ok, out = await call(client, "robot_open_project", {"path": str(first)})
        check(ok and "ya es el proyecto activo" in str(out), "abrir el mismo archivo: no hace nada")

    print("== cierre")
    app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
    app = None
    time.sleep(6)
    shutil.rmtree(folder, ignore_errors=True)
    failed = [text for ok, text in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} comprobaciones correctas")
    for text in failed:
        print("   FALLO:", text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
