"""Shared G2 execution rules and privacy metadata. No dynamic expressions."""

import math
import re
from pathlib import Path

from ._privacy_rules import Scope, field_type
from .common import EngineError, read_json, sha256_file

PII = re.compile(
    r"姓名|手机号?|身份证|住址|地址|邮箱|电子邮件|座机|护照|银行卡|车主名|联系人|(?:^|_)(?:full_?name|customer_?name|address|mobile|phone|email|passport|ssn|national_id)(?:_|$)",
    re.I,
)
MASK = re.compile(r"[*●•]|^\[(?:redacted|[a-z]+_[0-9a-f]{24})\]$")


def minimize(df, meta, privacy):
    excluded = [c for c in df if field_type(c) or PII.search(c)]
    df = df.drop(columns=excluded)
    if not len(df.columns):
        raise EngineError("NO_BUSINESS_COLUMNS", "没有可用的非个人业务字段")
    meta["column_types"] = {
        k: v for k, v in meta["column_types"].items() if k not in excluded
    }
    info = {}
    for c in df:
        spec = privacy.get(c, {})
        masked = (
            any(bool(MASK.search(str(x))) for x in df[c].dropna())
            if not str(df[c].dtype).startswith(("int", "float"))
            else False
        )
        if not (masked or spec):
            continue
        flags = spec.get("comparable")
        comparable = flags is True or (
            isinstance(flags, list)
            and len(flags) == len(df)
            and all(x is True for x in flags)
        )
        reliable = bool(
            comparable
            and spec.get("scope")
            and spec.get("method") in ("scoped-token", "stable-key")
            and spec.get("represents")
            and not any(
                str(x) == "[redacted]" or re.search(r"[*●•]", str(x))
                for x in df[c].dropna()
            )
        )
        info[c] = {
            "comparable": reliable,
            "scope": spec.get("scope"),
            "represents": spec.get("represents", "unknown"),
            "unique": spec.get("unique") is True,
        }
    meta.update(excluded_private_columns=len(excluded), privacy=info)
    return df


def sanitized(obj):
    scope = Scope()

    def clean(x):
        if isinstance(x, str):
            return scope.mask(x)
        if isinstance(x, list):
            return [clean(v) for v in x]
        if isinstance(x, dict):
            return {scope.mask(k): clean(v) for k, v in x.items()}
        if isinstance(x, int) and len(str(x)) >= 8 and scope.mask(str(x)) != str(x):
            return "[redacted]"
        return x

    try:
        return clean(obj)
    finally:
        scope.close()


def check_keys(step, datasets):
    params = step.get("params", {})
    ds = step["dataset"]

    def metadata(name, key):
        return datasets[name].get("ingest_meta", {}).get("privacy", {}).get(key, {})

    if step["op"] == "M07_multi_table_reconcile":
        left = metadata(ds, params["left_key"])
        right = metadata(params["right_dataset"], params["right_key"])
        if left or right:
            if not (
                left.get("comparable")
                and right.get("comparable")
                and left["scope"] == right["scope"]
                and left["represents"] == right["represents"]
            ):
                raise EngineError("KEY_NOT_COMPARABLE", "关联键缺少同范围可比性证明")
    if params.get("agg") == "nunique" or params.get("entity") == "customer":
        key = params.get("metric_col") or params.get("left_key")
        spec = metadata(ds, key)
        if spec and not spec.get("comparable"):
            raise EngineError("KEY_NOT_COMPARABLE", "局部遮罩或范围不明，不能去重")
        if params.get("entity") == "customer" and (
            spec.get("represents") != "customer"
            or not spec.get("unique")
            or re.search("vin|车架|手机|phone", key or "", re.I)
        ):
            raise EngineError(
                "CUSTOMER_KEY_REQUIRED", "缺少可靠客户键，仅可计算独立指标"
            )


