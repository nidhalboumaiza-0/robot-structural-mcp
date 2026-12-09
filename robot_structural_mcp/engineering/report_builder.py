"""Generador puro (DOCX con python-docx o respaldo HTML) de informes estructurales en FR/ES (9.3)."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any, Literal

_LABELS: dict[str, dict[str, Any]] = {
    "fr": {
        "title": "Note de synthèse structurale",
        "toc": "Table des matières",
        "pass": "PASS",
        "fail": "FAIL",
        "sections": [
            "1. Informations générales du projet",
            "2. Normes de conception et unités d'affichage",
            "3. Résumé du modèle (matériaux, sections, appuis)",
            "4. Cas de charge et bilan des charges (audit)",
            "5. Combinaisons de charges",
            "6. État de l'analyse",
            "7. Principaux résultats",
            "8. Vérifications réglementaires (NEC / ACI)",
            "9. Vues graphiques",
            "10. Tableau récapitulatif des vérifications",
        ],
    },
    "es": {
        "title": "Memoria resumen de cálculo estructural",
        "toc": "Índice de contenidos",
        "pass": "PASS",
        "fail": "FAIL",
        "sections": [
            "1. Información general del proyecto",
            "2. Normas de diseño y unidades de pantalla",
            "3. Resumen del modelo (materiales, secciones, apoyos)",
            "4. Casos de carga y auditoría de cargas",
            "5. Combinaciones de carga",
            "6. Estado del análisis",
            "7. Resultados principales",
            "8. Verificaciones normativas (NEC / ACI)",
            "9. Vistas gráficas",
            "10. Tabla resumen de verificaciones",
        ],
    },
}


def build_verifications_rows(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Construye las filas de verificación PASS/FAIL a partir de auditoría, modelo, modal y cheques."""
    rows: list[dict[str, str]] = []
    status = str(payload.get("project", {}).get("results_status") or "NONE")
    rows.append({"criterion": "Analysis status", "measured": status, "limit": "AVAILABLE", "status": "PASS" if status == "AVAILABLE" else "FAIL"})

    audit = payload.get("audit_loads") or {}
    issues = int(audit.get("total_issues", 0)) if audit else 0
    if audit:
        rows.append({"criterion": "Load audit issues", "measured": str(issues), "limit": "0", "status": "PASS" if issues == 0 else "FAIL"})

    modal = payload.get("modal") or {}
    if modal:
        cum = modal.get("cumulative_mass_pct") or {}
        ux, uy = float(cum.get("ux", 0.0)), float(cum.get("uy", 0.0))
        rows.append(
            {
                "criterion": "Modal mass participation (X / Y)",
                "measured": f"{ux:.1f}% / {uy:.1f}%",
                "limit": ">= 90%",
                "status": "PASS" if ux >= 90.0 and uy >= 90.0 else "FAIL",
            }
        )

    for chk_name, chk_res in (payload.get("checks") or {}).items():
        if isinstance(chk_res, dict) and "passes" in chk_res:
            ok = bool(chk_res["passes"])
            rows.append(
                {
                    "criterion": chk_name,
                    "measured": str(chk_res.get("summary") or ("OK" if ok else "Exceeded")),
                    "limit": str(chk_res.get("limit_desc") or "-"),
                    "status": "PASS" if ok else "FAIL",
                }
            )
    return rows


