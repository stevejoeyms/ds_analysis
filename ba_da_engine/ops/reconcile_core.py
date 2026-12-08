"""Audit-grade multi-table reconciliation operator (M07) using integer cents and key isolation."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from ..common import EngineError, atomic_write_json


def _to_cents(val: Any) -> int:
    if pd.isna(val) or str(val).strip() == "":
        return 0
    s = str(val).strip().replace(",", "").replace("¥", "").replace("$", "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        dec = Decimal(s)
    except InvalidOperation as exc:
        raise EngineError("INVALID_MONETARY_VALUE", f"Cannot parse monetary amount as Decimal: '{val}'") from exc
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def m07_multi_table_reconcile(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    params: Dict[str, Any],
    run_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Reconcile two tables with exact integer cents, null-key isolation, and duplicate-key quarantine."""
    left_key = params["left_key"]
    right_key = params["right_key"]
    left_amt_col = params["left_amount_col"]
    right_amt_col = params["right_amount_col"]
    tol_cents = int(round(float(params.get("tolerance_amount", 0.0)) * 100))

    for col, df_ref, side in ((left_key, left_df, "left"), (left_amt_col, left_df, "left"), (right_key, right_df, "right"), (right_amt_col, right_df, "right")):
        if col not in df_ref.columns:
            raise EngineError("COLUMN_NOT_FOUND", f"Missing {side} column '{col}' for reconciliation.")

    def _prep(df_in: pd.DataFrame, kcol: str, acol: str) -> pd.DataFrame:
        w = df_in[[kcol, acol]].copy()
        w["_key"] = w[kcol].where(w[kcol].notna(), "").astype(str).str.strip()
        w["_cents"] = w[acol].apply(_to_cents)
        return w

    lw = _prep(left_df, left_key, left_amt_col)
    rw = _prep(right_df, right_key, right_amt_col)

    left_total_cents = int(lw["_cents"].sum())
    right_total_cents = int(rw["_cents"].sum())

    # Isolate missing/blank keys so pandas merge never creates NaN == NaN Cartesian explosion
    l_missing = lw[lw["_key"] == ""]
    r_missing = rw[rw["_key"] == ""]
    l_valid = lw[lw["_key"] != ""]
    r_valid = rw[rw["_key"] != ""]

    # Quarantine duplicate keys (count > 1) instead of silently multiplying rows on join
    l_counts = l_valid["_key"].value_counts()
    r_counts = r_valid["_key"].value_counts()
    dup_keys = sorted(set(l_counts[l_counts > 1].index).union(set(r_counts[r_counts > 1].index)))

    l_dup = l_valid[l_valid["_key"].isin(dup_keys)]
    r_dup = r_valid[r_valid["_key"].isin(dup_keys)]
    l_uniq = l_valid[~l_valid["_key"].isin(dup_keys)]
    r_uniq = r_valid[~r_valid["_key"].isin(dup_keys)]

    merged = pd.merge(l_uniq, r_uniq, on="_key", how="outer", suffixes=("_l", "_r"))
    matched_exact = merged[(merged["_cents_l"].notna()) & (merged["_cents_r"].notna()) & (merged["_cents_l"] == merged["_cents_r"])]
    matched_tol = merged[
        (merged["_cents_l"].notna())
        & (merged["_cents_r"].notna())
        & (merged["_cents_l"] != merged["_cents_r"])
        & ((merged["_cents_l"] - merged["_cents_r"]).abs() <= tol_cents)
    ] if tol_cents > 0 else merged.iloc[0:0]
    amt_diff = merged[
        (merged["_cents_l"].notna())
        & (merged["_cents_r"].notna())
        & ((merged["_cents_l"] - merged["_cents_r"]).abs() > tol_cents)
    ]
    left_only = merged[merged["_cents_r"].isna()]
    right_only = merged[merged["_cents_l"].isna()]

    # Control balance assertion: Left Total == Exact + Tol + AmtDiff_L + LeftOnly + Dup_L + Missing_L
    l_accounted = (
        int(matched_exact["_cents_l"].sum())
        + int(matched_tol["_cents_l"].sum())
        + int(amt_diff["_cents_l"].sum())
        + int(left_only["_cents_l"].sum())
        + int(l_dup["_cents"].sum())
        + int(l_missing["_cents"].sum())
    )
    r_accounted = (
        int(matched_exact["_cents_r"].sum())
        + int(matched_tol["_cents_r"].sum())
        + int(amt_diff["_cents_r"].sum())
        + int(right_only["_cents_r"].sum())
        + int(r_dup["_cents"].sum())
        + int(r_missing["_cents"].sum())
    )

    if l_accounted != left_total_cents or r_accounted != right_total_cents:
        raise EngineError(
            "RECONCILE_BALANCE_FAILED",
            f"Control balance failed: left={l_accounted}/{left_total_cents}, right={r_accounted}/{right_total_cents}",
        )

    quarantine_queue = {
        "ambiguous_duplicate_keys": dup_keys[:50],
        "duplicate_key_total_count": len(dup_keys),
        "left_missing_key_rows": int(len(l_missing)),
        "right_missing_key_rows": int(len(r_missing)),
    }
    if run_dir is not None:
        atomic_write_json(run_dir / "reconcile_quarantine.json", quarantine_queue)

    return {
        "op": "M07_multi_table_reconcile",
        "left_total_amount": round(left_total_cents / 100.0, 2),
        "right_total_amount": round(right_total_cents / 100.0, 2),
        "control_balance_passed": True,
        "counts": {
            "matched_exact": int(len(matched_exact)),
            "matched_within_tolerance": int(len(matched_tol)),
            "amount_mismatch": int(len(amt_diff)),
            "left_only": int(len(left_only)),
            "right_only": int(len(right_only)),
            "ambiguous_duplicate_keys": len(dup_keys),
            "left_missing_keys": int(len(l_missing)),
            "right_missing_keys": int(len(r_missing)),
        },
        "amounts": {
            "matched_exact": round(int(matched_exact["_cents_l"].sum()) / 100.0, 2),
            "left_only": round(int(left_only["_cents_l"].sum()) / 100.0, 2),
            "right_only": round(int(right_only["_cents_r"].sum()) / 100.0, 2),
            "duplicate_left": round(int(l_dup["_cents"].sum()) / 100.0, 2),
            "duplicate_right": round(int(r_dup["_cents"].sum()) / 100.0, 2),
        },
        "sample_discrepancies": [
            {"key": str(r["_key"]), "left": float(r["_cents_l"]) / 100.0, "right": float(r["_cents_r"]) / 100.0}
            for _, r in amt_diff.head(20).iterrows()
        ],
    }
