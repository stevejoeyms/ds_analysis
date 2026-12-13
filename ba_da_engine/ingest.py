"""Deterministic read-only data ingestion and profiling for CSV, Excel, JSON, and ds_playwright batches."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import openpyxl
import pandas as pd

from .common import (
    UNTRUSTED_NOTICE,
    EngineError,
    atomic_write_json,
    atomic_write_text,
    ensure_within_root,
    now_iso,
    read_json,
    record_lineage,
    sha256_file,
    truncate_rows,
)

ID_COL_RE = re.compile(r"(id|code|no|num|account|sku|order|phone|zip|单号|编号|账号|编码|邮编)", re.I)
LEADING_ZERO_RE = re.compile(r"^0\d+$")
LONG_INT_RE = re.compile(r"^\d{15,}$")
TOTAL_ROW_RE = re.compile(r"^(合计|总计|小计|total|subtotal|grand\s*total)\b", re.I)

ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16")


def _detect_encoding_and_delimiter(path: Path) -> Tuple[str, str]:
    raw = path.read_bytes()[:65536]
    chosen_enc: Optional[str] = None
    for enc in ENCODINGS:
        try:
            text = raw.decode(enc)
            if "\ufffd" in text:
                continue
            chosen_enc = enc
            break
        except UnicodeDecodeError:
            continue

    if chosen_enc is None:
        try:
            import chardet  # type: ignore

            guess = chardet.detect(raw)
            enc_name = guess.get("encoding")
            if enc_name:
                text = raw.decode(enc_name)
                if "\ufffd" not in text:
                    chosen_enc = enc_name
        except Exception:
            pass

    if chosen_enc is None:
        try:
            from charset_normalizer import from_bytes  # type: ignore

            best = from_bytes(raw).best()
            if best and best.encoding:
                text = raw.decode(best.encoding)
                if "\ufffd" not in text:
                    chosen_enc = best.encoding
        except Exception:
            pass

    if chosen_enc is None:
        raise EngineError(
            "ENCODING_UNSUPPORTED",
            f"Unable to cleanly decode file without replacement characters: {path.name}",
            hint="Supported encodings: UTF-8, UTF-8-SIG, GB18030, GBK, UTF-16.",
        )

    sample_text = raw.decode(chosen_enc)
    if path.suffix.lower() == ".tsv":
        return chosen_enc, "\t"
    try:
        dialect = csv.Sniffer().sniff(sample_text[:8192], delimiters=",;\t|")
        return chosen_enc, dialect.delimiter
    except csv.Error:
        return chosen_enc, ","


def _should_lock_as_string(col_name: str, series: pd.Series) -> bool:
    vals = [str(v).strip() for v in series.dropna().head(200).tolist() if str(v).strip() != ""]
    if not vals:
        return False
    if any(LEADING_ZERO_RE.match(v) or LONG_INT_RE.match(v) for v in vals):
        return True
    if ID_COL_RE.search(str(col_name)) and all(re.match(r"^[A-Za-z0-9_-]+$", v) for v in vals):
        return True
    return False


def _cast_dataframe_safely(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Keep leading-zero IDs and 15+ digit integers as strings; parse clean numerics."""
    locked_cols: Dict[str, str] = {}
    out = df.copy()
    out.columns = [str(c).strip() if str(c).strip() else f"col_{i}" for i, c in enumerate(out.columns)]

    for col in out.columns:
        s = out[col].astype("string")
        if _should_lock_as_string(col, s):
            out[col] = s.str.strip()
            locked_cols[col] = "string_locked"
            continue

        cleaned = s.str.replace(",", "", regex=False).str.replace("¥", "", regex=False).str.replace("$", "", regex=False).str.strip()
        # Handle accounting negative parentheses e.g. (1200.50) -> -1200.50
        cleaned = cleaned.str.replace(r"^\(([\d.]+)\)$", r"-\1", regex=True)
        num = pd.to_numeric(cleaned, errors="coerce")
        non_null = s.dropna()
        if len(non_null) > 0 and num.notna().sum() == len(non_null):
            out[col] = num
            locked_cols[col] = "float64" if (num % 1 != 0).any() else "int64"
        else:
            out[col] = s
            locked_cols[col] = "string"
    return out, locked_cols


def _read_csv_safe(path: Path) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    enc, delim = _detect_encoding_and_delimiter(path)
    df_raw = pd.read_csv(path, encoding=enc, delimiter=delim, dtype=str, keep_default_na=True)
    df, col_types = _cast_dataframe_safely(df_raw)
    return df, {"encoding": enc, "delimiter": delim, "column_types": col_types, "sheet_name": None}


