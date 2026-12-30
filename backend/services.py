"""Service layer orchestrating profiling, demo seeding, rebaselining, and alerting."""

import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
import pandas as pd
from sqlalchemy.orm import Session

from .engine.baseline_builder import build_baseline_profile, build_schema_signature
from .engine.chaos_simulator import generate_30_day_chaos_batches
from .engine.drift_math import evaluate_drift
from .engine.schema_guard import check_schema_diff
from .models import Baseline, FeatureMetric, Incident, Pipeline, PipelineRun

logger = logging.getLogger(__name__)

DEMO_PIPELINE_NAME = "ecommerce_orders_etl"


def _send_webhook_alert(payload: Dict[str, Any]) -> None:
    """Fire an optional outbound webhook when ALERT_WEBHOOK_URL is configured."""
    webhook_url = os.getenv("ALERT_WEBHOOK_URL")
    if not webhook_url:
        return
    try:
        with httpx.Client(timeout=5.0) as client:
            client.post(webhook_url, json=payload)
    except Exception as exc:
        logger.warning("Failed to send alert webhook to %s: %s", webhook_url, exc)


def profile_and_record_run(
    db: Session,
    pipeline: Pipeline,
    baseline: Baseline,
    df: pd.DataFrame,
    run_label: str,
    timestamp: Optional[datetime] = None,
    trigger_webhook: bool = True,
) -> PipelineRun:
    """Profile an incoming DataFrame against the active baseline and persist results."""
    t0 = time.perf_counter()

    schema_diff = check_schema_diff(df, baseline.schema_json)
    drift_result = evaluate_drift(df, baseline.profile_json, schema_diff)

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    run = PipelineRun(
        pipeline_id=pipeline.id,
        run_label=run_label,
        timestamp=timestamp or datetime.now(timezone.utc),
        row_count=int(len(df)),
        status=drift_result["status"],
        latency_ms=latency_ms,
        schema_diff_json=schema_diff,
    )
    db.add(run)
    db.flush()

    for m in drift_result["feature_metrics"]:
        db.add(
            FeatureMetric(
                run_id=run.id,
                column_name=m["column_name"],
                feature_type=m["feature_type"],
                null_rate=m["null_rate"],
                psi_score=m["psi_score"],
                ks_pvalue=m["ks_pvalue"],
                js_divergence=m["js_divergence"],
                current_hist_json=m["current_hist_json"],
                baseline_hist_json=m["baseline_hist_json"],
                severity=m["severity"],
            )
        )

    created_incidents: List[Incident] = []
    for inc in drift_result["incidents"]:
        incident = Incident(
            pipeline_id=pipeline.id,
            run_id=run.id,
            severity=inc["severity"],
            failure_type=inc["failure_type"],
            summary=inc["summary"],
            affected_assets_json=pipeline.downstream_assets or [],
            resolved=False,
            created_at=timestamp or datetime.now(timezone.utc),
        )
        db.add(incident)
        created_incidents.append(incident)

    db.commit()
    db.refresh(run)

    if trigger_webhook and run.status in ("WARN", "CRITICAL"):
        _send_webhook_alert(
            {
                "pipeline": pipeline.name,
                "run_id": run.id,
                "run_label": run.run_label,
                "status": run.status,
                "row_count": run.row_count,
                "latency_ms": run.latency_ms,
                "incidents": [
                    {
                        "failure_type": i.failure_type,
                        "severity": i.severity,
                        "summary": i.summary,
                    }
                    for i in created_incidents
                ],
            }
        )

    return run


