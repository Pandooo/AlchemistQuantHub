"""FMP 可配置数据管道。"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from data.pipeline.sources.fmp.fetcher import FmpFetcher
from data.pipeline.sources.fmp.storage import FmpStorage

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"
_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "fmp"
_PROGRESS_FILE = Path(__file__).resolve().parents[4] / "logs" / "fmp" / ".quota" / "fetch_progress.json"


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


class FmpPipeline:
    """FMP 数据管道。

    用法:
        pipeline = FmpPipeline()
        pipeline.run_dataset("us_acs_eod")
        pipeline.update_dataset("us_acs_eod")
        pipeline.update_all()
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.cfg = config or _load_config()
        self.storage = FmpStorage(_CACHE_ROOT)
        self.fetcher = FmpFetcher(_CACHE_ROOT)
        self._progress: dict | None = None

    @property
    def progress(self) -> dict:
        if self._progress is None:
            self._progress = self._load_progress()
        return self._progress

    # ── 核心方法 ───────────────────────────────────────────

    def run_dataset(
        self,
        name: str,
        years: list[int] | None = None,
        force: bool = False,
        replace: bool = False,
        incremental_start: str | None = None,
    ) -> dict:
        """运行单个数据集的管道。"""
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "snapshot")
        dedup_keys = ds_cfg.get("dedup_keys")
        date_col = ds_cfg.get("date_col", "date")
        write_mode = "replace" if replace else "merge"

        def skip_check(dataset: str, symbol: str) -> bool:
            if force:
                return False
            return self._is_symbol_done(dataset, symbol)

        total_rows = 0
        errors: dict[str, str] = {}
        pending_sidecars: dict[str, object] = {}

        for result in self.fetcher.fetch(name, ds_cfg, years=years, skip_check=skip_check,
                                         incremental_start=incremental_start):
            if result.df is None or result.df.empty:
                if result.metadata.get("error"):
                    errors[result.metadata["symbol"]] = result.metadata["error"]
                continue

            if mode == "snapshot":
                filename = ds_cfg.get("storage_filename", "snapshot.parquet")
                saved = self.storage.save(result.df, name, dedup_keys, filename=filename, write_mode=write_mode)
                total_rows += saved
                logger.info("%s snapshot: %d rows", name, saved)
            else:
                saved = self.storage.save_by_year(result.df, name, date_col, dedup_keys, write_mode=write_mode)
                total_rows += saved
                sym = result.metadata.get("symbol", "")
                if sym:
                    self._mark_symbol_done(name, sym)
                    logger.info("%s %s: %d rows", name, sym, saved)
            pending_sidecars.update(result.metadata.get("sidecars", {}))

        for filename, payload in sorted(pending_sidecars.items()):
            self.storage.save_json(payload, name, filename)
            logger.info("%s sidecar: %s", name, filename)

        if errors:
            logger.warning("%s: %d 个 symbol 错误", name, len(errors))

        self._register_declaration(name, ds_cfg)
        return {"dataset": name, "rows": total_rows, "errors": len(errors)}

    def update_dataset(self, name: str) -> dict:
        """增量更新: 检测缺失数据，最小化拉取量 + schema 一致性检查。"""
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "snapshot")

        if mode == "snapshot":
            return self.run_dataset(name, force=True)
        if mode == "exchange_calendar":
            logger.info("%s: 稀疏例外表执行完整刷新", name)
            return self.run_dataset(name, force=True, replace=True)

        cached_years = self.storage.get_cached_years(name)
        if cached_years:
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

        date_col = ds_cfg.get("date_col", "date")
        incremental_start = None
        last_date = self.storage.get_last_date(name, date_col) if date_col else None
        if last_date:
            overlap_days = int(self.cfg.get("update", {}).get("overlap_days", 5))
            incremental_start = str((pd.Timestamp(last_date) - timedelta(days=overlap_days)).date())
            logger.info("%s: 增量从 %s 起步 (%d 自然日回看, last_date=%s)",
                        name, incremental_start, overlap_days, last_date)

        if not incremental_start and not cached_years:
            logger.info("%s: 无缓存数据, 执行全量拉取", name)
            return self.run_dataset(name)

        if not incremental_start:
            logger.info("%s: 已是最新", name)
            self._register_declaration(name, ds_cfg)
            return {"dataset": name, "rows": 0, "status": "up_to_date"}

        logger.info("%s: 增量更新 from=%s", name, incremental_start)
        return self.run_dataset(name, force=True, incremental_start=incremental_start)

    def update_all(self, exclude: set[str] | None = None) -> dict:
        """增量更新全部数据集。"""
        exclude = exclude or set()
        results = []
        for name in sorted(self.cfg.get("datasets", {})):
            if name in exclude:
                logger.info("跳过: %s", name)
                continue
            logger.info("→ %s", name)
            result = self.update_dataset(name)
            results.append(result)
        return {"datasets": results}

    def clean_dataset(self, name: str, years: list[int] | None = None, progress_only: bool = False) -> dict:
        """清除数据集缓存文件和进度标记。"""
        cleaned_files = 0
        if not progress_only:
            d = _CACHE_ROOT / name
            if years:
                for y in years:
                    if self.storage.delete_year(name, y):
                        cleaned_files += 1
            elif d.exists():
                for f in d.glob("*.parquet"):
                    f.unlink()
                    cleaned_files += 1

        cleaned_progress = False
        if name in self.progress.get("datasets", {}):
            del self.progress["datasets"][name]
            self._save_progress(self.progress)
            cleaned_progress = True

        return {"cleaned_files": cleaned_files, "cleaned_progress": cleaned_progress}

    # ── 注册 ───────────────────────────────────────────────

    def _register_declaration(self, name: str, ds_cfg: dict) -> None:
        """拉取落地后把消费侧声明 upsert 入统一状态库 raw_registry。"""
        try:
            date_col = ds_cfg.get("date_col", "date")
            dedup = list(ds_cfg.get("dedup_keys") or ())
            asset_col = next((k for k in dedup if k != date_col), "")
            mode = ds_cfg.get("mode", "snapshot")
            partition_pattern = "snapshot.parquet" if mode == "snapshot" else "{year}.parquet"
            spec = {
                "source": "fmp",
                "backend": "parquet",
                "cache_dir": f"fmp/{name}",
                "date_col": date_col if mode != "snapshot" else "",
                "asset_col": asset_col,
                "unique_key": dedup,
                "table": "fmp_" + name.replace("/", "_").lower(),
                "partition_pattern": partition_pattern,
            }
            from quant_core.state_index.registry_sync import upsert_raw_dataset
            action = upsert_raw_dataset("fmp_" + name.replace("/", "_").lower(), spec)
            logger.info("%s: raw_registry 声明已注册 (%s)", name, action)
        except Exception as exc:
            logger.warning("%s: raw_registry 注册失败 (拉取不受影响): %s", name, exc)

    def register_all_declarations(self) -> dict:
        """全量对账: config.yaml 全部 datasets 声明刷入统一状态库。"""
        results = {"created": 0, "updated": 0, "failed": []}
        for name in sorted(self.cfg.get("datasets", {})):
            try:
                ds_cfg = self.resolve_dataset_config(name)
                self._register_declaration(name, ds_cfg)
            except Exception as exc:
                results["failed"].append(f"{name}: {exc}")
        return results

    # ── 配置 ───────────────────────────────────────────────

    def resolve_dataset_config(self, name: str) -> dict:
        """合并数据集配置与全局默认值。"""
        datasets = self.cfg.get("datasets", {})
        if name not in datasets:
            raise KeyError(f"未知数据集: {name}")
        ds = datasets[name].copy()
        for key, val in self.cfg.get("defaults", {}).items():
            ds.setdefault(key, val)
        ds["name"] = name
        return ds

    # ── 进度管理 ───────────────────────────────────────────

    def _load_progress(self) -> dict:
        if _PROGRESS_FILE.exists():
            try:
                return json.loads(_PROGRESS_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"datasets": {}}

    def _save_progress(self, progress: dict) -> None:
        _PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PROGRESS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(_PROGRESS_FILE)

    def _mark_symbol_done(self, dataset: str, symbol: str) -> None:
        ds_progress = self.progress.setdefault("datasets", {}).setdefault(dataset, {
            "status": "in_progress",
            "completed_symbols": [],
            "errors": {},
        })
        if symbol not in ds_progress["completed_symbols"]:
            ds_progress["completed_symbols"].append(symbol)
        ds_progress["updated_at"] = str(date.today())
        self._save_progress(self.progress)

    def _is_symbol_done(self, dataset: str, symbol: str) -> bool:
        ds_progress = self.progress.get("datasets", {}).get(dataset, {})
        return symbol in ds_progress.get("completed_symbols", [])
