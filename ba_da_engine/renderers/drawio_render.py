"""Offline Draw.io XML generator/linter and static SVG/PNG chart renderer."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

from ..common import EngineError, atomic_write_text
from .guard import assert_ready_for_render


def render_drawio(run_dir: Path, out_path: Path) -> Dict[str, Any]:
    """Generate uncompressed valid mxGraphModel .drawio XML from findings/problem tree."""
    bundle = assert_ready_for_render(run_dir)
    findings = bundle.get("findings", [])

    root_title = html.escape(str(bundle.get("title", "BA+DA 归因树")), quote=True)
    cells = [
        '<mxCell id="0"/>',
        '<mxCell id="1" parent="0"/>',
        f'<mxCell id="root_node" value="{root_title}" style="rounded=1;whiteSpace=wrap;fillColor=#1e3a8a;fontColor=#ffffff;" vertex="1" parent="1"><mxGeometry x="360" y="40" width="240" height="50" as="geometry"/></mxCell>',
    ]
    for i, f in enumerate(findings[:8]):
        nid = f"node_{i}"
        eid = f"edge_{i}"
        label = html.escape(f"[{f.get('claim_type')}] {str(f.get('statement'))[:45]}", quote=True)
        x = 40 + (i % 4) * 230
        y = 140 + (i // 4) * 110
        cells.append(
            f'<mxCell id="{nid}" value="{label}" style="rounded=1;whiteSpace=wrap;fillColor=#eff6ff;strokeColor=#2563eb;" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="200" height="65" as="geometry"/></mxCell>'
        )
        cells.append(
            f'<mxCell id="{eid}" edge="1" parent="1" source="root_node" target="{nid}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>'
        )

    xml_str = (
        '<mxfile host="dsh-data-expert"><diagram id="tree" name="AnalysisTree">'
        '<mxGraphModel dx="1000" dy="600" grid="1" gridSize="10"><root>'
        + "".join(cells)
        + "</root></mxGraphModel></diagram></mxfile>"
    )

    # XML lint: verify well-formedness and unique IDs
    try:
        tree = ET.fromstring(xml_str)
        ids = [el.attrib["id"] for el in tree.findall(".//mxCell") if "id" in el.attrib]
        if len(ids) != len(set(ids)):
            raise EngineError("DRAWIO_DUPLICATE_ID", "Duplicate mxCell IDs in generated Draw.io XML.")
    except ET.ParseError as exc:
        raise EngineError("DRAWIO_XML_INVALID", f"Invalid Draw.io XML generated: {exc}") from exc

    atomic_write_text(out_path, xml_str)
    return {"format": "drawio", "path": str(out_path), "xml_lint": "PASS"}


def render_static_svg_chart(run_dir: Path, out_path: Path, values: List[Dict[str, Any]], title: str = "KPI Chart") -> Dict[str, Any]:
    """Render static chart via matplotlib if installed, else zero-dependency offline SVG bar chart."""
    assert_ready_for_render(run_dir)
    if not values:
        return {"format": "svg", "status": "SKIPPED_NO_VALUES"}

    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore

        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        labels = [str(v.get("label", "")) for v in values[:15]]
        nums = [float(v.get("value", 0.0)) for v in values[:15]]

        fig, ax = plt.subplots(figsize=(8, 4.2))
        ax.bar(labels, nums, color="#2563eb")
        ax.set_title(title)
        ax.set_ylim(bottom=min(0.0, min(nums)))
        plt.xticks(rotation=25, ha="right")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=300, bbox_inches="tight")
        plt.close(fig)
        return {"format": out_path.suffix.lstrip("."), "path": str(out_path), "engine": "matplotlib"}
    except ImportError:
        # Pure-stdlib SVG fallback (zero external dependencies)
        svg_path = out_path.with_suffix(".svg")
        nums = [float(v.get("value", 0.0)) for v in values[:12]]
        max_v = max([abs(x) for x in nums] + [1.0])
        bars = []
        for idx, item in enumerate(values[:12]):
            val = float(item.get("value", 0.0))
            h = max(4.0, abs(val) / max_v * 180.0)
            x = 50 + idx * 55
            y = 220 - h
            lbl = html.escape(str(item.get("label", ""))[:8])
            bars.append(f'<rect x="{x}" y="{y:.1f}" width="36" height="{h:.1f}" fill="#2563eb"/>')
            bars.append(f'<text x="{x+18}" y="240" font-size="10" text-anchor="middle">{lbl}</text>')
        svg_doc = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="260">'
            f'<text x="380" y="24" font-size="14" font-weight="bold" text-anchor="middle">{html.escape(title)}</text>'
            + "".join(bars)
            + "</svg>"
        )
        atomic_write_text(svg_path, svg_doc)
        return {"format": "svg", "path": str(svg_path), "engine": "stdlib_svg_fallback"}
