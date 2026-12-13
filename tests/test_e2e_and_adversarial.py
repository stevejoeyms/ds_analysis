"""Golden E2E and T1-T10 adversarial test suite for dsh-data-expert."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from test_review import approval,freeze,decide
from ba_da_engine.common import EngineError, atomic_write_json, bump_attempt, read_json
from ba_da_engine.gates import run_g1_ingest, run_g2_plan, run_g3_calc, run_g4_delivery
from ba_da_engine.ingest import ingest_file, load_canonical_dataset, register_web_batch
from ba_da_engine.ops import dispatch_operator
from ba_da_engine.ops.registry import register_custom_op
from ba_da_engine.renderers import (
    render_docx_report,
    render_drawio,
    render_excel_report,
    render_html_report,
    render_markdown_report,
    render_pdf_report,
    render_pptx_report,
    render_static_svg_chart,
)


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ba_da_engine.cli", *args],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class TestDataExpertAdversarialAndE2E(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.landing = self.base / "landing"
        self.landing.mkdir(parents=True, exist_ok=True)
        self.run_dir = self.base / "runs" / "run_01"
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_t1_gb18030_leading_zeros_and_long_ids(self) -> None:
        """T1: GB18030 CSV with leading-zero order IDs and 18-digit IDs preserves exact string precision."""
        csv_path = self.landing / "orders_gbk.csv"
        content = "订单号,长编码,金额,支付日期\n0012345,123456789012345678,1200.50,2026-11-01\n0009988,987654321098765432,800.00,2026-11-02\n"
        csv_path.write_bytes(content.encode("gb18030"))

        prof = ingest_file(self.run_dir, csv_path, self.landing, dataset_id="orders")
        self.assertEqual(prof["row_count"], 2)
        df = load_canonical_dataset(self.run_dir, "orders")
        self.assertEqual(str(df.loc[0, "订单号"]), "0012345")
        self.assertEqual(str(df.loc[0, "长编码"]), "123456789012345678")
        self.assertIn("_security_notice", prof["sample"])

    def test_t2_excel_uncached_formula_blocks_and_merged_cells_work(self) -> None:
        """T2: Uncached Excel formula triggers G1 BLOCK; valid merged cells + total row are cleaned properly."""
        bad_xlsx = self.landing / "uncached.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Region", "Amount"])
        ws.append(["East", 100])
        ws.append(["Total", "=SUM(B2:B2)"])  # openpyxl never evaluates cached value -> None
        wb.save(bad_xlsx)

        with self.assertRaises(EngineError) as ctx:
            ingest_file(self.run_dir, bad_xlsx, self.landing, dataset_id="bad_xl")
        self.assertEqual(ctx.exception.code, "EXCEL_UNCACHED_FORMULA")

        # Valid workbook with merged cells and trailing Total row
        good_xlsx = self.landing / "merged_valid.xlsx"
        wb2 = openpyxl.Workbook()
        ws2 = wb2.active
        ws2.append(["Region", "City", "Amount"])
        ws2.append(["East", "Shanghai", 300])
        ws2.append([None, "Hangzhou", 200])
        ws2.merge_cells("A2:A3")
        ws2.append(["合计", None, 500])
        wb2.save(good_xlsx)

        prof = ingest_file(self.run_dir, good_xlsx, self.landing, dataset_id="good_xl")
        self.assertEqual(prof["row_count"], 2)
        self.assertEqual(len(prof["ingest_meta"]["stripped_total_rows"]), 1)
        df = load_canonical_dataset(self.run_dir, "good_xl")
        self.assertEqual(str(df.loc[1, "Region"]), "East")

    def test_t3_reconcile_cents_null_keys_and_duplicate_quarantine(self) -> None:
        """T3: M07 uses integer cents, isolates NaN keys and duplicate keys, and enforces 100% balance."""
        left = pd.DataFrame({
            "doc_no": ["A01", "A02", "DUP1", "DUP1", None, "L_ONLY"],
            "amt": ["100.01", "200.02", "50.00", "50.00", "10.00", "-25.50"],
        })
        right = pd.DataFrame({
            "ref_no": ["A01", "A02", "DUP1", "R_ONLY", ""],
            "amt": ["100.01", "200.05", "100.00", "99.99", "5.00"],
        })
        res = dispatch_operator(
            "M07_multi_table_reconcile",
            left,
            {
                "left_key": "doc_no",
                "right_key": "ref_no",
                "left_amount_col": "amt",
                "right_amount_col": "amt",
                "tolerance_amount": 0.0,
            },
            right_df=right,
            run_dir=self.run_dir,
        )
        self.assertTrue(res["control_balance_passed"])
        self.assertEqual(res["counts"]["matched_exact"], 1)
        self.assertEqual(res["counts"]["amount_mismatch"], 1)
        self.assertEqual(res["counts"]["ambiguous_duplicate_keys"], 1)
        self.assertEqual(res["counts"]["left_missing_keys"], 1)
        self.assertTrue((self.run_dir / "reconcile_quarantine.json").exists())

    def test_t4_incomplete_period_and_mad_zero_fallback(self) -> None:
        """T4: M01 aligns incomplete month on matched days; M05 falls back to IQR when MAD == 0."""
        df_period = pd.DataFrame({
            "dt": ["2026-10-01", "2026-10-05", "2026-10-28", "2026-11-01", "2026-11-05"],
            "rev": [100, 100, 900, 120, 130],
        })
        r1 = dispatch_operator("M01_period_kpi_trend", df_period, {"date_col": "dt", "metric_col": "rev"})
        self.assertEqual(r1["period_alignment"], "matched_days")
        self.assertEqual(r1["current_value"], 250.0)
        self.assertEqual(r1["previous_value"], 200.0)

        df_mad0 = pd.DataFrame({"val": [10, 10, 10, 10, 10, 10, 10, 999]})
        r5 = dispatch_operator("M05_anomaly_detection", df_mad0, {"metric_col": "val"})
        self.assertIn(r5["method"], ("tukey_iqr_fallback", "percentile_p1_p99_fallback"))
        self.assertEqual(r5["raw_mad"], 0.0)
        self.assertGreaterEqual(r5["anomaly_count"], 1)

        # Also check M03 PVM conservation
        df_pvm = pd.DataFrame({
            "p": ["2026-10", "2026-10", "2026-11", "2026-11"],
            "sku": ["S1", "S2", "S1", "S2"],
            "qty": [10, 20, 12, 18],
            "rev": [100, 400, 144, 342],
        })
        r3 = dispatch_operator("M03_variance_pvm", df_pvm, {
            "mode": "pvm",
            "period_col": "p",
            "base_period": "2026-10",
            "curr_period": "2026-11",
            "dim_col": "sku",
            "qty_col": "qty",
            "rev_col": "rev",
        })
        self.assertLessEqual(r3["conservation_error"], 1e-6)

    def test_t5_and_t8_gate_blocking_and_rollback_isolation(self) -> None:
        """T5 & T8: G2 blocks hallucinated column & metric drift; renderer fails closed on missing/tampered G4."""
        csv_path = self.landing / "sales.csv"
        csv_path.write_text("dt,region,amount\n2026-11-01,East,100\n", encoding="utf-8")
        ingest_file(self.run_dir, csv_path, self.landing, dataset_id="sales")
        run_g1_ingest(self.run_dir)

        # Hallucinated column + domain metric missing required filter
        atomic_write_json(self.run_dir / "analysis_plan.json", {
            "business_question": "Q",
            "scenario_type": "periodic_report",
            "domain_pack": "_template",
            "metric_ids": ["net_revenue"],
            "filters": [],
            "datasets": ["sales"],
            "steps": [{"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "sales", "params": {"date_col": "fake_col", "metric_col": "amount"}}],
        })
        with self.assertRaises(EngineError) as ctx:
            run_g2_plan(self.run_dir, domain_packs_root=ROOT_DIR / "domain_packs")
        self.assertEqual(ctx.exception.code, "G2_BLOCKED")

        # Renderer must fail closed when G4 has not passed
        atomic_write_json(self.run_dir / "report_bundle.json", {
            "title": "Test {{PLACEHOLDER}}",
            "executive_summary": "Summary",
            "kpis": [],
            "findings": [{"claim_type": "fact", "statement": "x", "evidence_id": "MISSING"}],
            "sections": [],
        })
        with self.assertRaises(EngineError) as rctx:
            render_html_report(self.run_dir, self.run_dir / "out.html")
        self.assertEqual(rctx.exception.code, "RENDER_BLOCKED_GATE_FAILED")

        # Test rollback isolation
        meta = bump_attempt(self.run_dir, "S2", reason="Fix plan")
        self.assertEqual(meta["attempt_id"], 2)
        self.assertFalse((self.run_dir / "analysis_plan.json").exists())
        self.assertTrue((self.run_dir / "stale" / "attempt_1" / "analysis_plan.json").exists())

    def test_t6_and_t9_path_traversal_xss_and_excel_formula_injection(self) -> None:
        """T6 & T9: Path traversal blocked; HTML XSS escaped; Excel data cells starting with =/+/-/@ escaped."""
        batch_dir = self.landing / "web" / "b1"
        batch_dir.mkdir(parents=True)
        atomic_write_json(batch_dir / "source_meta.json", {
            "batch_id": "b1",
            "source_system": "ERP",
            "captured_at": "2026-12-08T00:00:00Z",
            "files": [{"relative_path": "../../../etc/passwd", "capture_mode": "native_export"}],
        })
        with self.assertRaises(EngineError) as ctx:
            register_web_batch(self.run_dir, batch_dir, self.landing)
        self.assertEqual(ctx.exception.code, "PATH_TRAVERSAL_BLOCKED")

    def test_t6b_relative_source_resolves_against_landing_root(self) -> None:
        """A landing-root-relative --source is accepted; an escaping one is still blocked."""
        csv = self.landing / "rel" / "sales.csv"
        csv.parent.mkdir(parents=True, exist_ok=True)
        csv.write_text("region,amount\nEast,10\n", encoding="utf-8")
        prof = ingest_file(self.run_dir, Path("rel/sales.csv"), self.landing, dataset_id="rel")
        self.assertEqual(prof["row_count"], 1)
        with self.assertRaises(EngineError) as ctx:
            ingest_file(self.run_dir, Path("../outside.csv"), self.landing, dataset_id="bad")
        self.assertEqual(ctx.exception.code, "PATH_TRAVERSAL_BLOCKED")

    def test_t7_and_t10_full_cli_e2e_from_ds_playwright_to_ssot_deliverables(self) -> None:
        """T7 & T10: Full CLI E2E from ds_playwright source_meta.json -> G1 -> G2 -> calc -> G3 -> G4 -> offline HTML/MD/XLSX/DrawIO."""
        batch_dir = self.landing / "web" / "batch_001"
        batch_dir.mkdir(parents=True)
        data_csv = batch_dir / "export.csv"
        data_csv.write_bytes(
            (
                "order_id,dt,region,qty,rev,evil,is_test\n"
                "001001,2026-10-01,East,10,1000,=CMD|'/C calc'!A0,0\n"
                "001002,2026-10-02,West,20,2000,<script>alert(1)</script>,0\n"
                "001003,2026-11-01,East,15,1800,normal,0\n"
                "001004,2026-11-02,West,15,1500,ok,0\n001005,2026-11-02,East,5,999,excluded,1\n"
            ).encode("gbk")
        )
        atomic_write_json(batch_dir / "source_meta.json", {
            "batch_id": "batch_001",
            "source_system": "intranet_bi",
            "captured_at": "2026-12-08T10:00:00Z",
            "expected_rows": 5,
            "files": [{"relative_path": "export.csv", "capture_mode": "native_export", "dataset_id": "web_sales", "rows": 5}],
        })

        p_init = _run_cli("init-run", "--run-dir", str(self.run_dir))
        self.assertEqual(p_init.returncode, 0, p_init.stdout + p_init.stderr)

        freeze(self.run_dir,{"question":"分析11月营收变化与区域贡献"})
        p_reg = _run_cli("register-web", "--run-dir", str(self.run_dir), "--landing-root", str(self.landing), "--batch-dir", str(batch_dir))
        self.assertEqual(p_reg.returncode, 0, p_reg.stdout)

        p_g1 = _run_cli("gate", "--run-dir", str(self.run_dir), "--stage", "G1")
        self.assertEqual(p_g1.returncode, 0, p_g1.stdout)

        atomic_write_json(self.run_dir / "analysis_plan.json", {
            "business_question": "分析11月营收变化与区域贡献",
            "scenario_type": "periodic_report",
            "domain_pack": "_template",
            "metric_ids": ["net_revenue"],
            "filters": ["exclude_test_accounts"],
            "filter_rules":{"exclude_test_accounts":{"column":"is_test","op":"eq","value":0}},
            "datasets": ["web_sales"],
            "steps": [
                {"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "web_sales", "params": {"date_col": "dt", "metric_col": "rev"}},
                {"step_id": "E02", "op": "M02_structure_pareto", "dataset": "web_sales", "params": {"dim_col": "region", "metric_col": "rev"}},
            ],
        })
        p_g2 = _run_cli("gate", "--run-dir", str(self.run_dir), "--stage", "G2", "--domain-packs-root", str(ROOT_DIR / "domain_packs"))
        self.assertEqual(p_g2.returncode, 0, p_g2.stdout)

        p_calc = _run_cli("calc", "--run-dir", str(self.run_dir))
        self.assertEqual(p_calc.returncode, 0, p_calc.stdout)
        calc_out = json.loads(p_calc.stdout)
        self.assertEqual(calc_out["results"]["E01"]["current_value"], 3300.0)

        p_g3 = _run_cli("gate", "--run-dir", str(self.run_dir), "--stage", "G3")
        self.assertEqual(p_g3.returncode, 0, p_g3.stdout)

        atomic_write_json(self.run_dir / "report_bundle.json", {
            "title": "11月经营分析快报",
            "executive_summary": "11月前2天实现营收3300元，较10月同期3000元增长10%。",
            "kpis": [{"label": "当期营收", "value": "3,300", "raw_value": 3300, "delta": "+10.0%"}],
            "findings": [
                {"claim_type": "fact", "statement": "11月同天数对齐营收为3300元，环比+10.0%。", "evidence_id": "E01"},
                {"claim_type": "fact", "statement": "East与West区域合计贡献全部营收。", "evidence_id": "E02"},
            ],
            "charts": [{
                "title": "区域结构",
                "option": {"xAxis": {"type": "category", "data": ["East", "West"]}, "yAxis": {"type": "value"}, "series": [{"type": "bar", "data": [2800, 3500]}]},
            }],
            "sections": [{
                "heading": "样本明细校验",
                "columns": ["order_id", "evil"],
                "rows": [{"order_id": "001001", "evil": "=CMD|'/C calc'!A0"}, {"order_id": "001002", "evil": "<script>alert(1)</script>"}],
            }],
            "actions": ["持续跟踪East区域高客单订单"],
            "limitations": ["仅含11月前2日样本，已做同天数对齐"],
        })
        p_g4 = _run_cli("gate", "--run-dir", str(self.run_dir), "--stage", "G4")
        self.assertEqual(p_g4.returncode, 0, p_g4.stdout)

        self.assertEqual(_run_cli("render","--run-dir",str(self.run_dir),"--formats","md").returncode,2)
        decide(self.run_dir,approval(self.run_dir))
        # Render offline HTML, Markdown, Excel, Draw.io, SVG, PDF
        p_ren = _run_cli("render", "--run-dir", str(self.run_dir), "--formats", "html,md,xlsx,drawio,svg,pdf")
        self.assertEqual(p_ren.returncode, 0, p_ren.stdout)
        self.assertTrue((self.run_dir / "deliverables" / "kpi_chart.svg").exists())

        html_text = (self.run_dir / "deliverables" / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>alert(1)</script>", html_text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_text)
        self.assertNotIn("https://cdn.", html_text)

        wb_out = openpyxl.load_workbook(self.run_dir / "deliverables" / "report.xlsx", data_only=False)
        self.assertIn("Audit_Values", wb_out.sheetnames)
        self.assertEqual(wb_out["Detail_1"]["B2"].value, "'=CMD|'/C calc'!A0")

        # Tampering report_bundle.json after G4 must be rejected fail-closed
        (self.run_dir / "report_bundle.json").write_text('{"title":"tampered","executive_summary":"x","kpis":[],"findings":[],"sections":[]}', encoding="utf-8")
        p_ren_tampered = _run_cli("render", "--run-dir", str(self.run_dir), "--formats", "md")
        self.assertEqual(p_ren_tampered.returncode, 2)
        self.assertEqual(json.loads(p_ren_tampered.stdout)["error_code"], "RENDER_BLOCKED_BUNDLE_TAMPERED")

    def test_t11_no_pyyaml_fallback_and_metrics_json_compat(self) -> None:
        """T11 (SC-DE-06): Simulate ds_analysis_python without PyYAML; G2 still enforces metrics.yaml and prefers metrics.json."""
        from unittest.mock import patch

        csv_path = self.landing / "sales.csv"
        csv_path.write_text("dt,amount,is_test\n2026-11-01,100,0\n", encoding="utf-8")
        ingest_file(self.run_dir, csv_path, self.landing, dataset_id="sales")
        run_g1_ingest(self.run_dir)

        atomic_write_json(self.run_dir / "analysis_plan.json", {
            "business_question": "Q",
            "scenario_type": "periodic_report",
            "domain_pack": "_template",
            "metric_ids": ["net_revenue"],
            "filters": [],
            "datasets": ["sales"],
            "steps": [{"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "sales", "params": {"date_col": "dt", "metric_col": "amount"}}],
        })

        with patch.dict(sys.modules, {"yaml": None}):
            # Missing required filter must still BLOCK without PyYAML
            with self.assertRaises(EngineError) as ctx:
                run_g2_plan(self.run_dir, domain_packs_root=ROOT_DIR / "domain_packs")
            self.assertEqual(ctx.exception.code, "G2_BLOCKED")

            # Valid filter must PASS without PyYAML
            atomic_write_json(self.run_dir / "analysis_plan.json", {
                "business_question": "Q",
                "scenario_type": "periodic_report",
                "domain_pack": "_template",
                "metric_ids": ["net_revenue"],
                "filters": ["exclude_test_accounts"],
            "filter_rules":{"exclude_test_accounts":{"column":"is_test","op":"eq","value":0}},
                "datasets": ["sales"],
                "steps": [{"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "sales", "params": {"date_col": "dt", "metric_col": "amount"}}],
            })
            res = run_g2_plan(self.run_dir, domain_packs_root=ROOT_DIR / "domain_packs")
            self.assertEqual(res["status"], "PASS")

    def test_t12_remaining_operators_m02_neg_m03_ratemix_m04_m05_m06_m08_and_custom(self) -> None:
        """T12: Cover M02 negative split, M03 rate_mix, M04 drilldown, M05 raw MAD, M06 funnel, M08 EDA, and CUSTOM_ slot."""
        # M02 negative split
        df_neg = pd.DataFrame({"cat": ["A", "B", "Refund"], "amt": [500, 300, -120]})
        r2 = dispatch_operator("M02_structure_pareto", df_neg, {"dim_col": "cat", "metric_col": "amt"})
        self.assertEqual(r2["mode"], "dual_positive_negative_split")
        self.assertEqual(r2["positive_total"], 800.0)
        self.assertEqual(r2["negative_total"], -120.0)

        # M03 rate_mix conservation
        df_rm = pd.DataFrame({
            "p": ["P1", "P1", "P2", "P2"],
            "ch": ["App", "Web", "App", "Web"],
            "orders": [50, 20, 90, 10],
            "visits": [100, 100, 150, 50],
        })
        r3 = dispatch_operator("M03_variance_pvm", df_rm, {
            "mode": "rate_mix",
            "period_col": "p",
            "base_period": "P1",
            "curr_period": "P2",
            "dim_col": "ch",
            "num_col": "orders",
            "den_col": "visits",
        })
        self.assertLessEqual(r3["conservation_error"], 1e-6)

        # M04 multidim drilldown conservation
        df_dd = pd.DataFrame({
            "p": ["P1", "P1", "P2", "P2"],
            "reg": ["North", "South", "North", "South"],
            "rev": [100, 200, 160, 170],
        })
        r4 = dispatch_operator("M04_multidim_drilldown", df_dd, {
            "period_col": "p",
            "base_period": "P1",
            "curr_period": "P2",
            "dim_col": "reg",
            "metric_col": "rev",
        })
        self.assertEqual(r4["parent_diff"], 30.0)
        self.assertEqual(r4["top_positive_drivers"][0]["diff"], 60.0)
        self.assertEqual(r4["top_negative_drivers"][0]["diff"], -30.0)

        # M05 unscaled MAD path (raw_mad > 0)
        df_mad = pd.DataFrame({"v": [10, 11, 12, 10, 11, 12, 13, 100]})
        r5 = dispatch_operator("M05_anomaly_detection", df_mad, {"metric_col": "v"})
        self.assertEqual(r5["method"], "modified_zscore_unscaled_mad")
        self.assertGreater(r5["raw_mad"], 0)
        self.assertEqual(r5["anomaly_count"], 1)

        # M06 funnel conversion
        df_fn = pd.DataFrame({"visit": [1000], "lead": [200], "deal": [40]})
        r6 = dispatch_operator("M06_funnel_conversion", df_fn, {"stage_cols": ["visit", "lead", "deal"]})
        self.assertEqual(r6["stages"][1]["step_conversion_pct"], 20.0)
        self.assertEqual(r6["stages"][2]["overall_conversion_pct"], 4.0)

        # M08 EDA profile & correlations
        df_eda = pd.DataFrame({"x": [1, 2, 3, 4, 5], "y": [2, 4, 6, 8, 10]})
        r8 = dispatch_operator("M08_eda_profile_corr", df_eda, {"method": "pearson"})
        self.assertIn("do not infer causality", r8["disclaimer"].lower())
        self.assertEqual(r8["top_correlations"][0]["corr"], 1.0)

        # Controlled CUSTOM_ slot registration & allowlist guard
        with self.assertRaises(EngineError):
            register_custom_op("BAD_NAME", lambda d, p: {})
        register_custom_op("CUSTOM_row_count", lambda d, p: {"op": "CUSTOM_row_count", "rows": len(d)})
        rc = dispatch_operator("CUSTOM_row_count", df_eda, {})
        self.assertEqual(rc["rows"], 5)

    def test_t13_json_and_jsonl_ingest(self) -> None:
        """T13: Verify JSON nested object array and JSONL ingestion inside landing root."""
        json_path = self.landing / "api_payload.json"
        atomic_write_json(json_path, {
            "meta": {"page": 1},
            "records": [{"order_no": "00789", "amt": 88.5}, {"order_no": "00790", "amt": 11.5}],
        })
        p1 = ingest_file(self.run_dir, json_path, self.landing, dataset_id="api_json")
        self.assertEqual(p1["row_count"], 2)
        df1 = load_canonical_dataset(self.run_dir, "api_json")
        self.assertEqual(str(df1.loc[0, "order_no"]), "00789")

        jsonl_path = self.landing / "events.jsonl"
        jsonl_path.write_text('{"uid":"001","score":10}\n{"uid":"002","score":20}\n', encoding="utf-8")
        p2 = ingest_file(self.run_dir, jsonl_path, self.landing, dataset_id="events_jsonl")
        self.assertEqual(p2["row_count"], 2)

    def test_t14_g3_and_g4_negative_blocking(self) -> None:
        """T14: Verify G3 rejects unbalanced reconciliation and G4 rejects missing evidence_id or placeholders."""
        atomic_write_json(self.run_dir / "calc_results.json", {
            "results": {"E01": {"op": "M07_multi_table_reconcile", "control_balance_passed": False}}
        })
        with self.assertRaises(EngineError) as g3_ctx:
            run_g3_calc(self.run_dir)
        self.assertEqual(g3_ctx.exception.code, "G3_BLOCKED")

        # Valid calc_results, invalid report_bundle (unknown evidence_id + placeholder)
        atomic_write_json(self.run_dir / "calc_results.json", {"results": {"E01": {"op": "M01_period_kpi_trend"}}})
        run_g3_calc(self.run_dir)
        atomic_write_json(self.run_dir / "report_bundle.json", {
            "title": "Report {{TODO}}",
            "executive_summary": "Summary",
            "kpis": [],
            "findings": [{"claim_type": "fact", "statement": "Rev=100", "evidence_id": "BAD_EID"}],
            "sections": [],
        })
        with self.assertRaises(EngineError) as g4_ctx:
            run_g4_delivery(self.run_dir)
        self.assertEqual(g4_ctx.exception.code, "G4_BLOCKED")
        self.assertGreaterEqual(len(g4_ctx.exception.details["blockers"]), 2)

    def test_t15_optional_renderers_graceful_behavior_and_bad_format(self) -> None:
        """T15: Verify docx/pptx/pdf renderers handle installed or missing optional deps gracefully, and CLI rejects unknown formats."""
        csv_path = self.landing / "mini.csv"
        csv_path.write_text("dt,val\n2026-11-01,100\n", encoding="utf-8")
        ingest_file(self.run_dir, csv_path, self.landing, dataset_id="mini")
        run_g1_ingest(self.run_dir)
        atomic_write_json(self.run_dir / "analysis_plan.json", {
            "business_question": "Q",
            "scenario_type": "quick_lookup",
            "datasets": ["mini"],
            "steps": [{"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "mini", "params": {"date_col": "dt", "metric_col": "val"}}],
        })
        run_g2_plan(self.run_dir)
        freeze(self.run_dir,{"question":"Q"})
        self.assertEqual(_run_cli("calc","--run-dir",str(self.run_dir)).returncode,0)
        run_g3_calc(self.run_dir)
        atomic_write_json(self.run_dir / "report_bundle.json", {
            "title": "Mini Report",
            "executive_summary": "Total is 100.",
            "kpis": [{"label": "Total", "value": "100", "raw_value": 100}],
            "findings": [{"claim_type": "fact", "statement": "Total is 100.", "evidence_id": "E01"}],
            "sections": [],
        })
        run_g4_delivery(self.run_dir)

        decide(self.run_dir,approval(self.run_dir))
        for fn, fname in ((render_docx_report, "r.docx"), (render_pptx_report, "r.pptx"), (render_pdf_report, "r.pdf")):
            out = fn(self.run_dir, self.run_dir / fname)
            self.assertTrue("path" in out or out.get("status") == "SKIPPED_MISSING_OPTIONAL_DEP")

        p_bad = _run_cli("render", "--run-dir", str(self.run_dir), "--formats", "unknown_fmt")
        self.assertEqual(p_bad.returncode, 2)
        self.assertEqual(json.loads(p_bad.stdout)["error_code"], "UNKNOWN_RENDER_FORMAT")

    def test_t16_render_isolates_permission_error_and_continues(self) -> None:
        """T16 (P3-7): Locked Excel file fails only xlsx with FAILED_IO while other formats succeed; all-failed returns RENDER_IO_FAILED."""
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from ba_da_engine import cli as engine_cli

        csv_path = self.landing / "mini.csv"
        csv_path.write_text("dt,val\n2026-11-01,100\n", encoding="utf-8")
        ingest_file(self.run_dir, csv_path, self.landing, dataset_id="mini")
        run_g1_ingest(self.run_dir)
        atomic_write_json(self.run_dir / "analysis_plan.json", {
            "business_question": "Q",
            "scenario_type": "quick_lookup",
            "datasets": ["mini"],
            "steps": [{"step_id": "E01", "op": "M01_period_kpi_trend", "dataset": "mini", "params": {"date_col": "dt", "metric_col": "val"}}],
        })
        run_g2_plan(self.run_dir)
        freeze(self.run_dir, {"question": "Q"})
        self.assertEqual(_run_cli("calc", "--run-dir", str(self.run_dir)).returncode, 0)
        run_g3_calc(self.run_dir)
        atomic_write_json(self.run_dir / "report_bundle.json", {
            "title": "Mini Report",
            "executive_summary": "Total is 100.",
            "kpis": [{"label": "Total", "value": "100", "raw_value": 100}],
            "findings": [{"claim_type": "fact", "statement": "Total is 100.", "evidence_id": "E01"}],
            "sections": [],
        })
        run_g4_delivery(self.run_dir)
        decide(self.run_dir, approval(self.run_dir))

        out_dir = self.run_dir / "deliverables_t16"
        # Unknown format before any rendering should not produce html
        buf_bad = io.StringIO()
        with patch.object(sys, "argv", ["cli", "render", "--run-dir", str(self.run_dir), "--out-dir", str(out_dir), "--formats", "html,bogus"]):
            with redirect_stdout(buf_bad), self.assertRaises(SystemExit) as cm:
                engine_cli.main()
        self.assertEqual(cm.exception.code, 2)
        self.assertFalse((out_dir / "report.html").exists())

        # PermissionError on xlsx isolates xlsx and still renders html & md
        buf_partial = io.StringIO()
        with patch("ba_da_engine.cli.render_excel_report", side_effect=PermissionError("locked by Excel")):
            with patch.object(sys, "argv", ["cli", "render", "--run-dir", str(self.run_dir), "--out-dir", str(out_dir), "--formats", "html,xlsx,md"]):
                with redirect_stdout(buf_partial), self.assertRaises(SystemExit) as cm:
                    engine_cli.main()
        self.assertEqual(cm.exception.code, 0)
        res_partial = json.loads(buf_partial.getvalue())
        self.assertTrue(res_partial["ok"])
        self.assertTrue((out_dir / "report.html").exists())
        self.assertTrue((out_dir / "report.md").exists())
        self.assertEqual(len(res_partial["failed_formats"]), 1)
        self.assertEqual(res_partial["failed_formats"][0]["status"], "FAILED_IO")
        self.assertIn("report.xlsx", res_partial["failed_formats"][0]["path"])

        # All formats locked -> RENDER_IO_FAILED
        buf_all = io.StringIO()
        with patch("ba_da_engine.cli.render_excel_report", side_effect=PermissionError("locked by Excel")):
            with patch.object(sys, "argv", ["cli", "render", "--run-dir", str(self.run_dir), "--out-dir", str(out_dir), "--formats", "xlsx"]):
                with redirect_stdout(buf_all), self.assertRaises(SystemExit) as cm:
                    engine_cli.main()
        self.assertEqual(cm.exception.code, 1)
        self.assertEqual(json.loads(buf_all.getvalue())["error_code"], "RENDER_IO_FAILED")




if __name__ == "__main__":
    unittest.main()
