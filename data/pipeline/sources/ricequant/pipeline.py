"""米筐可配置数据管道。"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from data.pipeline.sources.ricequant.fetcher import RqFetcher
from data.pipeline.sources.ricequant.quota import QuotaManager
from data.pipeline.sources.ricequant.storage import RqStorage
from data.pipeline.sources.ricequant.structurer import RqStructurer

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"
_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "ricequant"
_PROGRESS_FILE = _CACHE_ROOT / ".quota" / "fetch_progress.json"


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
        date_col = ds_cfg.get("date_col", "date")
        write_mode = "replace" if replace else "merge"

        def skip_check(dataset, year):
            if force:
                return False
            if year is None:
                return self._is_dataset_done(dataset)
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

        if mode in ("D",):
            return self.run_dataset(name)

        # Schema 一致性检查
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
        start_year = ds_cfg.get("start_year", 2005)
        current_year = date.today().year
        end_year = ds_cfg.get("end_year", current_year)

        all_years = set(range(start_year, end_year + 1))
        missing_years = sorted(all_years - set(cached_years))

        incremental_start = None
        last_date = self.storage.get_last_date(name, date_col)
        if last_date and current_year in cached_years:
            from datetime import timedelta
            overlap_days = 3
            fetch_from = date.fromisoformat(last_date) - timedelta(days=overlap_days)
            incremental_start = fetch_from.isoformat()
            logger.info("%s: 增量从 %s 起步 (last_date=%s)", name, incremental_start, last_date)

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
            return {"dataset": name, "rows": 0, "status": "up_to_date"}

        logger.info("%s: 增量更新 %d 个年份: %s", name, len(years_to_fetch), years_to_fetch)
        return self.run_dataset(name, years=years_to_fetch, force=True,
                                incremental_start=incremental_start)

    def update_all(self, exclude: set[str] | None = None) -> dict:
        """全量增量更新。"""
        excluded = set(exclude or ())
        updated = []
        skipped = []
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
                self.update_dataset(ds_name)
                updated.append(ds_name)
        return {"updated": updated, "skipped": skipped, "quota_stopped": quota_stopped}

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

    def _find_phase_num(self, dataset: str, ds_cfg: dict) -> str:
        for p in self.cfg.get("phases", []):
            if dataset in p.get("datasets", []):
                return str(p["phase_num"])
        return "1"
