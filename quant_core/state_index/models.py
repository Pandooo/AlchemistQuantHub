"""StateIndex ORM 模型.

6 张表覆盖全部实体状态:
  entity           统一实体注册表
  entity_artifact  实体产物清单
  entity_dependency 实体间依赖
  cache_snapshot   缓存快照
  pipeline_run     管线运行记录
  drift_event      漂移事件
"""

from __future__ import annotations

from sqlalchemy import (
    Column, Float, ForeignKey, Index, Integer, Text,
)
from sqlalchemy.orm import relationship

from quant_core.state_index.db import Base


class Entity(Base):
    __tablename__ = "entity"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_type = Column(Text, nullable=False)
    entity_code = Column(Text, nullable=False)
    display_name = Column(Text)
    category = Column(Text)
    version = Column(Text)
    source_path = Column(Text)
    author = Column(Text)
    origin = Column(Text)

    # lifecycle
    lifecycle_state = Column(Text, default="registered")

    # governance
    audit_status = Column(Text)
    validation_status = Column(Text)
    audited_at = Column(Text)

    # pipeline config
    schedule = Column(Text)
    incremental_ready = Column(Integer)  # 0/1
    indicators = Column(Text)  # JSON array

    # runtime state
    init_start = Column(Text)
    init_end = Column(Text)
    last_run_mode = Column(Text)
    last_run_start = Column(Text)
    last_run_end = Column(Text)
    last_date = Column(Text)
    run_count = Column(Integer, default=0)
    results_json = Column(Text)  # JSON: factors_results

    # ML model
    has_model_artifacts = Column(Integer, default=0)
    has_model_update_policy = Column(Integer, default=0)
    model_artifacts = Column(Text)  # JSON
    model_update_policy = Column(Text)  # JSON

    # provenance
    source_type = Column(Text)
    migration_source = Column(Text)
    migrated_at = Column(Text)
    source_report = Column(Text)
    literature_id = Column(Text)
    core_version = Column(Text)

    # strategy-specific
    engine = Column(Text)
    engine_version = Column(Text)
    metrics_json = Column(Text)  # JSON
    research_path = Column(Text)
    source_round = Column(Text)

    # research-specific
    pipeline_method = Column(Text)  # JSON
    spec_version = Column(Text)

    # drift detection
    code_file_mtime = Column(Float)
    code_file_hash = Column(Text)

    # extension
    meta_json = Column(Text)

    # timestamps
    registered_at = Column(Text)
    scanned_at = Column(Text, nullable=False)
    updated_at = Column(Text)

    # relationships
    artifacts = relationship("EntityArtifact", back_populates="entity", cascade="all, delete-orphan")
    dependencies = relationship("EntityDependency", back_populates="entity", cascade="all, delete-orphan")
    cache_snapshots = relationship("CacheSnapshot", back_populates="entity", cascade="all, delete-orphan")
    pipeline_runs = relationship("PipelineRun", back_populates="entity", cascade="all, delete-orphan")
    drift_events = relationship("DriftEvent", back_populates="entity", cascade="all, delete-orphan")

    __table_args__ = (
        Index("uq_entity_type_code", "entity_type", "entity_code", unique=True),
        Index("idx_entity_type", "entity_type"),
        Index("idx_entity_category", "category"),
        Index("idx_entity_author", "author"),
        Index("idx_entity_lifecycle", "lifecycle_state"),
        Index("idx_entity_audit", "audit_status"),
    )


class EntityArtifact(Base):
    __tablename__ = "entity_artifact"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_id = Column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False)
    artifact_type = Column(Text, nullable=False)
    path_pattern = Column(Text, nullable=False)
    file_mtime = Column(Float)
    file_exists = Column(Integer, default=1)
    scanned_at = Column(Text)

    entity = relationship("Entity", back_populates="artifacts")

    __table_args__ = (
        Index("idx_artifact_entity", "entity_id"),
        Index("idx_artifact_path", "path_pattern"),
    )


class EntityDependency(Base):
    __tablename__ = "entity_dependency"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_id = Column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False)
    dep_type = Column(Text, nullable=False)
    dep_code = Column(Text, nullable=False)
    window = Column(Integer)
    pit_anchor = Column(Text)
    as_industry_dummy = Column(Integer)  # 0/1
    sparse_ffill = Column(Integer)  # 0/1
    intraday_1min = Column(Integer)  # 0/1
    extra_json = Column(Text)

    entity = relationship("Entity", back_populates="dependencies")

    __table_args__ = (
        Index("idx_dep_entity", "entity_id"),
        Index("idx_dep_target", "dep_code"),
    )


class CacheSnapshot(Base):
    __tablename__ = "cache_snapshot"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_id = Column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False)
    indicator = Column(Text, nullable=False)
    rows = Column(Integer)
    cols = Column(Integer)
    first_date = Column(Text)
    last_date = Column(Text)
    gap_days = Column(Integer)
    file_size_bytes = Column(Integer)
    file_mtime = Column(Float)
    scanned_at = Column(Text)

    entity = relationship("Entity", back_populates="cache_snapshots")

    __table_args__ = (
        Index("idx_cache_entity", "entity_id"),
    )


class PipelineRun(Base):
    __tablename__ = "pipeline_run"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_id = Column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False)
    run_mode = Column(Text)
    start_date = Column(Text)
    end_date = Column(Text)
    started_at = Column(Text)
    finished_at = Column(Text)
    status = Column(Text)
    detail_json = Column(Text)

    entity = relationship("Entity", back_populates="pipeline_runs")

    __table_args__ = (
        Index("idx_run_entity", "entity_id"),
    )


class DriftEvent(Base):
    __tablename__ = "drift_event"

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_id = Column(Integer, ForeignKey("entity.id"), nullable=True)
    drift_type = Column(Text, nullable=False)
    artifact_path = Column(Text)
    detail = Column(Text)
    detected_at = Column(Text, nullable=False)
    resolved_at = Column(Text)
    resolved_by = Column(Text)

    entity = relationship("Entity", back_populates="drift_events")

    __table_args__ = (
        Index("idx_drift_entity", "entity_id"),
        Index("idx_drift_unresolved", "resolved_at"),
    )
