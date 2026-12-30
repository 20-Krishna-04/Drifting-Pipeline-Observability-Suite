"""Statistical drift calculations: PSI, Kolmogorov-Smirnov test, and Jensen-Shannon divergence."""

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from scipy.stats import ks_2samp

EPSILON = 1e-6


def _restore_bin_edges(raw_edges: List[Optional[float]]) -> np.ndarray:
    """Restore JSON-serialized None outer bounds back to -inf / +inf."""
    restored = []
    for i, val in enumerate(raw_edges):
        if val is None:
            restored.append(-float("inf") if i == 0 else float("inf"))
        else:
            restored.append(float(val))
    return np.array(restored, dtype=float)


def compute_psi(expected_probs: np.ndarray, actual_probs: np.ndarray, eps: float = EPSILON) -> float:
    """
    Compute Population Stability Index (PSI) with epsilon smoothing.

    PSI = sum((actual - expected) * ln(actual / expected))
    """
    exp_p = np.asarray(expected_probs, dtype=float)
    act_p = np.asarray(actual_probs, dtype=float)

    exp_p = np.clip(exp_p, eps, None)
    act_p = np.clip(act_p, eps, None)

    exp_p = exp_p / np.sum(exp_p)
    act_p = act_p / np.sum(act_p)

    psi = float(np.sum((act_p - exp_p) * np.log(act_p / exp_p)))
    return round(max(psi, 0.0), 6)


def compute_js_divergence(expected_freq: Dict[str, float], actual_freq: Dict[str, float]) -> Tuple[float, List[str], List[float], List[float]]:
    """
    Compute Jensen-Shannon divergence (distance squared) over the union of categories.
    Returns (js_divergence, categories, baseline_probs, current_probs).
    """
    categories = sorted(set(expected_freq.keys()) | set(actual_freq.keys()))
    if not categories:
        return 0.0, [], [], []

    p = np.array([float(expected_freq.get(c, 0.0)) for c in categories], dtype=float)
    q = np.array([float(actual_freq.get(c, 0.0)) for c in categories], dtype=float)

    p = np.clip(p, EPSILON, None)
    q = np.clip(q, EPSILON, None)
    p = p / np.sum(p)
    q = q / np.sum(q)

    # scipy returns JS distance (sqrt of divergence); square it for divergence in [0, 1]
    js_dist = float(jensenshannon(p, q, base=2.0))
    if np.isnan(js_dist):
        js_div = 0.0
    else:
        js_div = float(js_dist ** 2)

    base_out = [round(float(expected_freq.get(c, 0.0)), 6) for c in categories]
    curr_out = [round(float(actual_freq.get(c, 0.0)), 6) for c in categories]
    return round(js_div, 6), categories, base_out, curr_out


def classify_feature_severity(
    null_rate: float,
    psi_score: Optional[float],
    js_divergence: Optional[float] = None,
) -> str:
    """
    Apply feature-level severity rules:
      - CRITICAL: null_rate > 0.20 or PSI >= 0.25 (or JS divergence >= 0.25 for categorical)
      - WARN: 0.10 <= PSI < 0.25 or null_rate > 0.05 (or 0.10 <= JS < 0.25 for categorical)
      - OK: otherwise
    """
    if null_rate > 0.20:
        return "CRITICAL"
    if psi_score is not None and psi_score >= 0.25:
        return "CRITICAL"
    if js_divergence is not None and js_divergence >= 0.25:
        return "CRITICAL"

    if null_rate > 0.05:
        return "WARN"
    if psi_score is not None and psi_score >= 0.10:
        return "WARN"
    if js_divergence is not None and js_divergence >= 0.10:
        return "WARN"

    return "OK"