def _section_tables(payload: dict[str, Any]) -> dict[int, list[tuple[str, list[str], list[list[Any]]]]]:
    """Convierte el payload del modelo en tablas normalizadas (con unidades en cabeceras) por sección 1..10."""
    proj = payload.get("project") or {}
    prefs = payload.get("preferences") or {}
    mats = payload.get("materials") or []
    secs = payload.get("sections") or []
    sups = payload.get("supports") or []
    audit = payload.get("audit_loads") or {}
    combos = payload.get("combinations") or []
    res = payload.get("results") or {}
    modal = payload.get("modal") or {}
    verifs = build_verifications_rows(payload)

    cnt = proj.get("counts") or {}
    t1 = [(
        "Project",
        ["Property", "Value"],
        [
            ["Project name", proj.get("project_name", "")],
            ["File", proj.get("file") or "-"],
            ["Structure type", proj.get("structure_type", "")],
            ["Nodes / Bars / Panels / Cases / Storeys", f"{cnt.get('nodes', 0)} / {cnt.get('bars', 0)} / {cnt.get('panels', 0)} / {cnt.get('load_cases', 0)} / {cnt.get('storeys', 0)}"],
        ],
    )]
    codes_rows = [[k, v or "-"] for k, v in (prefs.get("codes") or {}).items()]
    unit_rows = [[k, u.get("unit", ""), u.get("precision", "")] for k, u in (prefs.get("display_units") or {}).items()]
    t2 = [("Design codes", ["Category", "Active code"], codes_rows or [["-", "-"]]), ("Display units", ["Quantity", "Unit", "Precision"], unit_rows or [["-", "-", "-"]])]

    t3 = [
        ("Materials", ["Name", "Type", "E (MPa)", "nu (-)", "Density (kN/m3)"], [[m.get("name"), m.get("type"), m.get("e_mpa"), m.get("nu"), m.get("density_kn_m3")] for m in mats] or [["-", "-", "-", "-", "-"]]),
        ("Sections", ["Name", "Shape", "Material", "A (cm2)", "Iy (cm4)", "Iz (cm4)", "It (cm4)", "Bars"], [[s.get("name"), s.get("shape"), s.get("material"), s.get("area_cm2"), s.get("iy_cm4"), s.get("iz_cm4"), s.get("it_cm4") or s.get("ix_cm4"), s.get("bars_count")] for s in secs] or [["-", "-", "-", "-", "-", "-", "-", 0]]),
        ("Supports", ["Name", "Fixities", "Nodes"], [[sp.get("name"), sp.get("fixities") or sp.get("summary") or "-", sp.get("nodes_count", "-")] for sp in sups] or [["-", "-", 0]]),
    ]
    t4 = [("Load cases & force sums", ["Case", "Name", "Nature", "Records", "Sum Fx (kN)", "Sum Fy (kN)", "Sum Fz (kN)"], [[c.get("case"), c.get("name"), c.get("nature"), c.get("records_count"), c.get("sum_fx_kn"), c.get("sum_fy_kn"), c.get("sum_fz_kn")] for c in (audit.get("cases") or [])] or [["-", "-", "-", 0, 0, 0, 0]])]
    t5 = [("Combinations", ["Number", "Name", "Type", "Definition"], [[c.get("number"), c.get("name"), c.get("combination_type"), c.get("formula") or "-"] for c in combos] or [["-", "-", "-", "-"]])]
    t6 = [("Analysis state", ["Metric", "Value"], [["Results status", proj.get("results_status", "NONE")], ["Available", proj.get("results_available", False)], ["Modal modes", modal.get("modes_count", 0)]])]

    t7: list[tuple[str, list[str], list[list[Any]]]] = []
    if res.get("reaction_totals"):
        t7.append(("Reaction sums", ["Case", "Sum Fx (kN)", "Sum Fy (kN)", "Sum Fz (kN)"], [[r["case"], r["sum_fx_kn"], r["sum_fy_kn"], r["sum_fz_kn"]] for r in res["reaction_totals"]]))
    if res.get("displacement_extremes"):
        t7.append(("Displacement extremes", ["Component", "Unit", "Max", "Max node", "Max case", "Min", "Min node", "Min case"], [[e["component"], e["unit"], (e.get("max") or {}).get("value"), (e.get("max") or {}).get("node"), (e.get("max") or {}).get("case"), (e.get("min") or {}).get("value"), (e.get("min") or {}).get("node"), (e.get("min") or {}).get("case")] for e in res["displacement_extremes"]]))
    if res.get("bar_extremes"):
        t7.append(("Bar force extremes", ["Component", "Unit", "Max", "Max bar", "Max case", "Min", "Min bar", "Min case"], [[e["component"], e["unit"], (e.get("max") or {}).get("value"), (e.get("max") or {}).get("bar"), (e.get("max") or {}).get("case"), (e.get("min") or {}).get("value"), (e.get("min") or {}).get("bar"), (e.get("min") or {}).get("case")] for e in res["bar_extremes"]]))
    if modal.get("modes"):
        t7.append(("Modal summary", ["Mode", "T (s)", "f (Hz)", "Ux (%)", "Uy (%)", "Uz (%)", "Cum Ux (%)", "Cum Uy (%)"], [[m["mode"], m["period_s"], m["frequency_hz"], m["mass_ux_pct"], m["mass_uy_pct"], m["mass_uz_pct"], m["cum_ux_pct"], m["cum_uy_pct"]] for m in modal["modes"]]))

    chk_rows = [[k, v.get("passes") if isinstance(v, dict) else "-", str(v)[:120]] for k, v in (payload.get("checks") or {}).items()]
    t8 = [("Code checks summary", ["Check", "Passes", "Details"], chk_rows or [["-", "-", "No automated checks run / N/A"]])]
    t10 = [("Verifications", ["Criterion", "Measured", "Limit", "Status"], [[v["criterion"], v["measured"], v["limit"], v["status"]] for v in verifs])]
    return {1: t1, 2: t2, 3: t3, 4: t4, 5: t5, 6: t6, 7: t7 or [("Results", ["Info"], [["No results available"]])], 8: t8, 10: t10}


