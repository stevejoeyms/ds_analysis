"""Operator registry and controlled read-only custom slot dispatcher (never evals untrusted text)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

from ..common import EngineError
from .metrics_core import (
    m01_period_kpi_trend,
    m02_structure_pareto,
    m03_variance_pvm,
    m04_multidim_drilldown,
    m05_anomaly_detection,
    m06_funnel_conversion,
    m08_eda_profile_corr,
)
from .reconcile_core import m07_multi_table_reconcile

SingleDfOp = Callable[[pd.DataFrame, Dict[str, Any]], Dict[str, Any]]

SINGLE_OPS: Dict[str, SingleDfOp] = {
    "M01_period_kpi_trend": m01_period_kpi_trend,
    "M02_structure_pareto": m02_structure_pareto,
    "M03_variance_pvm": m03_variance_pvm,
    "M04_multidim_drilldown": m04_multidim_drilldown,
    "M05_anomaly_detection": m05_anomaly_detection,
    "M06_funnel_conversion": m06_funnel_conversion,
    "M08_eda_profile_corr": m08_eda_profile_corr,
}

# Pre-registered safe custom read-only operators (explicit allowlist; never dynamic exec/eval)
CUSTOM_OPS: Dict[str, SingleDfOp] = {}


def register_custom_op(name: str, fn: SingleDfOp) -> None:
    if not name.startswith("CUSTOM_"):
        raise EngineError("INVALID_CUSTOM_OP_NAME", f"Custom operator name must start with 'CUSTOM_': {name}")
    CUSTOM_OPS[name] = fn


def list_operators() -> List[str]:
    return sorted(list(SINGLE_OPS.keys()) + ["M07_multi_table_reconcile"] + list(CUSTOM_OPS.keys()))


def dispatch_operator(
    op_name: str,
    df: pd.DataFrame,
    params: Dict[str, Any],
    right_df: Optional[pd.DataFrame] = None,
    run_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    if op_name == "M07_multi_table_reconcile":
        if right_df is None:
            raise EngineError("MISSING_RIGHT_DATASET", "M07_multi_table_reconcile requires right_df.")
        return m07_multi_table_reconcile(df, right_df, params, run_dir=run_dir)
    if op_name in SINGLE_OPS:
        return SINGLE_OPS[op_name](df, params)
    if op_name in CUSTOM_OPS:
        return CUSTOM_OPS[op_name](df, params)
    raise EngineError(
        "UNKNOWN_OPERATOR",
        f"Operator '{op_name}' is not registered.",
        hint=f"Allowed operators: {list_operators()}",
    )