def evaluate_drift(
    df: pd.DataFrame,
    profile_json: Dict[str, Any],
    schema_diff: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Evaluate all features and batch volume against the active baseline profile.

    Returns:
      - status: OK | WARN | CRITICAL
      - feature_metrics: List[Dict]
      - incidents: List[Dict] (failure_type, severity, summary)
      - volume_drop_ratio: float
    """
    expected_features: Dict[str, Dict[str, Any]] = profile_json.get("features", {})
    row_count = int(len(df))
    expected_row_mean = float(profile_json.get("row_count_mean", max(row_count, 1)))

    feature_metrics: List[Dict[str, Any]] = []
    incidents: List[Dict[str, Any]] = []

    overall_status = "OK"

    def escalate(level: str):
        nonlocal overall_status
        rank = {"OK": 0, "WARN": 1, "CRITICAL": 2}
        if rank.get(level, 0) > rank.get(overall_status, 0):
            overall_status = level

    # 1. Schema Break Check
    if schema_diff.get("has_break"):
        missing = schema_diff.get("missing_columns", [])
        mismatches = schema_diff.get("dtype_mismatches", [])
        parts = []
        if missing:
            parts.append(f"Missing column(s): {', '.join(missing)}")
        if mismatches:
            fmt = [f"{m['column']} ({m['expected']} -> {m['actual']})" for m in mismatches]
            parts.append(f"Dtype mismatch: {', '.join(fmt)}")
        summary = "Schema break detected. " + "; ".join(parts)
        incidents.append({
            "failure_type": "SCHEMA_BREAK",
            "severity": "CRITICAL",
            "summary": summary,
        })
        escalate("CRITICAL")

    # 2. Volume Anomaly Check
    volume_drop_ratio = 0.0
    if expected_row_mean > 0:
        volume_drop_ratio = (expected_row_mean - row_count) / expected_row_mean
        if row_count <= expected_row_mean * 0.5:
            pct = round(volume_drop_ratio * 100, 1)
            incidents.append({
                "failure_type": "VOLUME_ANOMALY",
                "severity": "CRITICAL",
                "summary": (
                    f"Batch volume dropped by {pct}% "
                    f"({row_count} rows vs. expected mean {expected_row_mean:.0f} rows)."
                ),
            })
            escalate("CRITICAL")

    # 3. Per-Feature Drift Evaluation
    for col, ref in expected_features.items():
        if col not in df.columns:
            continue

        ftype = ref["feature_type"]
        series = df[col]
        null_rate = float(series.isna().mean()) if len(series) > 0 else 0.0

        psi_score: Optional[float] = None
        ks_pvalue: Optional[float] = None
        js_divergence: Optional[float] = None
        current_hist: Dict[str, Any] = {}
        baseline_hist: Dict[str, Any] = {}

        if ftype == "numeric":
            bin_edges = _restore_bin_edges(ref["bin_edges"])
            bin_labels = ref.get("bin_labels", [])
            expected_probs = np.array(ref["proportions"], dtype=float)
            ref_sample = np.array(ref.get("sample", []), dtype=float)

            non_null = series.dropna().astype(float).to_numpy()
            if len(non_null) > 0:
                counts, _ = np.histogram(non_null, bins=bin_edges)
                total = counts.sum()
                actual_probs = (counts / total) if total > 0 else np.zeros_like(expected_probs)
                psi_score = compute_psi(expected_probs, actual_probs)

                if len(ref_sample) > 0:
                    ks_stat = ks_2samp(ref_sample, non_null)
                    ks_pvalue = round(float(ks_stat.pvalue), 6)
            else:
                actual_probs = np.zeros_like(expected_probs)
                psi_score = 0.0

            baseline_hist = {
                "labels": bin_labels,
                "values": [round(float(x) * 100, 2) for x in expected_probs.tolist()],
            }
            current_hist = {
                "labels": bin_labels,
                "values": [round(float(x) * 100, 2) for x in actual_probs.tolist()],
            }
        else:
            expected_freq = ref.get("frequencies", {})
            non_null = series.dropna().astype(str)
            if len(non_null) > 0:
                vc = non_null.value_counts(normalize=True)
                actual_freq = {str(k): float(v) for k, v in vc.items()}
            else:
                actual_freq = {}

            js_divergence, categories, base_p, curr_p = compute_js_divergence(expected_freq, actual_freq)
            # Also store a PSI-like metric for unified timeline charting
            psi_score = compute_psi(
                np.array(base_p, dtype=float) if base_p else np.array([1.0]),
                np.array(curr_p, dtype=float) if curr_p else np.array([1.0]),
            )

            baseline_hist = {
                "labels": categories,
                "values": [round(float(x) * 100, 2) for x in base_p],
            }
            current_hist = {
                "labels": categories,
                "values": [round(float(x) * 100, 2) for x in curr_p],
            }

        severity = classify_feature_severity(null_rate, psi_score, js_divergence)
        escalate(severity)

        feature_metrics.append({
            "column_name": col,
            "feature_type": ftype,
            "null_rate": round(null_rate, 6),
            "psi_score": psi_score,
            "ks_pvalue": ks_pvalue,
            "js_divergence": js_divergence,
            "current_hist_json": current_hist,
            "baseline_hist_json": baseline_hist,
            "severity": severity,
        })

        # Create targeted feature incidents
        if null_rate > 0.20:
            incidents.append({
                "failure_type": "NULL_SPIKE",
                "severity": "CRITICAL",
                "summary": f"Null rate spike in '{col}': {null_rate * 100:.1f}% missing values (threshold 20%).",
            })
        elif null_rate > 0.05:
            incidents.append({
                "failure_type": "NULL_SPIKE",
                "severity": "WARN",
                "summary": f"Elevated null rate in '{col}': {null_rate * 100:.1f}% missing values (threshold 5%).",
            })

        if psi_score is not None and psi_score >= 0.25:
            incidents.append({
                "failure_type": "FEATURE_DRIFT",
                "severity": "CRITICAL",
                "summary": f"Critical feature drift in '{col}': PSI={psi_score:.3f} (threshold 0.25).",
            })
        elif psi_score is not None and psi_score >= 0.10:
            incidents.append({
                "failure_type": "FEATURE_DRIFT",
                "severity": "WARN",
                "summary": f"Moderate feature drift in '{col}': PSI={psi_score:.3f} (threshold 0.10).",
            })

    return {
        "status": overall_status,
        "feature_metrics": feature_metrics,
        "incidents": incidents,
        "volume_drop_ratio": round(volume_drop_ratio, 4),
    }
