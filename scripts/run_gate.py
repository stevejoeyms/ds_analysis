#!/usr/bin/env python3
"""OpenSpec gate runner and archive-check validator for dsh-data-expert."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
TRACKED_DIRS = ["assets/vendor", "assets/wheels-win64", ".dsh/skills", "ba_da_engine", "contracts", "domain_packs", "plugins/data-expert", "scripts", "tests"]


def compute_tree_digest(root: Path = ROOT_DIR) -> str:
    h = hashlib.sha256()
    for rel_dir in TRACKED_DIRS:
        base = root / rel_dir
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = p.relative_to(root).as_posix()
                h.update(rel.encode("utf-8"))
                h.update(p.read_bytes())
    return h.hexdigest()


def get_git_head(root: Path = ROOT_DIR) -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, stderr=subprocess.DEVNULL, text=True)
        return out.strip()
    except subprocess.CalledProcessError:
        return "UNCOMMITTED"


def validate_skills() -> Dict[str, Any]:
    skills_dir = ROOT_DIR / ".dsh" / "skills"
    found = sorted(skills_dir.glob("*/SKILL.md"))
    if not found:
        raise RuntimeError("No SKILL.md files found under .dsh/skills/")
    checked = []
    for sk in found:
        text = sk.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---", text, re.S)
        if not m:
            raise RuntimeError(f"Missing YAML frontmatter in {sk}")
        fm = m.group(1)
        desc_m = re.search(r"^description:\s*(.+)$", fm, re.M)
        if not desc_m:
            raise RuntimeError(f"Missing description in {sk}")
        desc = desc_m.group(1).strip().strip("\"'")
        if len(desc) > 500:
            raise RuntimeError(f"Skill description exceeds 500 chars ({len(desc)}) in {sk}")
        checked.append({"skill": sk.parent.name, "description_len": len(desc)})
    return {"skills": checked}


def validate_plugin_and_node_smoke() -> Dict[str, Any]:
    pkg_path = ROOT_DIR / "plugins" / "data-expert" / "package.json"
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    if pkg.get("dependencies"):
        raise RuntimeError(f"Thin Cordis plugin must have zero runtime dependencies, found: {pkg['dependencies']}")

    node_script = (
        "import { apply } from './plugins/data-expert/index.js';"
        "let registered = null;"
        "const ctx = { tools: { register: (t) => { registered = t; } }, effect: () => {} };"
        "apply(ctx, { workspaceRoot: process.cwd(), pythonBin: process.env.PYTHON_BIN || 'python3' });"
        "if (!registered || registered.name !== 'data_expert_exec') throw new Error('Tool not registered');"
        "if (!registered.output?.schema || typeof registered.output.render !== 'function') throw new Error('Missing output contract');"
        "const res = await registered.execute({ command: 'list-ops', args: [] });"
        "if (!res.ok || !Array.isArray(res.operators) || !res.operators.includes('M07_multi_table_reconcile')) throw new Error('CLI smoke failed');"
        "console.log(JSON.stringify({ ok: true, count: res.operators.length }));"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        env={"PATH": subprocess.os.environ.get("PATH", ""), "PYTHON_BIN": sys.executable},
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Node plugin smoke failed: {proc.stderr or proc.stdout}")
    return json.loads(proc.stdout.strip())


def run_gate(run_id: Optional[str] = None) -> Dict[str, Any]:
    rid = run_id or datetime.now(timezone.utc).strftime("gate-%Y%m%dT%H%M%SZ")
    gate_dir = ROOT_DIR / ".gate" / rid
    gate_dir.mkdir(parents=True, exist_ok=True)

    steps: List[Dict[str, Any]] = []
    scenarios = {f"SC-DE-0{i}": "FAIL" for i in range(1, 8)}

    # Step 1: Validate Skills
    try:
        sk_res = validate_skills()
        steps.append({"name": "validate-skills", "status": "PASS", "detail": sk_res})
        skills_ok = True
    except Exception as exc:
        steps.append({"name": "validate-skills", "status": "FAIL", "error": str(exc)})
        skills_ok = False

    # Step 2: Validate thin Cordis plugin + Node -> Python CLI smoke
    try:
        pl_res = validate_plugin_and_node_smoke()
        steps.append({"name": "validate-plugin-node-smoke", "status": "PASS", "detail": pl_res})
        plugin_ok = True
    except Exception as exc:
        steps.append({"name": "validate-plugin-node-smoke", "status": "FAIL", "error": str(exc)})
        plugin_ok = False

    installed = subprocess.run(
        ["node", "tests/plugin-contract.test.js"], cwd=ROOT_DIR,
        env={**subprocess.os.environ, "PYTHON": sys.executable}, capture_output=True, text=True)
    if installed.returncode == 0:
        scenarios["SC-DE-07"] = "PASS"
    steps.append({"name": "installed-plugin", "status": scenarios["SC-DE-07"],
                  "error": installed.stderr[-2000:] if installed.returncode else None})

    # Step 3: Run unittest suite
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT_DIR / "tests"), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    tests_ok = result.wasSuccessful() and result.testsRun > 0
    steps.append({
        "name": "unittest-golden-and-adversarial",
        "status": "PASS" if tests_ok else "FAIL",
        "testsRun": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
    })

    if tests_ok:
        scenarios["SC-DE-01"] = "PASS"
        scenarios["SC-DE-02"] = "PASS"
        scenarios["SC-DE-03"] = "PASS"
        scenarios["SC-DE-04"] = "PASS"
        scenarios["SC-DE-06"] = "PASS"
    if skills_ok and plugin_ok:
        scenarios["SC-DE-05"] = "PASS"

    complete = all(v == "PASS" for v in scenarios.values())
    report = {
        "schema": "openspec-gate-report-v1",
        "runId": rid,
        "head": get_git_head(),
        "treeDigest": compute_tree_digest(),
        "complete": complete,
        "steps": steps,
        "scenarios": scenarios,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
    }
    report_path = gate_dir / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Gate report written to: {report_path}")
    return report


def archive_check(report_path: Path) -> None:
    if not report_path.exists():
        raise SystemExit(f"archive-check FAILED: report not found: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("schema") != "openspec-gate-report-v1":
        raise SystemExit("archive-check FAILED: invalid schema")
    if not report.get("complete"):
        raise SystemExit("archive-check FAILED: gate report incomplete")
    if report.get("treeDigest") != compute_tree_digest():
        raise SystemExit("archive-check FAILED: treeDigest mismatch (files changed after gate run)")
    if set(report.get("scenarios", {})) != {f"SC-DE-0{i}" for i in range(1, 8)}:
        raise SystemExit("archive-check FAILED: missing scenario coverage")
    for sc_id, status in report.get("scenarios", {}).items():
        if status != "PASS":
            raise SystemExit(f"archive-check FAILED: scenario {sc_id} is {status}")
    print(f"archive-check PASSED for {report_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id")
    parser.add_argument("--archive-check", type=Path)
    args = parser.parse_args()

    if args.archive_check:
        archive_check(args.archive_check)
        return

    rep = run_gate(run_id=args.run_id)
    if not rep["complete"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
