"""Registry-backed matrix build execution.

This module is the single execution surface for raw-to-matrix registry
contracts. Older ``ensure`` entry points and the batch data-pipeline updater
delegate here so contract matching, loading, derived builds and custom builders
do not drift across tools.
"""

from __future__ import annotations

import re
import sys
import warnings
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.data.adapter.matrix_governance import is_temp_matrix_name
from quant_core.data.adapter.matrix_query import MatrixAdapter
from quant_core.data.matrix.builder import MatrixBuilder
from quant_core.data.matrix.sync import MatrixSyncResult, infer_project_root, post_matrix_operation
from quant_core.data.raw_layer import RawCatalog


PLANNED_STATUSES = {"auto_ready", "derived_auto_ready"}
MULTI_OUTPUT_EXTERNAL_CONTRACTS = {
    "gild_fund_portfolio_quarterly",
    "gild_holding_stat_qfii",
    "gogoal_industry_analyst_monthly",
    "gogoal_industry_analyst_monthly_ma7",
    "wind_consensus_rolling_180d_rebuild",
    "wind_fund_stock_portfolio_team",
    "wind_stock_valinfo_direct",
    "wind_index_close_all_source_normalized",
}
RICEQUANT_EVENT_STREAM_CONTRACTS = {
    "dividend_event_stream": "dividend",
    "ricequant_split_event_stream": "split",
    "ricequant_buy_back_event_stream": "buy_back",
}
BUILTIN_CUSTOM_CONTRACTS = [
    {
        "id": "dividend_event_stream",
        "status": "auto_ready",
        "action": "matrix_rebuild",
        "runner": "data/pipeline/sources/ricequant/build_event_stream_matrices.py --only dividend",
        "matrix_class": "raw_state",
        "matrix_regex": [r"^ricequant_cn_eq_stock_dividend_event$"],
        "raw_path_regex": [r"^\.data/raw/ricequant/cn_cs_dividend$"],
        "notes": "内置事件流专用 builder; 事件长表不走 raw_to_matrix pivot。",
    },
    {
        "id": "ricequant_split_event_stream",
        "status": "auto_ready",
        "action": "matrix_rebuild",
        "runner": "data/pipeline/sources/ricequant/build_event_stream_matrices.py --only split",
        "matrix_class": "raw_state",
        "matrix_regex": [r"^ricequant_cn_eq_stock_split_event$"],
        "raw_path_regex": [r"^\.data/raw/ricequant/cn_cs_split$"],
        "notes": "内置事件流专用 builder; 送转事件长表不走 raw_to_matrix pivot。",
    },
    {
        "id": "ricequant_buy_back_event_stream",
        "status": "auto_ready",
        "action": "matrix_rebuild",
        "runner": "data/pipeline/sources/ricequant/build_event_stream_matrices.py --only buy_back",
        "matrix_class": "raw_state",
        "matrix_regex": [r"^ricequant_cn_eq_stock_buy_back_event$"],
        "raw_path_regex": [r"^\.data/raw/ricequant/cn_cs_buy_back$"],
        "notes": "内置事件流专用 builder; 回购事件长表由消费端按 procedure/purpose/date 自过滤。",
    },
    {
        "id": "ricequant_industry_change_matrix",
        "status": "auto_ready",
        "action": "matrix_rebuild",
        "runner": "data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py",
        "matrix_class": "raw_state",
        "matrix_regex": [r"^ricequant_cn_eq_stock_industry_change_industry_code$"],
        "raw_path_regex": [r"^\.data/raw/ricequant/cn_cs_industry_change$"],
        "notes": "RiceQuant 行业区间记录还原为 PIT event-state snapshot; 被 standard factor 行业中性化消费。",
    },
]
# build 节缺失时 _build_custom 可自动重建的契约白名单 (与其分发分支一一对应)。
# 白名单外依赖 owner 管线手跑, 返回 skipped_unsupported_external。
# handoff contract 交付预检经 supports_custom_build 消费此集合。
CUSTOM_BUILDER_CONTRACTS = frozenset({
    "builtin_universe_membership",
    "gild_industry_matrix",
    "ricequant_industry_sw1_component_matrix",
    "ricequant_trading_calendar_matrix",
    "gild_index_basicinfo_citic1_map",
    "remote_factor_pool_score_matrix",
    "ricequant_industry_change_matrix",
}) | MULTI_OUTPUT_EXTERNAL_CONTRACTS | frozenset(RICEQUANT_EVENT_STREAM_CONTRACTS)


def supports_custom_build(contract_id: str) -> bool:
    """build 节缺失的契约能否由 MatrixBuildExecutor 自动重建 (custom builder 路径)。"""
    return contract_id in CUSTOM_BUILDER_CONTRACTS
_EXACT_PLACEHOLDER_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")


class MatrixBuildError(RuntimeError):
    """Raised when a registry-backed matrix build cannot be executed."""


@dataclass(frozen=True)
class MatrixBuildResult:
    name: str
    status: str
    paths: tuple[Path, ...] = ()
    contract_id: str | None = None
    message: str = ""
    sync: MatrixSyncResult | None = None
    detail: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["paths"] = [str(path) for path in self.paths]
        payload["sync"] = self.sync.to_dict() if self.sync else None
        return payload


@dataclass(frozen=True)
class MatrixBuildContract:
    contract: dict[str, Any]
    build_spec: dict[str, Any] | None

    @property
    def id(self) -> str:
        return str(self.contract.get("id") or "")

    @property
    def status(self) -> str:
        return str(self.contract.get("status") or "")


