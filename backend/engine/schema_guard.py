"""Schema drift and structural contract validator."""

from typing import Any, Dict, List
import pandas as pd

from .baseline_builder import build_schema_signature

_NUMERIC_TYPES = {"int", "float"}


def _dtypes_compatible(expected: str, actual: str) -> bool:
    if expected == actual:
        return True
    # Allow int <-> float widening/narrowing only when explicitly strictness is relaxed?
    # Keep strict for observability except exact match.
    if expected in _NUMERIC_TYPES and actual in _NUMERIC_TYPES:
        return False
    return False


def check_schema_diff(df: pd.DataFrame, expected_schema: Dict[str, str]) -> Dict[str, Any]:
    """
    Compare incoming DataFrame schema against the active baseline schema_json.

    Returns a dictionary containing:
      - missing_columns: List[str]
      - added_columns: List[str]
      - dtype_mismatches: List[{column, expected, actual}]
      - has_break: bool
    """
    actual_schema = build_schema_signature(df)

    expected_cols = set(expected_schema.keys())
    actual_cols = set(actual_schema.keys())

    missing_columns: List[str] = sorted(expected_cols - actual_cols)
    added_columns: List[str] = sorted(actual_cols - expected_cols)
    dtype_mismatches: List[Dict[str, str]] = []

    for col in sorted(expected_cols & actual_cols):
        exp_t = expected_schema[col]
        act_t = actual_schema[col]
        if not _dtypes_compatible(exp_t, act_t):
            dtype_mismatches.append({"column": col, "expected": exp_t, "actual": act_t})

    has_break = bool(missing_columns or dtype_mismatches)

    return {
        "missing_columns": missing_columns,
        "added_columns": added_columns,
        "dtype_mismatches": dtype_mismatches,
        "has_break": has_break,
    }
