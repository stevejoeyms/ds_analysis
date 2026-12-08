"""Self-contained single-file offline HTML + ECharts renderer with strict HTML escaping."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List

from ..common import atomic_write_text
from .guard import assert_ready_for_render

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ECHARTS_PATH = PROJECT_ROOT / "assets" / "vendor" / "echarts.min.js"


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def render_html_report(run_dir: Path, out_path: Path, echarts_path: Path = DEFAULT_ECHARTS_PATH) -> Dict[str, Any]:
    bundle = assert_ready_for_render(run_dir)

    echarts_inline = ""
    echarts_mode = "inline_vendor"
    if echarts_path.exists():
        echarts_inline = echarts_path.read_text(encoding="utf-8")
    else:
        echarts_mode = "fallback_no_echarts_js"

    kpi_cards_html: List[str] = []
    for kpi in bundle.get("kpis", []):
        kpi_cards_html.append(
            f'<div class="kpi-card">'
            f'<div class="kpi-label">{_esc(kpi.get("label"))}</div>'
            f'<div class="kpi-value">{_esc(kpi.get("value"))}</div>'
            f'<div class="kpi-sub">{_esc(kpi.get("delta", ""))}</div>'
            f'</div>'
        )

    findings_html: List[str] = []
    for f in bundle.get("findings", []):
        findings_html.append(
            f'<li><span class="badge">{_esc(f.get("claim_type"))}</span> '
            f'{_esc(f.get("statement"))} '
            f'<code class="ev">[{_esc(f.get("evidence_id"))}]</code></li>'
        )

    sections_html: List[str] = []
    for sec in bundle.get("sections", []):
        rows_html = ""
        headers = sec.get("columns", [])
        table_rows = sec.get("rows", [])
        if headers and table_rows:
            ths = "".join(f"<th>{_esc(h)}</th>" for h in headers)
            trs = "".join(
                "<tr>" + "".join(f"<td>{_esc(r.get(h, ''))}</td>" for h in headers) + "</tr>"
                for r in table_rows
            )
            rows_html = f"<table><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>"
        sections_html.append(
            f'<section class="card"><h2>{_esc(sec.get("heading"))}</h2>'
            f'<p>{_esc(sec.get("summary", ""))}</p>{rows_html}</section>'
        )

    charts_divs: List[str] = []
    charts_scripts: List[str] = []
    for idx, ch in enumerate(bundle.get("charts", [])):
        cid = f"chart_{idx}"
        charts_divs.append(
            f'<section class="card"><h3>{_esc(ch.get("title", f"Chart {idx+1}"))}</h3>'
            f'<div id="{cid}" style="width:100%;height:360px;"></div></section>'
        )
        # Safely serialize chart JSON (escape '</' to prevent script tag breakout)
        safe_opt = json.dumps(ch.get("option", {}), ensure_ascii=False).replace("</", "<\\/")
        charts_scripts.append(
            f'if (window.echarts) {{ var c_{idx} = echarts.init(document.getElementById("{cid}")); c_{idx}.setOption({safe_opt}); }}'
        )

    actions_html = "".join(f"<li>{_esc(a)}</li>" for a in bundle.get("actions", []))
    limits_html = "".join(f"<li>{_esc(l)}</li>" for l in bundle.get("limitations", []))

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{_esc(bundle.get("title"))}</title>
<style>
  body {{ font-family: "Microsoft YaHei", "PingFang SC", "SimHei", sans-serif; background: #f5f7fa; color: #1f2937; margin: 0; padding: 24px; }}
  .container {{ max-width: 1200px; margin: 0 auto; }}
  .card {{ background: #fff; border-radius: 10px; padding: 20px 24px; margin-bottom: 18px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }}
  h1 {{ margin-top: 0; font-size: 24px; color: #111827; }}
  h2 {{ font-size: 18px; border-left: 4px solid #2563eb; padding-left: 10px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 18px; }}
  .kpi-card {{ background: #fff; border-radius: 10px; padding: 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }}
  .kpi-label {{ font-size: 13px; color: #6b7280; }}
  .kpi-value {{ font-size: 24px; font-weight: 700; margin: 6px 0; color: #1d4ed8; }}
  .kpi-sub {{ font-size: 12px; color: #4b5563; }}
  .badge {{ display: inline-block; background: #e0e7ff; color: #1e40af; font-size: 11px; padding: 2px 6px; border-radius: 4px; margin-right: 6px; }}
  .ev {{ background: #f3f4f6; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }}
  th {{ background: #f9fafb; font-weight: 600; }}
</style>
</head>
<body>
<div class="container">
  <section class="card">
    <h1>{_esc(bundle.get("title"))}</h1>
    <p>{_esc(bundle.get("executive_summary"))}</p>
  </section>
  <div class="kpi-grid">{"".join(kpi_cards_html)}</div>
  <section class="card"><h2>核心发现与证据绑定</h2><ul>{"".join(findings_html)}</ul></section>
  {"".join(charts_divs)}
  {"".join(sections_html)}
  <section class="card"><h2>行动建议</h2><ul>{actions_html}</ul></section>
  <section class="card"><h2>局限性与风险提示</h2><ul>{limits_html}</ul></section>
</div>
<script>
{echarts_inline}
</script>
<script>
{"".join(charts_scripts)}
</script>
</body>
</html>
"""
    atomic_write_text(out_path, html_doc)
    return {"format": "html", "path": str(out_path), "echarts_mode": echarts_mode}
