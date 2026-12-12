"""Three-state quality gates (PASS / WARN / BLOCK) with domain metric validation and SSOT signing."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .common import (
    EngineError,
    atomic_write_json,
    get_run_meta,
    now_iso,
    read_json,
    record_lineage,
    sha256_file,
)
from .ops import list_operators

PLACEHOLDER_RE = re.compile(r"(\{\{.*?\}\}|\[insert[^\]]*\]|\bTODO\b|\bTBD\b|xxx)", re.I)


def _parse_metrics_yaml_fallback(text: str) -> Dict[str, Any]:
    """Zero-dependency fallback parser for standard domain_packs metrics.yaml."""
    metrics: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    in_req_filters = False
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        stripped = line.lstrip()
        if stripped.startswith("- id:"):
            if cur is not None:
                metrics.append(cur)
            cur = {"id": stripped.split(":", 1)[1].strip().strip("\"'"), "required_filters": []}
            in_req_filters = False
        elif cur is not None:
            if stripped.startswith("required_filters:"):
                in_req_filters = True
                inline = stripped.split(":", 1)[1].strip()
                if inline.startswith("[") and inline.endswith("]"):
                    cur["required_filters"] = [x.strip().strip("\"'") for x in inline[1:-1].split(",") if x.strip()]
                    in_req_filters = False
            elif in_req_filters and stripped.startswith("- "):
                cur["required_filters"].append(stripped[2:].strip().strip("\"'"))
            elif ":" in stripped and not stripped.startswith("- "):
                in_req_filters = False
                k, v = stripped.split(":", 1)
                cur[k.strip()] = v.strip().strip("\"'")
    if cur is not None:
        metrics.append(cur)
    return {"metrics": metrics}


def _load_domain_metrics(domain_dir: Path) -> Optional[Dict[str, Any]]:
    json_file = domain_dir / "metrics.json"
    if json_file.exists():
        return json.loads(json_file.read_text(encoding="utf-8"))
    yaml_file = domain_dir / "metrics.yaml"
    if not yaml_file.exists():
        return None
    text = yaml_file.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text) or {}
    except ImportError:
        return _parse_metrics_yaml_fallback(text)


def _update_gate_state(
    run_dir: Path,
    gate_id: str,
    status: str,
    warnings: List[str],
    blockers: List[str],
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    state_path = run_dir / "gates_state.json"
    meta = get_run_meta(run_dir)
    if state_path.exists():
        state = read_json(state_path)
    else:
        state = {"run_id": run_dir.name, "attempt_id": meta.get("attempt_id", 1), "gates": {}}

    state["attempt_id"] = meta.get("attempt_id", 1)
    entry: Dict[str, Any] = {
        "status": status,
        "warnings": warnings,
        "blockers": blockers,
        "checked_at": now_iso(),
    }
    if extra:
        entry.update(extra)
    state["gates"] = {k:v for k,v in state["gates"].items() if k < gate_id}
    state["gates"][gate_id] = entry
    atomic_write_json(state_path, state)
    record_lineage(run_dir, f"gate_{gate_id}", entry)
    return entry


def run_g1_ingest(run_dir: Path) -> Dict[str, Any]:
    """G1: Verify ingested datasets exist, have SHA256, non-zero rows, and flag missing/duplicate risks."""
    profile_path = run_dir / "profile.json"
    if not profile_path.exists():
        raise EngineError("G1_MISSING_PROFILE", "profile.json missing; run ingest first.")

    profile = read_json(profile_path)
    datasets = profile.get("datasets", {})
    if not datasets:
        raise EngineError("G1_EMPTY_PROFILE", "No datasets registered in profile.json.")

    warnings: List[str] = []
    blockers: List[str] = []

    for ds_id, ds in datasets.items():
        if ds.get("row_count", 0) <= 0:
            blockers.append(f"{ds_id}: row_count <= 0")
        if not ds.get("source_sha256"):
            blockers.append(f"{ds_id}: missing source_sha256")
        if ds.get("coverage_mismatch"):
            (warnings if ds.get("sample_reason") else blockers).append(f"{ds_id}: web capture row mismatch {ds['coverage_mismatch']}")
        for col in ds.get("columns", []):
            nr = col.get("null_rate", 0.0)
            if nr > 0.20:
                warnings.append(f"{ds_id}.{col['name']}: high null_rate={nr:.1%}")
            elif nr > 0.05:
                warnings.append(f"{ds_id}.{col['name']}: moderate null_rate={nr:.1%}")

    status = "BLOCK" if blockers else ("WARN" if warnings else "PASS")
    res = _update_gate_state(run_dir, "G1", status, warnings, blockers, extra={"profile_sha256":sha256_file(profile_path)})
    if status == "BLOCK":
        raise EngineError("G1_BLOCKED", "Ingest gate G1 blocked.", details=res)
    return res


def run_g2_plan(run_dir: Path, domain_packs_root: Optional[Path] = None) -> Dict[str, Any]:
    """G2: Freeze analysis_plan.json, verify all referenced columns/ops exist, and enforce domain metrics.yaml."""
    plan_path = run_dir / "analysis_plan.json"
    profile_path = run_dir / "profile.json"
    if not plan_path.exists() or not profile_path.exists():
        raise EngineError("G2_MISSING_INPUT", "Both profile.json and analysis_plan.json are required for G2.")

    plan = read_json(plan_path)
    profile = read_json(profile_path)
    datasets = profile.get("datasets", {})
    allowed_ops = set(list_operators())

    warnings: List[str] = []
    blockers: List[str] = []

    for req_field in ("business_question", "scenario_type", "datasets", "steps"):
        if not plan.get(req_field):
            blockers.append(f"Missing required field: {req_field}")

    for ds_id in plan.get("datasets", []):
        if ds_id not in datasets:
            blockers.append(f"Unknown dataset '{ds_id}'; available={list(datasets.keys())}")

    # Verify every step's operator and referenced column names against profile.json
    col_param_keys = ("date_col", "metric_col", "dim_col", "period_col", "qty_col", "rev_col", "num_col", "den_col", "id_col")
    for idx, step in enumerate(plan.get("steps", [])):
        op = step.get("op", "")
        ds_id = step.get("dataset", "")
        params = step.get("params", {})
        if op not in allowed_ops:
            blockers.append(f"step[{idx}]: unknown operator '{op}'")
            continue
        if ds_id not in datasets:
            blockers.append(f"step[{idx}]: dataset '{ds_id}' not in profile")
            continue

        ds_cols = {c["name"] for c in datasets[ds_id].get("columns", [])}
        for k in col_param_keys:
            if k in params and params[k] is not None and params[k] not in ds_cols:
                blockers.append(f"step[{idx}]: column '{params[k]}' not found in '{ds_id}' (available={sorted(ds_cols)})")

        if "stage_cols" in params:
            for sc in params["stage_cols"]:
                if sc not in ds_cols:
                    blockers.append(f"step[{idx}]: stage_col '{sc}' not found in '{ds_id}'")

        if op == "M07_multi_table_reconcile":
            rds_id = params.get("right_dataset")
            if not rds_id or rds_id not in datasets:
                blockers.append(f"step[{idx}]: right_dataset '{rds_id}' not found in profile")
            else:
                rds_cols = {c["name"] for c in datasets[rds_id].get("columns", [])}
                for lk in ("left_key", "left_amount_col"):
                    if params.get(lk) not in ds_cols:
                        blockers.append(f"step[{idx}]: {lk} '{params.get(lk)}' not found in '{ds_id}'")
                for rk in ("right_key", "right_amount_col"):
                    if params.get(rk) not in rds_cols:
                        blockers.append(f"step[{idx}]: {rk} '{params.get(rk)}' not found in '{rds_id}'")

    # Deterministic domain_pack metrics.json / metrics.yaml check to prevent metric definition drift
    domain_name = plan.get("domain_pack")
    from .controls import check_keys, rules
    if domain_name and not domain_packs_root:
        blockers.append("domain pack root required")
    ids=set()
    used=set()
    for i,step in enumerate(plan.get("steps",[]),1):
        eid=step.get("step_id") or f"E{i:02d}"
        if eid in ids:
            blockers.append("duplicate evidence id")
        ids.add(eid)
        used.add(step.get("dataset"))
        if step.get("op")=="M07_multi_table_reconcile":
            used.add(step.get("params",{}).get("right_dataset"))
        if not blockers:
            try:
                check_keys(step,datasets)
            except (EngineError,KeyError) as exc:
                blockers.append(str(exc))
    if not blockers:
        try:
            applied=set()
            for ds in used:
                if ds not in plan["datasets"]:
                    blockers.append("undeclared dataset")
                applied.update(k for k,_ in rules(plan,ds,datasets[ds]["column_types"]))
            if applied!=set(plan.get("filters",[])):
                blockers.append("filter targets unused dataset")
        except EngineError as exc:
            blockers.append(str(exc))
    if domain_name and domain_packs_root:
        reg = _load_domain_metrics(domain_packs_root / domain_name)
        if reg is None:
            blockers.append(f"Bound domain_pack '{domain_name}' missing metrics.json / metrics.yaml")
        else:
            reg_metrics = {m["id"]: m for m in reg.get("metrics", []) if "id" in m}
            for mid in plan.get("metric_ids", []):
                if mid not in reg_metrics:
                    blockers.append(f"metric_id '{mid}' not defined in {domain_name} metric registry")
                else:
                    req_filters = reg_metrics[mid].get("required_filters", [])
                    plan_filters = plan.get("filters", [])
                    for rf in req_filters:
                        if rf not in plan_filters:
                            blockers.append(f"metric_id '{mid}' requires filter '{rf}' missing in analysis_plan.filters")

    status = "BLOCK" if blockers else ("WARN" if warnings else "PASS")
    res = _update_gate_state(
        run_dir,
        "G2",
        status,
        warnings,
        blockers,
        extra={"analysis_plan_sha256": sha256_file(plan_path)},
    )
    if status == "BLOCK":
        raise EngineError("G2_BLOCKED", "Analysis plan gate G2 blocked.", details=res)
    return res


def run_g3_calc(run_dir: Path) -> Dict[str, Any]:
    """G3: Verify calculation results passed conservation/balance assertions and check red flags."""
    calc_path = run_dir / "calc_results.json"
    if not calc_path.exists():
        raise EngineError("G3_MISSING_CALC", "calc_results.json missing; run calc first.")

    calc = read_json(calc_path)
    results = calc.get("results", {})
    if not results:
        raise EngineError("G3_EMPTY_CALC", "calc_results.json contains no operator results.")

    warnings: List[str] = []
    blockers: List[str] = []

    from .controls import conservation, check_gate_files
    if (run_dir/"profile.json").exists():
        check_gate_files(run_dir,2)
        state=read_json(run_dir/"gates_state.json")
        if state["gates"]["G2"].get("executed_sha256")!=sha256_file(calc_path):
            blockers.append("missing execution trace or modified calculation")
    for eid, item in results.items():
        if not conservation(item):
            blockers.append(f"{eid}: decomposition does not balance")
        op = item.get("op", "")
        if item.get("warning"):
            warnings.append(f"{eid} ({op}): {item['warning']}")
        if op == "M01_period_kpi_trend":
            mom = item.get("mom_pct")
            if mom is not None and abs(mom) > 50.0:
                warnings.append(f"FLAG_FOR_REVIEW {eid}: large MoM swing ({mom}%)")
            if item.get("period_alignment") == "matched_days":
                warnings.append(f"{eid}: incomplete month detected; aligned on matched days ({item.get('latest_max_day')}d)")
        if op == "M07_multi_table_reconcile":
            if not item.get("control_balance_passed"):
                blockers.append(f"{eid}: reconciliation control balance failed")
            dup_cnt = item.get("counts", {}).get("ambiguous_duplicate_keys", 0)
            if dup_cnt > 0:
                warnings.append(f"FLAG_FOR_REVIEW {eid}: {dup_cnt} duplicate key(s) quarantined for review")

    status = "BLOCK" if blockers else ("WARN" if warnings else "PASS")
    res = _update_gate_state(
        run_dir,
        "G3",
        status,
        warnings,
        blockers,
        extra={"calc_results_sha256": sha256_file(calc_path)},
    )
    if status == "BLOCK":
        raise EngineError("G3_BLOCKED", "Calculation audit gate G3 blocked.", details=res)
    return res


def run_g4_delivery(run_dir: Path) -> Dict[str, Any]:
    """G4: Verify every finding binds to a valid evidence_id, no placeholders remain, and sign report_bundle."""
    bundle_path = run_dir / "report_bundle.json"
    calc_path = run_dir / "calc_results.json"
    if not bundle_path.exists() or not calc_path.exists():
        raise EngineError("G4_MISSING_INPUT", "report_bundle.json and calc_results.json are required for G4.")

    bundle = read_json(bundle_path)
    calc = read_json(calc_path)
    valid_eids = set(calc.get("results", {}).keys())

    warnings: List[str] = []
    blockers: List[str] = []

    from .controls import binding_ok,sanitized,check_gate_files
    if (run_dir/"profile.json").exists():
        check_gate_files(run_dir,3)
    if sanitized(bundle)!=bundle:
        blockers.append("report contains possible personal data")
    for idx, finding in enumerate(bundle.get("findings", [])):
        eid = finding.get("evidence_id", "")
        ctype = finding.get("claim_type", "")
        if ctype != "unknown_gap" and eid not in valid_eids:
            blockers.append(f"finding[{idx}] references unknown evidence_id '{eid}'")
        if not binding_ok(finding,calc["results"].get(eid,{})):
            blockers.append(f"finding[{idx}] numeric binding mismatch")
        if not finding.get("statement"):
            blockers.append(f"finding[{idx}] has empty statement")

    raw_bundle_text = bundle_path.read_text(encoding="utf-8")
    matches = PLACEHOLDER_RE.findall(raw_bundle_text)
    if matches:
        blockers.append(f"Unresolved placeholder(s) found in report_bundle.json: {sorted(set(matches))[:5]}")

    if not bundle.get("title") or not bundle.get("executive_summary"):
        blockers.append("Missing required title or executive_summary in report_bundle.json")

    status = "BLOCK" if blockers else ("WARN" if warnings else "PASS")
    bundle_sha = sha256_file(bundle_path)
    res = _update_gate_state(
        run_dir,
        "G4",
        status,
        warnings,
        blockers,
        extra={"report_bundle_sha256": bundle_sha},
    )
    if status == "BLOCK":
        raise EngineError("G4_BLOCKED", "Delivery gate G4 blocked.", details=res)
    return res
