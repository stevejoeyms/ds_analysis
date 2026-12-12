"""Bounded G5 adjudication. Local files and reviewer transport are trusted."""

import json
from .common import (
    EngineError,
    read_json,
    atomic_write_json,
    get_run_meta,
    sha256_file,
    sha256_bytes,
    bump_attempt,
    record_lineage,
)
from .controls import check_gate_files, sanitized


def require(ok):
    if not ok:
        raise EngineError("REVIEW_PENDING", "独立复核缺失、不完整或已过期，暂停交付")


def digest(obj):
    return sha256_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode())


def freeze(run, brief):
    meta = get_run_meta(run)
    require(isinstance(brief.get("question"), str) and brief["question"].strip())
    path = run / "user_brief.json"
    old = meta.get("brief_sha256")
    if old:
        require(path.exists() and sha256_file(path) == old)
        prior = read_json(path)
        changes = prior.get("approved_changes", [])
        require(
            brief.get("approved_changes", [])[: len(changes)] == changes
            and all(
                brief.get(k) == v for k, v in prior.items() if k != "approved_changes"
            )
        )
    atomic_write_json(path, sanitized(brief))
    meta["brief_sha256"] = sha256_file(path)
    atomic_write_json(run / "run_meta.json", meta)


def packet(run):
    check_gate_files(run, 4)
    meta = get_run_meta(run)
    path = run / "user_brief.json"
    require(
        path.exists()
        and sha256_file(path) == meta.get("brief_sha256")
        and not meta.get("pending")
    )
    brief = read_json(path)
    keys = ("profile", "analysis_plan", "calc_results", "report_bundle")
    hashes = {k: sha256_file(run / (k + ".json")) for k in keys}
    profile, plan, calc, report = [read_json(run / (k + ".json")) for k in keys]
    coverage = {
        name: {
            k: d[k]
            for k in (
                "row_count",
                "coverage_mismatch",
                "sample_reason",
                "ingest_meta",
                "source_sha256",
            )
            if k in d
        }
        for name, d in profile["datasets"].items()
    }
    goals = {"question": brief["question"]}
    for k in ("objectives", "approved_changes"):
        goals.update({f"{k}.{i}": v for i, v in enumerate(brief.get(k, []))})
    claims = [
        f"{k}.{i}"
        for k, v in report.items()
        if isinstance(v, list)
        for i in range(len(v))
    ]
    claims.extend(k for k, v in report.items() if not isinstance(v, list))
    forward = sanitized(
        dict(brief=brief, goals=goals, coverage=coverage, plan=plan, calculation=calc)
    )
    fingerprint = digest([run.name, meta["attempt_id"], meta["brief_sha256"], hashes])
    latest = (meta.get("reviews") or [{}])[-1]
    cached = None
    if latest.get("fingerprint") == fingerprint and "receipt" in latest:
        body = {k: v for k, v in latest.items() if k != "receipt"}
        require(latest["receipt"] == digest(body))
        cached = latest
    require(cached or not latest.get("stop"))
    return dict(
        ok=True,
        cached=cached,
        fingerprint=fingerprint,
        inputs=hashes,
        forward=forward,
        claims=claims,
        report=sanitized(report),
    )


def recover(run):
    if not (run / "run_meta.json").exists():
        return
    meta = get_run_meta(run)
    pending = meta.get("pending")
    if pending:
        if pending["attempt"] == meta["attempt_id"]:
            meta = bump_attempt(run, pending["stage"], "G5")
        meta.pop("pending")
        atomic_write_json(run / "run_meta.json", meta)


def validate(rows, targets, evidence):
    require(
        isinstance(rows, list)
        and len(rows) == len(targets)
        and {r["id"] for r in rows} == set(targets)
    )
    for row in rows:
        status = row.get("result")
        require(
            status in ("supported", "limited", "issue")
            and isinstance(row.get("basis"), str)
            and row["basis"].strip()
        )
        refs = row.get("evidence")
        require(isinstance(refs, list) and set(refs) <= set(evidence))
        if status == "supported":
            require(refs)
        if status == "issue":
            require(
                row.get("stage") in ("G1", "G2", "G3", "G4")
                and isinstance(row.get("impact"), str)
                and row["impact"].strip()
                and row.get("kind")
                in (
                    "scope",
                    "coverage",
                    "calculation",
                    "unsupported",
                    "omission",
                    "contradiction",
                )
            )


def decide(run, answer):
    p = packet(run)
    meta = get_run_meta(run)
    history = meta.setdefault("reviews", [])
    require(answer.get("fingerprint") == p["fingerprint"])
    if p["cached"]:
        return p["cached"]
    require(not history or not history[-1].get("stop"))
    forward = p["forward"]
    evidence = forward["calculation"]["results"]
    groups = {}
    for name, targets in (
        ("assessment", forward["goals"]),
        ("checks", p["claims"]),
        ("coverage", forward["goals"]),
    ):
        validate(answer.get(name), targets, evidence)
        groups[name] = sanitized(answer[name])
    rows = [row for group in groups.values() for row in group]
    issues = [r for r in rows if r["result"] == "issue"]
    status = (
        "BLOCK"
        if issues
        else "WARN"
        if any(r["result"] == "limited" for r in rows)
        else "PASS"
    )
    record = dict(
        fingerprint=p["fingerprint"],
        attempt=meta["attempt_id"],
        status=status,
        **groups,
    )
    if issues:
        stage = min(i["stage"] for i in issues)
        record["rollback"] = "S" + stage[1]

        def claim(key):
            field, _, index = key.rpartition(".")
            if field in p["report"] and index.isdigit():
                return p["report"][field][int(index)]
            return p["report"].get(key, forward["goals"].get(key))

        record["problems"] = [
            digest(
                [
                    i["id"],
                    i["stage"],
                    i["kind"],
                    p["inputs"]["calc_results"],
                    claim(i["id"]),
                ]
            )
            for i in issues
        ]
        if history and set(record["problems"]) & set(history[-1].get("problems", [])):
            record["stop"] = "no_progress"
        elif sum(r["status"] == "BLOCK" for r in history) >= 3:
            record["stop"] = "budget"
        else:
            meta["pending"] = dict(stage=record["rollback"], attempt=meta["attempt_id"])
    require(packet(run)["fingerprint"] == p["fingerprint"])
    record["receipt"] = digest(record)
    history.append(record)
    atomic_write_json(run / "run_meta.json", meta)
    record_lineage(run, "gate_G5", dict(status=status, fingerprint=p["fingerprint"]))
    recover(run)
    return record


def ready(run):
    latest = packet(run)["cached"]
    require(latest and latest.get("status") in ("PASS", "WARN"))
