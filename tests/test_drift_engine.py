import pandas as pd

from backend.engine.baseline_builder import build_baseline_profile, build_schema_signature
from backend.engine.chaos_simulator import generate_30_day_chaos_batches, generate_clean_batch
from backend.engine.drift_math import evaluate_drift
from backend.engine.schema_guard import check_schema_diff


def _build_demo_baseline():
    baseline_dfs, monitored_runs = generate_30_day_chaos_batches(seed=42)
    combined = pd.concat(baseline_dfs, ignore_index=True)
    schema = build_schema_signature(combined)
    profile = build_baseline_profile(combined, daily_row_counts=[len(d) for d in baseline_dfs])
    return schema, profile, monitored_runs


def test_clean_batch_scores_ok_with_low_psi():
    schema, profile, _ = _build_demo_baseline()
    clean_df = generate_clean_batch(day=99, seed=123)
    diff = check_schema_diff(clean_df, schema)
    result = evaluate_drift(clean_df, profile, diff)

    assert not diff["has_break"]
    assert result["status"] == "OK"
    assert len(result["incidents"]) == 0
    for m in result["feature_metrics"]:
        if m["psi_score"] is not None:
            assert m["psi_score"] < 0.05, f"Expected PSI < 0.05 for {m['column_name']}, got {m['psi_score']}"


def test_chaos_simulator_injected_faults():
    schema, profile, monitored_runs = _build_demo_baseline()
    runs_by_day = {day: df for day, _, df in monitored_runs}

    # Day 10: Dropped `region` column -> SCHEMA_BREAK
    df10 = runs_by_day[10]
    res10 = evaluate_drift(df10, profile, check_schema_diff(df10, schema))
    assert res10["status"] == "CRITICAL"
    assert "SCHEMA_BREAK" in {i["failure_type"] for i in res10["incidents"]}

    # Day 15: 38% NaN in `user_age` -> NULL_SPIKE
    df15 = runs_by_day[15]
    res15 = evaluate_drift(df15, profile, check_schema_diff(df15, schema))
    assert res15["status"] == "CRITICAL"
    assert "NULL_SPIKE" in {i["failure_type"] for i in res15["incidents"]}

    # Day 20: amount_usd * 83 -> FEATURE_DRIFT
    df20 = runs_by_day[20]
    res20 = evaluate_drift(df20, profile, check_schema_diff(df20, schema))
    assert res20["status"] == "CRITICAL"
    assert "FEATURE_DRIFT" in {i["failure_type"] for i in res20["incidents"]}

    # Day 25: volume dropped to 350 rows -> VOLUME_ANOMALY
    df25 = runs_by_day[25]
    res25 = evaluate_drift(df25, profile, check_schema_diff(df25, schema))
    assert res25["status"] == "CRITICAL"
    assert "VOLUME_ANOMALY" in {i["failure_type"] for i in res25["incidents"]}

    # Day 28: category shifted heavily -> FEATURE_DRIFT
    df28 = runs_by_day[28]
    res28 = evaluate_drift(df28, profile, check_schema_diff(df28, schema))
    assert res28["status"] == "CRITICAL"
    assert "FEATURE_DRIFT" in {i["failure_type"] for i in res28["incidents"]}
