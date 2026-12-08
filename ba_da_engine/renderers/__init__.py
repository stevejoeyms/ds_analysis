"""Fail-closed SSOT offline renderers package."""

from .drawio_render import render_drawio, render_static_svg_chart
from .guard import assert_ready_for_render
from .html_echarts import render_html_report
from .markdown_render import render_markdown_report
from .office_bundle import render_docx_report, render_excel_report, render_pdf_report, render_pptx_report

__all__ = [
    "assert_ready_for_render",
    "render_html_report",
    "render_markdown_report",
    "render_excel_report",
    "render_docx_report",
    "render_pptx_report",
    "render_pdf_report",
    "render_drawio",
    "render_static_svg_chart",
]