def _read_excel_safe(path: Path, sheet_name: Optional[str] = None) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    wb_formulas = openpyxl.load_workbook(path, data_only=False, read_only=False)
    wb_values = openpyxl.load_workbook(path, data_only=True, read_only=False)

    available_sheets = wb_formulas.sheetnames
    target_sheet = sheet_name or available_sheets[0]
    if target_sheet not in available_sheets:
        raise EngineError(
            "EXCEL_SHEET_NOT_FOUND",
            f"Sheet '{target_sheet}' not found in {path.name}",
            hint=f"Available sheets: {available_sheets}",
        )

    ws_f = wb_formulas[target_sheet]
    ws_v = wb_values[target_sheet]

    # Check for uncached formula cells (openpyxl data_only=True returns None for formulas never saved by Excel)
    uncached_cells: List[str] = []
    for row in ws_f.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                val_cell = ws_v[cell.coordinate].value
                if val_cell is None:
                    uncached_cells.append(cell.coordinate)

    if uncached_cells:
        raise EngineError(
            "EXCEL_UNCACHED_FORMULA",
            f"Detected {len(uncached_cells)} uncached formula cell(s) in {path.name} [{target_sheet}] (e.g. {uncached_cells[:5]}).",
            hint="Open and save the workbook in Excel/LibreOffice (or run recalculation) before ingestion; never treat None as 0.",
            details={"uncached_cells": uncached_cells[:20], "sheet": target_sheet},
        )

    # Expand merged cells top-left value across merged range in memory
    merged_ranges = list(ws_v.merged_cells.ranges)
    grid: List[List[Any]] = []
    for r_idx in range(1, ws_v.max_row + 1):
        row_vals = [ws_v.cell(r_idx, c_idx).value for c_idx in range(1, ws_v.max_column + 1)]
        grid.append(row_vals)

    for mrange in merged_ranges:
        top_val = ws_v.cell(mrange.min_row, mrange.min_col).value
        for r in range(mrange.min_row, mrange.max_row + 1):
            for c in range(mrange.min_col, mrange.max_col + 1):
                if grid[r - 1][c - 1] is None:
                    grid[r - 1][c - 1] = top_val

    # Find header row: first row with >=2 non-empty cells and highest non-empty density in top 10 rows
    non_empty_counts = [sum(1 for x in row if x is not None and str(x).strip() != "") for row in grid[:10]]
    if not non_empty_counts or max(non_empty_counts) == 0:
        raise EngineError("EMPTY_SHEET", f"Sheet '{target_sheet}' in {path.name} is empty.")
    header_idx = non_empty_counts.index(max(non_empty_counts))

    headers = [str(x).strip() if x is not None and str(x).strip() != "" else f"col_{i}" for i, x in enumerate(grid[header_idx])]
    data_rows = grid[header_idx + 1 :]

    # Drop trailing empty rows and detect/strip summary ("合计"/"Total") rows
    cleaned_rows: List[List[Any]] = []
    stripped_totals: List[Dict[str, Any]] = []
    for row in data_rows:
        if all(x is None or str(x).strip() == "" for x in row):
            continue
        first_non_empty = next((str(x).strip() for x in row if x is not None and str(x).strip() != ""), "")
        if TOTAL_ROW_RE.match(first_non_empty):
            stripped_totals.append(dict(zip(headers, [None if x is None else str(x) for x in row])))
            continue
        cleaned_rows.append(row)

    df_raw = pd.DataFrame(cleaned_rows, columns=headers)
    # Format values as strings first so leading-zero detection works uniformly
    df_str = df_raw.map(lambda v: None if v is None else str(v))
    df, col_types = _cast_dataframe_safely(df_str)

    return df, {
        "encoding": "xlsx-binary",
        "sheet_name": target_sheet,
        "available_sheets": available_sheets,
        "header_row_1based": header_idx + 1,
        "merged_ranges_expanded": len(merged_ranges),
        "stripped_total_rows": stripped_totals,
        "column_types": col_types,
    }


def _read_json_safe(path: Path) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    raw_text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        records = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
    else:
        obj = json.loads(raw_text)
        if isinstance(obj, list):
            records = obj
        elif isinstance(obj, dict):
            list_candidates = [v for v in obj.values() if isinstance(v, list)]
            if not list_candidates:
                records = [obj]
            else:
                records = max(list_candidates, key=len)
        else:
            raise EngineError("JSON_UNSUPPORTED", f"Unsupported JSON root type in {path.name}")

    df_norm = pd.json_normalize(records)
    df_str = df_norm.map(lambda v: None if pd.isna(v) else str(v))
    df, col_types = _cast_dataframe_safely(df_str)
    return df, {"encoding": "utf-8", "column_types": col_types, "sheet_name": None}


