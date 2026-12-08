"""Offline Office renderers (Excel with 3-tier recalc & formula-injection protection, Word, PPT)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import openpyxl
from openpyxl.styles import Font, PatternFill

from .guard import assert_ready_for_render

FORMULA_INJECTION_PREFIXES = ("=", "+", "-", "@")


def _safe_excel_cell_value(val: Any) -> Any:
    """Escape untrusted data cell strings starting with =/+/-/@ to prevent Excel formula injection."""
    if isinstance(val, str) and val.startswith(FORMULA_INJECTION_PREFIXES):
        return "'" + val
    return val


def _recalc_excel_three_tier(xlsx_path: Path) -> Dict[str, Any]:
    """Tier 1: Windows Excel COM DispatchEx -> Tier 2: LibreOffice CLI -> Tier 3: Audit_Values note."""
    # Tier 1: Windows Excel COM (isolated DispatchEx instance)
    if os.name == "nt":
        try:
            import win32com.client  # type: ignore

            excel = win32com.client.DispatchEx("Excel.Application")
            excel.Visible = False
            excel.DisplayAlerts = False
            wb = excel.Workbooks.Open(str(xlsx_path.resolve()))
            wb.CalculateFullRebuild()
            wb.Save()
            wb.Close(False)
            excel.Quit()
            return {"recalc_tier": "tier1_excel_com", "cached_values_updated": True}
        except Exception:
            pass

    # Tier 2: LibreOffice headless CLI (avoids AF_UNIX shim crash on Windows)
    soffice = shutil.which("soffice") or shutil.which("soffice.exe")
    if soffice:
        try:
            out_dir = xlsx_path.parent / ".recalc_tmp"
            out_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [soffice, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out_dir), str(xlsx_path)],
                check=True,
                capture_output=True,
                timeout=60,
            )
            converted = out_dir / xlsx_path.name
            if converted.exists():
                shutil.move(str(converted), str(xlsx_path))
                shutil.rmtree(out_dir, ignore_errors=True)
                return {"recalc_tier": "tier2_libreoffice_cli", "cached_values_updated": True}
        except Exception:
            pass

    # Tier 3: Offline fallback without Office/LibreOffice
    return {"recalc_tier": "tier3_audit_sheet_fallback", "cached_values_updated": False}


def render_excel_report(run_dir: Path, out_path: Path) -> Dict[str, Any]:
    bundle = assert_ready_for_render(run_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "Executive_Summary"

    header_font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    input_font = Font(name="Microsoft YaHei", color="0000FF")
    formula_font = Font(name="Microsoft YaHei", bold=True, color="000000")

    ws_sum["A1"] = _safe_excel_cell_value(bundle.get("title", "Report"))
    ws_sum["A1"].font = Font(name="Microsoft YaHei", size=14, bold=True)
    ws_sum["A2"] = _safe_excel_cell_value(bundle.get("executive_summary", ""))

    ws_sum["A4"] = "指标名称"
    ws_sum["B4"] = "数值"
    ws_sum["C4"] = "变化/说明"
    for col_let in ("A", "B", "C"):
        ws_sum[f"{col_let}4"].font = header_font
        ws_sum[f"{col_let}4"].fill = header_fill

    row_idx = 5
    numeric_kpis: List[Dict[str, Any]] = []
    for k in bundle.get("kpis", []):
        ws_sum.cell(row_idx, 1, _safe_excel_cell_value(k.get("label", ""))).font = Font(name="Microsoft YaHei")
        val = k.get("raw_value", k.get("value", ""))
        c_val = ws_sum.cell(row_idx, 2, val if isinstance(val, (int, float)) else _safe_excel_cell_value(val))
        c_val.font = input_font
        if isinstance(val, (int, float)):
            numeric_kpis.append({"row": row_idx, "value": val})
        ws_sum.cell(row_idx, 3, _safe_excel_cell_value(k.get("delta", ""))).font = Font(name="Microsoft YaHei")
        row_idx += 1

    # Add whitelisted live SUM formula if numeric KPI rows exist
    if numeric_kpis:
        first_r, last_r = numeric_kpis[0]["row"], numeric_kpis[-1]["row"]
        ws_sum.cell(row_idx, 1, "数值指标合计 (Live Formula)").font = formula_font
        f_cell = ws_sum.cell(row_idx, 2, f"=SUM(B{first_r}:B{last_r})")
        f_cell.font = formula_font

    for idx, sec in enumerate(bundle.get("sections", [])):
        cols = sec.get("columns", [])
        rows = sec.get("rows", [])
        if not cols or not rows:
            continue
        sheet_title = f"Detail_{idx + 1}"[:31]
        ws_d = wb.create_sheet(sheet_title)
        for c_i, h in enumerate(cols, start=1):
            cell = ws_d.cell(1, c_i, _safe_excel_cell_value(h))
            cell.font = header_font
            cell.fill = header_fill
        for r_i, r in enumerate(rows, start=2):
            for c_i, h in enumerate(cols, start=1):
                raw_v = r.get(h, "")
                ws_d.cell(r_i, c_i, raw_v if isinstance(raw_v, (int, float)) else _safe_excel_cell_value(raw_v))

    # Tier 3 Audit_Values tab guarantees downstream readable audit numbers even without Office/LibreOffice
    ws_audit = wb.create_sheet("Audit_Values")
    ws_audit["A1"] = "Claim_Type"
    ws_audit["B1"] = "Evidence_ID"
    ws_audit["C1"] = "Statement"
    for r_i, f in enumerate(bundle.get("findings", []), start=2):
        ws_audit.cell(r_i, 1, _safe_excel_cell_value(f.get("claim_type", "")))
        ws_audit.cell(r_i, 2, _safe_excel_cell_value(f.get("evidence_id", "")))
        ws_audit.cell(r_i, 3, _safe_excel_cell_value(f.get("statement", "")))

    wb.save(out_path)
    recalc_info = _recalc_excel_three_tier(out_path)
    return {"format": "xlsx", "path": str(out_path), **recalc_info}


def render_docx_report(run_dir: Path, out_path: Path, template_path: Path | None = None) -> Dict[str, Any]:
    bundle = assert_ready_for_render(run_dir)
    try:
        from docx import Document  # type: ignore
        from docx.oxml.ns import qn  # type: ignore
    except ImportError:
        return {"format": "docx", "status": "SKIPPED_MISSING_OPTIONAL_DEP", "missing": "python-docx"}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if template_path and template_path.exists():
        try:
            from docxtpl import DocxTemplate  # type: ignore

            tpl = DocxTemplate(str(template_path))
            tpl.render(bundle)
            tpl.save(str(out_path))
            return {"format": "docx", "path": str(out_path), "mode": "docxtpl_template"}
        except ImportError:
            pass

    doc = Document()

    def _add_zh_para(text: str, bold: bool = False) -> None:
        p = doc.add_paragraph()
        run = p.add_run(str(text))
        run.bold = bold
        # Initialize rPr via run.font.name first, then set w:eastAsia to prevent Microsoft YaHei fallback
        run.font.name = "Microsoft YaHei"
        r_pr = run._element.get_or_add_rPr()
        r_fonts = r_pr.get_or_add_rFonts()
        r_fonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    _add_zh_para(bundle.get("title", "分析报告"), bold=True)
    _add_zh_para(bundle.get("executive_summary", ""))
    for f in bundle.get("findings", []):
        _add_zh_para(f"[{f.get('claim_type')}] {f.get('statement')} ({f.get('evidence_id')})")

    doc.save(str(out_path))
    return {"format": "docx", "path": str(out_path), "mode": "python_docx_yahei"}


def render_pptx_report(run_dir: Path, out_path: Path, template_path: Path | None = None) -> Dict[str, Any]:
    bundle = assert_ready_for_render(run_dir)
    try:
        from pptx import Presentation  # type: ignore
    except ImportError:
        return {"format": "pptx", "status": "SKIPPED_MISSING_OPTIONAL_DEP", "missing": "python-pptx"}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation(str(template_path)) if (template_path and template_path.exists()) else Presentation()

    slide = prs.slides.add_slide(prs.slide_layouts[0])
    if slide.shapes.title:
        slide.shapes.title.text = str(bundle.get("title", "分析报告"))
    if len(slide.placeholders) > 1:
        slide.placeholders[1].text = str(bundle.get("executive_summary", ""))[:300]

    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    if slide2.shapes.title:
        slide2.shapes.title.text = "核心发现与证据"
    if len(slide2.placeholders) > 1:
        tf = slide2.placeholders[1].text_frame
        tf.text = ""
        for idx, f in enumerate(bundle.get("findings", [])[:6]):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.text = f"[{f.get('claim_type')}] {f.get('statement')} ({f.get('evidence_id')})"

    prs.save(str(out_path))
    return {"format": "pptx", "path": str(out_path)}


def render_pdf_report(run_dir: Path, out_path: Path) -> Dict[str, Any]:
    """Render offline PDF report via reportlab (with Windows CJK font auto-registration) or LibreOffice."""
    bundle = assert_ready_for_render(run_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from reportlab.lib.pagesizes import A4  # type: ignore
        from reportlab.pdfbase import pdfmetrics  # type: ignore
        from reportlab.pdfbase.ttfonts import TTFont  # type: ignore
        from reportlab.pdfgen import canvas  # type: ignore

        font_name = "Helvetica"
        for font_path in (
            Path("C:/Windows/Fonts/simhei.ttf"),
            Path("C:/Windows/Fonts/msyh.ttc"),
            Path("/System/Library/Fonts/STHeiti Light.ttc"),
        ):
            if font_path.exists():
                try:
                    pdfmetrics.registerFont(TTFont("CNFont", str(font_path)))
                    font_name = "CNFont"
                    break
                except Exception:
                    continue

        c = canvas.Canvas(str(out_path), pagesize=A4)
        _, height = A4
        y = height - 50
        c.setFont(font_name, 14)
        c.drawString(45, y, str(bundle.get("title", "分析报告"))[:80])
        y -= 28
        c.setFont(font_name, 10)
        c.drawString(45, y, str(bundle.get("executive_summary", ""))[:100])
        y -= 24
        for f in bundle.get("findings", [])[:25]:
            if y < 60:
                c.showPage()
                c.setFont(font_name, 10)
                y = height - 50
            c.drawString(45, y, f"[{f.get('claim_type')}] {str(f.get('statement'))[:90]} ({f.get('evidence_id')})")
            y -= 18
        c.save()
        return {"format": "pdf", "path": str(out_path), "engine": "reportlab"}
    except ImportError:
        return {"format": "pdf", "status": "SKIPPED_MISSING_OPTIONAL_DEP", "missing": "reportlab"}

