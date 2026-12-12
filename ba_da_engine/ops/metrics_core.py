"""Core descriptive, diagnostic, and EDA deterministic operators (M01-M06, M08)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from ..common import EngineError


def _require_cols(df: pd.DataFrame, cols: List[str]) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise EngineError(
            "COLUMN_NOT_FOUND",
            f"Referenced column(s) missing: {missing}",
            hint=f"Available columns: {list(df.columns)}",
        )


def m01_period_kpi_trend(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Period KPI aggregation with automatic incomplete-period matched-days alignment."""
    date_col = params["date_col"]
    metric_col = params["metric_col"]
    agg = params.get("agg", "sum")
    _require_cols(df, [date_col, metric_col])

    work = df[[date_col, metric_col]].copy()
    work[date_col] = pd.to_datetime(work[date_col], errors="coerce")
    if agg not in ("sum","mean","nunique","count","min","max","median"):
        raise EngineError("INVALID_AGG","Unsupported aggregation")
    if agg not in ("nunique","count"):
        work[metric_col] = pd.to_numeric(work[metric_col], errors="coerce")
    work = work.dropna(subset=[date_col, metric_col])
    if work.empty:
        raise EngineError("EMPTY_AFTER_FILTER", "No valid date/metric rows for M01 period trend.")

    work["period"] = work[date_col].dt.to_period("M")
    periods = sorted(work["period"].unique())
    latest_p = periods[-1]
    latest_days = int(work.loc[work["period"] == latest_p, date_col].dt.day.max())
    full_month_days = int(latest_p.days_in_month)
    incomplete = latest_days < full_month_days

    alignment_mode = "full_period"
    if incomplete and len(periods) >= 2:
        alignment_mode = "matched_days"
        prev_p = periods[-2]
        # Compare 1..latest_days of both latest period and previous period to prevent partial-month bias
        cur_val = float(getattr(work.loc[(work["period"] == latest_p) & (work[date_col].dt.day <= latest_days), metric_col], agg)())
        prev_val = float(getattr(work.loc[(work["period"] == prev_p) & (work[date_col].dt.day <= latest_days), metric_col], agg)())
    else:
        cur_val = float(getattr(work.loc[work["period"] == latest_p, metric_col], agg)())
        prev_val = float(getattr(work.loc[work["period"] == periods[-2], metric_col], agg)()) if len(periods) >= 2 else None

    mom_pct = round((cur_val - prev_val) / abs(prev_val) * 100, 4) if (prev_val is not None and prev_val != 0) else None
    series_df = work.groupby("period")[metric_col].agg(agg).reset_index()
    series_df["period"] = series_df["period"].astype(str)

    return {
        "op": "M01_period_kpi_trend",
        "metric": metric_col,
        "agg":agg,
        "latest_period": str(latest_p),
        "latest_max_day": latest_days,
        "period_alignment": alignment_mode,
        "current_value": round(cur_val, 4),
        "previous_value": round(prev_val, 4) if prev_val is not None else None,
        "mom_pct": mom_pct,
        "series": series_df.tail(24).to_dict(orient="records"),
    }


