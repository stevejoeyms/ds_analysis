"""Standard GFM Markdown renderer from verified report_bundle.json."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ..common import atomic_write_text
from .guard import assert_ready_for_render


def render_markdown_report(run_dir: Path, out_path: Path) -> Dict[str, Any]:
    bundle = assert_ready_for_render(run_dir)
    lines: List[str] = [f"# {bundle.get('title')}", "", "## 执行摘要", str(bundle.get("executive_summary", "")), ""]

    if bundle.get("kpis"):
        lines.extend(["## 核心指标", "", "| 指标 | 数值 | 变化/说明 |", "|---|---|---|"])
        for k in bundle["kpis"]:
            lines.append(f"| {k.get('label', '')} | {k.get('value', '')} | {k.get('delta', '')} |")
        lines.append("")

    if bundle.get("findings"):
        lines.append("## 核心发现与证据")
        for f in bundle["findings"]:
            lines.append(f"- **[{f.get('claim_type')}]** {f.get('statement')} (`{f.get('evidence_id')}`)")
        lines.append("")

    for sec in bundle.get("sections", []):
        lines.append(f"## {sec.get('heading', '')}")
        if sec.get("summary"):
            lines.append(str(sec["summary"]))
        cols = sec.get("columns", [])
        rows = sec.get("rows", [])
        if cols and rows:
            lines.append("")
            lines.append("| " + " | ".join(str(c) for c in cols) + " |")
            lines.append("|" + "|".join(["---"] * len(cols)) + "|")
            for r in rows:
                lines.append("| " + " | ".join(str(r.get(c, "")).replace("|", "\\|") for c in cols) + " |")
        lines.append("")

    if bundle.get("actions"):
        lines.append("## 行动建议")
        for a in bundle["actions"]:
            lines.append(f"- {a}")
        lines.append("")

    if bundle.get("limitations"):
        lines.append("## 局限与未决项")
        for l in bundle["limitations"]:
            lines.append(f"- {l}")
        lines.append("")

    atomic_write_text(out_path, "\n".join(lines))
    return {"format": "markdown", "path": str(out_path)}
