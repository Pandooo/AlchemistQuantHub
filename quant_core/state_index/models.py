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
    # factor.py 声明形态: "class" (BaseFactor 子类) | "function" (@factor_def 装饰器)
    form = Column(Text)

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


class RawRegistry(Base):
    """raw 数据集注册声明 (源: data/registry.yaml datasets — registry-sync 导入)。

    统一收口 (2026-06-10): 运行时 RawCatalog 从本表读取; yaml 文件保留为编辑/审计格式。
    """

    __tablename__ = "raw_registry"

    id = Column(Integer, primary_key=True, autoincrement=True)
    dataset = Column(Text, nullable=False, unique=True)   # registry.yaml datasets 键
    source = Column(Text)                                  # gild / ricequant / ...
    cache_dir = Column(Text)                               # raw 相对路径
    date_col = Column(Text)
    asset_col = Column(Text)
    backend = Column(Text)
    partition_pattern = Column(Text)
    table_name = Column(Text)
    description = Column(Text)
    payload_json = Column(Text)                            # 完整声明 (含 unique_key/fields/tags 等)
    synced_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_raw_registry_dataset", "dataset"),
        Index("idx_raw_registry_source", "source"),
    )


class MatrixContract(Base):
    """matrix 构建契约 (唯一事实源; registry-import 入库, registry-export 分发)。

    回放能力载体: 管理员/池侧凭本表 build --from-registry 重建任意已登记 matrix。
    shard 列保留作者命名空间 (core / <author>__<topic>), 研究员上收分片 sync 后入库。
    """

    __tablename__ = "matrix_contract"

    id = Column(Integer, primary_key=True, autoincrement=True)
    contract_id = Column(Text, nullable=False, unique=True)
    shard = Column(Text, nullable=False)                   # 来源命名空间 (core / <author>__<topic>)
    stage = Column(Text, nullable=False, default="published")  # published=正式 / draft=研究员本地草稿
    status = Column(Text)                                  # auto_ready / blocked_* ...
    matrix_regex_json = Column(Text)                       # JSON array
    payload_json = Column(Text, nullable=False)            # 完整 contract (含 build spec)
    synced_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_matrix_contract_id", "contract_id"),
        Index("idx_matrix_contract_shard", "shard"),
    )


class ResearchLedger(Base):
    """研究试验记录汇总 (每个研究一行; 事实源 = 研究目录 EVOLUTION.jsonl, 可重建)。

    由 scanner.scan_research_evolution() 从文件系统扫描写入, 规范见 quant_core/evolution/README.md。
    """

    __tablename__ = "research_ledger"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_path = Column(Text, nullable=False, unique=True)   # factor/<author>/<name> 等
    domain = Column(Text)                                      # factor / strategy
    author = Column(Text)
    name = Column(Text)
    entity_code = Column(Text)                                 # manifest factor_code / strategy_code
    display_name = Column(Text)
    node_count = Column(Integer)
    open_count = Column(Integer)                               # 已登记 + 进行中
    mainline_head = Column(Text)
    goal_changes = Column(Integer)
    hint_count = Column(Integer)
    last_event_at = Column(Text)
    state_json = Column(Text)                                  # 归约后的完整状态 (LedgerState.to_dict)
    board_json = Column(Text)                                  # 看板数据 (analysis.board_payload)
    file_mtime = Column(Float)
    scanned_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("idx_research_ledger_author", "author"),
    )


class ResearchNode(Base):
    """研究试验节点 (每个试验一行, 供跨项目检索; 随所属研究整体重写)。"""

    __tablename__ = "research_node"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_path = Column(Text, nullable=False)
    node_id = Column(Text, nullable=False)
    title = Column(Text)
    kind = Column(Text)
    status = Column(Text)
    verdict = Column(Text)
    parents_json = Column(Text)
    caliber = Column(Text)
    batch = Column(Text)
    decided_by = Column(Text)
    node_date = Column(Text)
    depth = Column(Integer)
    on_mainline = Column(Integer)                              # 0/1
    hint_count = Column(Integer)
    conclusion = Column(Text)
    payload_json = Column(Text)                                # 节点完整字段 + 派生字段
    scanned_at = Column(Text, nullable=False)

    __table_args__ = (
        Index("uq_research_node", "project_path", "node_id", unique=True),
        Index("idx_research_node_verdict", "verdict"),
        Index("idx_research_node_kind", "kind"),
    )
