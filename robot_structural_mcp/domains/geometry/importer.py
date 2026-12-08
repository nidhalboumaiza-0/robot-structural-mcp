"""Herramienta MCP de importación de geometría desde archivos locales CSV, XLSX y DXF."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.guard import _delete_created, _execute
from ...core.schema import WRITE, DiscardResults, DryRun
from ...core.session import Session
from ...engineering.importers import DxfPlane, ImportFormat, LengthUnit, parse_geometry_file
from ._batch_build import apply_nodes_and_bars, plan_nodes_and_bars, validate_model_labels

_DEP_HINT = 'Instala las dependencias opcionales con: .venv\\Scripts\\python.exe -m pip install -e ".[import]" (o pip install ezdxf openpyxl).'


def _work_import_geometry(
    s: Session,
    path: str,
    bars_path: str | None,
    fmt: ImportFormat,
    units: LengthUnit,
    z: float,
    layer_map: dict[str, str] | None,
    plane: DxfPlane,
    merge_existing: bool,
    dry_run: bool,
    discard_results: bool,
) -> dict[str, Any]:
    try:
        parsed = parse_geometry_file(path, bars_path=bars_path, fmt=fmt, units=units, z=z, layer_map=layer_map, plane=plane)
    except ImportError as exc:
        pkg = str(exc)
        raise ToolError(f"Falta la librería opcional '{pkg}' para importar este formato. {_DEP_HINT}") from exc
    except (FileNotFoundError, ValueError) as exc:
        raise ToolError(str(exc)) from exc

    secs = {br["section"] for br in parsed["bars"] if br.get("section")}
    mats = {br["material"] for br in parsed["bars"] if br.get("material")}
    validate_model_labels(s, secs, materials=mats)

    raw_nodes = [(nd["id"], nd["x"], nd["y"], nd["z"]) for nd in parsed["nodes"]]
    plan_nb = plan_nodes_and_bars(s, raw_nodes, parsed["bars"], merge_existing=merge_existing)
    plan: dict[str, Any] = {
        "format": parsed["format"],
        "nodes_to_create": len(plan_nb["nodes_to_create"]),
        "bars_to_create": len(plan_nb["bars_to_create"]),
        "reused_nodes": plan_nb["reused_nodes"],
        "reused_bars": plan_nb["reused_bars"],
        "bounding_box": parsed["bounding_box"],
        "duplicates_merged": parsed["duplicates_merged"],
        "zero_length_skipped": parsed["zero_length_skipped"],
        "duplicate_bars_skipped": parsed["duplicate_bars_skipped"],
        "sections_used": sorted(secs),
    }
    if parsed.get("plane"):
        plan["plane"] = parsed["plane"]
    if parsed["ignored_entities"]:
        plan["ignored_entities"] = parsed["ignored_entities"]
    if parsed["unmapped_layers"]:
        plan["unmapped_layers"] = parsed["unmapped_layers"]

    created_nodes: list[int] = []
    created_bars: list[int] = []

    def apply() -> dict[str, Any]:
        apply_nodes_and_bars(s, plan_nb["nodes_to_create"], plan_nb["bars_to_create"], created_nodes, created_bars)
        return {"created_nodes": len(created_nodes), "created_bars": len(created_bars)}

    def rollback() -> list[Any]:
        om = s.om
        reverted: list[Any] = []
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_BAR, created_bars))
        reverted.extend(_delete_created(s, om.IRobotObjectType.I_OT_NODE, created_nodes))
        return reverted

    changed = bool(plan_nb["nodes_to_create"] or plan_nb["bars_to_create"])
    return _execute(
        s, tool="robot_import_geometry", dry_run=dry_run, discard_results=discard_results,
        plan=plan, apply=apply, affects_results=changed, rollback=rollback,
    )


async def robot_import_geometry(
    path: Annotated[str, Field(min_length=1, description="Ruta local en la máquina de Robot al archivo CSV, XLSX o DXF.")],
    bars_path: Annotated[str | None, Field(description="Archivo CSV secundario con las barras cuando nudos y barras van separados.")] = None,
    format: Annotated[ImportFormat, Field(description="Formato de entrada: auto (por extensión) | csv | xlsx | dxf.")] = "auto",
    units: Annotated[LengthUnit, Field(description="Unidades de coordenadas del archivo: m | cm | mm.")] = "m",
    z: Annotated[float, Field(description="Cota Z (m) por defecto para entidades 2D.")] = 0.0,
    layer_map: Annotated[dict[str, str] | None, Field(description="DXF: mapa capa -> sección existente en Robot, p. ej. {'POTEAUX':'HEA 200'}.")] = None,
    plane: Annotated[DxfPlane, Field(description="DXF: plano del dibujo respecto al modelo ('xy' planta, 'xz' alzado Y=z, 'yz' lateral X=z).")] = "xy",
    merge_existing: Annotated[bool, Field(description="true = reutiliza barras coincidentes con el modelo actual; false = rechaza solapes.")] = False,
    dry_run: DryRun = True,
    discard_results: DiscardResults = False,
) -> dict[str, Any]:
    """Importa nudos y barras desde archivos locales CSV, XLSX o DXF con fusión por tolerancia y previsualización."""
    return await on_robot(
        lambda s: _work_import_geometry(s, path, bars_path, format, units, z, layer_map, plane, merge_existing, dry_run, discard_results)
    )


def register_write(mcp: MCPServer) -> None:
    """Registra la herramienta de importación de geometría desde archivo local."""
    mcp.tool(name="robot_import_geometry", title="Importar geometría desde archivo", annotations=WRITE)(robot_import_geometry)