def rules(plan, ds, columns):
    registry = plan.get("filter_rules", {})
    out = []
    for name in plan.get("filters", []):
        rule = registry.get(name) if isinstance(name, str) else None
        if (
            not isinstance(rule, dict)
            or rule.get("op") not in ("eq", "ne", "gt", "ge", "lt", "le", "in")
            or "value" not in rule
        ):
            raise EngineError("INVALID_FILTER", "筛选条件没有可执行定义")
        if rule.get("dataset", ds) != ds:
            continue
        if rule.get("column") not in columns or (rule["op"] == "in") != isinstance(
            rule["value"], list
        ):
            raise EngineError("INVALID_FILTER", "筛选字段或值无效")
        out.append((name, rule))
    return out


def filtered(df, plan, ds):
    trace = []
    for name, rule in rules(plan, ds, df.columns):
        before = len(df)
        column = df[rule["column"]]
        op = rule["op"]
        keep = (
            column.isin(rule["value"])
            if op == "in"
            else getattr(column, op)(rule["value"])
        )
        df = df.loc[column.notna() & keep.fillna(False)]
        trace.append({"filter": name, "before": before, "after": len(df)})
    return df, trace


def check_gate_files(run, through):
    state = read_json(run / "gates_state.json")
    meta = read_json(run / "run_meta.json")
    if (
        state.get("attempt_id") != meta.get("attempt_id")
        or state.get("run_id") != run.name
    ):
        raise EngineError("STALE_GATE", "运行轮次不一致")
    for n, (file, key) in enumerate(
        [
            ("profile", "profile"),
            ("analysis_plan", "analysis_plan"),
            ("calc_results", "calc_results"),
            ("report_bundle", "report_bundle"),
        ],
        1,
    ):
        if n > through:
            break
        gate = state.get("gates", {}).get("G" + str(n), {})
        path = run / (file + ".json")
        if (
            gate.get("status") not in ("PASS", "WARN")
            or not path.is_file()
            or gate.get(key + "_sha256") != sha256_file(path)
        ):
            raise EngineError("STALE_GATE", f"G{n} 缺失或输入已变更")
    for ds in read_json(run / "profile.json")["datasets"].values():
        item = ds["canonical_storage"]
        path = Path(item["path"])
        if not path.is_file() or sha256_file(path) != item["sha256"]:
            raise EngineError("STALE_DATA", "规范化数据发生变更")


def conservation(item):
    if item.get("op") != "M03_variance_pvm":
        return True
    pvm = item.get("mode") == "pvm"
    parts = (
        ["price_effect", "volume_effect", "mix_effect"]
        if pvm
        else ["rate_effect", "mix_effect"]
    )
    try:
        total = item["total_variance" if pvm else "total_rate_change"]
        return abs(item["conservation_error"]) <= 1e-6 and math.isclose(
            sum(item[k] for k in parts), total, rel_tol=0, abs_tol=1e-6
        )
    except (KeyError, TypeError):
        return False


def binding_ok(finding, result):
    binding = finding.get("binding")
    if binding is None:
        return True  # 自由叙述由 G5 独立核对
    if not isinstance(binding, dict):
        return False
    key = binding.get("field", "")
    number = result.get(key)
    unit = binding.get("unit", "")
    text = binding.get("text", "")
    if (
        type(number) not in (int, float)
        or not math.isfinite(number)
        or not text
        or text not in finding.get("statement", "")
    ):
        return False
    if key.endswith("_pct") and unit != "%":
        return False
    if result.get("unit") and not key.endswith("_pct") and result["unit"] != unit:
        return False
    if binding.get("baseline") and binding["baseline"] != result.get(
        "period_alignment"
    ):
        return False
    match = re.fullmatch(
        r"(增长|上升|下降|减少|下跌|增加)?\s*([+-]?\d+(?:\.\d+)?)" + re.escape(unit),
        text,
    )
    if not match:
        return False
    direction, raw = match.groups()
    if direction and raw.startswith("-"):
        return False
    actual = float(raw) * (-1 if direction in ("下降", "减少", "下跌") else 1)
    return round(number, len(raw.partition(".")[2])) == actual and (
        number == 0 or actual * number > 0
    )
