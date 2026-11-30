"""Structured spreadsheet analysis (Phase 4, spec §7).

Operations arrive as STRUCTURED JSON — never free text, never LLM code.
Execution is pandas on an in-memory frame read from the uploaded bytes:
no file/network functions, no macros, per-request isolation, row limits.
Blank (NaN/None) is kept distinct from zero in outputs and in `describe`.
"""
from __future__ import annotations

import io
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.errors import AppError


class AnalysisError(AppError):
    status_code = 400
    code = "analysis_error"


class FilterSpec(BaseModel):
    column: str
    op: str  # eq|ne|gt|gte|lt|lte|contains|in|isnull|notnull
    value: Any = None


class AggregationSpec(BaseModel):
    column: str
    fn: str  # sum|mean|count|min|max|nunique
    alias: str | None = None


class SpreadsheetOperation(BaseModel):
    sheet: str | None = None
    operation: str  # filter|group_aggregate|pivot|describe|sort_limit
    columns: list[str] | None = None
    filters: list[FilterSpec] = Field(default_factory=list)
    group_by: list[str] | None = None
    aggregations: list[AggregationSpec] | None = None
    pivot_column: str | None = None
    sort_by: str | None = None
    ascending: bool = False
    limit: int = 100


AGG_FNS = {"sum", "mean", "count", "min", "max", "nunique"}


def load_frame(data: bytes, filename: str, sheet: str | None) -> pd.DataFrame:
    settings = get_settings()
    lower = filename.lower()
    try:
        if lower.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(data), nrows=settings.spreadsheet_max_rows + 1)
        elif lower.endswith(".xlsx"):
            df = pd.read_excel(
                io.BytesIO(data), sheet_name=sheet or 0, engine="openpyxl",
                nrows=settings.spreadsheet_max_rows + 1,
            )
        else:
            raise AnalysisError("Only .csv and .xlsx are supported for analysis")
    except AnalysisError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AnalysisError(f"Could not read spreadsheet: {type(exc).__name__}") from exc
    if len(df) > settings.spreadsheet_max_rows:
        raise AnalysisError(f"Row limit exceeded ({settings.spreadsheet_max_rows})")
    return df


def _require_columns(df: pd.DataFrame, cols: list[str]) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise AnalysisError(f"Unknown column(s): {missing}")


def _apply_filters(df: pd.DataFrame, filters: list[FilterSpec]) -> pd.DataFrame:
    for f in filters:
        _require_columns(df, [f.column])
        col = df[f.column]
        if f.op == "eq":
            df = df[col == f.value]
        elif f.op == "ne":
            df = df[col != f.value]
        elif f.op == "gt":
            df = df[col > f.value]
        elif f.op == "gte":
            df = df[col >= f.value]
        elif f.op == "lt":
            df = df[col < f.value]
        elif f.op == "lte":
            df = df[col <= f.value]
        elif f.op == "contains":
            df = df[col.astype(str).str.contains(str(f.value), na=False)]
        elif f.op == "in":
            if not isinstance(f.value, list):
                raise AnalysisError("'in' filter requires a list value")
            df = df[col.isin(f.value)]
        elif f.op == "isnull":
            df = df[col.isna()]
        elif f.op == "notnull":
            df = df[col.notna()]
        else:
            raise AnalysisError(f"Unknown filter op: {f.op}")
    return df


def _records(df: pd.DataFrame) -> list[dict]:
    out = []
    for row in df.itertuples(index=False, name=None):
        rec = {}
        for col, val in zip(df.columns, row):
            if val is None or (isinstance(val, float) and pd.isna(val)) or val is pd.NaT:
                rec[str(col)] = None
            elif hasattr(val, "item"):
                rec[str(col)] = val.item()
            else:
                rec[str(col)] = val if isinstance(val, (str, int, float, bool)) else str(val)
        out.append(rec)
    return out


def run_operation(data: bytes, filename: str, op: SpreadsheetOperation) -> dict:
    limit = max(1, min(op.limit, 500))
    df = load_frame(data, filename, op.sheet)
    source_rows = len(df)
    df = _apply_filters(df, op.filters)

    if op.operation == "describe":
        cols = {}
        for col in df.columns:
            s = df[col]
            entry: dict[str, Any] = {"count": int(s.count()), "null_count": int(s.isna().sum()),
                                     "unique": int(s.nunique())}
            if pd.api.types.is_numeric_dtype(s) and s.count() > 0:
                entry.update({
                    "mean": float(s.mean()), "min": float(s.min()), "max": float(s.max()),
                    "sum": float(s.sum()), "zeros": int((s == 0).sum()),
                })
            cols[str(col)] = entry
        return {"operation": "describe", "source_rows": source_rows,
                "filtered_rows": len(df), "describe": cols}

    if op.operation == "filter":
        if op.columns:
            _require_columns(df, op.columns)
            df = df[op.columns]
        result = df.head(limit)
        return {"operation": "filter", "source_rows": source_rows,
                "filtered_rows": len(df), "rows": _records(result)}

    if op.operation == "group_aggregate":
        if not op.group_by or not op.aggregations:
            raise AnalysisError("group_aggregate requires group_by and aggregations")
        _require_columns(df, op.group_by)
        agg: dict[str, tuple[str, str]] = {}
        for a in op.aggregations:
            _require_columns(df, [a.column])
            if a.fn not in AGG_FNS:
                raise AnalysisError(f"Unknown aggregation fn: {a.fn}")
            agg[a.alias or f"{a.column}_{a.fn}"] = (a.column, a.fn)
        result = df.groupby(op.group_by, dropna=False).agg(**agg).reset_index()
        if op.sort_by:
            _require_columns(result, [op.sort_by])
            result = result.sort_values(op.sort_by, ascending=op.ascending)
        return {"operation": "group_aggregate", "source_rows": source_rows,
                "filtered_rows": len(df), "rows": _records(result.head(limit))}

    if op.operation == "pivot":
        if not op.group_by or not op.pivot_column or not op.aggregations:
            raise AnalysisError("pivot requires group_by (index), pivot_column and aggregations")
        _require_columns(df, op.group_by + [op.pivot_column])
        a = op.aggregations[0]
        _require_columns(df, [a.column])
        if a.fn not in AGG_FNS:
            raise AnalysisError(f"Unknown aggregation fn: {a.fn}")
        table = pd.pivot_table(df, index=op.group_by, columns=op.pivot_column,
                               values=a.column, aggfunc=a.fn, fill_value=0)
        result = table.reset_index()
        result.columns = [str(c) for c in result.columns]
        return {"operation": "pivot", "source_rows": source_rows,
                "filtered_rows": len(df), "rows": _records(result.head(limit))}

    if op.operation == "sort_limit":
        if op.sort_by:
            _require_columns(df, [op.sort_by])
            df = df.sort_values(op.sort_by, ascending=op.ascending)
        if op.columns:
            _require_columns(df, op.columns)
            df = df[op.columns]
        return {"operation": "sort_limit", "source_rows": source_rows,
                "filtered_rows": len(df), "rows": _records(df.head(limit))}

    raise AnalysisError(f"Unknown operation: {op.operation}")
