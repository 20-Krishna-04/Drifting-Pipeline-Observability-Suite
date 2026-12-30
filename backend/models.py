from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def _utcnow():
    return datetime.now(timezone.utc)


class Pipeline(Base):
    __tablename__ = "pipelines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False, index=True)
    description = Column(Text, default="", nullable=False)
    owner = Column(String(120), default="data-platform", nullable=False)
    downstream_assets = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    baselines = relationship("Baseline", back_populates="pipeline", cascade="all, delete-orphan")
    runs = relationship("PipelineRun", back_populates="pipeline", cascade="all, delete-orphan")
    incidents = relationship("Incident", back_populates="pipeline", cascade="all, delete-orphan")


class Baseline(Base):
    __tablename__ = "baselines"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(Integer, ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    schema_json = Column(JSON, nullable=False)
    profile_json = Column(JSON, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    pipeline = relationship("Pipeline", back_populates="baselines")


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(Integer, ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False, index=True)
    run_label = Column(String(120), nullable=False)
    timestamp = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    row_count = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="OK")  # OK | WARN | CRITICAL
    latency_ms = Column(Float, nullable=False, default=0.0)
    schema_diff_json = Column(JSON, default=dict, nullable=False)

    pipeline = relationship("Pipeline", back_populates="runs")
    metrics = relationship("FeatureMetric", back_populates="run", cascade="all, delete-orphan")
    incidents = relationship("Incident", back_populates="run", cascade="all, delete-orphan")


class FeatureMetric(Base):
    __tablename__ = "feature_metrics"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    column_name = Column(String(120), nullable=False, index=True)
    feature_type = Column(String(20), nullable=False)  # numeric | categorical
    null_rate = Column(Float, nullable=False, default=0.0)
    psi_score = Column(Float, nullable=True)
    ks_pvalue = Column(Float, nullable=True)
    js_divergence = Column(Float, nullable=True)
    current_hist_json = Column(JSON, default=dict, nullable=False)
    baseline_hist_json = Column(JSON, default=dict, nullable=False)
    severity = Column(String(20), nullable=False, default="OK")  # OK | WARN | CRITICAL

    run = relationship("PipelineRun", back_populates="metrics")


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(Integer, ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id = Column(Integer, ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    severity = Column(String(20), nullable=False, default="WARN")  # WARN | CRITICAL
    failure_type = Column(String(40), nullable=False)  # SCHEMA_BREAK | NULL_SPIKE | FEATURE_DRIFT | VOLUME_ANOMALY
    summary = Column(Text, nullable=False)
    affected_assets_json = Column(JSON, default=list, nullable=False)
    resolved = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    pipeline = relationship("Pipeline", back_populates="incidents")
    run = relationship("PipelineRun", back_populates="incidents")
