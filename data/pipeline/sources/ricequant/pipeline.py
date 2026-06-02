"""米筐可配置数据管道。"""

from __future__ import annotations

import hashlib
import json
import logging
import math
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

    def run_all_factors(
        self,
        *,
        years: list[int] | None = None,
        start_year: int = 2010,
        end_year: int | None = None,
        field_chunk_size: int = 25,
        code_batch_size: int = 200,
        dataset_root: str = "cn_cs_factor_all_1d",
        limit_chunks: int | None = None,
        force: bool = False,
    ) -> dict:
        """下载米筐 get_factor 全量 A 股日频因子。

        全量因子字段过宽，按字段 chunk 拆成:
        `.data/raw/ricequant/{dataset_root}/chunk_XXXX/{year}.parquet`。
        年份按倒序执行，满足 2026 → 2010 这类配额耗尽式回补。
        """
        if field_chunk_size <= 0:
            raise ValueError("field_chunk_size 必须大于 0")
        if code_batch_size <= 0:
            raise ValueError("code_batch_size 必须大于 0")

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
            years=years,
            chunks=chunks,
        )

        summary: dict[str, Any] = {
            "dataset_root": dataset_root,
            "factor_count": len(factors),
            "field_chunk_size": field_chunk_size,
            "chunk_count": len(chunks),
            "years": years,
            "completed": [],
            "skipped": [],
            "empty": [],
            "errors": [],
            "quota_stopped": False,
        }

        codes = self.quota.get_all_codes("CS")
        if not codes:
            summary["errors"].append({"error": "empty_code_universe"})
            return summary

        for year in years:
            if self.quota.should_stop():
                summary["quota_stopped"] = True
                break

            for chunk_idx, fields in enumerate(chunks):
                if self.quota.should_stop():
                    summary["quota_stopped"] = True
                    break

                chunk_name = f"{dataset_root}/chunk_{chunk_idx:04d}"
                if not force and self._factor_chunk_year_complete(dataset_root, chunk_idx, year, fields):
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

            if summary["quota_stopped"]:
                break

        return summary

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

    def _factor_chunk_dir(self, dataset_root: str, chunk_idx: int) -> Path:
        return self.storage.cache_root / dataset_root / f"chunk_{chunk_idx:04d}"

    def _factor_chunk_year_dir(self, dataset_root: str, chunk_idx: int, year: int) -> Path:
        return self._factor_chunk_dir(dataset_root, chunk_idx) / f"year={year}"

    def _factor_chunk_year_complete(
        self,
        dataset_root: str,
        chunk_idx: int,
        year: int,
        fields: list[str],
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

        sd = f"{year}-01-01"
        ed = f"{year}-12-31" if year < date.today().year else date.today().strftime("%Y-%m-%d")
        total_rows = 0
        part_count = 0
        skipped_parts = 0
        empty_batches = 0
        batches = [codes[i: i + code_batch_size] for i in range(0, len(codes), code_batch_size)]

        for batch_idx, batch in enumerate(batches):
            part_path = year_dir / f"batch_{batch_idx:04d}.parquet"
            if not force and part_path.exists():
                skipped_parts += 1
                continue
            if self.quota.should_stop():
                return {
                    "rows": total_rows,
                    "parts": part_count,
                    "skipped_parts": skipped_parts,
                    "quota_stopped": True,
                }

            batch_error: str | None = None
            for _ in range(5):
                try:
                    df = self.quota.rq.get_factor(
                        batch,
                        start_date=sd,
                        end_date=ed,
                        factor=fields,
                        expect_df=True,
                    )
                    if df is None or (hasattr(df, "empty") and df.empty):
                        empty_batches += 1
                        df = None
                    else:
                        df = self.structurer.structure(df)
                    if df is not None and not df.empty:
                        df_bytes = df.memory_usage(deep=True).sum()
                        self.quota.record("get_factor", dataset_root, len(batch), len(df), int(df_bytes))
                        saved = self.storage._write_parquet(
                            df,
                            part_path,
                            ["secu_code", "date"],
                            write_mode="replace",
                        )
                        total_rows += saved
                        part_count += 1
                    batch_error = None
                    break
                except Exception as e:
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if self.quota.handle_api_quota_error():
                            continue
                        return {
                            "rows": total_rows,
                            "parts": part_count,
                            "skipped_parts": skipped_parts,
                            "quota_stopped": True,
                        }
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
            if batch_error and batch_idx == 0 and part_count == 0 and skipped_parts == 0:
                return {
                    "rows": total_rows,
                    "parts": part_count,
                    "skipped_parts": skipped_parts,
                    "error": batch_error,
                }

        success_payload = {
            "dataset": dataset_root,
            "chunk": f"chunk_{chunk_idx:04d}",
            "year": year,
            "fields": fields,
            "field_count": len(fields),
            "code_batch_size": code_batch_size,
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

    def _find_phase_num(self, dataset: str, ds_cfg: dict) -> str:
        for p in self.cfg.get("phases", []):
            if dataset in p.get("datasets", []):
                return str(p["phase_num"])
        if str(dataset).startswith("cn_cs_factor_all_1d/"):
            return "factor_all"
        return "1"

    def _write_factor_all_manifest(
        self,
        *,
        dataset_root: str,
        factors: list[str],
        field_chunk_size: int,
        code_batch_size: int,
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

全量字段过宽，按字段 chunk + 年度 + 代码批次分区落盘，保证每批取到即写入:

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
- **年度下载顺序**: {', '.join(str(y) for y in years)}
- **主键**: `(secu_code, date)`

## 使用约束

这是 raw 层全量落地，不可被因子、策略或 Web 直接消费。需要使用时，先根据 `manifest.json` 定位字段所在 chunk，再按年度读取该 chunk 下的 batch parquet，并通过 matrix-build 转成具体 matrix。

"""
        (root / "README.md").write_text(readme, encoding="utf-8")