def _persist_canonical(df: pd.DataFrame, out_dir: Path, dataset_id: str) -> Dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    # Prefer Parquet if pyarrow is installed; otherwise preserve exact string/numeric schema via CSV + meta
    try:
        import pyarrow  # type: ignore  # noqa: F401

        pq_path = out_dir / f"{dataset_id}.parquet"
        df.to_parquet(pq_path, index=False)
        return {"format": "parquet", "path": str(pq_path), "sha256": sha256_file(pq_path)}
    except ImportError:
        csv_path = out_dir / f"{dataset_id}.csv"
        atomic_write_text(csv_path, df.to_csv(index=False))
        return {"format": "csv_fallback", "path": str(csv_path), "sha256": sha256_file(csv_path)}


def load_canonical_dataset(run_dir: Path, dataset_id: str) -> pd.DataFrame:
    """Load canonical dataset from run directory while respecting locked string columns."""
    profile = read_json(run_dir / "profile.json")
    ds_info = profile.get("datasets", {}).get(dataset_id)
    if not ds_info:
        raise EngineError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found in profile.json")

    storage = ds_info["canonical_storage"]
    path = Path(storage["path"])
    col_types = ds_info.get("column_types", {})
    dtype_map = {col: "string" for col, t in col_types.items() if t in ("string", "string_locked")}

    if storage["format"] == "parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path, dtype=dtype_map, keep_default_na=True)


def _build_dataset_profile(
    df: pd.DataFrame,
    dataset_id: str,
    source_path: Path,
    source_sha: str,
    ingest_meta: Dict[str, Any],
    storage_meta: Dict[str, str],
) -> Dict[str, Any]:
    columns_summary: List[Dict[str, Any]] = []
    for col in df.columns:
        s = df[col]
        null_count = int(s.isna().sum())
        total = len(df)
        null_rate = round(null_count / total, 4) if total > 0 else 0.0
        non_null = s.dropna()
        unique_count = int(non_null.nunique())
        col_info: Dict[str, Any] = {
            "name": col,
            "inferred_type": ingest_meta["column_types"].get(col, str(s.dtype)),
            "null_count": null_count,
            "null_rate": null_rate,
            "unique_count": unique_count,
            "is_unique_key_candidate": total > 0 and null_count == 0 and unique_count == total,
        }
        if pd.api.types.is_numeric_dtype(s) and len(non_null) > 0:
            col_info["min"] = float(non_null.min())
            col_info["max"] = float(non_null.max())
            col_info["sum"] = float(non_null.sum())
        columns_summary.append(col_info)

    from .controls import sanitized
    sample_records = json.loads(df.head(20).to_json(orient="records", force_ascii=False))
    return {
        "dataset_id": dataset_id,
        "source_file": sanitized(str(source_path)),
        "source_sha256": source_sha,
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": columns_summary,
        "column_types": ingest_meta["column_types"],
        "ingest_meta": {k: v for k, v in ingest_meta.items() if k != "column_types"},
        "canonical_storage": storage_meta,
        "sample": truncate_rows(sanitized(sample_records), max_rows=20),
    }