class MatrixBuildRegistry:
    """Loader and matcher for the raw-to-matrix build registry.

    注册层唯一事实源 = 统一状态库 ``matrix_contract`` 表 (文件草稿机制已退役 2026-06-10):
    - published: 正式契约 (池侧入库, registry-export 分发)
    - draft: 研究员本地草稿 (`registry-import matrix <yaml> --stage draft` 即写即用,
      `aqh data push-registry` 从库导出上收, 管理员 import 转正)

    平台契约头内置 ``quant_core/data/matrix/registry_schema.yaml`` (代码资产)。
    显式传入 ``registry_path`` 指向单 yaml 文件时走纯文件加载 (测试/工具兼容)。
    """

    def __init__(
        self,
        registry_path: str | Path | None = None,
        *,
        project_root: str | Path | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve() if project_root else Path.cwd().resolve()
        self.path = Path(registry_path) if registry_path is not None else None
        self.payload = self.load(self.path)

    @classmethod
    def load(cls, path: Path | None) -> dict[str, Any]:
        if path is not None and path.suffix in (".yaml", ".yml"):
            if not path.exists():
                raise MatrixBuildError(f"raw-to-matrix registry 文件不存在: {path}")
            return cls._load_file(path)
        if path is not None and path.is_dir():
            return cls._load_legacy_dir(path)  # 测试/迁移兼容: 目录聚合
        return cls._load_db()

    @staticmethod
    def _load_file(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as fh:
            payload = yaml.safe_load(fh) or {}
        if not isinstance(payload, dict):
            raise MatrixBuildError(f"raw-to-matrix registry 格式错误: {path}")
        return payload

    @classmethod
    def _builtin_schema(cls) -> dict[str, Any]:
        schema_path = Path(__file__).resolve().parent / "registry_schema.yaml"
        return cls._load_file(schema_path) if schema_path.exists() else {}

    @classmethod
    def _load_db(cls) -> dict[str, Any]:
        """唯一正路: 内置平台契约头 + 状态库全量 contracts (published + 本地 draft)。"""
        payload = cls._builtin_schema()
        payload.setdefault("contracts", [])
        try:
            from quant_core.state_index.registry_sync import load_matrix_contracts_from_db

            payload["contracts"].extend(BUILTIN_CUSTOM_CONTRACTS)
            payload["contracts"].extend(load_matrix_contracts_from_db())
        except Exception as exc:  # noqa: BLE001
            raise MatrixBuildError(f"统一状态库不可达: {exc} — 先跑 bin/init_state_db.sh (或工作区 aqh data pull --registry)") from exc
        if not payload["contracts"]:
            raise MatrixBuildError(
                "matrix_contract 表为空 — 池侧跑 bin/init_state_db.sh; 工作区跑 aqh data pull --registry"
            )
        return payload

    @classmethod
    def _load_legacy_dir(cls, root: Path) -> dict[str, Any]:
        """迁移/测试兼容: 目录分片纯文件聚合 (不再用于生产路径)。"""
        payload = cls._builtin_schema()
        schema_path = root / "_schema.yaml"
        if schema_path.exists():
            payload.update(cls._load_file(schema_path))
        payload.setdefault("contracts", [])
        seen_ids: dict[str, str] = {}
        shards = sorted(
            (p for p in root.glob("*.yaml") if p.name != "_schema.yaml"),
            key=lambda p: (p.name != "core.yaml", p.name),
        )
        for shard in shards:
            data = cls._load_file(shard)
            for contract in data.get("contracts", []) or []:
                cid = str(contract.get("id") or "")
                if cid and cid in seen_ids:
                    raise MatrixBuildError(
                        f"registry contract id 跨分片重复: {cid!r} ({seen_ids[cid]} vs {shard.name})"
                    )
                if cid:
                    seen_ids[cid] = shard.name
                payload["contracts"].append(contract)
            if "default" in data and "default" not in payload:
                payload["default"] = data["default"]
        return payload

    def match(self, matrix_name: str) -> MatrixBuildContract:
        # 可执行契约 (auto_ready/derived_auto_ready) 优先于候选/占位契约 —
        # contract_candidate 是宽 regex 的文档性占位, 不应按插入序拦截后注册的可执行契约。
        fallback: MatrixBuildContract | None = None
        for contract in self.payload.get("contracts", []) or []:
            matched, context = _match_any(contract.get("matrix_regex"), matrix_name)
            if not matched:
                continue
            build_spec = _render_build_spec(contract.get("build"), matrix_name=matrix_name, context=context)
            matrix_class = contract.get("matrix_class")
            if build_spec and isinstance(build_spec.get("md_meta"), dict):
                build_spec["md_meta"].setdefault("matrix_class", matrix_class or "raw_direct")
                if matrix_class == "source_normalized":
                    build_spec["md_meta"].setdefault("derivation", contract.get("derivation", ""))
            candidate = MatrixBuildContract(contract=contract, build_spec=build_spec)
            if candidate.status in PLANNED_STATUSES:
                return candidate
            if fallback is None:
                fallback = candidate
        if fallback is not None:
            return fallback

        default = self.payload.get("default", {})
        return MatrixBuildContract(
            contract={
                "id": "default",
                "status": default.get("status", "blocked_contract_missing"),
                "notes": default.get("notes", ""),
            },
            build_spec=None,
        )


class MatrixBuildExecutor:
    """Execute registry-backed matrix build/update nodes."""

    def __init__(
        self,
        *,
        matrix_root: str | Path = ".data/matrix",
        temp_matrix_root: str | Path | None = None,
        registry_path: str | Path | None = None,
        project_root: str | Path | None = None,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.temp_matrix_root = (
            Path(temp_matrix_root)
            if temp_matrix_root is not None
            else self.matrix_root.parent / "temp_matrix"
        )
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else infer_project_root(self.matrix_root)
        )
        self.registry = MatrixBuildRegistry(registry_path, project_root=self.project_root)

    def build(self, name: str, *, force: bool = False, _seen: set[str] | None = None) -> MatrixBuildResult:
        """Build one matrix from the registry contract."""

        if is_temp_matrix_name(name):
            path = self.temp_matrix_root / f"{name}.parquet"
            if path.exists() and not force:
                return MatrixBuildResult(name=name, status="exists", paths=(path,))
            raise MatrixBuildError(
                f"temp matrix {name!r} 缺失; temp_matrix 必须由 owner pipeline 重建, "
                "不走 registry build/ensure"
            )

        path = self.matrix_root / f"{name}.parquet"
        if path.exists() and not force:
            return MatrixBuildResult(name=name, status="exists", paths=(path,))

        seen = set(_seen or set())
        if name in seen:
            raise MatrixBuildError(f"matrix build dependency cycle: {' -> '.join([*seen, name])}")
        seen.add(name)

        matched = self.registry.match(name)
        if matched.status not in PLANNED_STATUSES:
            raise MatrixBuildError(
                f"matrix {name!r} contract {matched.id!r} status={matched.status!r}; "
                f"不允许自动构建。notes={matched.contract.get('notes', '')}"
            )

        if matched.status == "derived_auto_ready":
            if not matched.build_spec:
                raise MatrixBuildError(f"matrix {name!r} derived contract {matched.id!r} 缺 build spec")
            return self._build_derived_full(name, matched.build_spec, seen=seen, contract_id=matched.id)

        if matched.build_spec:
            return self._build_raw_full(name, matched.build_spec, seen=seen, contract_id=matched.id)

        return self._build_custom(name, matched.id, execute=True)

    def run_plan_node(self, node: dict[str, Any], *, execute: bool) -> dict[str, Any]:
        """Execute a data-pipeline-update matrix node through the core executor."""

        code = str(node["code"])
        status = str(node.get("contract_status") or "")
        contract_id = str(node.get("contract_id") or "")
        build_spec = node.get("build_spec")

        if status == "derived_auto_ready":
            detail = self._run_derived_plan_node(code, build_spec or {}, execute=execute)
            detail.setdefault("contract_id", contract_id)
            return detail

        if build_spec:
            return self._run_rebuild_plan_node(code, build_spec, execute=execute)

        custom = self._build_custom(code, contract_id, execute=execute)
        detail = custom.detail.copy() if custom.detail else {}
        detail.setdefault("status", custom.status)
        if custom.paths:
            detail.setdefault("paths", [str(path) for path in custom.paths])
        if custom.sync:
            detail.setdefault("sync", custom.sync.to_dict())
        return detail

    def _build_raw_full(
        self,
        name: str,
        build_spec: dict[str, Any],
        *,
        seen: set[str],
        contract_id: str,
    ) -> MatrixBuildResult:
        raw_df = self._load_raw(build_spec=build_spec, start=None, require_files=True)
        fields_spec = self._prepare_fields_spec(build_spec.get("fields_spec") or {}, seen=seen)
        paths = MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_from_raw(
            raw_df=raw_df,
            matrix_name=name,
            form=str(build_spec["form"]),
            fields_spec=fields_spec,
            md_meta=build_spec["md_meta"],
            user="agent",
            version=_next_version((self.matrix_root / f"{name}.parquet").with_suffix(".md")),
        )
        sync = post_matrix_operation(self.matrix_root, project_root=self.project_root)
        return MatrixBuildResult(
            name=name,
            status="built",
            paths=tuple(Path(path) for path in paths),
            contract_id=contract_id,
            sync=sync,
        )

    def _run_rebuild_plan_node(
        self,
        code: str,
        build_spec: dict[str, Any],
        *,
        execute: bool,
    ) -> dict[str, Any]:
        raw_df = self._load_raw(build_spec=build_spec, start=None, require_files=True)
        fields_spec = self._prepare_fields_spec(build_spec.get("fields_spec") or {}, seen=set())
        if not execute:
            return {"status": "dry_run", "raw_rows": int(len(raw_df))}

        paths = MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_from_raw(
            raw_df=raw_df,
            matrix_name=code,
            form=str(build_spec["form"]),
            fields_spec=fields_spec,
            md_meta=build_spec["md_meta"],
            user="agent",
            version=_next_version((self.matrix_root / f"{code}.parquet").with_suffix(".md")),
        )
        sync = post_matrix_operation(self.matrix_root, project_root=self.project_root)
        return {
            "status": "done",
            "paths": [str(path) for path in paths],
            "time_range": self._matrix_time_range(self.matrix_root / f"{code}.parquet"),
            "sync": sync.to_dict(),
        }

    def _build_derived_full(
        self,
        name: str,
        build_spec: dict[str, Any],
        *,
        seen: set[str],
        contract_id: str,
    ) -> MatrixBuildResult:
        parent_name = str(build_spec["derived_from_parent"])
        adj_name = str(build_spec["requires_matrix"])
        self.build(parent_name, _seen=seen)
        self.build(adj_name, _seen=seen)
        long = self._make_derived_long(
            parent_name=parent_name,
            adj_name=adj_name,
            start=None,
        )
        paths = MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_from_raw(
            raw_df=long,
            matrix_name=name,
            form="OTV",
            fields_spec={
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "symbol",
                "field": "value",
            },
            md_meta={
                "matrix_source": f"derived adjusted price: {parent_name} * {adj_name}",
                "matrix_class": "source_normalized",
                "derivation": str(build_spec.get("derivation") or f"{parent_name} * {adj_name}"),
                "transform_desc": (
                    "source_normalized adjusted price derived from parent price matrix "
                    "and daily adjustment-factor matrix"
                ),
                "raw_path": str(self.matrix_root / f"{parent_name}.parquet"),
                "raw_fields": [parent_name, adj_name],
                "extract_snippet": "parent price * adjustment factor aligned by calendar",
                "scope": "A 股全市场",
                "adjusted": "后复权/复权因子口径",
                "frequency": "1d",
                "known_limitations": [
                    "source_normalized matrix; parent and adjustment-factor matrices must be rebuilt first.",
                ],
            },
            user="agent",
            version=_next_version((self.matrix_root / f"{name}.parquet").with_suffix(".md")),
        )
        sync = post_matrix_operation(self.matrix_root, project_root=self.project_root)
        return MatrixBuildResult(
            name=name,
            status="built",
            paths=tuple(Path(path) for path in paths),
            contract_id=contract_id,
            sync=sync,
        )

    def _run_derived_plan_node(
        self,
        code: str,
        build_spec: dict[str, Any],
        *,
        execute: bool,
    ) -> dict[str, Any]:
        parent_name = str(build_spec["derived_from_parent"])
        adj_name = str(build_spec["requires_matrix"])
        long = self._make_derived_long(parent_name=parent_name, adj_name=adj_name, start=None)
        if not execute:
            return {"status": "dry_run", "raw_rows": int(len(long)), "parent": parent_name, "adj": adj_name}

        target_path = self.matrix_root / f"{code}.parquet"
        paths = MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_from_raw(
            raw_df=long,
            matrix_name=code,
            form="OTV",
            fields_spec={
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "symbol",
                "field": "value",
            },
            md_meta={
                "matrix_source": f"derived adjusted price: {parent_name} * {adj_name}",
                "matrix_class": "source_normalized",
                "derivation": str(build_spec.get("derivation") or f"{parent_name} * {adj_name}"),
                "transform_desc": (
                    "source_normalized adjusted price derived from parent price matrix "
                    "and daily adjustment-factor matrix"
                ),
                "raw_path": str(self.matrix_root / f"{parent_name}.parquet"),
                "raw_fields": [parent_name, adj_name],
                "extract_snippet": "parent price * adjustment factor aligned by calendar",
                "scope": "A 股全市场",
                "adjusted": "后复权/复权因子口径",
                "frequency": "1d",
                "known_limitations": [
                    "source_normalized matrix; parent and adjustment-factor matrices must be rebuilt first.",
                ],
            },
            user="agent",
            version=_next_version((self.matrix_root / f"{code}.parquet").with_suffix(".md")),
        )
        sync = post_matrix_operation(self.matrix_root, project_root=self.project_root)
        return {
            "status": "done",
            "paths": [str(path) for path in paths],
            "time_range": self._matrix_time_range(target_path),
            "sync": sync.to_dict(),
        }

    def _make_derived_long(
        self,
        *,
        parent_name: str,
        adj_name: str,
        start: pd.Timestamp | None,
    ) -> pd.DataFrame:
        parent = _single_index_by_biz_date(self._read_matrix(parent_name))
        if start is not None:
            parent = parent[parent.index >= start]
        adj = _single_index_by_biz_date(self._read_matrix(adj_name))
        aligned = sparse_observation_asof_to_calendar(adj, parent.index)
        common = parent.columns.intersection(aligned.columns)
        derived = parent[common] * aligned[common]
        try:
            stacked = derived.stack(future_stack=True).dropna()
        except TypeError:
            stacked = derived.stack(dropna=True)
        long = stacked.rename("value").reset_index()
        index_cols = [col for col in long.columns if col != "value"]
        rename_map: dict[Any, str] = {}
        if index_cols:
            rename_map[index_cols[0]] = "date"
        if len(index_cols) > 1:
            rename_map[index_cols[1]] = "symbol"
        return long.rename(columns=rename_map)[["date", "symbol", "value"]]

    def _build_custom(self, name: str, contract_id: str, *, execute: bool) -> MatrixBuildResult:
        if not execute:
            return MatrixBuildResult(
                name=name,
                status="dry_run_external",
                contract_id=contract_id,
                detail={"runner": contract_id},
            )

        if contract_id == "builtin_universe_membership":
            from quant_core.data.universe_membership import build_membership_matrix_by_name

            paths = build_membership_matrix_by_name(
                name,
                project_root=self.project_root,
                matrix_root=self.matrix_root,
                force=True,
            )
            return self._custom_result(name, contract_id, paths or [])

        if contract_id == "remote_factor_pool_score_matrix":
            # remote_<broker>_<factor>: 本地 raw score 直转 (不远程 fetch;
            # raw 水位由 remote_factor.refresh_standard_seeds 维护)
            m = re.match(r"^remote_(gf|zxjt|hy|df|fz)_([a-z0-9_]+)$", name)
            if not m:
                raise MatrixBuildError(f"matrix 名不符合 remote_<broker>_<factor> 规约: {name}")
            from data.pipeline.sources.remote_factor.fetcher import build_matrix as _remote_build

            path = _remote_build(m.group(1), m.group(2), overwrite=True)
            return self._custom_result(name, contract_id, [path])

        if contract_id == "gild_industry_matrix":
            from data.pipeline.sources.gild.cn_eq_stock_industry.build_industry_matrix import build_matrix

            scheme = "zx1" if "_zx1_" in name else "sw1"
            summary = build_matrix(scheme, dry_run=False)
            built_path = self.matrix_root / f"{name}.parquet"
            if not built_path.exists():
                raise MatrixBuildError(f"gild_industry_matrix builder finished but did not create {built_path}")
            return self._custom_result(name, contract_id, [built_path], detail={"summary": summary})

        if contract_id == "ricequant_industry_sw1_component_matrix":
            from data.pipeline.sources.ricequant.cn_indx_component.build_component_matrices import (
                build_sw1_industry_matrix,
            )

            build_sw1_industry_matrix(dry_run=False)
            built_path = self.matrix_root / f"{name}.parquet"
            if not built_path.exists():
                raise MatrixBuildError(
                    "ricequant_industry_sw1_component_matrix builder finished "
                    f"but did not create {built_path}"
                )
            return self._custom_result(name, contract_id, [built_path])

        if contract_id == "ricequant_trading_calendar_matrix":
            path = self._build_ricequant_trading_calendar_matrix(name)
            return self._custom_result(name, contract_id, [path])

        if contract_id == "gild_index_basicinfo_citic1_map":
            detail = self._build_gild_citic_index_map(execute=True)
            paths = [Path(path) for path in detail.get("paths") or []]
            return self._custom_result(name, contract_id, paths, detail=detail)

        if contract_id in RICEQUANT_EVENT_STREAM_CONTRACTS:
            from data.pipeline.sources.ricequant import build_event_stream_matrices

            builder_name = RICEQUANT_EVENT_STREAM_CONTRACTS[contract_id]
            path = build_event_stream_matrices.BUILDERS[builder_name](self.matrix_root)
            return self._custom_result(
                name,
                contract_id,
                [path],
                detail={"status": "done", "builder": builder_name},
            )

        if contract_id == "ricequant_industry_change_matrix":
            from data.pipeline.sources.ricequant.cn_cs_industry_change.build_industry_matrix import (
                build_matrix,
            )

            summary = build_matrix(dry_run=False, matrix_root=self.matrix_root)
            built_path = self.matrix_root / f"{name}.parquet"
            if not built_path.exists():
                raise MatrixBuildError(
                    "ricequant_industry_change_matrix builder finished "
                    f"but did not create {built_path}"
                )
            return self._custom_result(name, contract_id, [built_path], detail={"summary": summary})

        multi_detail = self._run_multi_output_custom(contract_id, execute=True)
        if multi_detail is not None:
            paths = [Path(path) for path in multi_detail.get("paths") or []]
            return self._custom_result(name, contract_id, paths, detail=multi_detail)

        if contract_id in CUSTOM_BUILDER_CONTRACTS:
            raise MatrixBuildError(
                f"contract {contract_id!r} 已列入 CUSTOM_BUILDER_CONTRACTS 但 _build_custom 缺分发分支"
            )
        return MatrixBuildResult(
            name=name,
            status="skipped_unsupported_external",
            contract_id=contract_id,
            detail={"runner": contract_id},
        )

    def _custom_result(
        self,
        name: str,
        contract_id: str,
        paths: list[str | Path],
        *,
        detail: dict[str, Any] | None = None,
    ) -> MatrixBuildResult:
        path_tuple = tuple(Path(path) for path in paths)
        sync = post_matrix_operation(self.matrix_root, project_root=self.project_root)
        return MatrixBuildResult(
            name=name,
            status="done" if detail is not None else "built",
            paths=path_tuple,
            contract_id=contract_id,
            sync=sync,
            detail=detail,
        )

    def _run_multi_output_custom(self, contract_id: str, *, execute: bool) -> dict[str, Any] | None:
        if contract_id == "gild_fund_portfolio_quarterly":
            script_dir = self.project_root / "data" / "pipeline" / "sources" / "gild" / "cn_fund_portfolio"
            flow = _import_from_script_dir(script_dir, "build_industry_flow_matrix")
            team = _import_from_script_dir(script_dir, "build_team_fund_factor_matrix")
            long, flow_summary = flow.build_long_frame()
            fund_scores, industry_scores, team_summary = team.build_frames()
            summary = {"flow": flow_summary, "team": team_summary}
            if not execute:
                return {"status": "dry_run_external", "summary": summary}
            paths = []
            paths.extend(flow.write_matrices(long))
            paths.extend(team.write_matrices(fund_scores, industry_scores))
            return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}

        if contract_id == "gild_holding_stat_qfii":
            script_dir = (
                self.project_root / "data" / "pipeline" / "sources" / "gild" / "cn_eq_stock_holding_stat"
            )
            builder = _import_from_script_dir(script_dir, "build_holding_stat_matrices")
            raw = builder._load_raw()
            summary = builder.build_summary(raw)
            if not execute:
                return {"status": "dry_run_external", "summary": summary}
            paths = builder.write_matrices(raw)
            return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}

        if contract_id in {"gogoal_industry_analyst_monthly", "gogoal_industry_analyst_monthly_ma7"}:
            script_dir = (
                self.project_root
                / "data"
                / "pipeline"
                / "sources"
                / "gogoal"
                / "cn_eq_industry_analyst_prosperity"
            )
            builder = _import_from_script_dir(script_dir, "build_analyst_base_matrices")
            ma_window = 7 if contract_id.endswith("_ma7") else 1
            suffix = "ma7" if ma_window == 7 else ""
            frames, panel, selected, summary = builder.build_frames(ma_window=ma_window)
            if not execute:
                return {"status": "dry_run_external", "summary": summary}
            paths = builder.write_matrices(
                frames,
                panel,
                selected,
                summary,
                suffix=suffix,
                ma_window=ma_window,
            )
            return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}

        if contract_id == "wind_stock_valinfo_direct":
            script_dir = self.project_root / "data" / "pipeline" / "sources" / "wind" / "cn_eq_stock_valinfo"
            builder = _import_from_script_dir(script_dir, "build_valinfo_matrix")
            raw = builder._load_raw()
            summary = builder.build_summary(raw)
            if not execute:
                return {"status": "dry_run_external", "summary": summary}
            paths = builder.write_matrices(raw)
            return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}

        if contract_id == "wind_index_close_all_source_normalized":
            script_dir = self.project_root / "data" / "pipeline" / "sources" / "wind"
            builder = _import_from_script_dir(script_dir, "build_legacy_single_factor_matrices")
            if not execute:
                summary = builder.build_all_index_close_matrix(overwrite=False, dry_run=True)
                return {"status": "dry_run_external", "summary": {"paths": [str(p) for p in summary]}}
            paths = builder.build_all_index_close_matrix(overwrite=True, dry_run=False)
            return {"status": "done", "paths": [str(path) for path in paths]}

        if contract_id == "wind_consensus_rolling_180d_rebuild":
            # 复刻已停更 AShareConsensusRollingData 的滚动同比 (4 输出: NP/REV x YOY/YOY2,
            # consensus 180d + 业绩快报 ∪ RQ 年报 PIT 基准, 公式/口径实证见 builder docstring)
            script_dir = self.project_root / "data" / "pipeline" / "sources" / "wind" / "cn_eq_stock_consensus"
            builder = _import_from_script_dir(script_dir, "build_rolling_yoy_matrix")
            if not execute:
                return {"status": "dry_run_external", "summary": builder.build(dry_run=True)}
            summary = builder.build()
            paths = [
                str(self.matrix_root / f"{spec['matrix']}.parquet")
                for spec in builder.OUTPUTS.values()
            ]
            return {"status": "done", "paths": paths, "summary": summary}

        if contract_id == "wind_fund_stock_portfolio_team":
            script_dir = self.project_root / "data" / "pipeline" / "sources" / "wind" / "cn_fund_stock_portfolio"
            long_builder = _import_from_script_dir(script_dir, "build_portfolio_long_matrix")
            team_builder = _import_from_script_dir(script_dir, "build_team_fund_factor_matrix")
            raw = long_builder._load_raw()
            long_summary = long_builder.build_summary(raw)
            fund_scores, industry_scores, team_summary = team_builder.build_frames()
            summary = {"long": long_summary, "team": team_summary}
            if not execute:
                return {"status": "dry_run_external", "summary": summary}
            paths = [long_builder.write_matrix(raw)]
            paths.extend(team_builder.write_matrices(fund_scores, industry_scores))
            return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}

        return None

    def _load_raw(
        self,
        *,
        build_spec: dict[str, Any],
        start: pd.Timestamp | None,
        require_files: bool,
    ) -> pd.DataFrame:
        raw_spec = None
        if build_spec.get("raw_dataset"):
            raw_spec = RawCatalog(
                raw_root=self.project_root / ".data" / "raw",
            ).get(str(build_spec["raw_dataset"]))

        loader = dict(build_spec.get("loader") or {})
        if build_spec.get("row_filter") and not loader.get("row_filter"):
            loader["row_filter"] = build_spec["row_filter"]
        columns = loader.get("select_columns")
        raw_cache_dir = str(raw_spec.cache_dir) if raw_spec is not None else str(build_spec["raw_cache_dir"])
        dataset_dir = self.project_root / ".data" / "raw" / raw_cache_dir
        df = _read_raw_files(
            dataset_dir,
            columns=columns,
            start=start,
            row_filters=_loader_row_filters(loader),
            require_files=require_files,
        )
        date_col = str(raw_spec.date_col) if raw_spec is not None else str(build_spec.get("date_col") or "")
        if start is not None and date_col and date_col in df.columns and not df.empty:
            dates = pd.to_datetime(df[date_col], errors="coerce")
            df = df[dates >= start]
        unique_key = raw_spec.unique_key if raw_spec is not None else build_spec.get("unique_key", [])
        present = [key for key in unique_key if key in df.columns]
        missing = [key for key in unique_key if key not in df.columns]
        if present and not df.empty:
            if missing:
                # ★ 截断键去重防塌缩: 配置的 unique_key 引用了 (按列裁剪后的) df 中
                # 不存在的列 —— 典型是 raw_registry 沿用 A 股口径的 `secu_code` 键, 而本
                # matrix 实际按 `underlying_symbol` (期货品种) 等其它列分维。此时若用截断后
                # 的部分键去重, 残键可能退化成 `[date]` 单键, 静默把 symbol 维度塌缩成每个
                # 截面日期仅留一行。改为跳过这次冗余去重, 交由 form handler 按其权威 grain
                # (ann/biz + symbol_col) 在 pivot 前去重 (5 个 handler 均自带去重)。
                warnings.warn(
                    f"[_load_raw] unique_key {list(unique_key)} 含 df 不存在的列 {missing} "
                    f"(df 列: {list(df.columns)}); 跳过截断键去重以免塌缩维度, "
                    f"交由 form handler 按 (date, symbol) grain 去重。请核对 raw_registry "
                    f"unique_key 与本 matrix 的 symbol_col 是否一致。",
                    stacklevel=2,
                )
            else:
                df = df.drop_duplicates(subset=present, keep="last")
        return _apply_loader_ops(df, loader, date_col=date_col)

    def _prepare_fields_spec(self, fields_spec: dict[str, Any], *, seen: set[str]) -> dict[str, Any]:
        spec = dict(fields_spec)
        calendar_from = spec.pop("calendar_dates_from_matrix", None)
        if calendar_from:
            self.build(str(calendar_from), _seen=seen)
            df = pd.read_parquet(self.matrix_root / f"{calendar_from}.parquet")
            spec["calendar_dates"] = list(_matrix_dates(df))
        symbols_from = spec.pop("symbols_from_matrix", None)
        if symbols_from:
            self.build(str(symbols_from), _seen=seen)
            df = pd.read_parquet(self.matrix_root / f"{symbols_from}.parquet")
            spec["symbols"] = [str(col) for col in df.columns]
        return spec

    def _read_matrix(self, matrix_name: str) -> pd.DataFrame:
        return MatrixAdapter(
            matrix_root=self.matrix_root,
            code_style="wind",
            auto_update=False,
        ).get_matrix(matrix_name, warn_stale=False)

    def _matrix_time_range(self, matrix_path: Path) -> str | None:
        if not matrix_path.exists():
            return None
        df = self._read_matrix(matrix_path.stem)
        if df.empty:
            return None
        dates = _matrix_dates(df)
        if dates.empty:
            return None
        return f"{dates.min().date()} - {dates.max().date()}"

    def _build_ricequant_trading_calendar_matrix(self, name: str) -> Path:
        match = re.match(r"^ricequant_(?P<region>cn|hk)_all_market_trading_calendar_1d_is_open$", name)
        if not match:
            raise MatrixBuildError(f"无法从 matrix 名推断交易日历市场: {name}")
        region = match.group("region")
        raw_path = self.project_root / ".data" / "raw" / "ricequant" / "trading_calendar" / "calendar.parquet"
        if not raw_path.exists():
            raise MatrixBuildError(f"RiceQuant trading_calendar raw 不存在: {raw_path}")
        raw = pd.read_parquet(raw_path, columns=["market", "trading_date"])
        raw = raw.loc[raw["market"].astype(str).str.lower() == region, ["trading_date"]].copy()
        if raw.empty:
            raise MatrixBuildError(f"RiceQuant trading_calendar raw 中无 market={region!r}")
        dates = pd.DatetimeIndex(pd.to_datetime(raw["trading_date"], errors="coerce").dropna().unique()).sort_values()
        if dates.empty:
            raise MatrixBuildError(f"RiceQuant trading_calendar raw 中 market={region!r} 无有效 trading_date")
        index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        matrix_df = pd.DataFrame(
            1.0,
            index=index,
            columns=pd.Index([region], name="symbol"),
            dtype="float32",
        )
        today = datetime.now(UTC).date().isoformat()
        return MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_base_frame(
            matrix_df=matrix_df,
            matrix_name=name,
            md_meta={
                "matrix_source": "ricequant.get_trading_dates — trading_calendar",
                "matrix_class": "source_normalized",
                "derivation": (
                    "source_normalized: raw trading_calendar rows list open trading dates; "
                    "matrix converts row existence for the requested market into is_open=1.0."
                ),
                "transform_desc": (
                    "market trading_date list -> MultiIndex(ann_date=biz_date=trading_date) x market is_open"
                ),
                "initialized_at": today,
                "updated_at": today,
                "initialized_by": "agent",
                "update_reason": "补齐 FactorRunner 标准交易日历锚点",
                "raw_path": ".data/raw/ricequant/trading_calendar",
                "raw_fields": ["market", "trading_date"],
                "extract_snippet": "quant_core.data.matrix.executor::_build_ricequant_trading_calendar_matrix",
                "scope": f"RiceQuant {region} market trading days",
                "time_range": f"{dates.min().date()} - {dates.max().date()}",
                "adjusted": "not applicable",
                "frequency": "1d",
                "known_limitations": [
                    "raw 只列出开市日期；matrix 值 1.0 表示该 market 当日开市。",
                    "不包含自然日闭市行，也不包含日内交易时段。",
                ],
            },
            user="agent",
            version=_next_version((self.matrix_root / f"{name}.parquet").with_suffix(".md")),
        )

    def _build_gild_citic_index_map(self, *, execute: bool) -> dict[str, Any]:
        raw_index = pd.read_parquet(
            self.project_root / ".data" / "raw" / "gild" / "cn_eq_index_basicinfo" / "all.parquet"
        )
        industry = pd.read_parquet(
            self.project_root / ".data" / "raw" / "gild" / "cn_eq_stock_industry" / "classification.parquet"
        )
        code_map = (
            industry.loc[
                industry["standard"].eq(37) & industry["ifperformed"].eq(1),
                ["firstindustrycode", "firstindustryname"],
            ]
            .drop_duplicates()
            .copy()
        )
        code_map["industry_name_key"] = code_map["firstindustryname"].astype(str).str.strip()
        selected = raw_index.loc[
            raw_index["industrystandard"].eq(37)
            & raw_index["indextype"].eq(30)
            & raw_index["componenttype"].eq(1001)
            & raw_index["indexdesigntype"].eq(1)
            & raw_index["relationship"].eq(5)
            & raw_index["enddate"].isna(),
            ["secucode", "secuabbr"],
        ].copy()
        selected = selected[selected["secucode"].astype(str).str.fullmatch(r"CI005\d{3}", na=False)]
        selected["industry_name_key"] = selected["secuabbr"].astype(str).str.replace(
            r"^中信",
            "",
            regex=True,
        ).str.strip()
        mapped = selected.merge(code_map, on="industry_name_key", how="left")
        mapped["firstindustrycode"] = pd.to_numeric(mapped["firstindustrycode"], errors="coerce")
        mapped = mapped.dropna(subset=["firstindustrycode"]).sort_values("secucode")
        if not execute:
            return {
                "status": "dry_run_external",
                "mapped_rows": int(len(mapped)),
                "missing_rows": int(len(selected) - len(mapped)),
            }

        today = datetime.now(UTC).date().isoformat()
        paths = MatrixBuilder(self.matrix_root, temp_matrix_root=self.temp_matrix_root).build_from_raw(
            raw_df=mapped,
            matrix_name="gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode",
            form="OV",
            fields_spec={"symbol_col": "secucode", "field": "firstindustrycode"},
            md_meta={
                "matrix_source": "gild.cn_eq_index_basicinfo + gild.cn_eq_stock_industry standard=37",
                "transform_desc": (
                    "OV static mapping: CITIC 2019 level-1 industry index code -> "
                    "Gild stock-industry firstindustrycode, joined by current industry Chinese name."
                ),
                "initialized_at": today,
                "updated_at": today,
                "initialized_by": "agent",
                "update_reason": "data-pipeline-update external refresh",
                "raw_path": ".data/raw/gild/cn_eq_index_basicinfo/",
                "raw_fields": [
                    "secucode",
                    "secuabbr",
                    "industrystandard",
                    "industrytype",
                    "indextype",
                    "componenttype",
                    "indexdesigntype",
                    "relationship",
                    "firstindustrycode",
                    "firstindustryname",
                ],
                "extract_snippet": (
                    "filter industrystandard=37, indextype=30, componenttype=1001, "
                    "indexdesigntype=1, relationship=5, active CI005*** first-level indexes; "
                    "join current standard=37 firstindustryname after removing prefix."
                ),
                "scope": "CITIC 2019 level-1 A-share industry indexes, 30 industries",
                "time_range": f"static snapshot, current raw as of {today}",
                "adjusted": "not applicable",
                "frequency": "static",
                "known_limitations": [
                    "Static dictionary mapping; historical stock membership still comes from "
                    "gild_cn_eq_stock_industry_zx1_firstindustrycode event_state_snapshot.",
                    "Index quote CI005030 starts in 2017; before that date the industry can be "
                    "present in stock industry mapping but has no tradable index quote.",
                ],
            },
            user="agent",
            version=_next_version(
                self.matrix_root / "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode.md"
            ),
        )
        return {"status": "done", "paths": [str(path) for path in paths], "mapped_rows": int(len(mapped))}


