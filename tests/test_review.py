import tempfile
import unittest
from pathlib import Path

from ba_da_engine.common import (
    EngineError,
    atomic_write_json as write,
    read_json,
    bump_attempt,
)
from ba_da_engine.gates import run_g1_ingest, run_g2_plan, run_g3_calc, run_g4_delivery
from ba_da_engine.ingest import ingest_file, register_web_batch
from ba_da_engine.renderers.guard import assert_ready_for_render


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.run = self.base / "run"
        self.run.mkdir()
        self.source = self.base / "sales.csv"
        self.source.write_text(
            "dt,amount,is_test,手机号,身份证,地址,车主姓名,VIN\n2026-01-01,100,0,13800001234,11010519491231002X,私密街,某人,LHGCM82633A004352\n2026-02-01,92,0,,,,,LHGCM82633A004352\n2026-02-01,999,1,,,,,LHGCM82633A004353\n",
            encoding="utf8",
        )
        self.plan = {
            "business_question": "收入变化",
            "scenario_type": "quick_lookup",
            "datasets": ["sales"],
            "filters": ["exclude_test_accounts"],
            "filter_rules": {
                "exclude_test_accounts": {"column": "is_test", "op": "eq", "value": 0}
            },
            "steps": [
                {
                    "step_id": "E1",
                    "op": "M01_period_kpi_trend",
                    "dataset": "sales",
                    "params": {"metric_col": "amount", "date_col": "dt"},
                }
            ],
        }

    def test_coverage(self):
        meta = {
            "batch_id": "batch",
            "expected_rows": 4,
            "files": [{"relative_path": "sales.csv", "rows": 3, "dataset_id": "sales"}],
        }
        write(self.base / "source_meta.json", meta)
        register_web_batch(self.run, self.base, self.base)
        with self.assertRaises(EngineError):
            run_g1_ingest(self.run)
        meta.update(coverage="sample", sample_reason="只分析样本")
        write(self.base / "source_meta.json", meta)
        register_web_batch(self.run, self.base, self.base)
        self.assertEqual(run_g1_ingest(self.run)["status"], "WARN")

    def test_minimal(self):
        profile = ingest_file(self.run, self.source, self.base)
        self.assertIn("VIN", profile["column_types"])
        for raw in ("13800001234", "11010519491231002X", "某人", "私密街"):
            self.assertNotIn(raw, str(profile))

    def test_filters(self):
        ingest_file(self.run, self.source, self.base)
        run_g1_ingest(self.run)
        write(self.run / "analysis_plan.json", dict(self.plan, filter_rules={}))
        with self.assertRaises(EngineError):
            run_g2_plan(self.run)

    def test_conservation(self):
        write(
            self.run / "calc_results.json",
            {
                "results": {
                    "E1": {
                        "op": "M03_variance_pvm",
                        "mode": "pvm",
                        "total_variance": 3,
                        "price_effect": 1,
                        "volume_effect": 0,
                        "mix_effect": 0,
                        "conservation_error": 0,
                    }
                }
            },
        )
        with self.assertRaises(EngineError):
            run_g3_calc(self.run)
        write(
            self.run / "calc_results.json",
            {
                "results": {
                    "E1": {
                        "op": "M01_period_kpi_trend",
                        "agg": "mean",
                        "current_value": 3,
                    }
                }
            },
        )
        self.assertEqual(run_g3_calc(self.run)["status"], "PASS")

    def test_direction(self):
        write(
            self.run / "calc_results.json",
            {"results": {"E1": {"op": "M01_period_kpi_trend", "mom_pct": -8}}},
        )
        for claim in ("增长8%", "下降18%", "增长-8%"):
            write(
                self.run / "report_bundle.json",
                {
                    "title": "变化",
                    "executive_summary": "收入",
                    "findings": [
                        {
                            "statement": claim,
                            "evidence_id": "E1",
                            "binding": {"field": "mom_pct", "unit": "%", "text": claim},
                        }
                    ],
                },
            )
            with self.assertRaises(EngineError):
                run_g4_delivery(self.run)


from ba_da_engine.review import packet, decide, freeze, recover
from ba_da_engine.controls import check_keys


def approval(run):
    p = packet(run)

    def rows(ids):
        return [
            dict(
                id=k,
                result="supported",
                basis="核对原始收入与匹配期间",
                evidence=[next(iter(p["forward"]["calculation"]["results"]))],
            )
            for k in ids
        ]

    return dict(
        fingerprint=p["fingerprint"],
        assessment=rows(p["forward"]["goals"]),
        coverage=rows(p["forward"]["goals"]),
        checks=rows(p["claims"]),
    )