def ingest_file(
    run_dir: Path,
    source_path: Path,
    landing_root: Path,
    dataset_id: Optional[str] = None,
    sheet_name: Optional[str] = None,
    privacy=None,
) -> Dict[str, Any]:
    """Ingest a single file inside landing_root into run_dir and update profile.json.

    A relative source is taken relative to landing_root, which is what a caller
    reading ``--source sales.csv`` next to ``--landing-root D:/landing`` expects.
    """
    candidate = source_path if source_path.is_absolute() else landing_root / source_path
    resolved = ensure_within_root(candidate, landing_root)
    if not resolved.exists() or not resolved.is_file():
        raise EngineError("SOURCE_FILE_MISSING", f"Source file does not exist: {resolved}")

    from .controls import sanitized
    ds_id = dataset_id or re.sub(r"[^a-zA-Z0-9_-]+", "_", resolved.stem).strip("_") or "dataset"
    if sanitized(ds_id)!=ds_id or not re.fullmatch(r"[A-Za-z0-9_-]+",ds_id):
        raise EngineError("INVALID_DATASET","Invalid dataset identifier")
    ext = resolved.suffix.lower()

    if ext in (".csv", ".tsv", ".txt"):
        df, meta = _read_csv_safe(resolved)
    elif ext in (".xlsx", ".xlsm"):
        df, meta = _read_excel_safe(resolved, sheet_name=sheet_name)
    elif ext == ".xls":
        try:
            import xlrd  # type: ignore  # noqa: F401
        except ImportError as exc:
            raise EngineError("XLS_REQUIRES_XLRD", f"Reading legacy .xls requires xlrd: {resolved.name}") from exc
        df_raw = pd.read_excel(resolved, sheet_name=sheet_name or 0, engine="xlrd", dtype=str)
        df, col_types = _cast_dataframe_safely(df_raw.map(lambda v: None if pd.isna(v) else str(v)))
        meta = {"encoding": "xls-binary", "sheet_name": sheet_name or 0, "column_types": col_types}
    elif ext in (".json", ".jsonl"):
        df, meta = _read_json_safe(resolved)
    else:
        raise EngineError("UNSUPPORTED_FILE_TYPE", f"Unsupported file extension: {ext}")

    if len(df) == 0:
        raise EngineError("EMPTY_DATASET", f"Ingested dataset '{ds_id}' has 0 data rows.")

    from .controls import minimize
    if any(sanitized(str(c))!=str(c) for c in df.columns):
        raise EngineError("PRIVATE_HEADER","请先移除列名中的个人值")
    df=minimize(df,meta,privacy or {})
    source_sha = sha256_file(resolved)
    storage_meta = _persist_canonical(df, run_dir / "datasets", ds_id)
    ds_profile = _build_dataset_profile(df, ds_id, resolved, source_sha, meta, storage_meta)

    profile_path = run_dir / "profile.json"
    profile = read_json(profile_path) if profile_path.exists() else {"_security_notice": UNTRUSTED_NOTICE, "datasets": {}}
    profile["datasets"][ds_id] = ds_profile
    atomic_write_json(profile_path, profile)

    record_lineage(
        run_dir,
        "ingest",
        {
            "dataset_id": ds_id,
            "source_file": sanitized(str(resolved)),
            "source_sha256": source_sha,
            "row_count": len(df),
            "canonical_sha256": storage_meta["sha256"],
        },
    )
    return ds_profile


def register_web_batch(run_dir: Path, batch_dir: Path, landing_root: Path) -> Dict[str, Any]:
    """Register and ingest a ds_playwright landing batch using its source_meta.json."""
    resolved_batch = ensure_within_root(batch_dir, landing_root)
    meta_path = resolved_batch / "source_meta.json"
    if not meta_path.exists():
        raise EngineError("SOURCE_META_MISSING", f"ds_playwright source_meta.json missing in {resolved_batch}")

    meta = read_json(meta_path)
    files = meta.get("files", [])
    if not files:
        raise EngineError("SOURCE_META_EMPTY", "source_meta.json contains no files.")

    from .controls import sanitized
    ingested: List[Dict[str, Any]] = []
    for idx, fitem in enumerate(files):
        rel_path = fitem.get("relative_path", "")
        candidate = ensure_within_root(resolved_batch / rel_path, landing_root)
        ds_id = fitem.get("dataset_id") or f"web_{meta.get('batch_id', 'batch')}_{idx + 1}"
        if any(i["dataset_id"]==ds_id for i in ingested):
            raise EngineError("DUPLICATE_DATASET","批次内数据集重名")
        prof = ingest_file(run_dir, candidate, landing_root, dataset_id=ds_id, sheet_name=fitem.get("sheet_name"),privacy=fitem.get("privacy"))

        expected = fitem.get("rows")
        if expected is not None and int(expected) != prof["row_count"]:
            prof["coverage_mismatch"] = {"expected_rows": int(expected), "actual_rows": prof["row_count"]}
        profile=read_json(run_dir/"profile.json")
        profile["datasets"][ds_id]=prof
        atomic_write_json(run_dir/"profile.json",profile)
        ingested.append({"dataset_id": ds_id, "row_count": prof["row_count"], "source_sha256": prof["source_sha256"]})

    profile=read_json(run_dir/"profile.json")
    total=sum(item["row_count"] for item in ingested)
    for item in ingested:
        ds=profile["datasets"][item["dataset_id"]]
        if meta.get("expected_rows") is not None and int(meta["expected_rows"])!=total:
            ds["coverage_mismatch"]={"expected_rows":int(meta["expected_rows"]),"actual_rows":total}
        if meta.get("coverage")=="sample" and str(meta.get("sample_reason") or "").strip():
            ds["sample_reason"]=sanitized(meta["sample_reason"])
    atomic_write_json(run_dir/"profile.json",profile)
    manifest_path = run_dir / "data_manifest.json"
    manifest = {
        "batch_id": meta.get("batch_id"),
        "source_system": meta.get("source_system"),
        "captured_at": meta.get("captured_at"),
        "filters": meta.get("filters", {}),
        "registered_at": now_iso(),
        "ingested": ingested,
    }
    manifest=sanitized(manifest)
    atomic_write_json(manifest_path, manifest)
    record_lineage(run_dir, "register_web_batch", manifest)
    return manifest