def m02_structure_pareto(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Dimension share & Pareto cumulative contribution with negative-value dual-column split."""
    dim_col = params["dim_col"]
    metric_col = params["metric_col"]
    top_n = int(params.get("top_n", 20))
    _require_cols(df, [dim_col, metric_col])

    work = df[[dim_col, metric_col]].copy()
    work[metric_col] = pd.to_numeric(work[metric_col], errors="coerce").fillna(0.0)
    grouped = work.groupby(dim_col, dropna=False)[metric_col].sum().reset_index()
    grouped[dim_col] = grouped[dim_col].fillna("**MISSING**").astype(str)

    has_negative = bool((grouped[metric_col] < 0).any())
    if has_negative:
        pos = grouped[grouped[metric_col] >= 0].sort_values(metric_col, ascending=False)
        neg = grouped[grouped[metric_col] < 0].sort_values(metric_col, ascending=True)
        pos_total = float(pos[metric_col].sum())
        neg_total = float(neg[metric_col].sum())
        pos_rows = [
            {
                dim_col: r[dim_col],
                "value": round(float(r[metric_col]), 4),
                "share_pct": round(float(r[metric_col]) / pos_total * 100, 2) if pos_total else 0.0,
            }
            for _, r in pos.head(top_n).iterrows()
        ]
        neg_rows = [
            {
                dim_col: r[dim_col],
                "value": round(float(r[metric_col]), 4),
                "share_pct": round(float(r[metric_col]) / neg_total * 100, 2) if neg_total else 0.0,
            }
            for _, r in neg.head(top_n).iterrows()
        ]
        return {
            "op": "M02_structure_pareto",
            "mode": "dual_positive_negative_split",
            "warning": "Negative values detected; split positive and negative contributors instead of monotonic Pareto.",
            "positive_total": round(pos_total, 4),
            "negative_total": round(neg_total, 4),
            "net_total": round(pos_total + neg_total, 4),
            "positive_top": pos_rows,
            "negative_top": neg_rows,
        }

    grouped = grouped.sort_values(metric_col, ascending=False).reset_index(drop=True)
    total = float(grouped[metric_col].sum())
    grouped["share_pct"] = np.where(total != 0, grouped[metric_col] / total * 100.0, 0.0)
    grouped["cum_share_pct"] = grouped["share_pct"].cumsum()

    top_df = grouped.head(top_n).copy()
    if len(grouped) > top_n:
        other_val = float(grouped.iloc[top_n:][metric_col].sum())
        other_row = pd.DataFrame([{
            dim_col: "**OTHER**",
            metric_col: other_val,
            "share_pct": round(other_val / total * 100.0, 4) if total else 0.0,
            "cum_share_pct": 100.0,
        }])
        top_df = pd.concat([top_df, other_row], ignore_index=True)

    return {
        "op": "M02_structure_pareto",
        "mode": "standard_pareto",
        "total": round(total, 4),
        "items": [
            {
                dim_col: r[dim_col],
                "value": round(float(r[metric_col]), 4),
                "share_pct": round(float(r["share_pct"]), 2),
                "cum_share_pct": round(float(r["cum_share_pct"]), 2),
            }
            for _, r in top_df.iterrows()
        ],
    }


def m03_variance_pvm(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """PVM (Price-Volume-Mix) or Ratio Rate-Mix decomposition with strict conservation assertion."""
    mode = params.get("mode", "pvm")
    period_col = params["period_col"]
    base_period = str(params["base_period"])
    curr_period = str(params["curr_period"])
    dim_col = params["dim_col"]

    if mode == "pvm":
        qty_col = params["qty_col"]
        rev_col = params["rev_col"]
        _require_cols(df, [period_col, dim_col, qty_col, rev_col])
        work = df[[period_col, dim_col, qty_col, rev_col]].copy()
        work[period_col] = work[period_col].astype(str)
        work[qty_col] = pd.to_numeric(work[qty_col], errors="coerce").fillna(0.0)
        work[rev_col] = pd.to_numeric(work[rev_col], errors="coerce").fillna(0.0)

        g0 = work[work[period_col] == base_period].groupby(dim_col)[[qty_col, rev_col]].sum()
        g1 = work[work[period_col] == curr_period].groupby(dim_col)[[qty_col, rev_col]].sum()
        joined = g0.join(g1, lsuffix="_0", rsuffix="_1", how="outer").fillna(0.0)

        q0_tot = float(joined[f"{qty_col}_0"].sum())
        q1_tot = float(joined[f"{qty_col}_1"].sum())
        r0_tot = float(joined[f"{rev_col}_0"].sum())
        r1_tot = float(joined[f"{rev_col}_1"].sum())
        total_var = r1_tot - r0_tot

        # Standard exact additive PVM decomposition:
        # Price Effect = sum((p1 - p0) * q1); Volume Effect = sum((q1 - q0) * p0)
        # Split Volume Effect into Pure Volume (based on total avg price p_bar0) + Mix Effect
        p_bar0 = (r0_tot / q0_tot) if q0_tot else 0.0
        price_eff = 0.0
        pure_vol_eff = (q1_tot - q0_tot) * p_bar0
        mix_eff = 0.0

        for _, row in joined.iterrows():
            q0, q1 = float(row[f"{qty_col}_0"]), float(row[f"{qty_col}_1"])
            r0, r1 = float(row[f"{rev_col}_0"]), float(row[f"{rev_col}_1"])
            p0 = (r0 / q0) if q0 else (r1 / q1 if q1 else 0.0)
            p1 = (r1 / q1) if q1 else p0
            price_eff += (p1 - p0) * q1
            mix_eff += (q1 - q0) * (p0 - p_bar0)

        reconstructed = price_eff + pure_vol_eff + mix_eff
        if abs(reconstructed - total_var) > 1e-6:
            raise EngineError(
                "CONSERVATION_ASSERTION_FAILED",
                f"PVM decomposition mismatch: sum={reconstructed} vs total_variance={total_var}",
            )
        return {
            "op": "M03_variance_pvm",
            "mode": "pvm",
            "base_total": round(r0_tot, 4),
            "curr_total": round(r1_tot, 4),
            "total_variance": round(total_var, 9),
            "price_effect": round(price_eff, 9),
            "volume_effect": round(pure_vol_eff, 9),
            "mix_effect": round(mix_eff, 9),
            "conservation_error": round(abs(reconstructed - total_var), 8),
        }

    # Ratio Rate-Mix decomposition
    num_col = params["num_col"]
    den_col = params["den_col"]
    _require_cols(df, [period_col, dim_col, num_col, den_col])
    work = df[[period_col, dim_col, num_col, den_col]].copy()
    work[period_col] = work[period_col].astype(str)
    work[num_col] = pd.to_numeric(work[num_col], errors="coerce").fillna(0.0)
    work[den_col] = pd.to_numeric(work[den_col], errors="coerce").fillna(0.0)

    g0 = work[work[period_col] == base_period].groupby(dim_col)[[num_col, den_col]].sum()
    g1 = work[work[period_col] == curr_period].groupby(dim_col)[[num_col, den_col]].sum()
    joined = g0.join(g1, lsuffix="_0", rsuffix="_1", how="outer").fillna(0.0)

    d0_tot = float(joined[f"{den_col}_0"].sum())
    d1_tot = float(joined[f"{den_col}_1"].sum())
    if d0_tot == 0 or d1_tot == 0:
        raise EngineError("ZERO_DENOMINATOR", "Ratio decomposition denominator is zero.")

    r0_tot = float(joined[f"{num_col}_0"].sum()) / d0_tot
    r1_tot = float(joined[f"{num_col}_1"].sum()) / d1_tot
    total_diff = r1_tot - r0_tot

    rate_eff = 0.0
    mix_eff = 0.0
    for _, row in joined.iterrows():
        d0, d1 = float(row[f"{den_col}_0"]), float(row[f"{den_col}_1"])
        n0, n1 = float(row[f"{num_col}_0"]), float(row[f"{num_col}_1"])
        w0, w1 = d0 / d0_tot, d1 / d1_tot
        rate0 = (n0 / d0) if d0 else (n1 / d1 if d1 else 0.0)
        rate1 = (n1 / d1) if d1 else rate0
        rate_eff += (rate1 - rate0) * w1
        mix_eff += (w1 - w0) * rate0

    if abs((rate_eff + mix_eff) - total_diff) > 1e-6:
        raise EngineError("CONSERVATION_ASSERTION_FAILED", "Rate + Mix does not equal total ratio change.")
    return {
        "op": "M03_variance_pvm",
        "mode": "rate_mix",
        "base_rate": round(r0_tot, 6),
        "curr_rate": round(r1_tot, 6),
        "total_rate_change": round(total_diff, 9),
        "rate_effect": round(rate_eff, 9),
        "mix_effect": round(mix_eff, 9),
        "conservation_error": round(abs((rate_eff + mix_eff) - total_diff), 10),
    }


def m04_multidim_drilldown(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Variance-conserving drilldown across dimensions showing top positive and negative drivers."""
    period_col = params["period_col"]
    base_period = str(params["base_period"])
    curr_period = str(params["curr_period"])
    dim_col = params["dim_col"]
    metric_col = params["metric_col"]
    _require_cols(df, [period_col, dim_col, metric_col])

    work = df[[period_col, dim_col, metric_col]].copy()
    work[period_col] = work[period_col].astype(str)
    work[metric_col] = pd.to_numeric(work[metric_col], errors="coerce").fillna(0.0)
    work[dim_col] = work[dim_col].fillna("**MISSING**").astype(str)

    g0 = work[work[period_col] == base_period].groupby(dim_col)[metric_col].sum()
    g1 = work[work[period_col] == curr_period].groupby(dim_col)[metric_col].sum()
    merged = pd.DataFrame({"base": g0, "curr": g1}).fillna(0.0)
    merged["diff"] = merged["curr"] - merged["base"]

    parent_diff = float(merged["diff"].sum())
    if abs(float(merged["curr"].sum() - merged["base"].sum()) - parent_diff) > 1e-6:
        raise EngineError("CONSERVATION_ASSERTION_FAILED", "Drilldown child diffs do not sum to parent diff.")

    pos = merged[merged["diff"] > 0].sort_values("diff", ascending=False).head(10)
    neg = merged[merged["diff"] < 0].sort_values("diff", ascending=True).head(10)
    return {
        "op": "M04_multidim_drilldown",
        "dimension": dim_col,
        "parent_base": round(float(merged["base"].sum()), 4),
        "parent_curr": round(float(merged["curr"].sum()), 4),
        "parent_diff": round(parent_diff, 4),
        "top_positive_drivers": [
            {dim_col: idx, "diff": round(float(r["diff"]), 4), "base": round(float(r["base"]), 4), "curr": round(float(r["curr"]), 4)}
            for idx, r in pos.iterrows()
        ],
        "top_negative_drivers": [
            {dim_col: idx, "diff": round(float(r["diff"]), 4), "base": round(float(r["base"]), 4), "curr": round(float(r["curr"]), 4)}
            for idx, r in neg.iterrows()
        ],
    }


def m05_anomaly_detection(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Robust anomaly detection with unscaled raw MAD and automatic IQR fallback when MAD == 0."""
    metric_col = params["metric_col"]
    id_col = params.get("id_col")
    cols = [metric_col] + ([id_col] if id_col else [])
    _require_cols(df, cols)

    vals = pd.to_numeric(df[metric_col], errors="coerce")
    valid_mask = vals.notna()
    s = vals[valid_mask]
    if len(s) < 4:
        return {"op": "M05_anomaly_detection", "method": "insufficient_samples", "anomaly_count": 0, "anomalies": []}

    median = float(s.median())
    raw_mad = float((s - median).abs().median())
    skew = float(s.skew()) if len(s) >= 8 else 0.0

    # Never divide by zero when >=50% samples share the same value (MAD == 0)
    if raw_mad == 0.0:
        q1 = float(s.quantile(0.25))
        q3 = float(s.quantile(0.75))
        iqr = q3 - q1
        if iqr > 0.0:
            method = "tukey_iqr_fallback"
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        else:
            method = "percentile_p1_p99_fallback"
            low, high = float(s.quantile(0.01)), float(s.quantile(0.99))
        outlier_idx = s[(s < low) | (s > high)].index
    elif abs(skew) <= 1.0 and len(s) >= 30:
        method = "standard_zscore"
        mean = float(s.mean())
        std = float(s.std(ddof=1))
        if std == 0.0:
            outlier_idx = pd.Index([])
            low, high = mean, mean
        else:
            z = (s - mean) / std
            outlier_idx = s[z.abs() > 3.0].index
            low, high = mean - 3.0 * std, mean + 3.0 * std
    else:
        method = "modified_zscore_unscaled_mad"
        # Iglewicz-Hoaglin: M_i = 0.6745 * (x_i - median) / raw_MAD
        mod_z = 0.6745 * (s - median) / raw_mad
        outlier_idx = s[mod_z.abs() > 3.5].index
        low = median - (3.5 * raw_mad / 0.6745)
        high = median + (3.5 * raw_mad / 0.6745)

    anomalies = []
    for idx in outlier_idx[:20]:
        rec = {"row_index": int(idx), "value": float(vals.loc[idx])}
        if id_col:
            rec[id_col] = str(df.loc[idx, id_col])
        anomalies.append(rec)

    return {
        "op": "M05_anomaly_detection",
        "metric": metric_col,
        "method": method,
        "raw_mad": round(raw_mad, 6),
        "bounds": {"low": round(low, 4), "high": round(high, 4)},
        "anomaly_count": int(len(outlier_idx)),
        "anomalies": anomalies,
    }


def m06_funnel_conversion(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Step-by-step funnel conversion and drop-off quantification."""
    stage_cols: List[str] = params["stage_cols"]
    _require_cols(df, stage_cols)
    counts = [int(pd.to_numeric(df[c], errors="coerce").fillna(0).sum()) for c in stage_cols]
    stages = []
    for i, c in enumerate(stage_cols):
        prev = counts[i - 1] if i > 0 else counts[0]
        cur = counts[i]
        step_conv = round(cur / prev * 100, 2) if prev else 0.0
        overall_conv = round(cur / counts[0] * 100, 2) if counts[0] else 0.0
        drop = (prev - cur) if i > 0 else 0
        stages.append({
            "stage": c,
            "count": cur,
            "step_conversion_pct": step_conv,
            "overall_conversion_pct": overall_conv,
            "drop_count": drop,
        })
    return {"op": "M06_funnel_conversion", "stages": stages}


def m08_eda_profile_corr(df: pd.DataFrame, params: Dict[str, Any]) -> Dict[str, Any]:
    """Controlled EDA summary: quantiles and top Pearson/Spearman correlations with non-causal disclaimer."""
    num_df = df.select_dtypes(include=[np.number])
    if num_df.shape[1] < 2:
        return {
            "op": "M08_eda_profile_corr",
            "disclaimer": "Correlation does not imply causation.",
            "top_correlations": [],
        }

    corr_method = params.get("method", "spearman")
    corr = num_df.corr(method=corr_method)
    pairs = []
    cols = list(corr.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            val = corr.iloc[i, j]
            if pd.notna(val):
                pairs.append({"col_a": cols[i], "col_b": cols[j], "corr": round(float(val), 4)})
    pairs.sort(key=lambda x: abs(x["corr"]), reverse=True)
    return {
        "op": "M08_eda_profile_corr",
        "method": corr_method,
        "disclaimer": "Statistical correlation only; do not infer causality without domain/experimental verification.",
        "top_correlations": pairs[:20],
    }
