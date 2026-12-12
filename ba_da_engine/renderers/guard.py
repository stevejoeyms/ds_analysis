"""Fail-Closed renderer entry guard verifying G1-G5 gates and report_bundle SHA256."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from ..common import EngineError, get_run_meta, read_json, sha256_file


def assert_ready_for_render(run_dir: Path) -> Dict[str, Any]:
    """Ensure G1-G5 passed and report_bundle.json has not been tampered with since G4."""
    state_path = run_dir / "gates_state.json"
    bundle_path = run_dir / "report_bundle.json"

    if not state_path.exists():
        raise EngineError("RENDER_BLOCKED_NO_GATES", "gates_state.json missing; run G1-G5 gates before rendering.")
    if not bundle_path.exists():
        raise EngineError("RENDER_BLOCKED_NO_BUNDLE", "report_bundle.json missing.")

    state = read_json(state_path)
    meta = get_run_meta(run_dir)
    if int(state.get("attempt_id", -1)) != int(meta.get("attempt_id", 1)):
        raise EngineError(
            "RENDER_BLOCKED_STALE_GATES",
            "gates_state.json attempt_id does not match current run_meta.json (re-run gates after rollback).",
        )

    gates = state.get("gates", {})
    for gid in ("G1", "G2", "G3", "G4"):
        g = gates.get(gid)
        if not g:
            raise EngineError("RENDER_BLOCKED_MISSING_GATE", f"Gate {gid} has not been executed.")
        if g.get("status") == "BLOCK":
            raise EngineError("RENDER_BLOCKED_GATE_FAILED", f"Gate {gid} status is BLOCK; rendering forbidden.")

    signed_sha = gates["G4"].get("report_bundle_sha256")
    actual_sha = sha256_file(bundle_path)
    if signed_sha != actual_sha:
        raise EngineError(
            "RENDER_BLOCKED_BUNDLE_TAMPERED",
            "report_bundle.json SHA256 differs from G4 signed hash; re-run G4 gate before rendering.",
        )

    from ..review import ready
    ready(run_dir)
    return read_json(bundle_path)
