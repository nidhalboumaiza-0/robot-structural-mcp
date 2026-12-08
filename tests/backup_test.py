"""Prueba real de copias de seguridad automáticas y restauración contra Robot.

Uso (con Robot CERRADO):  .venv\\Scripts\\python.exe tests\\backup_test.py

Abre su propio Robot, crea y guarda un pórtico en carpeta temporal, aplica dos cambios
comprobando las copias de seguridad y que Project.FileName no cambia, restaura la copia
anterior verificando el conteo de nudos, prueba save_over_original=true y ROBOT_MCP_BACKUP=0,
y al final cierra Robot sin guardar.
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

    tmp = Path(tempfile.mkdtemp(prefix="robot_mcp_real_backup_"))
    project_file = tmp / "portico_respaldo.rtd"
    local_app = tmp / "localappdata"
    env = {**os.environ, "LOCALAPPDATA": str(local_app)}

    try:
        params = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT), env=env)
        async with Client(params) as client:
            ok, out = await call(
                client,
                "robot_new_project",
                {"structure_type": "FRAME_3D", "path": str(project_file), "create_folder": True, "dry_run": False, "discard_current": True},
            )
            check(ok and project_file.is_file(), f"proyecto creado: {project_file}")

            # Cambio 1: 4 nudos (el respaldo previo tenía 0 nudos)
            ok, out1 = await call(
                client,
                "robot_create_nodes",
                {"nodes": [{"x": 0, "y": 0, "z": 0}, {"x": 5, "y": 0, "z": 0}, {"x": 5, "y": 4, "z": 0}, {"x": 0, "y": 4, "z": 0}], "dry_run": False},
            )
            bk1 = out1.get("backup") if ok else None
            ok_info, info1 = await call(client, "robot_get_project_info")
            check(ok and bk1 and Path(bk1).is_file(), f"cambio 1 respaldado: {bk1}")
            check(ok_info and Path(info1["file"]).resolve() == project_file.resolve(), "FileName sin cambios tras cambio 1")

            await asyncio.sleep(1.1)
            # Cambio 2: +2 nudos (total 6; el respaldo previo tiene 4 nudos)
            ok, out2 = await call(
                client,
                "robot_create_nodes",
                {"nodes": [{"x": 0, "y": 0, "z": 3}, {"x": 5, "y": 0, "z": 3}], "dry_run": False},
            )
            bk2 = out2.get("backup") if ok else None
            ok_info, info2 = await call(client, "robot_get_project_info")
            check(ok and bk2 and Path(bk2).is_file() and bk2 != bk1, f"cambio 2 respaldado: {bk2}")
            check(ok_info and info2["counts"]["nodes"] == 6 and Path(info2["file"]).resolve() == project_file.resolve(), "6 nudos y FileName intacto")

            ok, listed = await call(client, "robot_list_backups", {})
            check(ok and listed["total"] >= 2 and listed["items"][0]["path"] == bk2, f"listado más reciente primero: {listed.get('total')}")

            # Restaurar bk2 devuelve el modelo de 4 nudos sin tocar el archivo de respaldo
            ok, rest = await call(client, "robot_restore_backup", {"backup": bk2, "dry_run": False, "discard_current": True})
            ok_info, info_rest = await call(client, "robot_get_project_info")
            check(ok and ok_info and info_rest["counts"]["nodes"] == 4, f"restaurado a 4 nudos: {info_rest if ok_info else out}")

            # save_over_original=true guarda sobre project_file
            ok, over = await call(
                client,
                "robot_restore_backup",
                {"backup": bk2, "save_over_original": True, "dry_run": False, "discard_current": True},
            )
            check(ok and Path(over["project_after"]["file"]).resolve() == project_file.resolve(), "save_over_original guarda sobre el original")

        # Con ROBOT_MCP_BACKUP=0 no se crean copias nuevas
        env_off = {**env, "ROBOT_MCP_BACKUP": "0"}
        params_off = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT), env=env_off)
        async with Client(params_off) as client:
            ok, before_list = await call(client, "robot_list_backups", {"limit": 50})
            ok, no_bk = await call(client, "robot_create_nodes", {"nodes": [{"x": 9, "y": 9, "z": 0}], "dry_run": False})
            ok, after_list = await call(client, "robot_list_backups", {"limit": 50})
            check(ok and "backup" not in no_bk and after_list["total"] == before_list["total"], "ROBOT_MCP_BACKUP=0 no crea copias")
    finally:
        app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
        app = None
        time.sleep(6)
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [text for ok, text in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} comprobaciones correctas")
    for text in failed:
        print("   FALLO:", text)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
