"""FastAPI entrypoint for the Drifting-Pipeline Observability Suite."""

import io
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from .database import SessionLocal, get_db, init_db
from .models import Baseline, FeatureMetric, Incident, Pipeline, PipelineRun
from .services import profile_and_record_run, promote_run_to_baseline, seed_demo_pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Auto-create SQLite tables on startup and seed the 30-day demo if DB is empty."""
    init_db()
    db = SessionLocal()
    try:
        if db.query(Pipeline).count() == 0:
            seed_demo_pipeline(db, reset=False)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Drifting-Pipeline Observability Suite API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/v1/seed-demo")
def api_seed_demo(db: Session = Depends(get_db)):
    """Reset and seed the 30-day ecommerce_orders_etl demo pipeline."""
    return seed_demo_pipeline(db, reset=True)


@app.get("/api/v1/pipelines")
def list_pipelines(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """Return all pipelines with latest run status, row count, and unresolved incident count."""
    pipelines = db.query(Pipeline).order_by(Pipeline.id.asc()).all()
    result = []
    for p in pipelines:
        latest_run = (
            db.query(PipelineRun)
            .filter(PipelineRun.pipeline_id == p.id)
            .order_by(PipelineRun.timestamp.desc(), PipelineRun.id.desc())
            .first()
        )
        active_baseline = (
            db.query(Baseline)
            .filter(Baseline.pipeline_id == p.id, Baseline.is_active.is_(True))
            .first()
        )
        unresolved_count = (
            db.query(func.count(Incident.id))
            .filter(Incident.pipeline_id == p.id, Incident.resolved.is_(False))
            .scalar()
            or 0
        )
        avg_latency = (
            db.query(func.avg(PipelineRun.latency_ms))
            .filter(PipelineRun.pipeline_id == p.id)
            .scalar()
            or 0.0
        )
        total_runs = (
            db.query(func.count(PipelineRun.id))
            .filter(PipelineRun.pipeline_id == p.id)
            .scalar()
            or 0
        )
        result.append(
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "owner": p.owner,
                "downstream_assets": p.downstream_assets or [],
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "latest_status": latest_run.status if latest_run else "OK",
                "latest_row_count": latest_run.row_count if latest_run else 0,
                "latest_run_label": latest_run.run_label if latest_run else None,
                "unresolved_incidents": int(unresolved_count),
                "total_runs": int(total_runs),
                "avg_latency_ms": round(float(avg_latency), 2),
                "active_baseline_version": active_baseline.version if active_baseline else None,
            }
        )
    return result


@app.get("/api/v1/pipelines/{pipeline_id}/runs")
def list_pipeline_runs(pipeline_id: int, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """Return chronological run history with max PSI score for timeline charting."""
    pipeline = db.query(Pipeline).filter(Pipeline.id == pipeline_id).first()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found.")

    runs = (
        db.query(PipelineRun)
        .filter(PipelineRun.pipeline_id == pipeline_id)
        .order_by(PipelineRun.timestamp.asc(), PipelineRun.id.asc())
        .all()
    )

    out = []
    for r in runs:
        max_psi = (
            db.query(func.max(FeatureMetric.psi_score))
            .filter(FeatureMetric.run_id == r.id)
            .scalar()
        )
        incident_count = (
            db.query(func.count(Incident.id))
            .filter(Incident.run_id == r.id)
            .scalar()
            or 0
        )
        out.append(
            {
                "id": r.id,
                "pipeline_id": r.pipeline_id,
                "run_label": r.run_label,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "row_count": r.row_count,
                "status": r.status,
                "latency_ms": r.latency_ms,
                "max_psi": round(float(max_psi), 4) if max_psi is not None else 0.0,
                "schema_diff": r.schema_diff_json or {},
                "incident_count": int(incident_count),
            }
        )
    return out


@app.get("/api/v1/pipelines/{pipeline_id}/incidents")
def list_pipeline_incidents(pipeline_id: int, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """Return all incidents for a pipeline ordered newest first."""
    incidents = (
        db.query(Incident)
        .filter(Incident.pipeline_id == pipeline_id)
        .order_by(Incident.resolved.asc(), Incident.created_at.desc(), Incident.id.desc())
        .all()
    )
    return [
        {
            "id": i.id,
            "pipeline_id": i.pipeline_id,
            "run_id": i.run_id,
            "run_label": i.run.run_label if i.run else None,
            "severity": i.severity,
            "failure_type": i.failure_type,
            "summary": i.summary,
            "affected_assets": i.affected_assets_json or [],
            "resolved": i.resolved,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in incidents
    ]


@app.get("/api/v1/runs/{run_id}")
def get_run_detail(run_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return full run details, schema diffs, per-column metrics, and histogram arrays."""
    run = db.query(PipelineRun).filter(PipelineRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")

    metrics = (
        db.query(FeatureMetric)
        .filter(FeatureMetric.run_id == run.id)
        .order_by(FeatureMetric.column_name.asc())
        .all()
    )
    incidents = db.query(Incident).filter(Incident.run_id == run.id).all()

    return {
        "id": run.id,
        "pipeline_id": run.pipeline_id,
        "run_label": run.run_label,
        "timestamp": run.timestamp.isoformat() if run.timestamp else None,
        "row_count": run.row_count,
        "status": run.status,
        "latency_ms": run.latency_ms,
        "schema_diff": run.schema_diff_json or {},
        "metrics": [
            {
                "id": m.id,
                "column_name": m.column_name,
                "feature_type": m.feature_type,
                "null_rate": m.null_rate,
                "psi_score": m.psi_score,
                "ks_pvalue": m.ks_pvalue,
                "js_divergence": m.js_divergence,
                "current_hist": m.current_hist_json or {},
                "baseline_hist": m.baseline_hist_json or {},
                "severity": m.severity,
            }
            for m in metrics
        ],
        "incidents": [
            {
                "id": i.id,
                "severity": i.severity,
                "failure_type": i.failure_type,
                "summary": i.summary,
                "affected_assets": i.affected_assets_json or [],
                "resolved": i.resolved,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in incidents
        ],
    }


@app.post("/api/v1/ingest/{pipeline_id}")
async def ingest_batch(
    pipeline_id: int,
    request: Request,
    file: Optional[UploadFile] = File(default=None),
    run_label: Optional[str] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Accept a CSV file upload or JSON records payload, evaluate schema + drift against the
    active baseline, save results, and trigger outbound alert webhook if WARN/CRITICAL.
    """
    pipeline = db.query(Pipeline).filter(Pipeline.id == pipeline_id).first()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found.")

    baseline = (
        db.query(Baseline)
        .filter(Baseline.pipeline_id == pipeline_id, Baseline.is_active.is_(True))
        .first()
    )
    if not baseline:
        raise HTTPException(status_code=400, detail="Pipeline has no active baseline.")

    content_type = request.headers.get("content-type", "")
    df: pd.DataFrame

    if file is not None:
        raw = await file.read()
        try:
            df = pd.read_csv(io.BytesIO(raw))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid CSV file: {exc}")
        label = run_label or file.filename or "CSV Upload"
    elif "application/json" in content_type:
        body = await request.json()
        if isinstance(body, dict) and "records" in body:
            records = body["records"]
            label = run_label or body.get("run_label") or "JSON Batch"
        elif isinstance(body, list):
            records = body
            label = run_label or "JSON Batch"
        else:
            raise HTTPException(status_code=400, detail="JSON body must be a list of records or {records: [...]}.")
        df = pd.DataFrame(records)
    else:
        raise HTTPException(status_code=400, detail="Provide a CSV file upload or JSON records payload.")

    if df.empty:
        raise HTTPException(status_code=400, detail="Uploaded batch is empty.")

    run = profile_and_record_run(
        db=db,
        pipeline=pipeline,
        baseline=baseline,
        df=df,
        run_label=label,
        trigger_webhook=True,
    )

    return {
        "run_id": run.id,
        "pipeline_id": run.pipeline_id,
        "run_label": run.run_label,
        "row_count": run.row_count,
        "status": run.status,
        "latency_ms": run.latency_ms,
        "schema_diff": run.schema_diff_json or {},
    }


@app.post("/api/v1/pipelines/{pipeline_id}/rebaseline/{run_id}")
def rebaseline_pipeline(
    pipeline_id: int,
    run_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Promote a run's distribution to become the new active baseline (version + 1)."""
    pipeline = db.query(Pipeline).filter(Pipeline.id == pipeline_id).first()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found.")

    run = (
        db.query(PipelineRun)
        .filter(PipelineRun.id == run_id, PipelineRun.pipeline_id == pipeline_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Run not found for this pipeline.")

    try:
        new_baseline = promote_run_to_baseline(db, pipeline, run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "pipeline_id": pipeline.id,
        "new_baseline_version": new_baseline.version,
        "promoted_from_run_id": run.id,
        "promoted_from_run_label": run.run_label,
    }


@app.patch("/api/v1/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Mark an incident as resolved."""
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found.")

    incident.resolved = True
    db.commit()
    db.refresh(incident)
    return {
        "id": incident.id,
        "resolved": incident.resolved,
    }
