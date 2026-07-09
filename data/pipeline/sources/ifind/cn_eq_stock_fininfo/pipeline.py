"""iFinD A股财务报表 Pipeline — chunk 级获取与检查点。

获取策略:
  - 每次 API = active_codes × ≤50 指标 × 1 日期
  - BS(186) → 4 chunks, IS(105) → 3, CF(123) → 3, Meta(3) → 1 = 11 次/日期
  - Notes(1193, 18组) → ~24 chunks/日期
  - 按 IPO 过滤: 越老的日期越少股票, dataVol 递减
  - 每个 chunk 成功立即 merge 到 parquet, 断点精确到 chunk

存储: .cache/ifind/cn_eq_stock_fininfo/{bs,is,cf,notes}/MRQ/{year}.parquet
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from data.pipeline.clients.ths_client import ThsQuotaError

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"

CHUNK_SIZE = 50


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


def _chunk_list(lst: list, size: int) -> list[list]:
    return [lst[i : i + size] for i in range(0, len(lst), size)]


class FinfoPipeline:

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.cfg = config or _load_config()
        self._client = None

    @property
    def client(self):
        if self._client is None:
            from data.pipeline.clients.ths_client import create_ths_client
            self._client = create_ths_client()
        return self._client

    @property
    def cache_dir(self) -> Path:
        from data.pipeline.base.cache_path import IFIND_CACHE
        d = IFIND_CACHE / self.cfg["storage"]["base_dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def ifind_cache(self) -> Path:
        from data.pipeline.base.cache_path import IFIND_CACHE
        return IFIND_CACHE

    def _fetcher(self):
        from .fetcher import FininfoFetcher
        return FininfoFetcher(self.client, self.cfg)

    def _storage(self):
        from .storage import FininfoStorage
        return FininfoStorage(self.cache_dir, self.cfg)

    def _recognizer(self):
        from .recognizer import FininfoRecognizer
        return FininfoRecognizer(self.cache_dir)

    # ── 构建 chunk 计划 ──

    def _build_chunk_plan(self, include_notes: bool) -> list[dict[str, Any]]:
        """构建所有 chunk 的执行计划。

        返回: [{layer, chunk_key, indicators, indiparams}, ...]
        """
        plan: list[dict[str, Any]] = []

        # 三张表: bs, is, cf
        for layer_name, layer_cfg in self.cfg["layers"].items():
            chunks = _chunk_list(layer_cfg["indicators"], CHUNK_SIZE)
            for idx, chunk_indis in enumerate(chunks):
                plan.append({
                    "layer": layer_name,
                    "chunk_key": f"{layer_name}_{idx}",
                    "indicators": chunk_indis,
                    "indiparams": layer_cfg["indiparams"],
                })

        # Meta
        meta_indis = self.cfg.get("meta_indicators", [])
        if meta_indis:
            plan.append({
                "layer": "meta",
                "chunk_key": "meta_0",
                "indicators": meta_indis,
                "indiparams": self.cfg["meta_indiparams"],
                "is_meta": True,
            })

        # Notes
        if include_notes:
            for gidx, group in enumerate(self.cfg.get("notes", {}).get("groups", [])):
                chunks = _chunk_list(group["indicators"], CHUNK_SIZE)
                for cidx, chunk_indis in enumerate(chunks):
                    plan.append({
                        "layer": "notes",
                        "chunk_key": f"notes_g{gidx}_{cidx}",
                        "indicators": chunk_indis,
                        "indiparams": group["indiparams"],
                    })

        return plan

    # ── Step 1: 代码列表 ──

    def fetch_stock_codes(self) -> list[str]:
        src = self.cfg["codes_source"]
        resp = self.client.data_pool(
            reportname=src["reportname"],
            functionpara={"date": time.strftime("%Y%m%d"), "blockname": src["blockname"]},
            outputpara="p03291_f002,p03291_f003",
        )
        tables = resp.get("tables", [])
        if tables:
            all_codes = tables[0].get("table", {}).get("p03291_f002", [])
            codes = [c for c in all_codes if not c.endswith(".BJ")]
            logger.info("A股代码: %d (排除北交所 %d)", len(codes), len(all_codes) - len(codes))
            return codes
        return []

    # ── 主流程 ──

    def run(
        self,
        include_notes: bool = True,
        force: bool = False,
        max_empty: int = 8,
    ) -> None:
        logger.info("=== iFinD 财务报表 Pipeline 开始 ===")

        codes = self.fetch_stock_codes()
        if not codes:
            logger.error("未获取到A股代码")
            return

        # IPO 映射 (用于按日期过滤股票)
        from .recognizer import FininfoRecognizer
        ipo_map = FininfoRecognizer.load_ipo_map(self.ifind_cache, self.cfg)

        # chunk 计划
        plan = self._build_chunk_plan(include_notes)
        stmt_plan = [p for p in plan if p["layer"] != "notes"]
        notes_plan = [p for p in plan if p["layer"] == "notes"]
        all_chunk_keys = [p["chunk_key"] for p in plan]

        logger.info(
            "Chunk plan: 三张表+meta=%d chunks, notes=%d chunks, total=%d",
            len(stmt_plan), len(notes_plan), len(plan),
        )

        # 日期序列
        recognizer = self._recognizer()
        fcfg = self.cfg["fetch"]
        all_dates = FininfoRecognizer.generate_date_sequence(
            start_year=fcfg["start_year"],
            min_year=fcfg["min_year"],
            report_dates=self.cfg["report_dates"],
        )

        if not force:
            all_dates = [
                d for d in all_dates
                if not recognizer.is_date_fully_done(d, all_chunk_keys)
            ]

        logger.info("待获取: %d 日期切片", len(all_dates))

        fetcher = self._fetcher()
        storage = self._storage()
        empty_streak = 0
        total_vol = 0

        for di, date in enumerate(all_dates):
            # 按 IPO 过滤
            active_codes = FininfoRecognizer.filter_codes_for_date(codes, ipo_map, date)
            if not active_codes:
                empty_streak += 1
                if empty_streak >= max_empty:
                    logger.info("连续 %d 空日期, 停止", max_empty)
                    break
                continue

            logger.info(
                "━━━ [%d/%d] date=%s codes=%d ━━━",
                di + 1, len(all_dates), date, len(active_codes),
            )

            # 先处理三张表 + meta
            active_plan = stmt_plan if not include_notes else plan
            date_has_data = False

            # 收集 meta 数据 (用于合并到三张表)
            meta_df: pd.DataFrame | None = None

            for chunk_info in active_plan:
                chunk_key = chunk_info["chunk_key"]

                if recognizer.is_chunk_done(date, chunk_key):
                    continue

                try:
                    tables, vol = fetcher.fetch_chunk(
                        active_codes, date, chunk_key,
                        chunk_info["indicators"],
                        chunk_info["indiparams"],
                    )
                    total_vol += vol
                except (ThsQuotaError, Exception) as e:
                    if isinstance(e, ThsQuotaError) or "-4318" in str(e):
                        logger.error(
                            "⚠️ 额度不足! 断点: date=%s chunk=%s total_vol=%d",
                            date, chunk_key, total_vol,
                        )
                        logger.error("额度恢复后重新运行即可从断点继续")
                        self._print_status(storage, recognizer)
                        return
                    raise

                # 解析
                from .structurer import tables_to_dataframe
                df = tables_to_dataframe(tables, chunk_info["indicators"])

                if df.empty:
                    recognizer.mark_chunk_done(date, chunk_key)
                    continue

                date_has_data = True

                # Meta 特殊处理: 缓存但不单独存储, 合并到同日期的表层
                if chunk_info.get("is_meta"):
                    meta_df = df
                    recognizer.mark_chunk_done(date, chunk_key)
                    continue

                # 合并 meta (如有)
                layer = chunk_info["layer"]
                if meta_df is not None and layer in ("bs", "is", "cf"):
                    merge_on = [c for c in ["thscode", "time"]
                                if c in df.columns and c in meta_df.columns]
                    if merge_on:
                        meta_cols = [c for c in meta_df.columns if c not in df.columns]
                        if meta_cols:
                            df = df.merge(
                                meta_df[merge_on + meta_cols],
                                on=merge_on, how="left",
                            )

                # 持久化
                storage.save_chunk(layer, date, df)
                recognizer.mark_chunk_done(date, chunk_key)

            if date_has_data:
                empty_streak = 0
            else:
                empty_streak += 1
                if empty_streak >= max_empty:
                    logger.info("连续 %d 空日期, 停止", max_empty)
                    break

        self._print_status(storage, recognizer)

    def run_statements_only(self, **kwargs) -> None:
        self.run(include_notes=False, **kwargs)

    def run_notes_only(self, **kwargs) -> None:
        """仅获取报表附注 (跳过三张表)。"""
        # 复用 run() 但只执行 notes 相关 chunk
        # 简化: 直接调用 run() 并让三张表 chunks 全部跳过 (已完成)
        self.run(include_notes=True, **kwargs)

    def _print_status(self, storage, recognizer):
        logger.info("=== Pipeline 状态 ===")
        status = storage.status()
        for layer, info in status.items():
            logger.info(
                "  %s: %d files, %d rows, %.1f MB",
                layer, info["files"], info["rows"], info["size_mb"],
            )
        logger.info("已完成 chunks: %d", recognizer.get_completed_count())