class Review(unittest.TestCase):
    setUp = Checks.setUp

    def prepare(self):
        from ba_da_engine.cli import _cmd_calc
        from argparse import Namespace
        from unittest.mock import patch

        freeze(self.run, dict(question="利润变化", objectives=["利润是否下降"]))
        ingest_file(self.run, self.source, self.base)
        run_g1_ingest(self.run)
        write(self.run / "analysis_plan.json", self.plan)
        run_g2_plan(self.run)
        with patch("ba_da_engine.cli._emit"):
            _cmd_calc(Namespace(run_dir=self.run))
        self.assertEqual(
            read_json(self.run / "calc_results.json")["results"]["E1"]["current_value"],
            92,
        )
        run_g3_calc(self.run)
        self.report()

    def report(self, summary="收入下降8%，缺少成本，无法判断利润及原因"):
        write(
            self.run / "report_bundle.json",
            dict(
                title="变化",
                executive_summary=summary,
                findings=[dict(statement="收入下降8%", evidence_id="E1")],
            ),
        )
        run_g4_delivery(self.run)

    def test_pending_and_limit(self):
        self.prepare()
        with self.assertRaises(EngineError):
            assert_ready_for_render(self.run)
        answer = approval(self.run)
        answer["coverage"][0].update(result="limited", basis="利润未知，流失仅为假设")
        self.assertEqual(decide(self.run, answer)["status"], "WARN")
        self.assertEqual(decide(self.run, answer)["status"], "WARN")
        assert_ready_for_render(self.run)
        self.report("利润下降，原因是客户流失")
        with self.assertRaises(EngineError):
            assert_ready_for_render(self.run)
        with self.assertRaises(EngineError):
            decide(self.run, answer)
        answer = approval(self.run)
        answer["checks"].pop()
        with self.assertRaises(EngineError):
            decide(self.run, answer)

    def reject(self):
        a = approval(self.run)
        next(x for x in a["checks"] if x["id"] == "executive_summary").update(
            result="issue",
            basis="收入不代表利润，没有客户流失证据",
            impact="错误决策",
            kind="unsupported",
            stage="G4",
        )
        return decide(self.run, a)

    def test_repeat(self):
        self.prepare()
        self.report("利润下降，原因是客户流失")
        self.reject()
        self.assertFalse((self.run / "report_bundle.json").exists())
        self.report("利润下降，原因是客户流失")
        self.assertEqual(self.reject()["stop"], "no_progress")

        self.assertEqual(packet(self.run)["cached"]["stop"], "no_progress")
        self.report()
        with self.assertRaises(EngineError):
            packet(self.run)

    def test_damaged_receipt(self):
        self.prepare()
        verdict = decide(self.run, approval(self.run))
        self.assertEqual(packet(self.run)["cached"], verdict)
        path = self.run / "run_meta.json"
        meta = read_json(path)
        meta["reviews"][-1]["checks"].pop()
        write(path, meta)
        with self.assertRaises(EngineError):
            assert_ready_for_render(self.run)

    def test_callback(self):
        from ba_da_engine._privacy_rules import Scope

        def dataset(scope, attached=True):
            tokens, spec = scope.column("phone", ["13800001234", "+86 138 0000 1234"])
            self.assertEqual(tokens[0], tokens[1])
            self.source.write_text(
                "alias,amount\n" + "".join(f"{t},3\n" for t in tokens)
            )
            return ingest_file(
                self.run,
                self.source,
                self.base,
                privacy={"alias": dict(spec, unique=True)} if attached else {},
            )

        a, b = Scope(), Scope()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        step = dict(
            op="M07_multi_table_reconcile",
            dataset="a",
            params=dict(left_key="alias", right_key="alias", right_dataset="b"),
        )
        datasets = dict(a=dataset(a), b=dataset(a))
        check_keys(step, datasets)
        step["params"]["entity"] = "customer"
        with self.assertRaises(EngineError):
            check_keys(step, datasets)
        del step["params"]["entity"]
        for other in (dataset(b), dataset(a, False)):
            datasets["b"] = other
            with self.assertRaises(EngineError):
                check_keys(step, datasets)

    def test_budget(self):
        self.prepare()
        for i in range(4):
            self.report(f"利润下降{i}%，原因是客户流失")
            r = self.reject()
        self.assertEqual(r["stop"], "budget")

    def test_recovery(self):
        from unittest.mock import patch

        self.prepare()
        self.report("利润下降，原因是客户流失")
        with (
            patch("ba_da_engine.review.bump_attempt", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.reject()
        recover(self.run)
        recover(self.run)
        self.assertEqual(read_json(self.run / "run_meta.json")["attempt_id"], 2)
        self.report()
        decide(self.run, approval(self.run))
        assert_ready_for_render(self.run)

    def test_keys(self):
        self.source.write_text(
            "alias,VIN,amount\n138****1234,car,3\n138****1234,car,8\n"
        )
        d = ingest_file(self.run, self.source, self.base)
        datasets = dict(a=d, b=d)
        step = dict(
            op="M07_multi_table_reconcile",
            dataset="a",
            params=dict(left_key="alias", right_key="alias", right_dataset="b"),
        )
        with self.assertRaises(EngineError):
            check_keys(step, datasets)
        spec = dict(
            scope="A",
            represents="customer",
            unique=True,
            method="stable-key",
            comparable=True,
        )
        self.source.write_text("alias,VIN,amount\nkey1,car,3\nkey2,car,8\n")
        datasets["a"] = ingest_file(
            self.run, self.source, self.base, privacy=dict(alias=spec)
        )
        datasets["b"] = ingest_file(
            self.run, self.source, self.base, privacy=dict(alias=dict(spec, scope="B"))
        )
        with self.assertRaises(EngineError):
            check_keys(step, datasets)
        for key in ("VIN", "alias"):
            step = dict(
                op="M01_period_kpi_trend",
                dataset="a",
                params=dict(metric_col=key, entity="customer", agg="nunique"),
            )
            if key == "VIN":
                with self.assertRaises(EngineError):
                    check_keys(step, datasets)
            else:
                check_keys(step, datasets)