def _render_html(payload: dict[str, Any], out_path: Path, language: Literal["fr", "es"]) -> dict[str, Any]:
    lang = _LABELS[language]
    tables = _section_tables(payload)
    images = payload.get("images") or []
    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        f"<title>{html.escape(lang['title'])}</title>",
        "<style>body{font-family:Arial,sans-serif;margin:32px;color:#1e293b}h1{color:#0f172a}h2{border-bottom:1px solid #cbd5e1;padding-bottom:4px;margin-top:24px}table{border-collapse:collapse;width:100%;margin:10px 0;font-size:13px}th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:left}th{background:#f1f5f9}.pass{color:#15803d;font-weight:bold}.fail{color:#b91c1c;font-weight:bold}img{max-width:720px;border:1px solid #cbd5e1;margin:8px 0}</style></head><body>",
        f"<h1>{html.escape(lang['title'])}</h1>",
        f"<h3>{html.escape(lang['toc'])}</h3><ul>" + "".join(f"<li><a href='#sec{i}'>{html.escape(title)}</a></li>" for i, title in enumerate(lang["sections"], 1)) + "</ul>",
    ]
    for idx, heading in enumerate(lang["sections"], 1):
        parts.append(f"<h2 id='sec{idx}'>{html.escape(heading)}</h2>")
        if idx == 9:
            if not images:
                parts.append("<p>-</p>")
            for img in images:
                p = Path(img["path"])
                if p.exists():
                    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                    parts.append(f"<figure><img src='data:image/png;base64,{b64}' alt='{html.escape(img.get('title', 'View'))}'><figcaption>{html.escape(img.get('title', p.name))}</figcaption></figure>")
            continue
        for subtitle, headers, rows in tables.get(idx, []):
            parts.append(f"<h4>{html.escape(subtitle)}</h4><table><thead><tr>" + "".join(f"<th>{html.escape(str(h))}</th>" for h in headers) + "</tr></thead><tbody>")
            for row in rows:
                cells = []
                for cell in row:
                    txt = html.escape(str("-" if cell is None else cell))
                    cls = " class='pass'" if txt == "PASS" else (" class='fail'" if txt == "FAIL" else "")
                    cells.append(f"<td{cls}>{txt}</td>")
                parts.append("<tr>" + "".join(cells) + "</tr>")
            parts.append("</tbody></table>")
    parts.append("</body></html>")
    out_path.write_text("\r\n".join(parts), encoding="utf-8")
    return {"format": "html", "path": str(out_path), "table_of_contents": list(lang["sections"])}


def _render_docx(payload: dict[str, Any], out_path: Path, language: Literal["fr", "es"]) -> dict[str, Any]:
    import docx  # type: ignore[import-not-found]
    from docx.shared import Inches  # type: ignore[import-not-found]

    lang = _LABELS[language]
    tables = _section_tables(payload)
    images = payload.get("images") or []
    doc = docx.Document()
    doc.add_heading(lang["title"], level=0)
    doc.add_heading(lang["toc"], level=1)
    for title in lang["sections"]:
        doc.add_paragraph(title, style="List Bullet")

    for idx, heading in enumerate(lang["sections"], 1):
        doc.add_heading(heading, level=1)
        if idx == 9:
            if not images:
                doc.add_paragraph("-")
            for img in images:
                p = Path(img["path"])
                if p.exists():
                    doc.add_paragraph(str(img.get("title") or p.name))
                    doc.add_picture(str(p), width=Inches(6.0))
            continue
        for subtitle, headers, rows in tables.get(idx, []):
            doc.add_heading(subtitle, level=2)
            tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
            tbl.style = "Table Grid"
            for ci, h in enumerate(headers):
                tbl.rows[0].cells[ci].text = str(h)
            for ri, row in enumerate(rows, start=1):
                for ci, val in enumerate(row):
                    tbl.rows[ri].cells[ci].text = "-" if val is None else str(val)
    doc.save(str(out_path))
    return {"format": "docx", "path": str(out_path), "table_of_contents": list(lang["sections"])}


def build_report_file(
    payload: dict[str, Any],
    base_path: Path,
    *,
    requested_format: Literal["docx", "html"] = "docx",
    language: Literal["fr", "es"] = "fr",
    overwrite: bool = False,
    export_pdf: bool = False,
) -> dict[str, Any]:
    """Genera el informe en DOCX (si python-docx está instalado) o respalda limpiamente a HTML, y opcionalmente PDF."""
    actual_fmt: Literal["docx", "html"] = requested_format
    fallback_reason: str | None = None
    if requested_format == "docx":
        try:
            import docx  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            actual_fmt = "html"
            fallback_reason = "Paquete opcional 'python-docx' no instalado (instala extra [report]); se generó un informe HTML completo."

    out_path = base_path.with_suffix(f".{actual_fmt}")
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"El informe '{out_path}' ya existe. Usa overwrite=true para sobrescribirlo.")

    meta = _render_docx(payload, out_path, language) if actual_fmt == "docx" else _render_html(payload, out_path, language)
    meta["requested_format"] = requested_format
    meta["language"] = language
    if fallback_reason:
        meta["fallback_reason"] = fallback_reason

    if export_pdf:
        if actual_fmt != "docx":
            meta["pdf_note"] = "La conversión a PDF requiere formato DOCX (python-docx + docx2pdf + Microsoft Word)."
        else:
            try:
                import docx2pdf  # type: ignore[import-not-found]

                pdf_path = out_path.with_suffix(".pdf")
                docx2pdf.convert(str(out_path), str(pdf_path))
                meta["pdf_path"] = str(pdf_path)
            except Exception as exc:
                meta["pdf_note"] = f"No se pudo exportar a PDF (requiere docx2pdf y Microsoft Word instalado): {exc}"
    return meta
