"""Generación de informe completo DOCX/HTML construido por el servidor MCP (9.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ...core.connection import on_robot
from ...core.session import Session
from ...engineering.report_builder import build_report_file
from ..loads.audit import _work_audit_loads
from ..project.preferences import _work_get_preferences
from ..project.read import _project_info_work
from ..results.common import DISPLACEMENTS, FORCES
from ..results.elements import _work_reactions
from ..results.summary import _work_modal_results, _work_result_extremes
from ..sections.read import _work_list_materials, _work_list_sections
from ..supports.read import _work_list_supports
from ..views.capture import capture_view_to_file
from .calc_note import REPORT_ANNOTATIONS


def _safe(call: Any, default: Any = None) -> Any:
    try:
        return call()
    except Exception:
        return default


def _collect_combinations(s: Session) -> list[dict[str, Any]]:
    col = s.structure.Cases.GetAll()
    out: list[dict[str, Any]] = []
    for i in range(1, int(col.Count) + 1):
        c = s.om.IRobotCase(col.Get(i))
        if str(c.Type) not in ("COMBINATION", "CODE_COMBINATION"):
            continue
        cmb = s.om.IRobotCaseCombination(c)
        mngr = cmb.CaseFactors
        terms = [f"{float(mngr.Get(j).Factor):.2f}·[{int(mngr.Get(j).CaseNumber)}]" for j in range(1, int(mngr.Count) + 1)]
        out.append({"number": int(c.Number), "name": str(c.Name), "combination_type": str(cmb.CombinationType), "formula": " + ".join(terms)})
    return out


def _collect_results(s: Session, case_nums: list[int]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    res_block: dict[str, Any] = {}
    if case_nums and bool(s.structure.Results.Available):
        cases_str = " ".join(str(n) for n in case_nums[:30])
        reac = _safe(lambda: _work_reactions(s, cases_str, None, 1, 0))
        if reac:
            res_block["reaction_totals"] = reac.get("totals") or []
        dext = _safe(lambda: _work_result_extremes(s, "node_displacements", cases_str, None, None, None, None, list(DISPLACEMENTS)))
        if dext:
            res_block["displacement_extremes"] = dext.get("extremes") or []
        bext = _safe(lambda: _work_result_extremes(s, "bar_forces", cases_str, None, None, None, None, list(FORCES)))
        if bext:
            res_block["bar_extremes"] = bext.get("extremes") or []
    modal = _safe(lambda: _work_modal_results(s, None, 30)) if bool(s.structure.Results.Available) else None
    return res_block, modal


def _collect_checks(s: Session, user_checks: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = dict(user_checks or {})
    if "model_check" not in out:
        from ..analysis.model_check import _work_check_model

        mc = _safe(lambda: _work_check_model(s))
        if mc:
            out["model_check"] = {
                "passes": bool(mc.get("ok")),
                "summary": f"{len(mc.get('errors', []))} errors / {len(mc.get('warnings', []))} warnings",
                "limit_desc": "0 errors",
            }
    return out


def _work_generate_report(
    s: Session,
    filename: str,
    language: Literal["fr", "es"],
    fmt: Literal["docx", "html"],
    capture_views: list[Literal["3d_xyz", "xy", "xz", "yz"]] | None,
    image_paths: list[str] | None,
    checks_data: dict[str, Any] | None,
    export_pdf: bool,
    output_dir: str | None,
    overwrite: bool,
) -> dict[str, Any]:
    rtd = str(getattr(s.project, "FileName", "") or "")
    folder = Path(output_dir) if output_dir else (Path(rtd).parent if rtd else Path.cwd())
    folder.mkdir(parents=True, exist_ok=True)
    clean_name = Path(filename).stem
    base_path = folder / clean_name

    project_info = _project_info_work(s)
    prefs = _safe(lambda: _work_get_preferences(s), {})
    materials = (_safe(lambda: _work_list_materials(s, False), {}) or {}).get("items") or []
    sections = (_safe(lambda: _work_list_sections(s, True), {}) or {}).get("items") or []
    supports_res = _safe(lambda: _work_list_supports(s, True), {"items": []})
    audit_loads = _safe(lambda: _work_audit_loads(s, None), {})
    combos = _safe(lambda: _collect_combinations(s), [])
    all_case_nums = [int(c["case"]) for c in (audit_loads.get("cases") or [])] + [int(c["number"]) for c in combos]
    results_block, modal_block = _collect_results(s, all_case_nums)
    checks_block = _collect_checks(s, checks_data)

    images: list[dict[str, Any]] = []
    skipped_captures: list[str] = []
    for pstr in image_paths or []:
        p = Path(pstr)
        if not p.exists():
            raise ToolError(f"No existe la imagen indicada '{pstr}'.")
        images.append({"path": str(p), "title": p.stem})
    for proj in capture_views or []:
        try:
            cap_path, _, cap_meta = capture_view_to_file(
                s,
                filename=f"{clean_name}_{proj}.png",
                projection=proj,
                title=f"Vue {proj.upper()}",
                output_dir=str(folder),
                overwrite=True,
            )
            images.append({"path": str(cap_path), "title": cap_meta["title"]})
        except Exception as exc:
            skipped_captures.append(f"{proj}: {exc}")

    payload = {
        "project": project_info,
        "preferences": prefs,
        "materials": materials,
        "sections": sections,
        "supports": supports_res.get("items") or [],
        "audit_loads": audit_loads,
        "combinations": combos,
        "results": results_block,
        "modal": modal_block,
        "checks": checks_block,
        "images": images,
    }
    try:
        meta = build_report_file(
            payload,
            base_path,
            requested_format=fmt,
            language=language,
            overwrite=overwrite,
            export_pdf=export_pdf,
        )
    except FileExistsError as exc:
        raise ToolError(str(exc)) from exc
    meta["generated"] = True
    meta["images_embedded"] = len(images)
    if skipped_captures:
        meta["skipped_captures"] = skipped_captures
    return meta


async def robot_generate_report(
    filename: Annotated[str, Field(min_length=1, max_length=120, description="Nombre base del informe (sin extensión).")] = "rapport_calcul",
    language: Annotated[Literal["fr", "es"], Field(description="Idioma del informe: 'fr' (francés, por defecto) o 'es' (español).")] = "fr",
    format: Annotated[Literal["docx", "html"], Field(description="Formato deseado: 'docx' (requiere python-docx; si falta pasa a 'html').")] = "docx",
    capture_views: Annotated[list[Literal["3d_xyz", "xy", "xz", "yz"]] | None, Field(description="Vistas de Robot a capturar automáticamente e incrustar.")] = None,
    image_paths: Annotated[list[str] | None, Field(description="Rutas locales de imágenes PNG adicionales a incrustar.")] = None,
    checks_data: Annotated[dict[str, Any] | None, Field(description="Resultados opcionales de verificaciones previas (p. ej. robot_check_*) para la tabla resumen.")] = None,
    export_pdf: Annotated[bool, Field(description="true = intenta convertir DOCX a PDF con docx2pdf (requiere Word).")] = False,
    output_dir: Annotated[str | None, Field(description="Carpeta destino (omitir = junto al .rtd abierto).")] = None,
    overwrite: Annotated[bool, Field(description="true = sobrescribe si el archivo ya existe.")] = False,
) -> dict[str, Any]:
    """Genera un informe completo (DOCX o HTML de respaldo) en francés o español con modelo, cargas, resultados, verificaciones PASS/FAIL e imágenes."""
    return await on_robot(
        lambda s: _work_generate_report(s, filename, language, format, capture_views, image_paths, checks_data, export_pdf, output_dir, overwrite)
    )


def register_report_generator(mcp: MCPServer) -> None:
    """Registra robot_generate_report en el servidor MCP."""
    mcp.tool(name="robot_generate_report", title="Generar informe de síntesis DOCX/HTML", annotations=REPORT_ANNOTATIONS)(robot_generate_report)