def _match_any(patterns: list[str] | None, value: str) -> tuple[bool, dict[str, Any]]:
    if not patterns:
        return True, {}
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return True, dict(match.groupdict())
    return False, {}


def _render_build_spec(
    build: dict[str, Any] | None,
    *,
    matrix_name: str,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    if not build:
        return None
    matrix_context = build.get("matrix_context") or {}
    specific_context = matrix_context.get(matrix_name, {})
    merged_context = {**context, **specific_context}
    base = {key: value for key, value in build.items() if key != "matrix_context"}
    merged = {**base, **specific_context}
    rendered = _render_value(merged, merged_context)
    if isinstance(rendered, dict):
        rendered["matrix_name"] = matrix_name
    return rendered


def _render_value(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        exact = _EXACT_PLACEHOLDER_RE.match(value)
        if exact:
            key = exact.group(1)
            return context.get(key, value)
        try:
            return value.format(**context)
        except (IndexError, KeyError):
            return value
    if isinstance(value, list):
        return [_render_value(item, context) for item in value]
    if isinstance(value, dict):
        return {key: _render_value(item, context) for key, item in value.items()}
    return value


def _read_raw_files(
    dataset_dir: Path,
    *,
    columns: list[str] | None,
    start: pd.Timestamp | None,
    row_filters: list[dict[str, Any]] | None,
    require_files: bool,
) -> pd.DataFrame:
    files = sorted(dataset_dir.glob("*.parquet"))
    if start is not None:
        selected: list[Path] = []
        for path in files:
            if path.stem.isdigit():
                if int(path.stem) >= int(start.year):
                    selected.append(path)
            else:
                selected.append(path)
        files = selected
    if not files:
        if require_files:
            raise MatrixBuildError(f"raw 目录无 parquet: {dataset_dir}")
        return pd.DataFrame(columns=columns or [])
    frames: list[pd.DataFrame] = []
    for path in files:
        if columns is None:
            part = pd.read_parquet(path)
        else:
            import pyarrow.parquet as pq

            names = set(pq.read_schema(path).names)
            available = [col for col in columns if col in names]
            part = pd.read_parquet(path, columns=available) if available else pd.DataFrame()
            for col in columns:
                if col not in part.columns:
                    part[col] = pd.NA
            part = part[columns]
        if row_filters:
            part = _apply_row_filters(part, row_filters)
        frames.append(part)
    return pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0].copy()


def _loader_row_filters(loader: dict[str, Any]) -> list[dict[str, Any]]:
    row_filters: list[dict[str, Any]] = []
    row_filter = loader.get("row_filter")
    if row_filter:
        row_filters.append(row_filter)
    row_filters.extend(loader.get("row_filters") or [])
    return row_filters


def _apply_row_filters(df: pd.DataFrame, row_filters: list[dict[str, Any]]) -> pd.DataFrame:
    for row_filter in row_filters:
        column = row_filter.get("column")
        if column in df.columns:
            series = df[column].astype(str)
            if "contains" in row_filter:
                df = df[series.str.contains(str(row_filter["contains"]), na=False)]
            if "equals" in row_filter:
                df = df[series == str(row_filter["equals"])]
            if "regex" in row_filter:
                df = df[series.str.match(str(row_filter["regex"]), na=False)]
    return df


def _apply_loader_ops(
    df: pd.DataFrame,
    loader: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    df = _apply_row_filters(df, _loader_row_filters(loader))

    # melt: 宽表 (id_col + N 指标列) → 长表 (id_col, var_col, value_col)。
    # 对应 raw README matrix_schema 的 `symbol_col: _wide_indicator` 宽表形态,
    # melt 后即可走标准 OTV handler (var 维当 symbol)。
    melt_spec = loader.get("melt")
    if melt_spec:
        id_col = str(melt_spec["id_col"])
        var_col = str(melt_spec.get("var_col", "indicator"))
        value_col = str(melt_spec.get("value_col", "value"))
        value_columns = melt_spec.get("value_columns")  # 省略 = id_col 外全部列
        cols = [c for c in (value_columns or [c for c in df.columns if c != id_col]) if c in df.columns]
        df = df.melt(id_vars=[id_col], value_vars=cols, var_name=var_col, value_name=value_col)

    add_constant = loader.get("add_constant_field")
    if add_constant:
        df = df.copy()
        df[str(add_constant["field"])] = add_constant.get("value", 1.0)

    derive_fields = []
    derive_field = loader.get("derive_field")
    if derive_field:
        derive_fields.append(derive_field)
    derive_fields.extend(loader.get("derive_fields") or [])
    for derive_field in derive_fields:
        df = _apply_derive_field(df, derive_field, date_col=date_col)

    rename_field = loader.get("rename_field")
    if rename_field:
        col_from = str(rename_field["from"])
        col_to = str(rename_field["to"])
        if col_from in df.columns and col_from != col_to:
            df = df.rename(columns={col_from: col_to})

    unit_scale_spec = loader.get("unit_scale")
    if unit_scale_spec:
        scale_field = str(unit_scale_spec["field"])
        scale_factor = float(unit_scale_spec.get("factor", 1.0))
        if scale_field in df.columns and scale_factor != 1.0:
            df[scale_field] = pd.to_numeric(df[scale_field], errors="coerce") * scale_factor

    dropna_subset = [col for col in loader.get("dropna_subset") or [] if col in df.columns]
    if dropna_subset:
        preserve_latest = pd.DataFrame()
        if loader.get("preserve_watermark_rows") and date_col and date_col in df.columns and not df.empty:
            dates = pd.to_datetime(df[date_col], errors="coerce")
            latest = dates.max()
            if pd.notna(latest):
                preserve_latest = df.loc[dates == latest].copy()
        df = df.dropna(subset=dropna_subset)
        if not preserve_latest.empty:
            remaining_dates = (
                pd.to_datetime(df[date_col], errors="coerce")
                if date_col in df.columns and not df.empty
                else pd.Series(dtype="datetime64[ns]")
            )
            latest = pd.to_datetime(preserve_latest[date_col], errors="coerce").max()
            if pd.notna(latest) and (remaining_dates.empty or not bool((remaining_dates == latest).any())):
                df = pd.concat([df, preserve_latest], ignore_index=True)

    dedupe_subset = [col for col in loader.get("drop_duplicates_subset") or [] if col in df.columns]
    if dedupe_subset:
        df = df.drop_duplicates(subset=dedupe_subset, keep="last")

    complete = loader.get("complete_snapshot_symbols")
    if complete:
        df = _complete_snapshot_symbols(df, complete, date_col=date_col)

    return df.reset_index(drop=True)


def _apply_derive_field(
    df: pd.DataFrame,
    derive_field: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    name = str(derive_field.get("name") or "")
    if name == "coalesce":
        sources = [str(col) for col in derive_field.get("sources") or []]
        if not sources:
            raise MatrixBuildError(f"{name} requires non-empty sources")
        missing = [col for col in sources if col not in df.columns]
        if missing:
            raise MatrixBuildError(f"{name} missing raw columns: {missing}")
        target = str(derive_field.get("field") or sources[0])
        out = df.copy()
        result = pd.Series(pd.NA, index=out.index, dtype="object")
        for source in sources:
            values = out[source].astype("object")
            if pd.api.types.is_string_dtype(out[source].dtype) or out[source].dtype == object:
                text = out[source].astype("string").str.strip()
                values = values.mask(text.isin(["", "nan", "NaT", "None", "<NA>"]))
            result = result.combine_first(values)
        out[target] = result
        return out
    if name == "date_days_since_epoch":
        source = str(derive_field.get("source") or date_col or "")
        if source not in df.columns:
            raise MatrixBuildError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_days")
        dates = pd.to_datetime(df[source], errors="coerce")
        out = df.copy()
        out[target] = (dates - pd.Timestamp("1970-01-01")).dt.days
        return out
    if name == "year_end_date_from_year":
        source = str(derive_field.get("source") or "")
        if source not in df.columns:
            raise MatrixBuildError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_date")
        years = pd.to_numeric(df[source], errors="coerce").astype("Int64")
        out = df.copy()
        out[target] = pd.to_datetime(years.astype("string") + "-12-31", errors="coerce")
        return out
    if name == "symbol_from_code_exchange":
        code_col = str(derive_field.get("code") or "")
        exchange_col = str(derive_field.get("exchange") or "")
        if code_col not in df.columns or exchange_col not in df.columns:
            raise MatrixBuildError(f"{name} missing raw columns: {[code_col, exchange_col]}")
        target = str(derive_field.get("field") or "symbol")
        codes = df[code_col].astype(str).str.strip().str.zfill(6)
        exchanges = df[exchange_col].astype(str).str.strip().str.upper()
        out = df.copy()
        out[target] = codes + "." + exchanges
        return out
    if name == "report_key_from_year_id":
        year_col = str(derive_field.get("year") or "")
        id_col = str(derive_field.get("id") or "")
        if year_col not in df.columns or id_col not in df.columns:
            raise MatrixBuildError(f"{name} missing raw columns: {[year_col, id_col]}")
        target = str(derive_field.get("field") or "report_key")
        years_num = pd.to_numeric(df[year_col], errors="coerce").astype("Int64")
        ids_num = pd.to_numeric(df[id_col], errors="coerce").astype("Int64")
        valid = years_num.notna() & ids_num.notna()
        keys = pd.Series(pd.NA, index=df.index, dtype="string")
        keys.loc[valid] = years_num.astype("string").loc[valid] + ":" + ids_num.astype("string").loc[valid]
        out = df.copy()
        out[target] = keys
        return out
    if name == "curve_key_from_curve_term":
        required = {"curve_code", "yield_type_code", "years_to_maturity"}
        missing = sorted(required.difference(df.columns))
        if missing:
            raise MatrixBuildError(f"{name} missing raw columns: {missing}")
        out = df.copy()
        target = str(derive_field.get("field") or "curve_key")
        curve = pd.to_numeric(out["curve_code"], errors="coerce").astype("Int64").astype(str)
        ytype = pd.to_numeric(out["yield_type_code"], errors="coerce").astype("Int64").astype(str)
        term = out["years_to_maturity"].map(_format_term)
        out[target] = "curve" + curve + "_yt" + ytype + "_" + term + "y"
        return out
    raise MatrixBuildError(f"unsupported derive_field: {name}")


def _complete_snapshot_symbols(
    df: pd.DataFrame,
    complete: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    snapshot_date_col = str(complete.get("date_col") or date_col or "")
    symbol_col = str(complete.get("symbol_col") or "")
    field = str(complete.get("field") or "")
    required = {snapshot_date_col, symbol_col, field}
    missing = sorted(col for col in required if col not in df.columns)
    if missing:
        raise MatrixBuildError(f"complete_snapshot_symbols missing raw columns: {missing}")
    fill_value = complete.get("fill_value", 0.0)
    dates = pd.DatetimeIndex(pd.to_datetime(df[snapshot_date_col], errors="coerce").dropna().unique()).sort_values()
    symbols = pd.Index(df[symbol_col].dropna().astype(str).drop_duplicates().sort_values())
    base = pd.MultiIndex.from_product([dates, symbols], names=[snapshot_date_col, symbol_col]).to_frame(index=False)
    current = df.copy()
    current[snapshot_date_col] = pd.to_datetime(current[snapshot_date_col], errors="coerce")
    current[symbol_col] = current[symbol_col].astype(str)
    current = current.drop_duplicates([snapshot_date_col, symbol_col], keep="last")
    out = base.merge(current, on=[snapshot_date_col, symbol_col], how="left")
    out[field] = out[field].fillna(fill_value)
    return out


def _format_term(value: object) -> str:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(number):
        return str(value)
    number = float(number)
    return str(int(number)) if number.is_integer() else f"{number:g}"


def _matrix_dates(df: pd.DataFrame) -> pd.DatetimeIndex:
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    return pd.DatetimeIndex(pd.to_datetime(values)).drop_duplicates().sort_values()


def _single_index_by_biz_date(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex):
        out = df.copy()
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index))
        return out
    level = "biz_date" if "biz_date" in df.index.names else df.index.names[-1]
    out = df.copy()
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(level)))
    return out.sort_index()


def _next_version(md_path: Path) -> str:
    if not md_path.exists():
        return "v1"
    text = md_path.read_text(encoding="utf-8")
    match = re.search(r"当前版本:\s*v(\d+)", text)
    if not match:
        return "v1"
    return f"v{int(match.group(1)) + 1}"


def _import_from_script_dir(script_dir: Path, module_name: str) -> Any:
    sys.path.insert(0, str(script_dir))
    try:
        if module_name in sys.modules:
            del sys.modules[module_name]
        return __import__(module_name)
    finally:
        try:
            sys.path.remove(str(script_dir))
        except ValueError:
            pass
