"""Registry-backed matrix build execution.

This module is the single execution surface for raw-to-matrix registry
contracts. Older ``ensure`` entry points and the batch data-pipeline updater
delegate here so contract matching, loading, derived builds and custom builders
do not drift across tools.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from quant_core.matrix import store
from quant_core.matrix.builder import MatrixBuilder
from quant_core.matrix.event_state import sparse_observation_asof_to_calendar
from quant_core.matrix.matrix_governance import is_temp_matrix_name
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.raw_loader import (
    MatrixBuildError,
    load_raw_frame,
)
from quant_core.matrix.raw_loader import (
    apply_derive_field as _apply_derive_field,  # noqa: F401 — 旧私有名 re-export (测试/外部兼容)
)
from quant_core.matrix.raw_loader import (
    apply_loader_ops as _apply_loader_ops,  # noqa: F401
)
from quant_core.matrix.raw_loader import (
    apply_row_filters as _apply_row_filters,  # noqa: F401
)
from quant_core.matrix.raw_loader import (
    complete_snapshot_symbols as _complete_snapshot_symbols,  # noqa: F401
)
from quant_core.matrix.raw_loader import (
    loader_row_filters as _loader_row_filters,  # noqa: F401
)
from quant_core.matrix.raw_loader import (
    read_raw_files as _read_raw_files,  # noqa: F401
)
from quant_core.matrix.sync import MatrixSyncResult, infer_project_root, post_matrix_operation

PLANNED_STATUSES = {"auto_ready", "derived_auto_ready"}


def _storage_exists(path: Path) -> bool:
    """目录式 (新) 或旧单文件 (迁移窗口) 任一存在。"""
    return store.exists(path) or (path.parent / f"{path.name}.parquet").exists()

# ★ 2026-07-02 matrix 管线收束: 全部 custom builder (事件流/行业/日历/universe/多产出/
#   remote 池等) 已迁 matrix/<source>/*.py BaseMatrix 类, executor 不再 import 任何
#   data/pipeline 构建脚本 — 构建统一走 class-first 分派 (resolve_matrix_class)。
#   以下符号保留为空是向后兼容 (plan_matrix_updates fallback / 旧调用方 import 不炸)。
BUILTIN_CUSTOM_CONTRACTS: list[dict[str, Any]] = []
CUSTOM_BUILDER_CONTRACTS: frozenset[str] = frozenset()


def supports_custom_build(contract_id: str) -> bool:
    """Deprecated (2026-07-02): custom builder 白名单已清空 (全部 class 化)。

    build 节缺失的契约能否重建, 现在取决于是否有对应 BaseMatrix 类 —
    用 ``quant_core.matrix.resolve_matrix_class(matrix_name) is not None`` 判断
    (handoff contract_subset 已切换该语义)。本函数恒返回 False, 仅存兼容。
    """
    return contract_id in CUSTOM_BUILDER_CONTRACTS


_EXACT_PLACEHOLDER_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")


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

    平台契约头内置 ``quant_core/matrix/registry_schema.yaml`` (代码资产)。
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
            if build_spec and isinstance(build_spec.get("md_meta"), dict):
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
            path = store.matrix_dir(self.temp_matrix_root, name)
            if _storage_exists(path) and not force:
                return MatrixBuildResult(name=name, status="exists", paths=(path,))
            # class-first: temp matrix 若有 BaseMatrix 类 (matrix/<source>/*.py) → MatrixRunner 重建
            class_result = self._try_class_build(name, force=force)
            if class_result is not None:
                return class_result
            raise MatrixBuildError(
                f"temp matrix {name!r} 缺失且无 BaseMatrix 类; "
                "temp_matrix 必须由 owner class/pipeline 重建, 不走 registry build/ensure"
            )

        path = store.matrix_dir(self.matrix_root, name)
        if _storage_exists(path) and not force:
            return MatrixBuildResult(name=name, status="exists", paths=(path,))

        # ★ class-first 分派: git 层 matrix/<source>/*.py 注册了 BaseMatrix 类 → 走
        #   MatrixRunner (class = 事实源); 未命中则回退 registry 契约路径 (共存迁移)。
        class_result = self._try_class_build(name, force=force)
        if class_result is not None:
            return class_result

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

    def update(
        self,
        name: str,
        *,
        since: str | None = None,
        dry_run: bool = False,
    ) -> MatrixBuildResult:
        """增量更新 (class-first): 从水位起只写新 ann_date 日文件, 历史零变动。

        - 水位 = max(日文件名); ``--since`` 显式覆盖 (重拉尾部窗口用)。
        - 未迁移 (legacy 单文件) / 不存在 → 报错引导 build 或迁移脚本。
        - OV 快照 (无日期轴) 由 execute 增量路径落当日快照文件。
        - registry-only matrix (无 BaseMatrix 类, class 覆盖率 100% 后不应出现) →
          报错引导 build --force。
        """
        import pandas as pd

        root = self.temp_matrix_root if is_temp_matrix_name(name) else self.matrix_root
        matrix_dir = store.matrix_dir(root, name)
        wm = store.watermark(matrix_dir)
        if wm is None:
            if (root / f"{name}.parquet").exists():
                raise MatrixBuildError(
                    f"matrix {name!r} 仍是旧单文件布局, 先跑 "
                    "bin/migrate_matrix_to_daily_dirs.py 迁移后再增量更新"
                )
            raise MatrixBuildError(
                f"matrix {name!r} 不存在, 增量无水位可依; 请先 "
                f"`python -m quant_core.matrix build {name}`"
            )
        effective_since = pd.Timestamp(since) if since else wm

        if dry_run:
            return MatrixBuildResult(
                name=name,
                status="dry_run",
                detail={"watermark": str(wm.date()), "since": str(effective_since.date())},
            )

        try:
            from quant_core.matrix.matrix_class_registry import resolve_matrix_class

            matrix_cls = resolve_matrix_class(name)
        except Exception:  # noqa: BLE001
            matrix_cls = None
        if matrix_cls is None:
            raise MatrixBuildError(
                f"matrix {name!r} 无 BaseMatrix 类, 增量更新不可用; "
                f"全量重建请用 `python -m quant_core.matrix build {name} --force`"
            )

        from quant_core.matrix.runner import MatrixRunner

        runner = MatrixRunner(
            matrix_root=self.matrix_root,
            temp_matrix_root=self.temp_matrix_root,
            project_root=self.project_root,
        )
        result = runner.run(matrix_cls, since=effective_since)
        new_wm = store.watermark(matrix_dir)
        return MatrixBuildResult(
            name=name,
            status="updated" if result.paths else "up_to_date",
            paths=result.paths,
            detail={
                **(result.detail or {}),
                "previous_watermark": str(wm.date()),
                "new_watermark": str(new_wm.date()) if new_wm is not None else None,
                "new_day_files": len(result.paths),
            },
        )

    def _try_class_build(self, name: str, *, force: bool) -> MatrixBuildResult | None:
        """class-first 分派: matrix/<source>/*.py 命中 BaseMatrix 类 → MatrixRunner。

        走 AST 定位快路径 (resolve_matrix_class): 只 import 命中的单个文件, 不执行
        无关 matrix/*.py 的模块代码。未命中 / matrix 目录不存在 / 定位出错 → 返回
        None (回退 registry 契约路径)。
        """
        try:
            from quant_core.matrix.matrix_class_registry import resolve_matrix_class

            matrix_cls = resolve_matrix_class(name)
        except Exception:  # noqa: BLE001 — class 层不可用不应拖垮 registry 路径
            return None
        if matrix_cls is None:
            return None
        from quant_core.matrix.runner import MatrixRunner

        runner = MatrixRunner(
            matrix_root=self.matrix_root,
            temp_matrix_root=self.temp_matrix_root,
            project_root=self.project_root,
        )
        return runner.run(matrix_cls, force=force)

    def run_plan_node(self, node: dict[str, Any], *, execute: bool) -> dict[str, Any]:
        """Execute a data-pipeline-update matrix node through the core executor."""

        code = str(node["code"])
        status = str(node.get("contract_status") or "")
        contract_id = str(node.get("contract_id") or "")
        build_spec = node.get("build_spec")

        # ★ class-first 分派 (与 build() 对齐): 已 class 化的 matrix, 增量更新也必须
        #   走 class 路径 — 否则 data-pipeline-update 会用旧契约/旧脚本配方悄悄覆盖
        #   类产物 (双轨漂移)。dry-run 只报告命中, 不执行。
        class_detail = self._try_class_plan_node(code, execute=execute)
        if class_detail is not None:
            class_detail.setdefault("contract_id", contract_id)
            return class_detail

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

    def _try_class_plan_node(self, code: str, *, execute: bool) -> dict[str, Any] | None:
        """run_plan_node 的 class-first 前置: 命中 BaseMatrix 类 → MatrixRunner 重建。

        未命中 / class 层不可用 → None (回退契约路径)。
        """
        try:
            from quant_core.matrix.matrix_class_registry import resolve_matrix_class

            matrix_cls = resolve_matrix_class(code)
        except Exception:  # noqa: BLE001
            return None
        if matrix_cls is None:
            return None
        # 增量优先 (2026-07 目录式存储): 有水位 → 从水位起只写新日文件;
        # 无水位 (未迁移/首建) → 全量 build。历史日文件零变动 (PIT 物理不可变)。
        root = self.temp_matrix_root if is_temp_matrix_name(code) else self.matrix_root
        wm = store.watermark(store.matrix_dir(root, code))
        if not execute:
            return {
                "status": "dry_run_class",
                "class": matrix_cls.__name__,
                "mode": "incremental" if wm is not None else "full_build",
                "watermark": str(wm.date()) if wm is not None else None,
            }
        from quant_core.matrix.runner import MatrixRunner

        runner = MatrixRunner(
            matrix_root=self.matrix_root,
            temp_matrix_root=self.temp_matrix_root,
            project_root=self.project_root,
        )
        result = runner.run(matrix_cls, since=wm)
        return {
            "status": "done",
            "built_via": "class",
            "mode": "incremental" if wm is not None else "full_build",
            "class": matrix_cls.__name__,
            "paths": [str(path) for path in result.paths],
            "new_day_files": len(result.paths) if wm is not None else None,
            "time_range": self._matrix_time_range(self.matrix_root / f"{code}.parquet"),
        }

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
                "derivation": str(build_spec.get("derivation") or f"{parent_name} * {adj_name}"),
                "transform_desc": (
                    "source_normalized adjusted price derived from parent price matrix "
                    "and daily adjustment-factor matrix"
                ),
                "raw_path": str(self.matrix_root / parent_name),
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
                "derivation": str(build_spec.get("derivation") or f"{parent_name} * {adj_name}"),
                "transform_desc": (
                    "source_normalized adjusted price derived from parent price matrix "
                    "and daily adjustment-factor matrix"
                ),
                "raw_path": str(self.matrix_root / parent_name),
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
        """无 build 节契约的通用兜底 (2026-07-02 起无任何专用分支)。

        全部 custom builder 已迁 matrix/ BaseMatrix 类 — class-first 分派在本方法
        之前命中; 走到这里说明既无 class 也无 build 节, 不可自动构建 (owner 管线
        手跑或补 class), 返回 skipped_unsupported_external。
        """
        if not execute:
            return MatrixBuildResult(
                name=name,
                status="dry_run_external",
                contract_id=contract_id,
                detail={"runner": contract_id},
            )
        return MatrixBuildResult(
            name=name,
            status="skipped_unsupported_external",
            contract_id=contract_id,
            detail={
                "runner": contract_id,
                "hint": "无 BaseMatrix 类且契约无 build 节; 在 matrix/<source>/ 补 class 后重试",
            },
        )


    def _load_raw(
        self,
        *,
        build_spec: dict[str, Any],
        start: pd.Timestamp | None,
        require_files: bool,
    ) -> pd.DataFrame:
        """Thin wrapper — 装载实现已抽到 ``raw_loader.load_raw_frame`` (class-base runner 共用)。"""
        return load_raw_frame(
            build_spec,
            project_root=self.project_root,
            start=start,
            require_files=require_files,
        )

    def _prepare_fields_spec(self, fields_spec: dict[str, Any], *, seen: set[str]) -> dict[str, Any]:
        spec = dict(fields_spec)
        calendar_from = spec.pop("calendar_dates_from_matrix", None)
        if calendar_from:
            self.build(str(calendar_from), _seen=seen)
            df = self._read_matrix(str(calendar_from))
            spec["calendar_dates"] = list(_matrix_dates(df))
        symbols_from = spec.pop("symbols_from_matrix", None)
        if symbols_from:
            self.build(str(symbols_from), _seen=seen)
            df = self._read_matrix(str(symbols_from))
            spec["symbols"] = [str(col) for col in df.columns]
        return spec

    def _read_matrix(self, matrix_name: str) -> pd.DataFrame:
        return MatrixAdapter(
            matrix_root=self.matrix_root,
            code_style="wind",
            auto_update=False,
        ).get_matrix(matrix_name, warn_stale=False)

    def _matrix_time_range(self, matrix_path: Path) -> str | None:
        # matrix_path 可能是目录 (新) / <name>.parquet (旧调用写法) — stem 均为名
        probe = matrix_path.parent / matrix_path.stem
        if not _storage_exists(probe):
            return None
        df = self._read_matrix(matrix_path.stem)
        if df.empty:
            return None
        dates = _matrix_dates(df)
        if dates.empty:
            return None
        return f"{dates.min().date()} - {dates.max().date()}"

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
