"""Baseline statistical profile and schema signature builder."""

from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

ID_LIKE_HINTS = ("_id", "uuid", "guid")


def _infer_coarse_dtype(series: pd.Series) -> str:
    """Normalize pandas dtype into a stable string for schema comparison."""
    if pd.api.types.is_bool_dtype(series):
        return "bool"
    if pd.api.types.is_integer_dtype(series):
        return "int"
    if pd.api.types.is_float_dtype(series):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    return "string"


def _is_id_column(col_name: str, series: pd.Series) -> bool:
    lower = col_name.lower()
    if lower == "id" or any(lower.endswith(h) for h in ID_LIKE_HINTS):
        if pd.api.types.is_integer_dtype(series) or pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
            return True
    return False


def build_schema_signature(df: pd.DataFrame) -> Dict[str, str]:
    """Return a mapping of column name -> normalized dtype string."""
    return {col: _infer_coarse_dtype(df[col]) for col in df.columns}


def build_baseline_profile(
    df: pd.DataFrame,
    daily_row_counts: Optional[List[int]] = None,
    n_bins: int = 10,
    max_sample_size: int = 2000,
) -> Dict[str, Any]:
    """
    Build a statistical baseline profile from a clean reference DataFrame.

    - Numeric features: 10 quantile bin edges with -inf and +inf outer bounds,
      normalized bin proportions, null rate, and a representative sample for KS tests.
    - Categorical features: normalized frequency map and null rate.
    - Volume stats: expected row count mean and std.
    """
    if daily_row_counts and len(daily_row_counts) > 0:
        row_mean = float(np.mean(daily_row_counts))
        row_std = float(np.std(daily_row_counts, ddof=0))
    else:
        row_mean = float(len(df))
        row_std = float(max(len(df) * 0.1, 1.0))

    features: Dict[str, Dict[str, Any]] = {}
    quantiles = np.linspace(0, 100, n_bins + 1)

    for col in df.columns:
        series = df[col]
        if _is_id_column(col, series):
            continue

        null_rate = float(series.isna().mean()) if len(series) > 0 else 0.0

        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            non_null = series.dropna().astype(float).to_numpy()
            if len(non_null) == 0:
                continue

            raw_edges = np.percentile(non_null, quantiles)
            # Deduplicate interior edges to avoid zero-width bins
            interior = np.unique(raw_edges[1:-1])
            bin_edges = [-float("inf")] + [float(x) for x in interior] + [float("inf")]

            counts, _ = np.histogram(non_null, bins=np.array(bin_edges, dtype=float))
            total = counts.sum()
            proportions = (counts / total).tolist() if total > 0 else [0.0] * len(counts)

            labels = _format_bin_labels(bin_edges)

            # Downsample for compact storage while preserving distribution for KS test
            if len(non_null) > max_sample_size:
                rng = np.random.default_rng(42)
                sample = rng.choice(non_null, size=max_sample_size, replace=False).tolist()
            else:
                sample = non_null.tolist()

            features[col] = {
                "feature_type": "numeric",
                "null_rate": round(null_rate, 6),
                "bin_edges": [None if np.isinf(e) else round(float(e), 6) for e in bin_edges],
                "bin_labels": labels,
                "proportions": [round(float(p), 6) for p in proportions],
                "mean": round(float(np.mean(non_null)), 6),
                "std": round(float(np.std(non_null, ddof=0)), 6),
                "sample": [round(float(x), 4) for x in sample],
            }
        else:
            non_null = series.dropna().astype(str)
            if len(non_null) == 0:
                freq_map = {}
            else:
                vc = non_null.value_counts(normalize=True)
                freq_map = {str(k): round(float(v), 6) for k, v in vc.items()}

            features[col] = {
                "feature_type": "categorical",
                "null_rate": round(null_rate, 6),
                "frequencies": freq_map,
            }

    return {
        "row_count_mean": round(row_mean, 2),
        "row_count_std": round(row_std, 2),
        "total_reference_rows": int(len(df)),
        "features": features,
    }


def _format_bin_labels(edges: List[float]) -> List[str]:
    """Create readable labels for histogram bins."""
    labels = []
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        if np.isneginf(lo) and np.isposinf(hi):
            labels.append("All")
        elif np.isneginf(lo):
            labels.append(f"< {hi:.1f}")
        elif np.isposinf(hi):
            labels.append(f">= {lo:.1f}")
        else:
            labels.append(f"{lo:.1f}–{hi:.1f}")
    return labels
