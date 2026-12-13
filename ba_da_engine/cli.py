"""Unified bounded-JSON CLI entrypoint for DSH BA+DA deterministic engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from .common import (
    EngineError,
    atomic_write_json,
    bump_attempt,
    get_run_meta,
    read_json,
    record_lineage,
)
from .common import sha256_file
from .controls import filtered, sanitized, check_gate_files
from .gates import run_g1_ingest, run_g2_plan, run_g3_calc, run_g4_delivery
from .ingest import ingest_file, load_canonical_dataset, register_web_batch
from .ops import dispatch_operator, list_operators
from .renderers.guard import assert_ready_for_render
from .renderers import (
    render_docx_report,
    render_drawio,
    render_excel_report,
    render_html_report,
    render_markdown_report,
    render_pdf_report,
    render_pptx_report,
    render_static_svg_chart,
)


def _emit(payload: Dict[str, Any], exit_code: int = 0) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    sys.exit(exit_code)


def _cmd_init_run(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = get_run_meta(run_dir)
    if args.brief_file:
        from .review import freeze
        freeze(run_dir,read_json(Path(args.brief_file)))
        meta=get_run_meta(run_dir)
    record_lineage(run_dir, "init_run", {"run_id": run_dir.name})
    _emit({"ok": True, "run_dir": str(run_dir), "meta": meta})


def _cmd_ingest(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    landing_root = Path(args.landing_root).resolve()
    source_path = Path(args.source)
    prof = ingest_file(run_dir, source_path, landing_root, dataset_id=args.dataset_id, sheet_name=args.sheet,privacy=read_json(Path(args.privacy_file)) if args.privacy_file else None)
    _emit({"ok": True, "dataset_id": prof["dataset_id"], "row_count": prof["row_count"], "profile_path": str(run_dir / "profile.json")})


def _cmd_register_web(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    landing_root = Path(args.landing_root).resolve()
    batch_dir = Path(args.batch_dir)
    manifest = register_web_batch(run_dir, batch_dir, landing_root)
    _emit({"ok": True, "manifest": manifest})


def _cmd_calc(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    check_gate_files(run_dir,2)
    plan = read_json(run_dir / "analysis_plan.json")
    results: Dict[str, Any] = {}
    for idx, step in enumerate(plan.get("steps", [])):
        step_id = step.get("step_id") or f"E{idx + 1:02d}"
        op_name = step["op"]
        ds_id = step["dataset"]
        params = step.get("params", {})
        trace={}
        def load(ds):
            df=load_canonical_dataset(run_dir,ds)
            subset,applied=filtered(df,plan,ds)
            trace[ds]={"rows":len(df),"selected":len(subset),"filters":applied}
            return subset
        df=load(ds_id)
        right_df=load(params["right_dataset"]) if op_name=="M07_multi_table_reconcile" else None
        res=dispatch_operator(op_name,df,params,right_df=right_df,run_dir=run_dir)
        if params.get("unit"):
            res["unit"]=params["unit"]
        results[step_id]=sanitized(dict(res,execution=trace))
    check_gate_files(run_dir,2)
    calc_path=run_dir/"calc_results.json"
    atomic_write_json(calc_path,{"run_id":run_dir.name,"results":results})
    state=read_json(run_dir/"gates_state.json")
    state["gates"]={k:v for k,v in state["gates"].items() if k<="G2"}
    state["gates"]["G2"]["executed_sha256"]=sha256_file(calc_path)
    atomic_write_json(run_dir/"gates_state.json",state)
    record_lineage(run_dir, "calc", {"steps_executed": list(results.keys())})
    _emit({"ok": True, "evidence_ids": list(results.keys()), "results": results})


def _read_answer(args: argparse.Namespace) -> Dict[str, Any]:
    hint = getattr(args, "answer_file", None)
    if hint:
        try:
            return read_json(Path(hint))
        except FileNotFoundError:
            raise EngineError("G5_MISSING_PAYLOAD", f"Reviewer answer file not found: {hint}")
        except json.JSONDecodeError as exc:
            raise EngineError("G5_BAD_PAYLOAD", f"Reviewer answer {hint} is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})")
    raw = ""
    try:
        if sys.stdin is not None and not sys.stdin.isatty():
            raw = sys.stdin.read()
    except (ValueError, OSError):
        raw = ""
    if not raw.strip():
        raise EngineError(
            "G5_MISSING_PAYLOAD",
            "G5 needs the reviewer answer: pass --answer-file <json> or pipe it on stdin.",
            hint="Run review-packet first; the answer must carry its fingerprint plus assessment, checks and coverage rows.",
        )
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EngineError("G5_BAD_PAYLOAD", f"Reviewer answer is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})")


def _cmd_gate(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    dp_root = Path(args.domain_packs_root).resolve() if args.domain_packs_root else None
    stage = args.stage.upper()
    if stage=="G5":
        from .review import decide
        res=decide(run_dir,_read_answer(args))
    elif stage == "G1":
        res = run_g1_ingest(run_dir)
    elif stage == "G2":
        res = run_g2_plan(run_dir, domain_packs_root=dp_root)
    elif stage == "G3":
        res = run_g3_calc(run_dir)
    elif stage == "G4":
        res = run_g4_delivery(run_dir)
    else:
        raise EngineError("UNKNOWN_GATE", f"Unsupported gate stage '{stage}'")
    _emit({"ok": True, "gate": stage, **res})


def _cmd_render(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    supported = {"html", "md", "markdown", "xlsx", "excel", "docx", "pptx", "pdf", "drawio", "svg", "png"}
    for fmt in formats:
        if fmt not in supported:
            raise EngineError("UNKNOWN_RENDER_FORMAT", f"Unsupported render format: {fmt}")

    bundle = assert_ready_for_render(run_dir)
    out_dir = Path(args.out_dir or (run_dir / "deliverables")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    rendered = []
    for fmt in formats:
        if fmt == "html":
            target = out_dir / "report.html"
            action = lambda t=target: render_html_report(run_dir, t)
        elif fmt in ("md", "markdown"):
            target = out_dir / "report.md"
            action = lambda t=target: render_markdown_report(run_dir, t)
        elif fmt in ("xlsx", "excel"):
            target = out_dir / "report.xlsx"
            action = lambda t=target: render_excel_report(run_dir, t)
        elif fmt == "docx":
            target = out_dir / "report.docx"
            action = lambda t=target: render_docx_report(run_dir, t)
        elif fmt == "pptx":
            target = out_dir / "report.pptx"
            action = lambda t=target: render_pptx_report(run_dir, t)
        elif fmt == "pdf":
            target = out_dir / "report.pdf"
            action = lambda t=target: render_pdf_report(run_dir, t)
        elif fmt == "drawio":
            target = out_dir / "analysis_tree.drawio"
            action = lambda t=target: render_drawio(run_dir, t)
        else:
            target = out_dir / f"kpi_chart.{fmt}"
            vals = [
                {"label": k.get("label", ""), "value": k.get("raw_value", 0)}
                for k in bundle.get("kpis", [])
                if isinstance(k.get("raw_value"), (int, float))
            ]
            action = lambda t=target, v=vals: render_static_svg_chart(run_dir, t, v, title=str(bundle.get("title", "KPI Chart")))

        try:
            rendered.append(action())
        except EngineError as exc:
            if exc.code != "ATOMIC_WRITE_FAILED":
                raise
            rendered.append({
                "format": fmt,
                "path": str(target),
                "status": "FAILED_IO",
                "error": f"{exc.code}: {exc.message}",
            })
        except (PermissionError, OSError) as exc:
            rendered.append({
                "format": fmt,
                "path": str(target),
                "status": "FAILED_IO",
                "error": f"{type(exc).__name__}: {exc}",
            })

    failed = [item for item in rendered if item.get("status") == "FAILED_IO"]
    succeeded = [item for item in rendered if item.get("status") not in ("FAILED_IO", "SKIPPED_MISSING_OPTIONAL_DEP")]
    record_lineage(run_dir, "render", {"deliverables": rendered})
    if failed and not succeeded:
        raise EngineError(
            "RENDER_IO_FAILED",
            f"All requested render outputs failed due to file/IO lock: {', '.join(item['path'] for item in failed)}",
            hint="Close any applications (such as Excel) holding the target files and retry.",
            status="ERROR",
            details={"deliverables": rendered, "failed_formats": failed},
        )
    payload: Dict[str, Any] = {"ok": True, "deliverables": rendered}
    if failed:
        payload["failed_formats"] = failed
    _emit(payload)


def _cmd_bump_attempt(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    meta = bump_attempt(run_dir, args.from_stage.upper(), reason=args.reason)
    _emit({"ok": True, "meta": meta})


def main() -> None:
    parser = argparse.ArgumentParser(prog="ba-da-cli", description="DSH BA+DA Deterministic Analytics CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-run")
    p_init.add_argument("--run-dir", required=True)
    p_init.add_argument("--brief-file")
    p_init.set_defaults(func=_cmd_init_run)

    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("--run-dir", required=True)
    p_ing.add_argument("--landing-root", required=True)
    p_ing.add_argument("--source", required=True)
    p_ing.add_argument("--dataset-id")
    p_ing.add_argument("--sheet")
    p_ing.add_argument("--privacy-file")
    p_ing.set_defaults(func=_cmd_ingest)

    p_web = sub.add_parser("register-web")
    p_web.add_argument("--run-dir", required=True)
    p_web.add_argument("--landing-root", required=True)
    p_web.add_argument("--batch-dir", required=True)
    p_web.set_defaults(func=_cmd_register_web)

    p_ops = sub.add_parser("list-ops")
    p_ops.set_defaults(func=lambda _a: _emit({"ok": True, "operators": list_operators()}))

    p_calc = sub.add_parser("calc")
    p_calc.add_argument("--run-dir", required=True)
    p_calc.set_defaults(func=_cmd_calc)

    from .review import packet,recover
    review=sub.add_parser("review-packet")
    review.add_argument("--run-dir",required=True)
    review.set_defaults(func=lambda a:_emit(packet(Path(a.run_dir).resolve())))
    p_gate = sub.add_parser("gate")
    p_gate.add_argument("--run-dir", required=True)
    p_gate.add_argument("--stage", required=True, choices=["G1", "G2", "G3", "G4", "G5"])
    p_gate.add_argument("--domain-packs-root")
    p_gate.add_argument("--answer-file")
    p_gate.set_defaults(func=_cmd_gate)

    p_ren = sub.add_parser("render")
    p_ren.add_argument("--run-dir", required=True)
    p_ren.add_argument("--formats", default="html,md,xlsx")
    p_ren.add_argument("--out-dir")
    p_ren.set_defaults(func=_cmd_render)

    p_bump = sub.add_parser("bump-attempt")
    p_bump.add_argument("--run-dir", required=True)
    p_bump.add_argument("--from-stage", required=True, choices=["S1", "S2", "S3", "S4"])
    p_bump.add_argument("--reason", default="")
    p_bump.set_defaults(func=_cmd_bump_attempt)

    args = parser.parse_args()
    try:
        if hasattr(args,"run_dir"):
            recover(Path(args.run_dir).resolve())
        args.func(args)
    except EngineError as err:
        code = 2 if err.status == "BLOCK" else 1
        _emit(err.to_dict(), exit_code=code)
    except Exception as exc:
        _emit({"ok": False, "status": "ERROR", "error_code": "UNHANDLED_EXCEPTION", "message": type(exc).__name__}, exit_code=1)


if __name__ == "__main__":
    main()