def seed_demo_pipeline(db: Session, reset: bool = True) -> Dict[str, Any]:
    """
    Create or reset the `ecommerce_orders_etl` demo pipeline, run the 30-day chaos simulator,
    build the Day 1-7 baseline, and profile Days 8-30.
    """
    existing = db.query(Pipeline).filter(Pipeline.name == DEMO_PIPELINE_NAME).first()
    if existing and reset:
        db.delete(existing)
        db.commit()
        existing = None

    if existing:
        return {
            "pipeline_id": existing.id,
            "name": existing.name,
            "message": "Demo pipeline already exists.",
        }

    pipeline = Pipeline(
        name=DEMO_PIPELINE_NAME,
        description="Daily e-commerce orders ingestion & feature pipeline powering LTV, fraud, and executive dashboards.",
        owner="data-platform@company.io",
        downstream_assets=[
            "model:ltv_prediction_v3",
            "model:fraud_scoring_realtime",
            "dashboard:exec_revenue_daily",
            "dashboard:checkout_funnel",
        ],
    )
    db.add(pipeline)
    db.flush()

    baseline_dfs, monitored_runs = generate_30_day_chaos_batches(seed=42)
    combined_baseline_df = pd.concat(baseline_dfs, ignore_index=True)
    daily_counts = [len(d) for d in baseline_dfs]

    schema_sig = build_schema_signature(combined_baseline_df)
    profile = build_baseline_profile(combined_baseline_df, daily_row_counts=daily_counts)

    baseline = Baseline(
        pipeline_id=pipeline.id,
        version=1,
        schema_json=schema_sig,
        profile_json=profile,
        is_active=True,
    )
    db.add(baseline)
    db.commit()
    db.refresh(pipeline)
    db.refresh(baseline)

    total_runs = 0
    for day, ts, df in monitored_runs:
        profile_and_record_run(
            db=db,
            pipeline=pipeline,
            baseline=baseline,
            df=df,
            run_label=f"Day {day:02d}",
            timestamp=ts,
            trigger_webhook=False,
        )
        total_runs += 1

    incident_count = db.query(Incident).filter(Incident.pipeline_id == pipeline.id).count()
    return {
        "pipeline_id": pipeline.id,
        "name": pipeline.name,
        "baseline_version": baseline.version,
        "runs_created": total_runs,
        "incidents_created": incident_count,
    }


def promote_run_to_baseline(db: Session, pipeline: Pipeline, run: PipelineRun) -> Baseline:
    """
    Promote a run's distribution to become the new active baseline (version + 1).
    Reconstructs the profile from the run's stored FeatureMetric histograms and row count.
    """
    active = (
        db.query(Baseline)
        .filter(Baseline.pipeline_id == pipeline.id, Baseline.is_active.is_(True))
        .first()
    )
    if not active:
        raise ValueError("No active baseline found for pipeline.")

    new_version = active.version + 1
    new_profile = dict(active.profile_json)
    new_features = dict(new_profile.get("features", {}))

    new_profile["row_count_mean"] = float(run.row_count)
    new_profile["row_count_std"] = round(float(max(run.row_count * 0.1, 1.0)), 2)

    for metric in run.metrics:
        col = metric.column_name
        if col not in new_features:
            continue
        feat = dict(new_features[col])
        feat["null_rate"] = float(metric.null_rate)
        curr_hist = metric.current_hist_json or {}
        labels = curr_hist.get("labels", [])
        values = curr_hist.get("values", [])
        if feat.get("feature_type") == "numeric" and values:
            total = sum(values) or 100.0
            feat["proportions"] = [round(v / total, 6) for v in values]
            feat["bin_labels"] = labels
        elif feat.get("feature_type") == "categorical" and labels and values:
            total = sum(values) or 100.0
            feat["frequencies"] = {lbl: round(val / total, 6) for lbl, val in zip(labels, values)}
        new_features[col] = feat

    new_profile["features"] = new_features

    # Deactivate old baseline(s)
    db.query(Baseline).filter(Baseline.pipeline_id == pipeline.id).update({"is_active": False})

    new_baseline = Baseline(
        pipeline_id=pipeline.id,
        version=new_version,
        schema_json=active.schema_json,
        profile_json=new_profile,
        is_active=True,
    )
    db.add(new_baseline)
    db.commit()
    db.refresh(new_baseline)
    return new_baseline
