"""米筐可配置数据管道。"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import shutil
import tempfile
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, as_completed, wait
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data.pipeline.sources.ricequant.fetcher import RqFetcher
from data.pipeline.sources.ricequant.quota import QuotaManager
from data.pipeline.sources.ricequant.storage import RqStorage
from data.pipeline.sources.ricequant.structurer import RqStructurer

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"
_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "ricequant"
# 运行态日志统一落 logs/ricequant (2026-07-08 从 raw/.quota 迁出)
_PROGRESS_FILE = Path(__file__).resolve().parents[4] / "logs" / "ricequant" / ".quota" / "fetch_progress.json"
FACTOR_CATEGORY_DATASET_ROOT = "cn_cs_factor_1d"
FACTOR_CHUNK_DATASET_ROOT = "cn_cs_factor_all_1d_chunk1000"
FACTOR_ALL_DATASET_ROOT = FACTOR_CATEGORY_DATASET_ROOT
DEPRECATED_FACTOR_ALL_DATASET_ROOTS = {"cn_cs_factor_all_1d"}
# 因子分类年度宽表流式重写时, 每批 (= 每行组) 解码后的体积上限; 行数按列数换算
FACTOR_WRITE_BATCH_BYTES = 512 * 1024 * 1024


def _conform_record_batch(batch: pa.RecordBatch, target: pa.Schema) -> pa.RecordBatch:
    """把 batch 对齐到目标 schema: 按目标列序取列、缺列补空、类型不符则转换。"""
    if batch.schema.equals(target, check_metadata=False):
        return batch
    names = batch.schema.names
    arrays = []
    for field in target:
        if field.name in names:
            arr = batch.column(names.index(field.name))
            if arr.type != field.type:
                arr = arr.cast(field.type, safe=False)
        else:
            arr = pa.nulls(batch.num_rows, type=field.type)
        arrays.append(arr)
    return pa.RecordBatch.from_arrays(arrays, schema=target)


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


def _col_info(df) -> dict | None:
    """计算 DataFrame 的列级摘要 (用于进度追踪)。"""
    if df is None or df.empty:
        return None
    cols = sorted(df.columns.tolist())
    col_hash = hashlib.sha256(",".join(cols).encode()).hexdigest()[:8]
    return {"col_count": len(cols), "col_hash": col_hash}


def _fetch_factor_batch_process(task: dict[str, Any]) -> dict[str, Any]:
    """进程池 worker: 初始化独立 RQ 连接，拉取并写入单个代码 batch。"""
    batch_idx = int(task["batch_idx"])
    dataset_root = str(task["dataset_root"])
    chunk_idx = int(task["chunk_idx"])
    year = int(task["year"])
    batch = list(task["batch"])
    fields = list(task["fields"])
    part_path = Path(task["part_path"])

    quota = QuotaManager()
    storage = RqStorage(Path(task["cache_root"]))
    structurer = RqStructurer()

    if quota.should_stop():
        return {"batch_idx": batch_idx, "quota_stopped": True}

    batch_error: str | None = None
    for _ in range(5):
        try:
            df = quota.rq.get_factor(
                batch,
                start_date=str(task["start_date"]),
                end_date=str(task["end_date"]),
                factor=fields,
                expect_df=True,
            )
            if df is None or (hasattr(df, "empty") and df.empty):
                return {"batch_idx": batch_idx, "rows": 0, "empty": True}

            df = structurer.structure(df)
            if df.empty:
                return {"batch_idx": batch_idx, "rows": 0, "empty": True}

            df_bytes = df.memory_usage(deep=True).sum()
            quota.record("get_factor", dataset_root, len(batch), len(df), int(df_bytes))
            saved = storage._write_parquet(
                df,
                part_path,
                ["secu_code", "date"],
                write_mode=str(task.get("write_mode", "replace")),
            )
            return {"batch_idx": batch_idx, "rows": saved, "part": 1}
        except Exception as e:
            try:
                if quota.check_network_error(e):
                    continue
            except SystemExit:
                return {"batch_idx": batch_idx, "error": f"network_error_limit: {e}"}
            if quota.is_quota_error(e):
                if quota.handle_api_quota_error():
                    continue
                return {"batch_idx": batch_idx, "quota_stopped": True}
            batch_error = str(e)
            logger.warning(
                "%s chunk_%04d %s batch_%04d error: %s",
                dataset_root,
                chunk_idx,
                year,
                batch_idx,
                e,
            )
            break

    return {"batch_idx": batch_idx, "error": batch_error or "unknown batch error"}


def _import_rq_parallel():
    """导入多账号并发基建 (agent/skills/data/ricequant/scripts/rq_parallel.py)。"""
    from data.pipeline.sources.ricequant.quota import _ensure_paths

    _ensure_paths()
    import rq_parallel

    return rq_parallel


def _factor_subtask_process(task: dict[str, Any]) -> dict[str, Any]:
    """子任务池 worker: (category, year, field_group, code_batch) 粒度取数落 part。

    与 _fetch_factor_batch_process 的差异 (subtask 调度专用):
    1. QuotaManager 走 rq_parallel.get_worker_quota() 池级单例
       (initializer 账号绑定 + 整池复用连接, 消除 per-task 重连 churn);
    2. part 文件已存在 → 直接跳过 (稳定 run 目录断点续传);
    3. part 经 _write_parquet(replace) 原子落盘 (tmp → os.replace), 存在即有效。
    """
    ident = {
        "task_idx": int(task["task_idx"]),
        "category": str(task["category"]),
        "year": int(task["year"]),
        "group_idx": int(task["group_idx"]),
        "batch_idx": int(task["batch_idx"]),
    }
    part_path = Path(task["part_path"])
    if part_path.exists():
        return {**ident, "rows": 0, "part": 1, "skipped": True}

    rq_parallel = _import_rq_parallel()
    quota = rq_parallel.get_worker_quota()
    storage = RqStorage(Path(task["cache_root"]))
    structurer = RqStructurer()

    if quota.should_stop():
        return {**ident, "quota_stopped": True}

    dataset = str(task["dataset"])
    batch = list(task["batch"])
    fields = list(task["fields"])

    batch_error: str | None = None
    for _ in range(5):
        try:
            df = quota.rq.get_factor(
                batch,
                start_date=str(task["start_date"]),
                end_date=str(task["end_date"]),
                factor=fields,
                expect_df=True,
            )
            if df is None or (hasattr(df, "empty") and df.empty):
                return {**ident, "rows": 0, "empty": True}

            df = structurer.structure(df)
            if df.empty:
                return {**ident, "rows": 0, "empty": True}

            df_bytes = df.memory_usage(deep=True).sum()
            quota.record("get_factor", dataset, len(batch), len(df), int(df_bytes))
            saved = storage._write_parquet(
                df,
                part_path,
                ["secu_code", "date"],
                write_mode="replace",
            )
            return {**ident, "rows": saved, "part": 1}
        except Exception as e:
            try:
                if quota.check_network_error(e):
                    continue
            except SystemExit:
                return {**ident, "error": f"network_error_limit: {e}"}
            if quota.is_quota_error(e):
                if quota.handle_api_quota_error():
                    continue
                return {**ident, "quota_stopped": True}
            batch_error = str(e)
            logger.warning(
                "%s %s group_%04d batch_%04d error: %s",
                dataset,
                ident["year"],
                ident["group_idx"],
                ident["batch_idx"],
                e,
            )
            break

    return {**ident, "error": batch_error or "unknown batch error"}


def _download_factor_category_year_process(task: dict[str, Any]) -> dict[str, Any]:
    """分类级 worker: 一个进程只写一个 cn_cs_factor_1d/<category>/<year> 分区。"""
    category = str(task["category"])
    year = int(task["year"])
    try:
        pipeline = RqPipeline()
        result = pipeline._download_factor_category_year(
            dataset_root=str(task["dataset_root"]),
            category=category,
            year=year,
            fields=list(task["fields"]),
            codes=list(task["codes"]),
            start_date=str(task["start_date"]),
            end_date=str(task["end_date"]),
            field_chunk_size=int(task["field_chunk_size"]),
            code_batch_size=int(task["code_batch_size"]),
            workers=int(task["workers"]),
            replace=bool(task["replace"]),
            sync_state=False,
        )
        return {
            "category": category,
            "year": year,
            **result,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("cn_cs_factor_1d/%s %s 并行 worker 失败", category, year)
        return {"category": category, "year": year, "error": str(exc)}


class RqPipeline:
    """可配置米筐数据管道。

    用法:
        pipeline = RqPipeline()
        pipeline.run_dataset("cn_cs_quote_1d", years=[2025])
        pipeline.run_dataset("cn_cs_fin/cf/ALL", force=True, replace=True)  # 字段扩展
        pipeline.run_phase(1)
        pipeline.run_all()
        pipeline.update_dataset("cn_cs_quote_1d")
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.cfg = config or _load_config()
        self.quota = QuotaManager()
        self.storage = RqStorage(_CACHE_ROOT)
        self.structurer = RqStructurer()
        self.fetcher = RqFetcher(self.quota, self.structurer)
        self._progress = None

    @property
    def progress(self) -> dict:
        if self._progress is None:
            self._progress = self._load_progress()
        return self._progress

    def _register_declaration(self, name: str, ds_cfg: dict) -> None:
        """生产配置驱动注册: 拉取落地后把消费侧声明 upsert 入统一状态库 raw_registry。

        单向流 config.yaml → 库, 消除生产配置与消费注册的字段漂移;
        已有条目的人工标注 (tags/description/exchange) 由 upsert 保留。
        注册失败只 warning, 不阻塞拉取主流程。
        """
        try:
            date_col = ds_cfg.get("date_col") or "date"
            dedup = list(ds_cfg.get("dedup_keys") or ())
            asset_col = next((k for k in dedup if k != date_col), "")
            spec = {
                "source": "ricequant",
                "backend": "parquet",
                "cache_dir": f"ricequant/{name}",
                "date_col": date_col,
                "asset_col": asset_col,
                "unique_key": dedup,
                "table": "rq_" + name.replace("/", "_").lower(),
                "partition_pattern": ds_cfg.get(
                    "partition_pattern", "{year}.parquet"
                ),
            }
            from quant_core.state_index.registry_sync import upsert_raw_dataset

            action = upsert_raw_dataset("rq_" + name.replace("/", "_").lower(), spec)
            logger.info("%s: raw_registry 声明已注册 (%s)", name, action)
        except Exception as exc:  # noqa: BLE001 — 注册失败不阻塞拉取
            logger.warning("%s: raw_registry 注册失败 (拉取不受影响): %s", name, exc)

    def register_all_declarations(self) -> dict:
        """全量对账: config.yaml 全部 datasets 声明刷入统一状态库 (初始化/漂移修复)。"""
        results = {"created": 0, "updated": 0, "failed": []}
        for name in sorted(self.cfg.get("datasets", {})):
            try:
                ds_cfg = self.resolve_dataset_config(name)
                date_col = ds_cfg.get("date_col") or "date"
                dedup = list(ds_cfg.get("dedup_keys") or ())
                from quant_core.state_index.registry_sync import upsert_raw_dataset

                action = upsert_raw_dataset("rq_" + name.replace("/", "_").lower(), {
                    "source": "ricequant",
                    "backend": "parquet",
                    "cache_dir": f"ricequant/{name}",
                    "date_col": date_col,
                    "asset_col": next((k for k in dedup if k != date_col), ""),
                    "unique_key": dedup,
                    "table": "rq_" + name.replace("/", "_").lower(),
                    "partition_pattern": ds_cfg.get(
                        "partition_pattern", "{year}.parquet"
                    ),
                })
                results[action] += 1
            except Exception as exc:  # noqa: BLE001
                results["failed"].append(f"{name}: {exc}")
        return results

    def resolve_dataset_config(self, name: str) -> dict:
        """合并数据集配置与全局默认值, 处理 inherit_fields_from。"""
        datasets = self.cfg.get("datasets", {})
        if name not in datasets:
            raise KeyError(f"未知数据集: {name}")
        ds = datasets[name].copy()
        for key, val in self.cfg.get("defaults", {}).items():
            ds.setdefault(key, val)
        ds["name"] = name
        if ds.get("inherit_fields_from"):
            parent = ds["inherit_fields_from"]
            if parent in datasets and datasets[parent].get("fields"):
                ds["fields"] = list(datasets[parent]["fields"])
        return ds

    def _update_date_col(self, ds_cfg: dict) -> str | None:
        """返回增量水位列。PIT/季度类默认用 info_date。"""
        raw_cfg = self.cfg.get("datasets", {}).get(ds_cfg.get("name", ""), {})
        mode = ds_cfg.get("mode")
        raw_dedup_keys = set(raw_cfg.get("dedup_keys") or ())

        if "date_col" in raw_cfg:
            return raw_cfg.get("date_col")

        if mode in {"E", "Eq"}:
            return "info_date"

        if mode in {"A", "C", "F", "G"}:
            return ds_cfg.get("date_col", "date")

        if mode == "D":
            for candidate in ("date", "trade_date", "info_date", "ex_dividend_date"):
                if candidate in raw_dedup_keys:
                    return candidate
            return None

        date_col = ds_cfg.get("date_col")
        if date_col:
            return date_col
        dedup_keys = set(ds_cfg.get("dedup_keys") or ())
        if mode in {"E", "Eq"} and "info_date" in dedup_keys:
            return "info_date"
        return None

    def _trading_day_incremental_start(
        self,
        last_date: str,
        *,
        overlap_days: int,
        market: str = "cn",
    ) -> str:
        """按交易日回看 overlap_days；本地日历不可用时降级为自然日。"""
        try:
            cal_path = self.storage.cache_root / "trading_calendar" / "calendar.parquet"
            cal = pd.read_parquet(cal_path, columns=["market", "trading_date"])
            cal = cal[cal["market"].astype(str) == market]
            dates = pd.to_datetime(cal["trading_date"], errors="coerce").dropna().dt.date
            dates = sorted(set(dates.tolist()))
            if not dates:
                raise ValueError(f"empty trading calendar for market={market}")
            last = date.fromisoformat(str(last_date)[:10])
            pos = None
            for i in range(len(dates) - 1, -1, -1):
                if dates[i] <= last:
                    pos = i
                    break
            if pos is None:
                return dates[0].isoformat()
            return dates[max(0, pos - overlap_days)].isoformat()
        except Exception as e:
            logger.warning("交易日回看失败，降级为自然日: %s", e)
            return (date.fromisoformat(str(last_date)[:10]) - timedelta(days=overlap_days)).isoformat()

    def run_dataset(self, name: str,
                    years: list[int] | None = None,
                    force: bool = False,
                    replace: bool = False,
                    incremental_start: str | None = None) -> dict:
        """运行单个数据集的管道。

        Args:
            force: 跳过进度检查，重新拉取已完成的年份
            replace: 覆写模式，不与已有数据 merge (用于字段扩展/schema 修正)
            incremental_start: 增量起始日期
        """
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "A")
        dedup_keys = ds_cfg.get("dedup_keys")
        date_col = self._update_date_col(ds_cfg)
        ds_cfg["date_col"] = date_col
        if ds_cfg.get("partition_granularity") == "month":
            dataset_dir = self.storage.cache_root / name
            ds_cfg["_existing_partition_files"] = (
                {path.name for path in dataset_dir.glob("*.parquet")}
                if dataset_dir.exists()
                else set()
            )
            ds_cfg["_force"] = bool(force)
        write_mode = "replace" if replace else "merge"

        def skip_check(dataset, year):
            if force:
                return False
            if year is None:
                return self._is_dataset_done(dataset)
            if ds_cfg.get("skip_existing_schema") and ds_cfg.get("fields"):
                if self._dataset_year_has_fields(dataset, int(year), list(ds_cfg["fields"])):
                    return True
                return False
            return self._is_dataset_year_done(dataset, year)

        total_rows = 0

        for result in self.fetcher.fetch(name, ds_cfg, years=years, skip_check=skip_check,
                                          incremental_start=incremental_start):
            if result.df.empty:
                if result.year is not None and result.metadata.get("empty_year"):
                    self._mark_year_done(name, result.year, 0, 0, ds_cfg)
                continue

            key = result.year
            ci = _col_info(result.df)

            partition_filename = result.metadata.get("partition_filename")
            if partition_filename:
                partition_write_mode = (
                    "replace"
                    if result.metadata.get("full_partition")
                    else write_mode
                )
                saved = self.storage.save(
                    result.df,
                    name,
                    dedup_keys,
                    filename=str(partition_filename),
                    write_mode=partition_write_mode,
                )
                total_rows += saved
                mb = result.df.memory_usage(deep=True).sum() / 1024 / 1024
                logger.info(
                    "%s %s: %d rows, %.1f MB",
                    name,
                    partition_filename,
                    saved,
                    mb,
                )
                continue

            if mode in ("C",):
                saved = self.storage.save(result.df, name, dedup_keys, year=key, write_mode=write_mode)
                total_rows += saved
                if saved > 0 and key is not None:
                    mb = result.df.memory_usage(deep=True).sum() / 1024 / 1024
                    self._mark_year_done(name, key, saved, mb, ds_cfg, ci)
                    logger.info("%s %s: %d rows, %.1f MB", name, key, saved, mb)
            elif mode in ("D",):
                d_col = result.metadata.get("date_col") or date_col
                if d_col and d_col in result.df.columns:
                    saved = self.storage.save_by_year(result.df, name, d_col, dedup_keys, write_mode=write_mode)
                else:
                    saved = self.storage.save(result.df, name, dedup_keys, write_mode=write_mode)
                total_rows += saved
            elif mode in ("B", "custom") and result.metadata.get("snapshot"):
                filename = result.metadata.get("filename") or ds_cfg.get("storage_filename") or "snapshot.parquet"
                saved = self.storage.save(result.df, name, dedup_keys, filename=filename, write_mode=write_mode)
                total_rows += saved
                if saved > 0:
                    self._mark_dataset_done(name, saved, ds_cfg)
                    logger.info("%s snapshot: %d rows", name, saved)
            else:
                saved = self.storage.save(result.df, name, dedup_keys, year=key, write_mode=write_mode)
                total_rows += saved
                if saved > 0 and key is not None:
                    mb = result.df.memory_usage(deep=True).sum() / 1024 / 1024
                    self._mark_year_done(name, key, saved, mb, ds_cfg, ci)

        self._register_declaration(name, ds_cfg)
        return {"dataset": name, "rows": total_rows}

    def run_phase(self, phase_num: int | str, force: bool = False, replace: bool = False) -> dict:
        """运行一个 phase 中的全部数据集。"""
        phase_cfg = self._get_phase(phase_num)
        if not phase_cfg:
            logger.error("未找到 Phase %s", phase_num)
            return {"phase": phase_num, "error": "not found"}

        results = []
        phase_name = phase_cfg.get("name", str(phase_num))
        logger.info("Phase %s: %s (%d 数据集)", phase_num, phase_name, len(phase_cfg.get("datasets", [])))

        quota_stopped = False
        for ds_name in phase_cfg.get("datasets", []):
            if self.quota.should_stop():
                logger.warning("配额耗尽，Phase %s 中断", phase_num)
                quota_stopped = True
                break
            logger.info("  → %s", ds_name)
            result = self.run_dataset(ds_name, force=force, replace=replace)
            results.append(result)

        return {"phase": phase_num, "name": phase_name, "datasets": results,
                "quota_stopped": quota_stopped}

    def run_all(self, force: bool = False, replace: bool = False) -> dict:
        """运行全部 phase。"""
        results = []
        for phase in self.cfg.get("phases", []):
            if self.quota.should_stop():
                break
            result = self.run_phase(phase["phase_num"], force=force, replace=replace)
            results.append(result)
        return {"phases": results}

    def update_dataset(self, name: str) -> dict:
        """增量更新: 检测缺失数据，最小化拉取量 + schema 一致性检查。"""
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "A")

        if mode == "B":
            return self.run_dataset(name, force=True)

        if ds_cfg.get("partition_granularity") == "month":
            start_year = int(ds_cfg.get("start_year", date.today().year))
            end_year = min(
                int(ds_cfg.get("end_year", date.today().year)),
                date.today().year,
            )
            # run_dataset 会跳过已落地的封闭月份，只完整替换当前开放月。
            # 不传 force / incremental_start，避免一次日常更新重拉全部历史月，
            # 也避免用半月结果覆盖完整月分区。
            return self.run_dataset(
                name,
                years=list(range(start_year, end_year + 1)),
            )

        if mode in ("D",) and not self._update_date_col(ds_cfg):
            return self.run_dataset(name)

        # Schema 一致性检查
        cached_years = self.storage.get_cached_years(name)
        if cached_years and not ds_cfg.get("allow_schema_drift", False):
            schemas = {}
            for y in cached_years:
                info = self.storage.get_schema_info(name, y)
                if info:
                    schemas[y] = info["col_count"]
            col_counts = set(schemas.values())
            if len(col_counts) > 1:
                logger.warning(
                    "%s: Schema 不一致! 列数分布: %s → 建议 --force --replace 重拉",
                    name, {y: c for y, c in schemas.items() if c != max(col_counts)})

        date_col = self._update_date_col(ds_cfg)
        start_year = ds_cfg.get("start_year", 2005)
        current_year = date.today().year
        end_year = ds_cfg.get("end_year", current_year)

        all_years = set(range(start_year, end_year + 1))
        missing_years = sorted(all_years - set(cached_years))

        incremental_start = None
        last_date = self.storage.get_last_date(name, date_col) if date_col else None
        if last_date and (current_year in cached_years or not cached_years):
            overlap_days = int(self.cfg.get("update", {}).get("overlap_trading_days", 3))
            market = ds_cfg.get("calendar_market", "cn")
            incremental_start = self._trading_day_incremental_start(
                last_date,
                overlap_days=overlap_days,
                market=market,
            )
            logger.info(
                "%s: 增量从 %s 起步 (%d 个交易日回看, last_date=%s, date_col=%s)",
                name,
                incremental_start,
                overlap_days,
                last_date,
                date_col,
            )

        if incremental_start:
            years_to_fetch = [current_year]
        else:
            years_to_fetch = missing_years.copy()
            if current_year not in years_to_fetch:
                years_to_fetch.append(current_year)

        # 财报类 (mode E) 必须覆盖 当年-1 以拉到跨年披露的年报
        # 例如 2025 年报 (报告期 2025q4) 在 2026-04 才披露, 但 get_pit_financials_ex
        # 按 start_quarter/end_quarter 圈定, 若只拉 2026 就漏掉 2025q4
        if mode == "E" and (current_year - 1) not in years_to_fetch:
            years_to_fetch.append(current_year - 1)
            logger.info("%s: mode=E 财报跨年补拉 %d (覆盖跨年披露)", name, current_year - 1)

        years_to_fetch = sorted(set(years_to_fetch))

        if not years_to_fetch and not incremental_start:
            logger.info("%s: 已是最新", name)
            self._register_declaration(name, ds_cfg)
            return {"dataset": name, "rows": 0, "status": "up_to_date"}

        logger.info("%s: 增量更新 %d 个年份: %s", name, len(years_to_fetch), years_to_fetch)
        return self.run_dataset(name, years=years_to_fetch, force=True,
                                incremental_start=incremental_start)

    def backfill_fields(
        self,
        name: str,
        fields: list[str],
        *,
        years: list[int] | None = None,
        force: bool = False,
        overwrite_fields: bool = False,
    ) -> dict:
        """字段侧历史补全: 只拉指定字段, 按主键并回已有年度 parquet。

        适用场景: `get_factor` 这类宽表已按需落库, 后续只新增少量指标。
        与 `run --force --replace` 不同, 本方法不会重拉数据集中已注册的所有字段。
        """
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "A")
        if mode != "A":
            raise ValueError(f"{name}: backfill-fields 当前仅支持 mode=A 年度分区数据集")
        registered_fields = set(ds_cfg.get("fields") or ())
        requested = [field.strip() for field in fields if field.strip()]
        if not requested:
            raise ValueError("fields 不能为空")
        unregistered = sorted(set(requested) - registered_fields)
        if unregistered:
            raise ValueError(f"{name}: 字段未在 config.yaml 注册: {unregistered}")

        date_col = ds_cfg.get("date_col", "date")
        asset_col = ds_cfg.get("asset_col", "secu_code")
        dedup_keys = ds_cfg.get("dedup_keys") or [asset_col, date_col]
        for col in dedup_keys:
            if not col:
                raise ValueError(f"{name}: dedup key 为空, 无法执行字段合并")

        if years is None:
            start_year = ds_cfg.get("start_year", 2005)
            end_year = ds_cfg.get("end_year", date.today().year)
            years = list(range(start_year, end_year + 1))

        year_status: dict[int, dict[str, Any]] = {}

        def skip_check(dataset, year):
            if force:
                return False
            if year is None:
                return False
            info = self.storage.get_schema_info(dataset, year)
            if info and all(field in info.get("columns", []) for field in requested):
                year_status[int(year)] = {"status": "skipped_existing", "rows": 0}
                return True
            return False

        fetch_cfg = ds_cfg.copy()
        fetch_cfg["fields"] = requested
        total_rows = 0
        for result in self.fetcher.fetch(name, fetch_cfg, years=years, skip_check=skip_check):
            if result.year is None:
                continue
            if result.df.empty:
                year_status[int(result.year)] = {"status": "empty", "rows": 0}
                continue
            rows = self.storage.merge_fields_by_key(
                result.df,
                name,
                list(dedup_keys),
                requested,
                year=int(result.year),
                overwrite=overwrite_fields,
            )
            total_rows += rows
            year_status[int(result.year)] = {"status": "merged", "rows": rows}
            self._mark_field_backfill_done(name, int(result.year), requested, rows)
            logger.info("%s %s: 字段补全 %s, merged_rows=%d", name, result.year, requested, rows)

        return {
            "dataset": name,
            "fields": requested,
            "years": sorted(year_status),
            "rows": total_rows,
            "year_status": {str(k): v for k, v in sorted(year_status.items())},
        }

    def backfill_wide_columns(
        self,
        name: str,
        *,
        years: list[int] | None = None,
        target_year: int | None = None,
        columns: list[str] | None = None,
        batch_size: int | None = None,
        overwrite: bool = False,
        dry_run: bool = False,
    ) -> dict:
        """宽表按列增量补齐年度 schema。

        适用形态: 年度 parquet 为 `date + 多个资产代码列`，例如 RQData 风险模型表。
        默认目标 schema 是现有年度 schema 的列名并集；每年只请求缺失资产列。
        """
        ds_cfg = self.resolve_dataset_config(name)
        if ds_cfg.get("mode", "A") != "A":
            raise ValueError(f"{name}: backfill-wide-columns 当前仅支持 mode=A 年度分区数据集")

        date_col = self._update_date_col(ds_cfg) or ds_cfg.get("date_col") or "date"
        cached_years = self.storage.get_cached_years(name)
        if not cached_years:
            raise ValueError(f"{name}: 未找到年度 parquet 分区")

        if years is None:
            years = cached_years
        else:
            years = sorted({int(year) for year in years})

        schema_by_year: dict[int, set[str]] = {}
        for year in cached_years:
            info = self.storage.get_schema_info(name, int(year))
            if info:
                schema_by_year[int(year)] = set(info.get("columns") or [])
        if not schema_by_year:
            raise ValueError(f"{name}: 无法读取年度 schema")

        if columns:
            target_cols = {col.strip() for col in columns if col.strip()}
        elif target_year is not None:
            if int(target_year) not in schema_by_year:
                raise ValueError(f"{name}: target_year={target_year} 无 schema")
            target_cols = set(schema_by_year[int(target_year)])
        else:
            target_cols = set().union(*schema_by_year.values())
        target_cols.add(date_col)
        target_data_cols = sorted(target_cols - {date_col})

        total_rows = 0
        total_requested_columns = 0
        year_status: dict[int, dict[str, Any]] = {}

        for year in years:
            if year not in schema_by_year:
                year_status[year] = {"status": "missing_year", "requested_columns": 0, "rows": 0}
                continue
            missing_cols = sorted(target_cols - schema_by_year[year] - {date_col})
            if not missing_cols:
                year_status[year] = {"status": "up_to_date", "requested_columns": 0, "rows": 0}
                continue
            if dry_run:
                year_status[year] = {
                    "status": "dry_run",
                    "requested_columns": len(missing_cols),
                    "rows": 0,
                }
                total_requested_columns += len(missing_cols)
                continue
            if self.quota.should_stop():
                year_status[year] = {
                    "status": "quota_stopped",
                    "requested_columns": len(missing_cols),
                    "rows": 0,
                }
                break

            fetch_cfg = ds_cfg.copy()
            fetch_cfg["date_col"] = date_col
            fetch_cfg["_codes"] = missing_cols
            if batch_size:
                fetch_cfg["batch_size"] = batch_size

            parts = []
            for result in self.fetcher.fetch(name, fetch_cfg, years=[year], skip_check=None):
                if result.df is not None and not result.df.empty:
                    parts.append(result.df)
            incoming = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
            rows = self.storage.merge_wide_columns_by_date(
                incoming,
                name,
                missing_cols,
                year=year,
                date_col=date_col,
                overwrite=overwrite,
            )
            total_rows += rows
            total_requested_columns += len(missing_cols)
            year_status[year] = {
                "status": "merged",
                "requested_columns": len(missing_cols),
                "returned_columns": len([col for col in missing_cols if col in incoming.columns]),
                "rows": rows,
            }
            self._mark_wide_column_backfill_done(name, year, missing_cols, rows)
            logger.info(
                "%s %s: 宽表缺列回填 requested=%d returned=%d rows=%d",
                name,
                year,
                len(missing_cols),
                year_status[year]["returned_columns"],
                rows,
            )

        return {
            "dataset": name,
            "date_col": date_col,
            "target_columns": len(target_cols),
            "target_data_columns": len(target_data_cols),
            "requested_columns": total_requested_columns,
            "rows": total_rows,
            "dry_run": dry_run,
            "year_status": {str(k): v for k, v in sorted(year_status.items())},
        }

    def run_all_factors(
        self,
        *,
        years: list[int] | None = None,
        start_year: int = 2010,
        end_year: int | None = None,
        field_chunk_size: int = 1000,
        code_batch_size: int = 200,
        dataset_root: str = FACTOR_ALL_DATASET_ROOT,
        layout: str = "auto",
        categories: list[str] | None = None,
        limit_categories: int | None = None,
        limit_chunks: int | None = None,
        force: bool = False,
        workers: int = 1,
        category_workers: int = 4,
        scheduler: str = "subtask",
        pool_workers: int = 0,
    ) -> dict:
        """下载米筐 get_factor 全量 A 股日频因子。

        默认按 `cn_cs_factor_1d/<category>/{year}.parquet` 分类维护；
        显式 `layout=chunk` 时保留旧 chunk 根目录兼容续跑。

        scheduler:
        - subtask (默认): (category, year, field_group, code_batch) 子任务展平进任务池,
          worker 只写 part, 父进程单写者流式合并 (负载均衡 + 账号绑定)
        - category: 旧路径, 整分类分进程 (workers / category_workers 生效)
        """
        if field_chunk_size <= 0:
            raise ValueError("field_chunk_size 必须大于 0")
        if code_batch_size <= 0:
            raise ValueError("code_batch_size 必须大于 0")
        if workers <= 0:
            raise ValueError("workers 必须大于 0")
        if category_workers <= 0:
            raise ValueError("category_workers 必须大于 0")
        scheduler = self._normalise_factor_scheduler(scheduler)
        dataset_root = str(dataset_root).strip().strip("/")
        factor_layout = self._resolve_factor_all_layout(dataset_root, layout)
        if factor_layout == "category":
            return self._run_all_factor_categories(
                years=years,
                start_year=start_year,
                end_year=end_year,
                field_chunk_size=field_chunk_size,
                code_batch_size=code_batch_size,
                dataset_root=dataset_root,
                categories=categories,
                limit_categories=limit_categories,
                force=force,
                workers=workers,
                category_workers=category_workers,
                scheduler=scheduler,
                pool_workers=pool_workers,
            )
        if scheduler == "subtask":
            logger.info("chunk 布局不支持 subtask 调度, 沿用旧 chunk 下载路径 (workers=%d)", workers)
        if dataset_root in DEPRECATED_FACTOR_ALL_DATASET_ROOTS:
            raise ValueError(
                f"{dataset_root} 已废弃并禁止写入；全量因子续跑必须使用 {FACTOR_CATEGORY_DATASET_ROOT}"
            )
        if not dataset_root:
            raise ValueError("dataset_root 不能为空")

        end_year = end_year or date.today().year
        if years is None:
            years = list(range(end_year, start_year - 1, -1))
        else:
            years = sorted({int(y) for y in years}, reverse=True)

        factors = sorted(str(f) for f in self.quota.rq.get_all_factor_names())
        chunks = [
            factors[i: i + field_chunk_size]
            for i in range(0, len(factors), field_chunk_size)
        ]
        if limit_chunks is not None:
            chunks = chunks[:limit_chunks]

        self._write_factor_all_manifest(
            dataset_root=dataset_root,
            factors=factors,
            field_chunk_size=field_chunk_size,
            code_batch_size=code_batch_size,
            workers=workers,
            years=years,
            chunks=chunks,
        )

        summary: dict[str, Any] = {
            "dataset_root": dataset_root,
            "factor_count": len(factors),
            "field_chunk_size": field_chunk_size,
            "chunk_count": len(chunks),
            "workers": workers,
            "years": years,
            "completed": [],
            "skipped": [],
            "empty": [],
            "errors": [],
            "quota_stopped": False,
        }

        for year in years:
            if self.quota.should_stop():
                summary["quota_stopped"] = True
                break

            codes = self._get_factor_year_codes(year)
            if not codes:
                summary["errors"].append({"year": year, "error": "empty_year_universe"})
                logger.warning("%s %s: 年度有效股票池为空，跳过", dataset_root, year)
                continue
            logger.info("%s %s: year_universe=%d stocks", dataset_root, year, len(codes))

            failed = False
            for chunk_idx, fields in enumerate(chunks):
                if self.quota.should_stop():
                    summary["quota_stopped"] = True
                    break

                chunk_name = f"{dataset_root}/chunk_{chunk_idx:04d}"
                if not force and self._factor_chunk_year_complete(
                    dataset_root,
                    chunk_idx,
                    year,
                    fields,
                    expected_code_count=len(codes),
                ):
                    summary["skipped"].append({"dataset": chunk_name, "year": year})
                    continue

                logger.info(
                    "%s %s: chunk %04d/%04d fields=%d (%s ... %s)",
                    dataset_root,
                    year,
                    chunk_idx + 1,
                    len(chunks),
                    len(fields),
                    fields[0],
                    fields[-1],
                )
                result = self._download_factor_chunk_year_parts(
                    dataset_root=dataset_root,
                    chunk_idx=chunk_idx,
                    year=year,
                    fields=fields,
                    codes=codes,
                    code_batch_size=code_batch_size,
                    force=force,
                    workers=workers,
                )
                entry = {
                    "dataset": chunk_name,
                    "year": year,
                    "rows": result.get("rows", 0),
                    "parts": result.get("parts", 0),
                    "skipped_parts": result.get("skipped_parts", 0),
                }
                if result.get("error"):
                    entry["error"] = result["error"]
                    summary["errors"].append(entry)
                    summary["quota_stopped"] = bool(result.get("quota_stopped"))
                    failed = True
                    break
                if result.get("quota_stopped"):
                    summary["quota_stopped"] = True
                    if result.get("rows", 0) > 0:
                        summary["completed"].append(entry)
                    break
                if result.get("rows", 0) > 0 or result.get("parts", 0) > 0:
                    summary["completed"].append(entry)
                else:
                    summary["empty"].append(entry)

            if failed or summary["quota_stopped"]:
                break

        return summary

    def update_all_factors(
        self,
        *,
        years: list[int] | None = None,
        field_chunk_size: int = 1000,
        code_batch_size: int = 200,
        dataset_root: str = FACTOR_ALL_DATASET_ROOT,
        layout: str = "auto",
        categories: list[str] | None = None,
        limit_categories: int | None = None,
        limit_chunks: int | None = None,
        workers: int = 1,
        category_workers: int = 4,
        scheduler: str = "subtask",
        pool_workers: int = 0,
    ) -> dict:
        """增量刷新米筐 get_factor 全量 A 股日频因子。

        默认按因子分类年度宽表的最大 date 计算尾部缺口；显式
        `layout=chunk` 时沿用旧 stockpart 增量逻辑。
        scheduler 语义同 run_all_factors (默认 subtask 子任务池)。
        """
        if field_chunk_size <= 0:
            raise ValueError("field_chunk_size 必须大于 0")
        if code_batch_size <= 0:
            raise ValueError("code_batch_size 必须大于 0")
        if workers <= 0:
            raise ValueError("workers 必须大于 0")
        if category_workers <= 0:
            raise ValueError("category_workers 必须大于 0")
        scheduler = self._normalise_factor_scheduler(scheduler)
        dataset_root = str(dataset_root).strip().strip("/")
        factor_layout = self._resolve_factor_all_layout(dataset_root, layout)
        if factor_layout == "category":
            return self._update_factor_categories(
                years=years,
                field_chunk_size=field_chunk_size,
                code_batch_size=code_batch_size,
                dataset_root=dataset_root,
                categories=categories,
                limit_categories=limit_categories,
                workers=workers,
                category_workers=category_workers,
                scheduler=scheduler,
                pool_workers=pool_workers,
            )
        if scheduler == "subtask":
            logger.info("chunk 布局不支持 subtask 调度, 沿用旧 stockpart 增量路径 (workers=%d)", workers)
        if dataset_root in DEPRECATED_FACTOR_ALL_DATASET_ROOTS:
            raise ValueError(
                f"{dataset_root} 已废弃并禁止写入；全量因子续跑必须使用 {FACTOR_CATEGORY_DATASET_ROOT}"
            )
        if not dataset_root:
            raise ValueError("dataset_root 不能为空")

        if years is None:
            years = [date.today().year]
        else:
            years = sorted({int(y) for y in years}, reverse=True)

        factors = sorted(str(f) for f in self.quota.rq.get_all_factor_names())
        chunks = [
            factors[i: i + field_chunk_size]
            for i in range(0, len(factors), field_chunk_size)
        ]
        if limit_chunks is not None:
            chunks = chunks[:limit_chunks]

        self._write_factor_all_manifest(
            dataset_root=dataset_root,
            factors=factors,
            field_chunk_size=field_chunk_size,
            code_batch_size=code_batch_size,
            workers=workers,
            years=years,
            chunks=chunks,
        )

        summary: dict[str, Any] = {
            "dataset_root": dataset_root,
            "factor_count": len(factors),
            "field_chunk_size": field_chunk_size,
            "chunk_count": len(chunks),
            "workers": workers,
            "years": years,
            "completed": [],
            "skipped": [],
            "empty": [],
            "errors": [],
            "quota_stopped": False,
        }

        for year in years:
            if self.quota.should_stop():
                summary["quota_stopped"] = True
                break

            codes = self._get_factor_year_codes(year)
            if not codes:
                summary["errors"].append({"year": year, "error": "empty_year_universe"})
                logger.warning("%s %s: 年度有效股票池为空，跳过", dataset_root, year)
                continue

            target_end = self._factor_target_end_date(year)
            logger.info(
                "%s %s: incremental year_universe=%d stocks target_end=%s",
                dataset_root,
                year,
                len(codes),
                target_end,
            )

            for chunk_idx, fields in enumerate(chunks):
                if self.quota.should_stop():
                    summary["quota_stopped"] = True
                    break

                chunk_name = f"{dataset_root}/chunk_{chunk_idx:04d}"
                logger.info(
                    "%s %s: incremental chunk %04d/%04d fields=%d",
                    dataset_root,
                    year,
                    chunk_idx + 1,
                    len(chunks),
                    len(fields),
                )
                result = self._update_factor_chunk_year_parts(
                    dataset_root=dataset_root,
                    chunk_idx=chunk_idx,
                    year=year,
                    fields=fields,
                    codes=codes,
                    code_batch_size=code_batch_size,
                    target_end=target_end,
                    workers=workers,
                )
                entry = {
                    "dataset": chunk_name,
                    "year": year,
                    "rows": result.get("rows", 0),
                    "parts": result.get("parts", 0),
                    "new_parts": result.get("new_parts", 0),
                    "skipped_parts": result.get("skipped_parts", 0),
                    "target_end": target_end,
                }
                if result.get("error"):
                    entry["error"] = result["error"]
                    summary["errors"].append(entry)
                    summary["quota_stopped"] = bool(result.get("quota_stopped"))
                    break
                if result.get("quota_stopped"):
                    summary["quota_stopped"] = True
                    if result.get("rows", 0) > 0 or result.get("parts", 0) > 0:
                        summary["completed"].append(entry)
                    break
                if result.get("new_parts", 0) > 0:
                    summary["completed"].append(entry)
                elif result.get("parts", 0) > 0:
                    summary["skipped"].append(entry)
                else:
                    summary["empty"].append(entry)

            if summary["quota_stopped"]:
                break

        return summary

    def _run_all_factor_categories(
        self,
        *,
        years: list[int] | None,
        start_year: int,
        end_year: int | None,
        field_chunk_size: int,
        code_batch_size: int,
        dataset_root: str,
        categories: list[str] | None,
        limit_categories: int | None,
        force: bool,
        workers: int,
        category_workers: int,
        scheduler: str = "category",
        pool_workers: int = 0,
    ) -> dict:
        """按官方因子类型维护 `cn_cs_factor_1d/<category>/{year}.parquet`。"""
        if field_chunk_size <= 0:
            raise ValueError("field_chunk_size 必须大于 0")
        if code_batch_size <= 0:
            raise ValueError("code_batch_size 必须大于 0")
        if workers <= 0:
            raise ValueError("workers 必须大于 0")
        if category_workers <= 0:
            raise ValueError("category_workers 必须大于 0")
        scheduler = self._normalise_factor_scheduler(scheduler)
        if not dataset_root:
            raise ValueError("dataset_root 不能为空")
        if dataset_root in DEPRECATED_FACTOR_ALL_DATASET_ROOTS:
            raise ValueError(f"{dataset_root} 已废弃并禁止写入；分类因子库使用 {FACTOR_CATEGORY_DATASET_ROOT}")

        if scheduler == "subtask" and pool_workers <= 0:
            pool_workers = _import_rq_parallel().resolve_parallel_config()["max_workers"]

        end_year = end_year or date.today().year
        if years is None:
            years = list(range(end_year, start_year - 1, -1))
        else:
            years = sorted({int(y) for y in years}, reverse=True)

        factors = sorted(str(f) for f in self.quota.rq.get_all_factor_names())
        pipelines = self._factor_category_pipelines(
            dataset_root=dataset_root,
            api_factors=factors,
            categories=categories,
            limit_categories=limit_categories,
        )
        self._write_factor_category_manifest(
            dataset_root=dataset_root,
            factors=factors,
            code_batch_size=code_batch_size,
            field_chunk_size=field_chunk_size,
            workers=workers,
            category_workers=category_workers,
            years=years,
            pipelines=pipelines,
            scheduler=scheduler,
            pool_workers=pool_workers,
        )

        summary: dict[str, Any] = {
            "dataset_root": dataset_root,
            "layout": "category",
            "scheduler": scheduler,
            "factor_count": len(factors),
            "category_count": len(pipelines),
            "pipeline_count": len(pipelines),
            "chunk_count": len(pipelines),
            "field_chunk_size": field_chunk_size,
            "workers": workers,
            "category_workers": category_workers,
            "pool_workers": pool_workers,
            "years": years,
            "completed": [],
            "skipped": [],
            "empty": [],
            "errors": [],
            "quota_stopped": False,
        }

        for year in years:
            if self.quota.should_stop():
                summary["quota_stopped"] = True
                break

            codes = self._get_factor_year_codes(year)
            if not codes:
                summary["errors"].append({"year": year, "error": "empty_year_universe"})
                logger.warning("%s %s: 年度有效股票池为空，跳过", dataset_root, year)
                continue
            target_end = self._factor_target_end_date(year)
            logger.info(
                "%s %s: category layout year_universe=%d stocks target_end=%s",
                dataset_root,
                year,
                len(codes),
                target_end,
            )

            pending_entries: list[dict[str, Any]] = []
            pending_tasks: list[dict[str, Any]] = []

            for idx, item in enumerate(pipelines):
                category = item["category"]
                fields = item["fields"]
                dataset = f"{dataset_root}/{category}"
                if self.quota.should_stop():
                    summary["quota_stopped"] = True
                    break

                start_date, start_reason = self._factor_category_start_date(
                    dataset=dataset,
                    year=year,
                    fields=fields,
                    target_end=target_end,
                    force=force,
                )
                entry = {
                    "dataset": dataset,
                    "category": category,
                    "year": year,
                    "field_count": len(fields),
                    "target_end": target_end,
                }
                if start_date is None:
                    entry["reason"] = start_reason
                    summary["skipped"].append(entry)
                    continue

                logger.info(
                    "%s %s: category %04d/%04d %s fields=%d start=%s reason=%s",
                    dataset_root,
                    year,
                    idx + 1,
                    len(pipelines),
                    category,
                    len(fields),
                    start_date,
                    start_reason,
                )
                pending_entries.append({**entry, "start_date": start_date, "fields": fields})
                pending_tasks.append({
                    "dataset_root": dataset_root,
                    "category": category,
                    "year": year,
                    "fields": fields,
                    "codes": codes,
                    "start_date": start_date,
                    "end_date": target_end,
                    "field_chunk_size": field_chunk_size,
                    "code_batch_size": code_batch_size,
                    "workers": workers,
                    "replace": force or start_date <= f"{year}-01-01",
                })

            if summary["quota_stopped"]:
                break

            if scheduler == "subtask":
                category_results = self._execute_factor_subtasks_windowed(
                    pending_tasks,
                    pool_workers=pool_workers,
                )
            elif category_workers == 1 or len(pending_tasks) <= 1:
                category_results = [
                    self._download_factor_category_year(
                        dataset_root=str(task["dataset_root"]),
                        category=str(task["category"]),
                        year=int(task["year"]),
                        fields=list(task["fields"]),
                        codes=list(task["codes"]),
                        start_date=str(task["start_date"]),
                        end_date=str(task["end_date"]),
                        field_chunk_size=int(task["field_chunk_size"]),
                        code_batch_size=int(task["code_batch_size"]),
                        workers=int(task["workers"]),
                        replace=bool(task["replace"]),
                        sync_state=False,
                    )
                    for task in pending_tasks
                ]
            else:
                category_results = []
                with ProcessPoolExecutor(max_workers=category_workers) as executor:
                    future_to_idx = {
                        executor.submit(_download_factor_category_year_process, task): idx
                        for idx, task in enumerate(pending_tasks)
                    }
                    for future in as_completed(future_to_idx):
                        idx = future_to_idx[future]
                        try:
                            category_results.append((idx, future.result()))
                        except Exception as exc:  # noqa: BLE001
                            category_results.append((idx, {"error": str(exc)}))
                category_results = [result for _, result in sorted(category_results, key=lambda x: x[0])]

            year_failed = False
            for entry, result in zip(pending_entries, category_results, strict=True):
                fields = list(entry.pop("fields"))
                entry.update({
                    "rows": result.get("rows", 0),
                    "parts": result.get("parts", 0),
                    "field_chunks": result.get("field_chunks", 0),
                })
                if result.get("error"):
                    entry["error"] = result["error"]
                    summary["errors"].append(entry)
                    summary["quota_stopped"] = summary["quota_stopped"] or bool(result.get("quota_stopped"))
                    year_failed = True
                    continue
                if result.get("quota_stopped"):
                    summary["quota_stopped"] = True
                    year_failed = True
                    continue
                if result.get("rows", 0) > 0:
                    summary["completed"].append(entry)
                    if not result.get("synced"):
                        # subtask 调度在流式合并时已 sync, 此处仅旧 category 路径需要
                        self._sync_factor_category_state(
                            dataset=entry["dataset"],
                            category=entry["category"],
                            year=year,
                            fields=fields,
                            rows=int(result.get("rows", 0)),
                        )
                else:
                    summary["empty"].append(entry)

            if year_failed or summary["quota_stopped"]:
                break

        return summary

    def _update_factor_categories(
        self,
        *,
        years: list[int] | None,
        field_chunk_size: int,
        code_batch_size: int,
        dataset_root: str,
        categories: list[str] | None,
        limit_categories: int | None,
        workers: int,
        category_workers: int,
        scheduler: str = "category",
        pool_workers: int = 0,
    ) -> dict:
        """分类版增量刷新，默认只维护当前年。"""
        if years is None:
            years = [date.today().year]
        return self._run_all_factor_categories(
            years=years,
            start_year=min(years),
            end_year=max(years),
            field_chunk_size=field_chunk_size,
            code_batch_size=code_batch_size,
            dataset_root=dataset_root,
            categories=categories,
            limit_categories=limit_categories,
            force=False,
            workers=workers,
            category_workers=category_workers,
            scheduler=scheduler,
            pool_workers=pool_workers,
        )

    def split_all_factor_years(
        self,
        *,
        years: list[int] | None = None,
        field_chunk_size: int = 1000,
        dataset_root: str = FACTOR_ALL_DATASET_ROOT,
        limit_chunks: int | None = None,
        code_batch_size: int = 200,
        drop_year_files: bool = True,
    ) -> dict:
        """把 chunk/year 年度 parquet 拆回 year=*/batch_*.parquet stockpart。"""
        if field_chunk_size <= 0:
            raise ValueError("field_chunk_size 必须大于 0")
        if code_batch_size <= 0:
            raise ValueError("code_batch_size 必须大于 0")
        dataset_root = str(dataset_root).strip().strip("/")
        if not dataset_root:
            raise ValueError("dataset_root 不能为空")

        factors = sorted(str(f) for f in self.quota.rq.get_all_factor_names())
        chunks = [
            factors[i: i + field_chunk_size]
            for i in range(0, len(factors), field_chunk_size)
        ]
        if limit_chunks is not None:
            chunks = chunks[:limit_chunks]

        requested_years = None if years is None else {int(y) for y in years}
        summary: dict[str, Any] = {
            "dataset_root": dataset_root,
            "chunk_count": len(chunks),
            "split": [],
            "skipped": [],
            "errors": [],
        }

        for chunk_idx, fields in enumerate(chunks):
            chunk_dir = self._factor_chunk_dir(dataset_root, chunk_idx)
            if not chunk_dir.exists():
                summary["skipped"].append({"chunk": f"chunk_{chunk_idx:04d}", "reason": "missing_chunk_dir"})
                continue

            year_files = []
            for path in sorted(chunk_dir.glob("*.parquet")):
                try:
                    year = int(path.stem)
                except Exception:
                    summary["skipped"].append({"path": str(path), "reason": "invalid_year_file"})
                    continue
                if requested_years is not None and year not in requested_years:
                    continue
                year_files.append((year, path))

            for year, parquet_path in year_files:
                if not parquet_path.exists():
                    summary["skipped"].append({
                        "chunk": f"chunk_{chunk_idx:04d}",
                        "year": year,
                        "reason": "missing_year_file",
                    })
                    continue

                try:
                    marker = self._factor_chunk_year_marker(dataset_root, chunk_idx, year)
                    info: dict[str, Any] = {}
                    if marker.exists():
                        try:
                            info = json.loads(marker.read_text("utf-8"))
                        except Exception:
                            info = {}

                    df = pd.read_parquet(parquet_path)
                    if "secu_code" not in df.columns or "date" not in df.columns:
                        raise ValueError(f"{parquet_path} missing secu_code/date")
                    df_symbol = df["secu_code"].astype(str)

                    codes = self._get_factor_year_codes(year)
                    if not codes:
                        codes = sorted(df["secu_code"].dropna().astype(str).unique().tolist())
                    batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]

                    year_dir = self._factor_chunk_year_dir(dataset_root, chunk_idx, year)
                    year_dir.mkdir(parents=True, exist_ok=True)
                    for old_part in year_dir.glob("batch_*.parquet"):
                        old_part.unlink()
                    old_success = year_dir / "_SUCCESS.json"
                    if old_success.exists():
                        old_success.unlink()

                    total_rows = 0
                    part_count = 0
                    for batch_idx, batch in enumerate(batches):
                        batch_keys = set(batch)
                        batch_keys.update(str(code).split(".", 1)[0] for code in batch)
                        batch_df = df[df_symbol.isin(batch_keys)]
                        if batch_df.empty:
                            continue
                        saved = self.storage._write_parquet(
                            batch_df,
                            year_dir / f"batch_{batch_idx:04d}.parquet",
                            ["secu_code", "date"],
                            write_mode="replace",
                        )
                        total_rows += saved
                        part_count += 1

                    if not df.empty and total_rows != len(df):
                        for part in year_dir.glob("batch_*.parquet"):
                            part.unlink()
                        raise ValueError(
                            f"{parquet_path} split row mismatch: wrote {total_rows}, expected {len(df)}"
                        )

                    code_count = int(info.get("code_count") or df["secu_code"].nunique())
                    success_payload = {
                        "dataset": dataset_root,
                        "chunk": f"chunk_{chunk_idx:04d}",
                        "year": year,
                        "fields": fields,
                        "field_count": len(fields),
                        "code_batch_size": code_batch_size,
                        "code_count": code_count,
                        "workers": 1,
                        "parts": part_count,
                        "new_parts": part_count,
                        "skipped_parts": 0,
                        "empty_batches": 0,
                        "rows": total_rows,
                        "empty": part_count == 0,
                        "mode": "split_from_year_file",
                        "source_file": parquet_path.name,
                        "completed_at": datetime.now().isoformat(timespec="seconds"),
                    }
                    old_success.write_bytes(
                        json.dumps(success_payload, ensure_ascii=False, indent=2).encode("utf-8")
                    )
                    self._mark_year_done(
                        f"{dataset_root}/chunk_{chunk_idx:04d}",
                        year,
                        total_rows,
                        0,
                        {"name": f"{dataset_root}/chunk_{chunk_idx:04d}"},
                        {"col_count": len(fields) + 2, "col_hash": hashlib.sha256(",".join(sorted(["secu_code", "date"] + fields)).encode()).hexdigest()[:8]},
                    )

                    if drop_year_files:
                        parquet_path.unlink()
                        if marker.exists():
                            marker.unlink()

                    summary["split"].append({
                        "chunk": f"chunk_{chunk_idx:04d}",
                        "year": year,
                        "rows": total_rows,
                        "parts": part_count,
                        "source_file": parquet_path.name,
                    })
                    del df
                except Exception as e:
                    logger.warning(
                        "%s chunk_%04d %s split failed: %s",
                        dataset_root,
                        chunk_idx,
                        year,
                        e,
                    )
                    summary["errors"].append({
                        "chunk": f"chunk_{chunk_idx:04d}",
                        "year": year,
                        "error": str(e),
                    })

        return summary

    def update_all(self, exclude: set[str] | None = None) -> dict:
        """全量增量更新。"""
        configured_exclude = set(self.cfg.get("update", {}).get("exclude") or ())
        excluded = configured_exclude | set(exclude or ())
        updated = []
        skipped = []
        errors = []
        quota_stopped = False
        for ds_name in self.cfg.get("datasets", {}):
            if ds_name in excluded:
                logger.info("跳过增量更新: %s (excluded)", ds_name)
                skipped.append(ds_name)
                continue
            if self.quota.should_stop():
                quota_stopped = True
                break
            cached = self.storage.get_cached_years(ds_name)
            has_snapshot = (self.storage.cache_root / ds_name / "snapshot.parquet").exists()
            has_data = (self.storage.cache_root / ds_name / "data.parquet").exists()
            if cached or has_snapshot or has_data:
                logger.info("增量更新: %s", ds_name)
                try:
                    self.update_dataset(ds_name)
                    updated.append(ds_name)
                except Exception as e:
                    logger.warning("增量更新失败并跳过: %s: %s", ds_name, e)
                    errors.append({"dataset": ds_name, "error": str(e)})
                    continue
        return {"updated": updated, "skipped": skipped, "errors": errors, "quota_stopped": quota_stopped}

    def clean_dataset(self, name: str, years: list[int] | None = None,
                      progress_only: bool = False) -> dict:
        """清除数据集的缓存文件和/或进度标记。"""
        cleaned_files = 0
        cleaned_progress = False

        if not progress_only:
            if years:
                for y in years:
                    if self.storage.delete_year(name, y):
                        cleaned_files += 1
            else:
                d = self.storage.cache_root / name
                if d.exists():
                    for f in d.glob("*.parquet"):
                        f.unlink()
                        cleaned_files += 1

        # 清除进度标记
        for p in self.progress.get("phases", {}).values():
            ds = p.get("datasets", {}).get(name)
            if ds:
                if years:
                    for y in years:
                        if str(y) in ds.get("completed_years", []):
                            ds["completed_years"].remove(str(y))
                        ds.get("year_stats", {}).pop(str(y), None)
                else:
                    p["datasets"].pop(name, None)
                cleaned_progress = True
        if cleaned_progress:
            self._save_progress()

        return {"cleaned_files": cleaned_files, "cleaned_progress": cleaned_progress}

    # ── Phase 查找 ──────────────────────────────────────────────────

    def _get_phase(self, phase_num: int | str) -> dict | None:
        phase_num_str = str(phase_num)
        for p in self.cfg.get("phases", []):
            if str(p.get("phase_num")) == phase_num_str:
                return p
        return None

    # ── 进度管理 ────────────────────────────────────────────────────

    def _load_progress(self) -> dict:
        if _PROGRESS_FILE.exists():
            return json.loads(_PROGRESS_FILE.read_text("utf-8"))
        return {}

    def _save_progress(self):
        self.progress["last_updated"] = datetime.now().isoformat(timespec="seconds")
        _PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PROGRESS_FILE.with_suffix(".tmp")
        tmp.write_bytes(json.dumps(self.progress, ensure_ascii=False, indent=2).encode("utf-8"))
        tmp.replace(_PROGRESS_FILE)

    def _is_dataset_done(self, dataset: str) -> bool:
        for p in self.progress.get("phases", {}).values():
            ds = p.get("datasets", {}).get(dataset, {})
            if ds.get("status") in ("completed", "skipped_trial_limit"):
                return True
        return False

    def _is_dataset_year_done(self, dataset: str, year: int) -> bool:
        for p in self.progress.get("phases", {}).values():
            ds = p.get("datasets", {}).get(dataset, {})
            if ds.get("status") in ("skipped_trial_limit",):
                return True
            if str(year) in ds.get("completed_years", []):
                return True
        return False

    def _dataset_year_has_fields(
        self,
        dataset: str,
        year: int,
        fields: list[str],
        key_cols: tuple[str, str] = ("secu_code", "date"),
    ) -> bool:
        info = self.storage.get_schema_info(dataset, year)
        if not info:
            return False
        cols = set(info.get("columns") or [])
        return set(key_cols).issubset(cols) and set(fields).issubset(cols)

    def _resolve_factor_all_layout(self, dataset_root: str, layout: str) -> str:
        value = str(layout or "auto").strip().lower()
        if value not in {"auto", "category", "chunk"}:
            raise ValueError(f"未知 all-factor layout: {layout}")
        root = str(dataset_root).strip().strip("/")
        if value == "chunk" and root == FACTOR_CATEGORY_DATASET_ROOT:
            raise ValueError(
                f"chunk 布局不能写入 {FACTOR_CATEGORY_DATASET_ROOT}; "
                f"请指定 --dataset-root {FACTOR_CHUNK_DATASET_ROOT}"
            )
        if value == "category" and root == FACTOR_CHUNK_DATASET_ROOT:
            raise ValueError(
                f"category 布局不能写入 {FACTOR_CHUNK_DATASET_ROOT}; "
                f"请指定 --dataset-root {FACTOR_CATEGORY_DATASET_ROOT}"
            )
        if value != "auto":
            return value
        if root == FACTOR_CHUNK_DATASET_ROOT:
            return "chunk"
        return "category"

    def _normalise_factor_scheduler(self, scheduler: str) -> str:
        value = str(scheduler or "subtask").strip().lower()
        if value not in {"subtask", "category"}:
            raise ValueError(f"未知 all-factor scheduler: {scheduler}; 可选 subtask / category")
        return value

    def _normalise_factor_category_filter(self, categories: list[str] | None) -> list[str] | None:
        if not categories:
            return None
        selected: list[str] = []
        for item in categories:
            selected.extend(part.strip() for part in str(item).split(",") if part.strip())
        return sorted(dict.fromkeys(selected)) or None

    def _factor_category_pipelines(
        self,
        *,
        dataset_root: str,
        api_factors: list[str],
        categories: list[str] | None,
        limit_categories: int | None,
    ) -> list[dict[str, Any]]:
        root = self.storage.cache_root / dataset_root
        mapping_path = root / "_factor_type_mapping.json"
        api_factor_set = set(api_factors)
        groups: dict[str, list[str]] = {}
        category_order: list[str] = []

        if mapping_path.exists():
            payload = json.loads(mapping_path.read_text("utf-8"))
            raw_mapping = payload.get("mapping", payload)
            type_summary = payload.get("type_summary") or {}
            category_order = [str(name) for name in type_summary.keys()]
            for factor, category in raw_mapping.items():
                factor_name = str(factor)
                if factor_name not in api_factor_set:
                    continue
                category_name = str(category or "other")
                groups.setdefault(category_name, []).append(factor_name)
            missing = sorted(api_factor_set - {str(f) for f in raw_mapping.keys()})
            if missing:
                groups.setdefault("other", []).extend(missing)
                if "other" not in category_order:
                    category_order.append("other")
                logger.warning("%s: %d 个 API 因子不在类型映射中，归入 other", dataset_root, len(missing))
        else:
            groups["other"] = list(api_factors)
            category_order = ["other"]
            logger.warning("%s: 未找到 _factor_type_mapping.json，降级为 other 单分类", dataset_root)

        selected = self._normalise_factor_category_filter(categories)
        if selected:
            unknown = sorted(set(selected) - set(groups))
            if unknown:
                raise ValueError(f"未知因子分类: {unknown}; 可用分类: {sorted(groups)}")
            groups = {name: groups[name] for name in selected}
            category_order = selected
        else:
            category_order = [name for name in category_order if name in groups]
            category_order.extend(sorted(set(groups) - set(category_order)))

        if limit_categories is not None:
            if limit_categories <= 0:
                raise ValueError("limit_categories 必须大于 0")
            category_order = category_order[:limit_categories]

        pipelines = [
            {
                "category": name,
                "dataset": f"{dataset_root}/{name}",
                "fields": sorted(dict.fromkeys(groups[name])),
            }
            for name in category_order
            if groups.get(name)
        ]
        if not pipelines:
            raise ValueError("没有可更新的因子分类")
        return pipelines

    def _factor_category_start_date(
        self,
        *,
        dataset: str,
        year: int,
        fields: list[str],
        target_end: str,
        force: bool,
    ) -> tuple[str | None, str]:
        year_start = date(year, 1, 1)
        if force:
            return year_start.isoformat(), "force"

        path = self.storage.cache_root / dataset / f"{year}.parquet"
        if not path.exists():
            return year_start.isoformat(), "missing_year"

        info = self.storage.get_schema_info(dataset, year)
        cols = set(info.get("columns") or []) if info else set()
        missing_cols = sorted({"secu_code", "date", *fields} - cols)
        if missing_cols:
            logger.warning("%s %s: schema 缺少 %d 列，将从年初重写", dataset, year, len(missing_cols))
            return year_start.isoformat(), "schema_incomplete"

        try:
            dates = pd.read_parquet(path, columns=["date"])
            if dates.empty:
                return year_start.isoformat(), "empty_existing"
            last = pd.to_datetime(dates["date"], errors="coerce").dropna().max()
            if pd.isna(last):
                return year_start.isoformat(), "invalid_existing_dates"
            last_date = last.date()
        except Exception as exc:
            logger.warning("%s %s: 读取已有日期失败，将从年初重写: %s", dataset, year, exc)
            return year_start.isoformat(), "read_existing_failed"

        target_end_date = date.fromisoformat(str(target_end)[:10])
        overlap_days = int(self.cfg.get("update", {}).get("overlap_trading_days", 3))
        if last_date > target_end_date or (last_date == target_end_date and overlap_days <= 0):
            return None, "up_to_date"
        # 回看 N 个交易日重拉 (与普通数据集同一口径 update.overlap_trading_days)。
        # 原先从 last_date+1 起步: 某日在数据就绪前被写进一整天空行后, 下次增量就越过它,
        # 空行永不回补 —— 2026 年 06-12/06-16/06-17/07-09/11-24/12-03 都是这样留下的空日。
        if overlap_days <= 0:
            return (last_date + timedelta(days=1)).isoformat(), "tail_incremental"
        start = date.fromisoformat(
            self._trading_day_incremental_start(last_date.isoformat(), overlap_days=overlap_days)
        )
        return max(start, year_start).isoformat(), "tail_incremental"

    def _factor_chunk_dir(self, dataset_root: str, chunk_idx: int) -> Path:
        return self.storage.cache_root / dataset_root / f"chunk_{chunk_idx:04d}"

    def _factor_chunk_year_dir(self, dataset_root: str, chunk_idx: int, year: int) -> Path:
        return self._factor_chunk_dir(dataset_root, chunk_idx) / f"year={year}"

    def _factor_chunk_year_path(self, dataset_root: str, chunk_idx: int, year: int) -> Path:
        return self._factor_chunk_dir(dataset_root, chunk_idx) / f"{year}.parquet"

    def _factor_chunk_year_marker(self, dataset_root: str, chunk_idx: int, year: int) -> Path:
        return self._factor_chunk_dir(dataset_root, chunk_idx) / f"{year}.json"

    def _get_factor_year_codes(self, year: int) -> list[str]:
        """返回指定年份内有效的 A 股 RQ order_book_id。

        口径: listed_date <= year_end 且 de_listed_date 为空或 de_listed_date >= year_start。
        对当前年使用截至今日的 year_end，避免请求未来日期。
        """
        rq = self.quota.rq
        year_start = f"{year}-01-01"
        year_end = f"{year}-12-31" if year < date.today().year else date.today().strftime("%Y-%m-%d")

        df = rq.all_instruments(type="CS")
        if df is None or df.empty:
            return []
        required = {"order_book_id", "listed_date", "de_listed_date"}
        missing = required - set(df.columns)
        if missing:
            logger.warning("all_instruments 缺少字段 %s，降级使用全量 CS 代码", sorted(missing))
            return df["order_book_id"].dropna().astype(str).tolist()

        listed = df["listed_date"].fillna("").astype(str)
        delisted = df["de_listed_date"].fillna("").astype(str)
        active = (
            (listed <= year_end)
            & (
                delisted.isin(["", "NaT", "None", "2999-12-31"])
                | delisted.isin(["0000-00-00"])
                | (delisted >= year_start)
            )
        )
        codes = df.loc[active, "order_book_id"].dropna().astype(str).tolist()
        return sorted(dict.fromkeys(codes))

    def _factor_target_end_date(self, year: int) -> str:
        year_end = date(year, 12, 31)
        today = date.today()
        upper = min(year_end, today)
        # 盘后就绪时点前不把"今天"列为目标日: 白天跑会拿到整天空行 (米筐当日因子尚未生成)
        ready_hour = int(self.cfg.get("update", {}).get("factor_ready_hour", 20))
        if upper == today and datetime.now().hour < ready_hour:
            upper = max(today - timedelta(days=1), date(year, 1, 1))
        try:
            cal_path = self.storage.cache_root / "trading_calendar" / "calendar.parquet"
            cal = pd.read_parquet(cal_path, columns=["market", "trading_date"])
            cal = cal[cal["market"].astype(str).str.lower() == "cn"]
            dates = pd.to_datetime(cal["trading_date"], errors="coerce").dropna().dt.date
            dates = sorted({d for d in dates.tolist() if date(year, 1, 1) <= d <= upper})
            if dates:
                return dates[-1].isoformat()
        except Exception as e:
            logger.warning("读取交易日历失败，因子增量目标日降级为自然日: %s", e)
        return upper.isoformat()

    def _download_factor_category_year(
        self,
        *,
        dataset_root: str,
        category: str,
        year: int,
        fields: list[str],
        codes: list[str],
        start_date: str,
        end_date: str,
        field_chunk_size: int,
        code_batch_size: int,
        workers: int,
        replace: bool,
        sync_state: bool = True,
    ) -> dict[str, Any]:
        """拉取一个因子分类的年度增量，并原子写回年度宽表。"""
        dataset = f"{dataset_root}/{category}"
        start = date.fromisoformat(str(start_date)[:10])
        end = date.fromisoformat(str(end_date)[:10])
        if start > end:
            return {"rows": 0, "parts": 0, "field_chunks": 0}

        field_groups = [
            fields[i: i + field_chunk_size]
            for i in range(0, len(fields), field_chunk_size)
        ]
        tmp_root = self.storage.cache_root / ".tmp_factor_categories"
        tmp_root.mkdir(parents=True, exist_ok=True)

        incoming: pd.DataFrame | None = None
        total_parts = 0
        total_api_rows = 0
        with tempfile.TemporaryDirectory(prefix=f"{category}_{year}_", dir=tmp_root) as tmp_name:
            tmp_dir = Path(tmp_name)
            for group_idx, group_fields in enumerate(field_groups):
                group_result = self._fetch_factor_field_group_to_frame(
                    dataset=dataset,
                    group_idx=group_idx,
                    year=year,
                    fields=group_fields,
                    codes=codes,
                    start_date=start.isoformat(),
                    end_date=end.isoformat(),
                    code_batch_size=code_batch_size,
                    workers=workers,
                    tmp_dir=tmp_dir,
                )
                if group_result.get("error") or group_result.get("quota_stopped"):
                    return {
                        "rows": 0,
                        "parts": total_parts,
                        "field_chunks": group_idx,
                        "error": group_result.get("error"),
                        "quota_stopped": bool(group_result.get("quota_stopped")),
                    }
                total_parts += int(group_result.get("parts", 0))
                total_api_rows += int(group_result.get("api_rows", 0))
                frame = group_result.get("df")
                if frame is None or frame.empty:
                    continue
                if incoming is None:
                    incoming = frame
                else:
                    incoming = incoming.merge(frame, on=["secu_code", "date"], how="outer")

        if incoming is None or incoming.empty:
            return {"rows": 0, "parts": total_parts, "field_chunks": len(field_groups), "api_rows": total_api_rows}

        incoming = self._prepare_factor_category_frame(incoming, fields)
        rewrite_from_start = replace or start <= date(year, 1, 1)
        rows = self._write_factor_category_year(
            dataset=dataset,
            year=year,
            frame=incoming,
            fields=fields,
            replace=rewrite_from_start,
            overlap_start=None if rewrite_from_start else start.isoformat(),
        )
        self._write_factor_category_success(
            dataset=dataset,
            category=category,
            year=year,
            fields=fields,
            code_batch_size=code_batch_size,
            code_count=len(codes),
            workers=workers,
            field_chunks=len(field_groups),
            parts=total_parts,
            api_rows=total_api_rows,
            rows=rows,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
        )
        if sync_state:
            self._sync_factor_category_state(
                dataset=dataset,
                category=category,
                year=year,
                fields=fields,
                rows=rows,
            )
        return {"rows": rows, "parts": total_parts, "field_chunks": len(field_groups), "api_rows": total_api_rows}

    def _sync_factor_category_state(
        self,
        *,
        dataset: str,
        category: str,
        year: int,
        fields: list[str],
        rows: int,
    ) -> None:
        """父进程同步分类 raw registry 与全局 progress，避免并行 worker 互相覆盖。"""
        self._register_factor_category_declaration(dataset, category)
        mb = (self.storage.cache_root / dataset / f"{year}.parquet").stat().st_size / 1024 / 1024
        self._mark_year_done(
            dataset,
            year,
            rows,
            mb,
            {"name": dataset},
            {"col_count": len(fields) + 2, "col_hash": self._factor_field_hash(fields)},
        )

    def _cn_trading_days(self, start: str, end: str) -> list[date]:
        cal_path = self.storage.cache_root / "trading_calendar" / "calendar.parquet"
        cal = pd.read_parquet(cal_path, columns=["market", "trading_date"])
        cal = cal[cal["market"].astype(str).str.lower() == "cn"]
        days = pd.to_datetime(cal["trading_date"], errors="coerce").dropna().dt.date
        lo, hi = date.fromisoformat(str(start)[:10]), date.fromisoformat(str(end)[:10])
        return sorted({d for d in days.tolist() if lo <= d <= hi})

    def _factor_trading_windows(self, start: str, end: str, max_days: int) -> list[tuple[str, str]]:
        """把 [start, end] 切成按时间顺序、每段 ≤ max_days 个交易日的窗口 (首尾保留原边界)。"""
        if max_days <= 0:
            return [(start, end)]
        try:
            days = self._cn_trading_days(start, end)
        except Exception as e:  # noqa: BLE001 — 日历不可用时不切分, 退回单窗口
            logger.warning("读取交易日历失败，因子增量不分窗: %s", e)
            return [(start, end)]
        if len(days) <= max_days:
            return [(start, end)]
        windows: list[tuple[str, str]] = []
        for i in range(0, len(days), max_days):
            chunk = days[i: i + max_days]
            w_start = start if i == 0 else chunk[0].isoformat()
            w_end = end if i + max_days >= len(days) else chunk[-1].isoformat()
            windows.append((w_start, w_end))
        return windows

    def _execute_factor_subtasks_windowed(
        self,
        pending_tasks: list[dict[str, Any]],
        *,
        pool_workers: int,
    ) -> list[dict[str, Any]]:
        """按交易日窗口顺序分段跑子任务池, 给单次合并的增量帧设上限。

        income_statement 有 3,644 列, 每个交易日约 5.2k 行 → 解码后约 0.15 GB/日。
        停机或账号续费空窗后一次补几十天, 合并帧会在 7.2 GB 内存的 NAS 上 OOM,
        且每晚都重试同一个窗口、永远过不去。窗口大小 = update.factor_window_trading_days
        (0 = 不分窗)。窗口严格按时间先后串行: 后一窗口合并时以其起点为 overlap 截断,
        前一窗口已落盘的行不受影响; 某分类某窗口失败即停止该分类后续窗口 (不越过缺口)。
        """
        max_days = int(self.cfg.get("update", {}).get("factor_window_trading_days", 0) or 0)
        # 只给尾部增量 (replace=False) 分窗; 整年重建 (replace=True) 保持单窗,
        # 否则一年被切成几十窗、每窗重写一遍越来越大的年文件
        plans = [
            [(str(t["start_date"])[:10], str(t["end_date"])[:10])] if t.get("replace")
            else self._factor_trading_windows(str(t["start_date"])[:10], str(t["end_date"])[:10], max_days)
            for t in pending_tasks
        ]
        n_windows = max((len(p) for p in plans), default=0)
        if n_windows <= 1:
            return self._execute_factor_subtask_pool(pending_tasks, pool_workers=pool_workers)

        combined: list[dict[str, Any] | None] = [None] * len(pending_tasks)
        for w in range(n_windows):
            idxs = [
                i for i, plan in enumerate(plans)
                if w < len(plan) and not (
                    combined[i] and (combined[i].get("error") or combined[i].get("quota_stopped"))
                )
            ]
            if not idxs:
                break
            window_tasks = []
            for i in idxs:
                w_start, w_end = plans[i][w]
                task = {**pending_tasks[i], "start_date": w_start, "end_date": w_end}
                if w > 0:
                    task["replace"] = False
                window_tasks.append(task)
            logger.info(
                "因子库分窗增量: 窗口 %d/%d (≤%d 交易日) × %d 个分类",
                w + 1, n_windows, max_days, len(window_tasks),
            )
            results = self._execute_factor_subtask_pool(window_tasks, pool_workers=pool_workers)
            for i, res in zip(idxs, results, strict=True):
                prev = combined[i]
                merged = dict(res)
                if prev:
                    merged["parts"] = int(prev.get("parts", 0)) + int(res.get("parts", 0))
                    merged["api_rows"] = int(prev.get("api_rows", 0)) + int(res.get("api_rows", 0))
                combined[i] = merged
            if any(r.get("quota_stopped") for r in results):
                break
        return [
            res if res is not None else {"rows": 0, "parts": 0, "error": "window_not_run"}
            for res in combined
        ]

    def _execute_factor_subtask_pool(
        self,
        pending_tasks: list[dict[str, Any]],
        *,
        pool_workers: int,
    ) -> list[dict[str, Any]]:
        """子任务池调度: 展平 (category, year, field_group, code_batch) 动态分派。

        - worker (账号绑定, 池级连接单例) 只写稳定 run 目录下的 part 文件;
        - 父进程是唯一写者: 某 (category, year) 全部子任务成功 → 立即流式合并
          parts → 年度宽表 + success 标记 + 状态同步 → 删 run 目录;
        - run 目录名含 start/end → 同日中断重跑 start 不变, part 命中直接跳过;
        - 子任务 5 试仍败 → 收尾统一补投一轮 (账号可能已重绑), 二次失败定格 error,
          该组不合并 (parts 留盘续跑), 其他组不受影响;
        - 配额全耗尽 → 停止提交、cancel 未启动、drain 在跑任务。

        返回与 pending_tasks 对齐的结果列表 (含 synced 标记, 语义兼容旧 category 路径)。
        """
        if not pending_tasks:
            return []

        import multiprocessing as mp

        rq_parallel = _import_rq_parallel()
        if pool_workers <= 0:
            pool_workers = rq_parallel.resolve_parallel_config()["max_workers"]

        tmp_root = self.storage.cache_root / ".tmp_factor_categories"
        tmp_root.mkdir(parents=True, exist_ok=True)

        subtasks: list[dict[str, Any]] = []
        groups: list[dict[str, Any]] = []
        for task_idx, task in enumerate(pending_tasks):
            category = str(task["category"])
            year = int(task["year"])
            fields = list(task["fields"])
            codes = list(task["codes"])
            start_date = str(task["start_date"])[:10]
            end_date = str(task["end_date"])[:10]
            field_chunk_size = int(task["field_chunk_size"])
            code_batch_size = int(task["code_batch_size"])
            field_groups = [
                fields[i: i + field_chunk_size]
                for i in range(0, len(fields), field_chunk_size)
            ]
            batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]

            run_dir = tmp_root / f"{category}_{year}_{start_date}_{end_date}"
            # 同 (category, year) 但窗口不同的 run 目录已过期 (增量窗口移动), 清掉
            for stale in tmp_root.glob(f"{category}_{year}_*"):
                if stale.is_dir() and stale != run_dir:
                    shutil.rmtree(stale, ignore_errors=True)
            run_dir.mkdir(parents=True, exist_ok=True)

            groups.append({
                "task": task,
                "run_dir": run_dir,
                "field_groups": field_groups,
                "pending": len(field_groups) * len(batches),
                "errors": [],
                "quota_stopped": False,
                "parts": 0,
                "api_rows": 0,
                "result": None,
            })
            dataset = f"{str(task['dataset_root'])}/{category}"
            for group_idx, group_fields in enumerate(field_groups):
                for batch_idx, batch in enumerate(batches):
                    subtasks.append({
                        "task_idx": task_idx,
                        "dataset": dataset,
                        "cache_root": str(self.storage.cache_root),
                        "category": category,
                        "year": year,
                        "group_idx": group_idx,
                        "batch_idx": batch_idx,
                        "fields": group_fields,
                        "batch": batch,
                        "start_date": start_date,
                        "end_date": end_date,
                        "part_path": str(run_dir / f"group_{group_idx:04d}_batch_{batch_idx:04d}.parquet"),
                    })

        n_workers = max(1, min(int(pool_workers), len(subtasks)))
        quota_stop = False
        retry_pool: list[dict[str, Any]] = []
        # 合并推迟到子任务池关闭之后: 宽表合并时各 worker 进程 (每个约 0.4 GB) 已退出。
        # 默认关 (边下边合并, 多分类时合并与下载重叠更快); NAS 日更 (内存 7.2 GB) 打开
        merge_after_pool = bool(self.cfg.get("update", {}).get("factor_merge_after_pool", False))
        ready_groups: list[int] = []

        def _merge_group(gi: int) -> None:
            # 合并验证失败也要保留分类错误，不让后续窗口越过缺口。
            try:
                _merge_group_checked(gi)
            except Exception as exc:
                groups[gi]["errors"].append(str(exc))
                logger.error("因子分类合并失败，保留原文件与暂存 parts: %s", exc)

        def _merge_group_checked(gi: int) -> None:
            """(category, year) 全部子任务成功后, 父进程单写者合并 parts → 年度宽表。"""
            group = groups[gi]
            task = group["task"]
            category = str(task["category"])
            year = int(task["year"])
            fields = list(task["fields"])
            dataset = f"{str(task['dataset_root'])}/{category}"
            run_dir: Path = group["run_dir"]
            start = date.fromisoformat(str(task["start_date"])[:10])
            end = date.fromisoformat(str(task["end_date"])[:10])
            field_chunks = len(group["field_groups"])

            incoming: pd.DataFrame | None = None
            for group_idx, group_fields in enumerate(group["field_groups"]):
                part_paths = sorted(run_dir.glob(f"group_{group_idx:04d}_batch_*.parquet"))
                if not part_paths:
                    raise ValueError(f"{dataset}: 字段组 {group_idx} 全空，拒绝合并")
                frames = [pd.read_parquet(path) for path in part_paths]
                frame = pd.concat(frames, ignore_index=True, sort=False)
                frame = frame.drop_duplicates(subset=["secu_code", "date"], keep="last")
                frame = frame.sort_values(["secu_code", "date"]).reset_index(drop=True)
                keep_cols = ["secu_code", "date", *[field for field in group_fields if field in frame.columns]]
                frame = frame[keep_cols]
                if incoming is None:
                    incoming = frame
                else:
                    left_keys = pd.MultiIndex.from_frame(incoming[["secu_code", "date"]])
                    right_keys = pd.MultiIndex.from_frame(frame[["secu_code", "date"]])
                    if not left_keys.equals(right_keys):
                        raise ValueError(f"{dataset}: 字段组主键覆盖不一致，拒绝用空值覆盖旧列")
                    incoming = incoming.merge(frame, on=["secu_code", "date"], how="outer")

            base = {
                "parts": int(group["parts"]),
                "field_chunks": field_chunks,
                "api_rows": int(group["api_rows"]),
                "synced": True,
            }
            if incoming is None or incoming.empty:
                raise ValueError(f"{dataset}: 因子窗口全空，拒绝跳过缺口")

            incoming = self._prepare_factor_category_frame(incoming, fields)
            expected_days = set(self._cn_trading_days(start.isoformat(), end.isoformat()))
            actual_days = set(incoming["date"].dt.date)
            if expected_days - actual_days:
                raise ValueError(f"{dataset}: 因子窗口缺交易日 {sorted(expected_days - actual_days)}")
            rewrite_from_start = bool(task["replace"]) or start <= date(year, 1, 1)
            rows = self._write_factor_category_year(
                dataset=dataset,
                year=year,
                frame=incoming,
                fields=fields,
                replace=rewrite_from_start,
                overlap_start=None if rewrite_from_start else start.isoformat(),
            )
            self._write_factor_category_success(
                dataset=dataset,
                category=category,
                year=year,
                fields=fields,
                code_batch_size=int(task["code_batch_size"]),
                code_count=len(task["codes"]),
                workers=n_workers,
                field_chunks=field_chunks,
                parts=int(group["parts"]),
                api_rows=int(group["api_rows"]),
                rows=rows,
                start_date=start.isoformat(),
                end_date=end.isoformat(),
            )
            self._sync_factor_category_state(
                dataset=dataset,
                category=category,
                year=year,
                fields=fields,
                rows=rows,
            )
            shutil.rmtree(run_dir, ignore_errors=True)
            logger.info("%s %s: 子任务组流式合并完成 rows=%d parts=%d", dataset, year, rows, group["parts"])
            group["result"] = {"rows": rows, **base}

        def _handle_result(task: dict[str, Any], res: dict[str, Any], *, allow_retry: bool) -> None:
            nonlocal quota_stop
            group = groups[int(task["task_idx"])]
            if res.get("quota_stopped"):
                group["quota_stopped"] = True
                if not quota_stop:
                    quota_stop = True
                    logger.warning("subtask 池: 全部账号配额耗尽 → 停止提交, drain 在跑子任务")
                return
            if res.get("error"):
                if allow_retry:
                    retry_pool.append(task)
                    return
                group["errors"].append(str(res["error"]))
                group["pending"] -= 1
                return
            if res.get("part"):
                group["parts"] += 1
                group["api_rows"] += int(res.get("rows", 0))
            group["pending"] -= 1
            if group["pending"] == 0 and not group["errors"] and not group["quota_stopped"]:
                if merge_after_pool:
                    ready_groups.append(int(task["task_idx"]))
                else:
                    _merge_group(int(task["task_idx"]))

        def _drain_wave(executor: ProcessPoolExecutor, wave_tasks: list[dict[str, Any]], *, allow_retry: bool) -> None:
            """有界 in-flight 窗口 (2×workers) 分批 submit + 流式回收。"""
            max_inflight = 2 * n_workers
            task_iter = iter(wave_tasks)
            inflight: dict[Any, dict[str, Any]] = {}

            def _submit_next() -> bool:
                for item in task_iter:
                    inflight[executor.submit(_factor_subtask_process, item)] = item
                    return True
                return False

            for _ in range(min(max_inflight, len(wave_tasks))):
                _submit_next()

            while inflight:
                done, _ = wait(list(inflight), return_when=FIRST_COMPLETED)
                for future in done:
                    item = inflight.pop(future)
                    try:
                        res = future.result()
                    except Exception as exc:  # noqa: BLE001 — 含 CancelledError
                        res = {"error": str(exc) or type(exc).__name__}
                    _handle_result(item, res, allow_retry=allow_retry)
                    if not quota_stop:
                        _submit_next()
                if quota_stop:
                    for future in list(inflight):
                        if future.cancel():
                            inflight.pop(future)

        slots = rq_parallel.build_account_slots(n_workers)
        manager = mp.Manager()
        try:
            slot_queue = manager.Queue()
            for ordinal, acct in enumerate(slots):
                slot_queue.put((ordinal, acct))
            logger.info(
                "subtask 池调度: %d 分类任务 → %d 子任务 × %d workers (账号槽位 %s)",
                len(pending_tasks),
                len(subtasks),
                n_workers,
                slots,
            )
            ctx = mp.get_context("spawn")
            with ProcessPoolExecutor(
                max_workers=n_workers,
                mp_context=ctx,
                initializer=rq_parallel.pool_initializer,
                initargs=(slot_queue,),
            ) as executor:
                _drain_wave(executor, subtasks, allow_retry=True)
                if retry_pool and not quota_stop:
                    retry_tasks, retry_pool = list(retry_pool), []
                    logger.info("subtask 池: %d 个失败子任务收尾补投一轮 (账号可能已重绑)", len(retry_tasks))
                    _drain_wave(executor, retry_tasks, allow_retry=False)
        finally:
            manager.shutdown()
        for gi in ready_groups:
            _merge_group(gi)

        # 兜底定格: quota 中断/补投未跑的组 → 结果对齐 (parts 留盘, 下次续跑命中)
        results: list[dict[str, Any]] = []
        for group in groups:
            if group["result"] is not None:
                results.append(group["result"])
                continue
            base = {
                "rows": 0,
                "parts": int(group["parts"]),
                "field_chunks": len(group["field_groups"]),
                "api_rows": int(group["api_rows"]),
            }
            if group["errors"]:
                results.append({**base, "error": group["errors"][0], "quota_stopped": group["quota_stopped"]})
            elif group["quota_stopped"] or quota_stop:
                results.append({**base, "quota_stopped": True})
            else:  # retry_pool 因 quota_stop 未补投等残留场景
                results.append({**base, "error": "subtask_incomplete"})
        return results

    def _fetch_factor_field_group_to_frame(
        self,
        *,
        dataset: str,
        group_idx: int,
        year: int,
        fields: list[str],
        codes: list[str],
        start_date: str,
        end_date: str,
        code_batch_size: int,
        workers: int,
        tmp_dir: Path,
    ) -> dict[str, Any]:
        batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]
        tasks = [
            {
                "cache_root": str(self.storage.cache_root),
                "dataset_root": dataset,
                "chunk_idx": group_idx,
                "year": year,
                "fields": fields,
                "batch_idx": batch_idx,
                "batch": batch,
                "start_date": start_date,
                "end_date": end_date,
                "part_path": str(tmp_dir / f"group_{group_idx:04d}_batch_{batch_idx:04d}.parquet"),
                "write_mode": "replace",
            }
            for batch_idx, batch in enumerate(batches)
        ]

        if workers == 1:
            results = [self._fetch_factor_batch_inline(task) for task in tasks]
        else:
            results = []
            with ProcessPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(_fetch_factor_batch_process, task) for task in tasks]
                for future in as_completed(futures):
                    try:
                        results.append(future.result())
                    except Exception as exc:  # noqa: BLE001
                        results.append({"batch_idx": -1, "error": str(exc)})

        errors = []
        quota_stopped = False
        parts = 0
        api_rows = 0
        for item in sorted(results, key=lambda x: x.get("batch_idx", -1)):
            if item.get("quota_stopped"):
                quota_stopped = True
            if item.get("part"):
                parts += int(item["part"])
                api_rows += int(item.get("rows", 0))
            elif item.get("error"):
                errors.append(item)
        if errors:
            return {"error": errors[0]["error"], "parts": parts, "api_rows": api_rows}
        if quota_stopped:
            return {"quota_stopped": True, "parts": parts, "api_rows": api_rows}

        part_paths = sorted(tmp_dir.glob(f"group_{group_idx:04d}_batch_*.parquet"))
        if not part_paths:
            return {"df": pd.DataFrame(), "parts": 0, "api_rows": api_rows}

        frames = [pd.read_parquet(path) for path in part_paths]
        frame = pd.concat(frames, ignore_index=True, sort=False)
        frame = frame.drop_duplicates(subset=["secu_code", "date"], keep="last")
        frame = frame.sort_values(["secu_code", "date"]).reset_index(drop=True)
        keep_cols = ["secu_code", "date", *[field for field in fields if field in frame.columns]]
        return {"df": frame[keep_cols], "parts": parts, "api_rows": api_rows}

    def _fetch_factor_batch_inline(self, task: dict[str, Any]) -> dict[str, Any]:
        """串行分类更新复用当前 RQ 连接，避免每个 batch 重新 init。"""
        batch_idx = int(task["batch_idx"])
        dataset_root = str(task["dataset_root"])
        chunk_idx = int(task["chunk_idx"])
        year = int(task["year"])
        batch = list(task["batch"])
        fields = list(task["fields"])
        part_path = Path(task["part_path"])

        if self.quota.should_stop():
            return {"batch_idx": batch_idx, "quota_stopped": True}

        batch_error: str | None = None
        for _ in range(5):
            try:
                df = self.quota.rq.get_factor(
                    batch,
                    start_date=str(task["start_date"]),
                    end_date=str(task["end_date"]),
                    factor=fields,
                    expect_df=True,
                )
                if df is None or (hasattr(df, "empty") and df.empty):
                    return {"batch_idx": batch_idx, "rows": 0, "empty": True}

                df = self.structurer.structure(df)
                if df.empty:
                    return {"batch_idx": batch_idx, "rows": 0, "empty": True}

                df_bytes = df.memory_usage(deep=True).sum()
                self.quota.record("get_factor", dataset_root, len(batch), len(df), int(df_bytes))
                saved = self.storage._write_parquet(
                    df,
                    part_path,
                    ["secu_code", "date"],
                    write_mode=str(task.get("write_mode", "replace")),
                )
                return {"batch_idx": batch_idx, "rows": saved, "part": 1}
            except Exception as exc:  # noqa: BLE001
                try:
                    if self.quota.check_network_error(exc):
                        continue
                except SystemExit:
                    return {"batch_idx": batch_idx, "error": f"network_error_limit: {exc}"}
                if self.quota.is_quota_error(exc):
                    if self.quota.handle_api_quota_error():
                        continue
                    return {"batch_idx": batch_idx, "quota_stopped": True}
                batch_error = str(exc)
                logger.warning(
                    "%s chunk_%04d %s batch_%04d error: %s",
                    dataset_root,
                    chunk_idx,
                    year,
                    batch_idx,
                    exc,
                )
                break

        return {"batch_idx": batch_idx, "error": batch_error or "unknown batch error"}

    def _prepare_factor_category_frame(self, frame: pd.DataFrame, fields: list[str]) -> pd.DataFrame:
        frame = frame.copy()
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame = frame.dropna(subset=["secu_code", "date"])
        for field in fields:
            if field not in frame.columns:
                frame[field] = float("nan")
        ordered = ["secu_code", "date", *fields]
        frame = frame[ordered]
        frame = frame.drop_duplicates(subset=["secu_code", "date"], keep="last")
        return frame.sort_values(["secu_code", "date"]).reset_index(drop=True)

    def _write_factor_category_year(
        self,
        *,
        dataset: str,
        year: int,
        frame: pd.DataFrame,
        fields: list[str],
        replace: bool,
        overlap_start: str | None,
    ) -> int:
        path = self.storage.cache_root / dataset / f"{year}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        expected_cols = ["secu_code", "date", *fields]
        frame = frame[expected_cols]
        if frame.empty:
            raise ValueError(f"{dataset}: 因子窗口全空，拒绝写入")
        # 财务科目可稀疏，但整市场某日所有因子全空不应推进水位。
        valid_rows = pd.Series(False, index=frame.index)
        for i in range(0, len(fields), 128):
            valid_rows |= frame[fields[i:i + 128]].notna().any(axis=1)
        valid_days = valid_rows.groupby(frame["date"]).any()
        if not valid_days.all():
            raise ValueError(f"{dataset}: 存在整市场因子全空日 {valid_days.index[~valid_days].tolist()}")
        if replace or not path.exists():
            return self.storage._write_parquet(
                frame,
                path,
                ["secu_code", "date"],
                write_mode="replace",
            )

        # 流式重写: 已有行按小批读出、截掉 overlap 起点之后的行, 攒成解码后
        # ≤ FACTOR_WRITE_BATCH_BYTES 的行组 (行数按列数换算) 写出, 最后追加增量。
        # 原实现整行组 read_row_group + to_pandas: income_statement 一个 48 万行的行组
        # 解码后约 14 GB, 7.2 GB 内存的 NAS 必然 OOM; 同时每次增量追加一个小行组,
        # 一年下来行组数线性膨胀 (3,644 列 × 每行组 ~140 字节元数据)。
        schema = pq.read_schema(path)
        schema_cols = list(schema.names)
        if set(schema_cols) == set(expected_cols):
            target = schema
        else:
            logger.warning(
                "%s: schema 变化 (%d → %d 列)，按目标列流式重写",
                path, len(schema_cols), len(expected_cols),
            )
            incoming_schema = pa.Schema.from_pandas(frame, preserve_index=False)
            target = pa.schema([
                schema.field(c) if c in schema_cols else incoming_schema.field(c)
                for c in expected_cols
            ])
        rows_per_group = max(1024, FACTOR_WRITE_BATCH_BYTES // (8 * max(1, len(target))))
        cutoff = pd.Timestamp(overlap_start) if overlap_start else None
        incoming_end = pd.to_datetime(frame["date"]).max()
        incoming_keys = pd.MultiIndex.from_frame(frame[["secu_code", "date"]])

        tmp = path.with_suffix(".tmp")
        writer = pq.ParquetWriter(str(tmp), target, compression="snappy")
        total_rows = 0
        buffer: list[pa.RecordBatch] = []
        buffered = 0

        def _flush() -> None:
            nonlocal buffer, buffered, total_rows
            if buffered:
                writer.write_table(pa.Table.from_batches(buffer, schema=target), row_group_size=buffered)
                total_rows += buffered
            buffer, buffered = [], 0

        try:
            parquet_file = pq.ParquetFile(path)
            read_cols = [c for c in target.names if c in schema_cols]
            # 小批 + 单线程解码, 攒满一个行组再写: Arrow 读宽表时每列按批大小预留缓冲,
            # 读侧占用约为一批体积的 3~4 倍; 多线程还会并行预读多列。income_statement 实测
            # (整行组批 + 多线程) 2.8 GB → (1/8 行组批 + 单线程) 1.2 GB, 行组大小不变
            read_rows = max(256, rows_per_group // 8)
            for batch in parquet_file.iter_batches(batch_size=read_rows, columns=read_cols, use_threads=False):
                if cutoff is not None:
                    dates = pd.to_datetime(batch.column("date").to_pandas(), errors="coerce")
                    overlap = (dates >= cutoff) & (dates <= incoming_end)
                    old_keys = pd.MultiIndex.from_arrays([
                        batch.column("secu_code").to_pandas()[overlap], dates[overlap],
                    ], names=["secu_code", "date"])
                    missing = old_keys.difference(incoming_keys)
                    if len(missing):
                        raise ValueError(f"{dataset}: 重叠窗口缺少 {len(missing)} 个旧主键，拒绝截尾")
                    # 分窗回补时保留尚未处理的后续日期；只替换已完整取回的区间。
                    keep = (~overlap).to_numpy()
                    if not keep.all():
                        batch = batch.filter(pa.array(keep))
                if batch.num_rows == 0:
                    continue
                batch = _conform_record_batch(batch, target)
                if buffered and buffered + batch.num_rows > rows_per_group:
                    _flush()
                buffer.append(batch)
                buffered += batch.num_rows
            _flush()
            # 一次转换, 类型已一致时不再 cast (宽表上每多一次拷贝就多一份增量帧体积)
            incoming = pa.Table.from_pandas(frame, preserve_index=False, columns=list(target.names))
            if not incoming.schema.equals(target, check_metadata=False):
                incoming = incoming.cast(target, safe=False)
            writer.write_table(incoming, row_group_size=rows_per_group)
            total_rows += incoming.num_rows
        except Exception:
            writer.close()
            if tmp.exists():
                tmp.unlink()
            raise
        else:
            writer.close()
            tmp.replace(path)
        return total_rows

    def _write_factor_category_success(
        self,
        *,
        dataset: str,
        category: str,
        year: int,
        fields: list[str],
        code_batch_size: int,
        code_count: int,
        workers: int,
        field_chunks: int,
        parts: int,
        api_rows: int,
        rows: int,
        start_date: str,
        end_date: str,
    ) -> None:
        payload = {
            "dataset": dataset,
            "category": category,
            "year": year,
            "fields": fields,
            "field_count": len(fields),
            "field_chunks": field_chunks,
            "code_batch_size": code_batch_size,
            "code_count": code_count,
            "workers": workers,
            "parts": parts,
            "api_rows": api_rows,
            "rows": rows,
            "start_date": start_date,
            "end_date": end_date,
            "layout": "category",
            "completed_at": datetime.now().isoformat(timespec="seconds"),
        }
        marker = self.storage.cache_root / dataset / f"{year}.json"
        marker.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))

    def _register_factor_category_declaration(self, dataset: str, category: str) -> None:
        try:
            from quant_core.state_index.registry_sync import upsert_raw_dataset

            spec = {
                "source": "ricequant",
                "backend": "parquet",
                "cache_dir": f"ricequant/{dataset}",
                "date_col": "date",
                "asset_col": "secu_code",
                "unique_key": ["secu_code", "date"],
                "table": "rq_" + dataset.replace("/", "_").lower(),
                "partition_pattern": "{year}.parquet",
                "tags": ["factor_all", "factor_category", category],
            }
            action = upsert_raw_dataset("rq_" + dataset.replace("/", "_").lower(), spec)
            logger.info("%s: raw_registry 分类声明已注册 (%s)", dataset, action)
        except Exception as exc:  # noqa: BLE001
            logger.warning("%s: raw_registry 分类声明注册失败 (拉取不受影响): %s", dataset, exc)

    def _factor_field_hash(self, fields: list[str]) -> str:
        cols = sorted(["secu_code", "date", *fields])
        return hashlib.sha256(",".join(cols).encode()).hexdigest()[:8]

    def _factor_chunk_year_complete(
        self,
        dataset_root: str,
        chunk_idx: int,
        year: int,
        fields: list[str],
        expected_code_count: int | None = None,
    ) -> bool:
        marker = self._factor_chunk_year_dir(dataset_root, chunk_idx, year) / "_SUCCESS.json"
        if not marker.exists():
            return False
        try:
            info = json.loads(marker.read_text("utf-8"))
        except Exception:
            return False
        marker_fields = set(info.get("fields") or [])
        if set(fields) != marker_fields:
            return False
        marker_code_count = info.get("code_count")
        if (
            expected_code_count is not None
            and marker_code_count is not None
            and int(marker_code_count) != int(expected_code_count)
        ):
            return False
        return int(info.get("parts", 0)) > 0 or bool(info.get("empty"))

    def _download_factor_chunk_year_parts(
        self,
        *,
        dataset_root: str,
        chunk_idx: int,
        year: int,
        fields: list[str],
        codes: list[str],
        code_batch_size: int,
        force: bool,
        workers: int,
    ) -> dict[str, Any]:
        """按代码批次落盘超宽因子 chunk，避免全年宽表攒内存。"""
        year_dir = self._factor_chunk_year_dir(dataset_root, chunk_idx, year)
        if force and year_dir.exists():
            for part in year_dir.glob("batch_*.parquet"):
                part.unlink()
            success = year_dir / "_SUCCESS.json"
            if success.exists():
                success.unlink()
        year_dir.mkdir(parents=True, exist_ok=True)

        success = year_dir / "_SUCCESS.json"
        if not force and success.exists():
            try:
                info = json.loads(success.read_text("utf-8"))
            except Exception:
                info = {}
            marker_code_count = info.get("code_count")
            if marker_code_count is not None and int(marker_code_count) != len(codes):
                logger.warning(
                    "%s chunk_%04d %s: code_count %s != %d，清理错误分区后重拉",
                    dataset_root,
                    chunk_idx,
                    year,
                    marker_code_count,
                    len(codes),
                )
                for part in year_dir.glob("batch_*.parquet"):
                    part.unlink()
                success.unlink()

        total_rows = 0
        part_count = 0
        skipped_parts = 0
        empty_batches = 0
        quota_stopped = False
        sd = f"{year}-01-01"
        ed = f"{year}-12-31" if year < date.today().year else date.today().strftime("%Y-%m-%d")
        batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]

        pending: list[tuple[int, list[str]]] = []
        for batch_idx, batch in enumerate(batches):
            if not force and (year_dir / f"batch_{batch_idx:04d}.parquet").exists():
                skipped_parts += 1
            else:
                pending.append((batch_idx, batch))

        if pending:
            tasks = [
                {
                    "cache_root": str(self.storage.cache_root),
                    "dataset_root": dataset_root,
                    "chunk_idx": chunk_idx,
                    "year": year,
                    "fields": fields,
                    "batch_idx": batch_idx,
                    "batch": batch,
                    "start_date": sd,
                    "end_date": ed,
                    "part_path": str(year_dir / f"batch_{batch_idx:04d}.parquet"),
                }
                for batch_idx, batch in pending
            ]
            if workers == 1:
                results = [self._fetch_factor_batch_inline(task) for task in tasks]
            else:
                results = []
                with ProcessPoolExecutor(max_workers=workers) as executor:
                    futures = [executor.submit(_fetch_factor_batch_process, task) for task in tasks]
                    for future in as_completed(futures):
                        try:
                            results.append(future.result())
                        except Exception as e:
                            results.append({"batch_idx": -1, "error": str(e)})

            errors = []
            for item in sorted(results, key=lambda x: x.get("batch_idx", -1)):
                if item.get("quota_stopped"):
                    quota_stopped = True
                if item.get("part"):
                    part_count += int(item["part"])
                    total_rows += int(item.get("rows", 0))
                elif item.get("empty"):
                    empty_batches += 1
                elif item.get("error"):
                    errors.append(item)
            if errors:
                return {
                    "rows": total_rows,
                    "parts": part_count,
                    "skipped_parts": skipped_parts,
                    "error": errors[0]["error"],
                }
            if quota_stopped:
                return {
                    "rows": total_rows,
                    "parts": part_count,
                    "skipped_parts": skipped_parts,
                    "quota_stopped": True,
                }

        success_payload = {
            "dataset": dataset_root,
            "chunk": f"chunk_{chunk_idx:04d}",
            "year": year,
            "fields": fields,
            "field_count": len(fields),
            "code_batch_size": code_batch_size,
            "code_count": len(codes),
            "workers": workers,
            "parts": part_count + skipped_parts,
            "new_parts": part_count,
            "skipped_parts": skipped_parts,
            "empty_batches": empty_batches,
            "rows": total_rows,
            "empty": part_count == 0 and skipped_parts == 0,
            "completed_at": datetime.now().isoformat(timespec="seconds"),
        }
        (year_dir / "_SUCCESS.json").write_bytes(
            json.dumps(success_payload, ensure_ascii=False, indent=2).encode("utf-8")
        )
        self._mark_year_done(
            f"{dataset_root}/chunk_{chunk_idx:04d}",
            year,
            total_rows,
            0,
            {"name": f"{dataset_root}/chunk_{chunk_idx:04d}"},
            {"col_count": len(fields) + 2, "col_hash": hashlib.sha256(",".join(sorted(["secu_code", "date"] + fields)).encode()).hexdigest()[:8]},
        )
        return {"rows": total_rows, "parts": part_count, "skipped_parts": skipped_parts}

    def _update_factor_chunk_year_parts(
        self,
        *,
        dataset_root: str,
        chunk_idx: int,
        year: int,
        fields: list[str],
        codes: list[str],
        code_batch_size: int,
        target_end: str,
        workers: int,
    ) -> dict[str, Any]:
        year_dir = self._factor_chunk_year_dir(dataset_root, chunk_idx, year)
        year_dir.mkdir(parents=True, exist_ok=True)

        target_end_date = date.fromisoformat(str(target_end)[:10])
        year_start = date(year, 1, 1)
        batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]
        expected_names = {f"batch_{idx:04d}.parquet" for idx in range(len(batches))}
        for stale_part in year_dir.glob("batch_*.parquet"):
            if stale_part.name not in expected_names:
                logger.info(
                    "%s chunk_%04d %s: remove stale batch outside current universe: %s",
                    dataset_root,
                    chunk_idx,
                    year,
                    stale_part.name,
                )
                stale_part.unlink()

        pending: list[dict[str, Any]] = []
        skipped_parts = 0

        for batch_idx, batch in enumerate(batches):
            part_path = year_dir / f"batch_{batch_idx:04d}.parquet"
            start_date = year_start
            if part_path.exists():
                try:
                    existing_dates = pd.read_parquet(part_path, columns=["date"])
                    if not existing_dates.empty:
                        last_date = pd.to_datetime(
                            existing_dates["date"],
                            errors="coerce",
                        ).dropna().max()
                        if pd.notna(last_date):
                            last = last_date.date()
                            if last >= target_end_date:
                                skipped_parts += 1
                                continue
                            start_date = last + timedelta(days=1)
                except Exception as e:
                    logger.warning(
                        "%s chunk_%04d %s batch_%04d 读取已有日期失败，将从年初重拉合并: %s",
                        dataset_root,
                        chunk_idx,
                        year,
                        batch_idx,
                        e,
                    )
            if start_date > target_end_date:
                skipped_parts += 1
                continue
            pending.append(
                {
                    "cache_root": str(self.storage.cache_root),
                    "dataset_root": dataset_root,
                    "chunk_idx": chunk_idx,
                    "year": year,
                    "fields": fields,
                    "batch_idx": batch_idx,
                    "batch": batch,
                    "start_date": start_date.isoformat(),
                    "end_date": target_end_date.isoformat(),
                    "part_path": str(part_path),
                    "write_mode": "merge",
                }
            )

        total_rows = 0
        new_parts = 0
        empty_batches = 0
        quota_stopped = False
        if pending:
            if workers == 1:
                results = [self._fetch_factor_batch_inline(task) for task in pending]
            else:
                results = []
                with ProcessPoolExecutor(max_workers=workers) as executor:
                    futures = [executor.submit(_fetch_factor_batch_process, task) for task in pending]
                    for future in as_completed(futures):
                        try:
                            results.append(future.result())
                        except Exception as e:
                            results.append({"batch_idx": -1, "error": str(e)})

            errors = []
            for item in sorted(results, key=lambda x: x.get("batch_idx", -1)):
                if item.get("quota_stopped"):
                    quota_stopped = True
                if item.get("part"):
                    new_parts += int(item["part"])
                    total_rows += int(item.get("rows", 0))
                elif item.get("empty"):
                    empty_batches += 1
                elif item.get("error"):
                    errors.append(item)
            if errors:
                return {
                    "rows": total_rows,
                    "parts": len(list(year_dir.glob("batch_*.parquet"))),
                    "new_parts": new_parts,
                    "skipped_parts": skipped_parts,
                    "error": errors[0]["error"],
                }
            if quota_stopped:
                return {
                    "rows": total_rows,
                    "parts": len(list(year_dir.glob("batch_*.parquet"))),
                    "new_parts": new_parts,
                    "skipped_parts": skipped_parts,
                    "quota_stopped": True,
                }

        total_parts = len(list(year_dir.glob("batch_*.parquet")))
        success_payload = {
            "dataset": dataset_root,
            "chunk": f"chunk_{chunk_idx:04d}",
            "year": year,
            "fields": fields,
            "field_count": len(fields),
            "code_batch_size": code_batch_size,
            "code_count": len(codes),
            "workers": workers,
            "parts": total_parts,
            "new_parts": new_parts,
            "skipped_parts": skipped_parts,
            "empty_batches": empty_batches,
            "rows": total_rows,
            "empty": total_parts == 0,
            "incremental": True,
            "target_end_date": target_end_date.isoformat(),
            "completed_at": datetime.now().isoformat(timespec="seconds"),
        }
        (year_dir / "_SUCCESS.json").write_bytes(
            json.dumps(success_payload, ensure_ascii=False, indent=2).encode("utf-8")
        )
        self._mark_year_done(
            f"{dataset_root}/chunk_{chunk_idx:04d}",
            year,
            total_rows,
            0,
            {"name": f"{dataset_root}/chunk_{chunk_idx:04d}"},
            {"col_count": len(fields) + 2, "col_hash": hashlib.sha256(",".join(sorted(["secu_code", "date"] + fields)).encode()).hexdigest()[:8]},
        )
        return {"rows": total_rows, "parts": total_parts, "new_parts": new_parts, "skipped_parts": skipped_parts}

    def _mark_year_done(self, dataset: str, year: int, rows: int, mb: float,
                        ds_cfg: dict, col_info: dict | None = None):
        phase_num = self._find_phase_num(dataset, ds_cfg)
        phases = self.progress.setdefault("phases", {})
        phase = phases.setdefault(str(phase_num), {"name": "", "status": "in_progress", "datasets": {}})
        ds = phase["datasets"].setdefault(dataset, {"status": "in_progress", "completed_years": []})
        if str(year) not in ds["completed_years"]:
            ds["completed_years"].append(str(year))
        stats = {"rows": rows, "mb": round(mb, 2)}
        if col_info:
            stats["col_count"] = col_info["col_count"]
            stats["col_hash"] = col_info["col_hash"]
        ds.setdefault("year_stats", {})[str(year)] = stats
        self._save_progress()

    def _mark_dataset_done(self, dataset: str, rows: int, ds_cfg: dict):
        phase_num = self._find_phase_num(dataset, ds_cfg)
        phases = self.progress.setdefault("phases", {})
        phase = phases.setdefault(str(phase_num), {"name": "", "status": "in_progress", "datasets": {}})
        mb = 0
        try:
            info = self.storage.status(dataset)
            mb = info.get("size_mb", 0)
        except Exception:
            pass
        phase["datasets"][dataset] = {"status": "completed", "rows": rows, "mb": round(mb, 2)}
        self._save_progress()

    def _mark_field_backfill_done(self, dataset: str, year: int, fields: list[str], rows: int):
        backfills = self.progress.setdefault("field_backfills", {})
        ds = backfills.setdefault(dataset, {})
        year_entry = ds.setdefault(str(year), {"fields": [], "rows": 0})
        existing_fields = set(year_entry.get("fields", []))
        year_entry["fields"] = sorted(existing_fields | set(fields))
        year_entry["rows"] = rows
        year_entry["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self._save_progress()

    def _mark_wide_column_backfill_done(self, dataset: str, year: int, columns: list[str], rows: int):
        backfills = self.progress.setdefault("wide_column_backfills", {})
        ds = backfills.setdefault(dataset, {})
        year_entry = ds.setdefault(str(year), {"columns": [], "rows": 0})
        existing_columns = set(year_entry.get("columns", []))
        year_entry["columns"] = sorted(existing_columns | set(columns))
        year_entry["rows"] = rows
        year_entry["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self._save_progress()

    def _find_phase_num(self, dataset: str, ds_cfg: dict) -> str:
        for p in self.cfg.get("phases", []):
            if dataset in p.get("datasets", []):
                return str(p["phase_num"])
        if (
            str(dataset).startswith(f"{FACTOR_CATEGORY_DATASET_ROOT}/")
            or str(dataset).startswith(f"{FACTOR_CHUNK_DATASET_ROOT}/")
        ):
            return "factor_all"
        return "1"

    def _write_factor_category_manifest(
        self,
        *,
        dataset_root: str,
        factors: list[str],
        code_batch_size: int,
        field_chunk_size: int,
        workers: int,
        category_workers: int,
        years: list[int],
        pipelines: list[dict[str, Any]],
        scheduler: str = "category",
        pool_workers: int = 0,
    ) -> None:
        root = self.storage.cache_root / dataset_root
        root.mkdir(parents=True, exist_ok=True)
        manifest = {
            "dataset": dataset_root,
            "api": "rqdatac.get_factor",
            "layout": "category",
            "scheduler": scheduler,
            "factor_count": len(factors),
            "category_count": len(pipelines),
            "field_chunk_size": field_chunk_size,
            "code_batch_size": code_batch_size,
            "workers": workers,
            "category_workers": category_workers,
            "worker_type": "process",
            "parallelism": {
                "scheduler": scheduler,
                "pool_workers": pool_workers,
                "category_workers": category_workers,
                "batch_workers_per_category": workers,
            },
            "universe_mode": "year_effective_cs",
            "universe_rule": "listed_date <= year_end and (de_listed_date is empty or de_listed_date >= year_start)",
            "years_requested": years,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "categories": [
                {
                    "category": item["category"],
                    "dataset": item["dataset"],
                    "field_count": len(item["fields"]),
                    "first_field": item["fields"][0],
                    "last_field": item["fields"][-1],
                    "fields": item["fields"],
                }
                for item in pipelines
            ],
        }
        (root / "manifest.json").write_bytes(
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        )

    def _write_factor_all_manifest(
        self,
        *,
        dataset_root: str,
        factors: list[str],
        field_chunk_size: int,
        code_batch_size: int,
        workers: int,
        years: list[int],
        chunks: list[list[str]],
    ):
        root = self.storage.cache_root / dataset_root
        root.mkdir(parents=True, exist_ok=True)

        manifest = {
            "dataset": dataset_root,
            "api": "rqdatac.get_factor",
            "factor_count": len(factors),
            "field_chunk_size": field_chunk_size,
            "code_batch_size": code_batch_size,
            "workers": workers,
            "worker_type": "process",
            "universe_mode": "year_effective_cs",
            "universe_rule": "listed_date <= year_end and (de_listed_date is empty or de_listed_date >= year_start)",
            "chunk_count": len(chunks),
            "years_requested": years,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "chunks": [
                {
                    "chunk": f"chunk_{idx:04d}",
                    "field_count": len(fields),
                    "first_field": fields[0],
                    "last_field": fields[-1],
                    "fields": fields,
                }
                for idx, fields in enumerate(chunks)
            ],
        }
        (root / "manifest.json").write_bytes(
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        )

        chunk_count = math.ceil(len(factors) / field_chunk_size) if field_chunk_size else 0
        readme = f"""---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
---

# {dataset_root} — 米筐 A股 get_factor 全量因子日频落地

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]
> 下游: [[matrix/catalog|matrix catalog]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(codes, factors, start_date, end_date, expect_df=True)`
- **字段全集**: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]
- **因子总数**: {len(factors):,}
- **生成时间**: {datetime.now().isoformat(timespec="seconds")}

## 分区结构

全量字段过宽，按字段 chunk + 年度 + 股票代码批次分区落盘，保证每个 stockpart 取到即写入:

```text
{dataset_root}/
├── manifest.json
├── chunk_0000/year=2026/batch_0000.parquet
├── chunk_0000/year=2026/_SUCCESS.json
├── chunk_0001/year=2026/batch_0000.parquet
└── ...
```

- **chunk 数**: {chunk_count}
- **每个 chunk 字段数**: {field_chunk_size}
- **每批代码数**: {code_batch_size}
- **并行进程数**: {workers}
- **股票池口径**: 年度有效 A 股股票池 (`listed_date <= year_end` 且 `de_listed_date` 为空或 `>= year_start`)
- **年度下载顺序**: {', '.join(str(y) for y in years)}
- **主键**: `(secu_code, date)`

## 使用约束

这是 raw 层全量落地，不可被因子、策略或 Web 直接消费。需要使用时，先根据 `manifest.json` 定位字段所在 chunk，再按年度读取该 chunk 下的 batch parquet，并通过 `/auto-data:matrix` 或 `python -m quant_core.data.matrix build` 转成具体 matrix。

"""
        (root / "README.md").write_text(readme, encoding="utf-8")
