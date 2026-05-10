"""gangtise 券商研报 Pipeline — 编排元数据拉取 + 文档下载。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from data.pipeline.base.pipeline import BasePipeline
from data.pipeline.base.fetcher import FetchError
from data.pipeline.sources.gangtise.cn_eq_brokerreport.fetcher import BrokerReportFetcher, year_to_ms_range
from data.pipeline.sources.gangtise.cn_eq_brokerreport.recognizer import BrokerReportRecognizer
from data.pipeline.sources.gangtise.cn_eq_brokerreport.structurer import BrokerReportStructurer
from data.pipeline.sources.gangtise.cn_eq_brokerreport.storage import BrokerReportStorage

logger = logging.getLogger(__name__)


def _load_config() -> dict:
    cfg_path = Path(__file__).parent / "config.yaml"
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))


def _yyyymmdd_to_ms(date_int: int) -> int:
    """YYYYMMDD 整数 → 毫秒时间戳（UTC 零点）。"""
    dt = datetime.strptime(str(date_int), "%Y%m%d").replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


class BrokerReportPipeline(BasePipeline):
    """
    券商研报完整管线。

    两个独立阶段：
    1. run_metadata(): 拉取并保存元数据（parquet）
    2. run_documents(): 下载缺失的 Markdown 正文
    """

    source_name = "cn_eq_brokerreport"

    def __init__(self) -> None:
        super().__init__(self.source_name)
        self._cfg = _load_config()
        self.fetcher = BrokerReportFetcher(self._cfg)
        self.recognizer = BrokerReportRecognizer(self._cfg)
        self.structurer = BrokerReportStructurer(self._cfg)
        self.storage = BrokerReportStorage(self._cfg)

    # ── Phase 1: 元数据 ─────────────────────────────────────────────

    def run_metadata(
        self,
        years: list[int] | None = None,
        incremental: bool = True,
    ) -> dict[str, Any]:
        """
        拉取并保存研报元数据。

        :param years: 年份列表，None 则按 config data_range 自动确定
        :param incremental: True=增量（当年从缓存最新 publish_date 续拉）
        :returns: {"years_processed": N, "records_saved": M}
        """
        dr = self._cfg.get("data_range", {})
        if years is None:
            start_y = dr.get("start_year", 2024)
            end_y = dr.get("end_year", datetime.now().year)
            years = list(range(start_y, end_y + 1))

        total_saved = 0
        current_year = datetime.now().year

        for year in years:
            start_ms, end_ms = year_to_ms_range(year)

            # 当年增量：从缓存最新 publish_date 的次日续拉
            if incremental and year == current_year:
                latest = self.recognizer.get_latest_publish_date(year)
                if latest:
                    # publish_date + 1 天作为新起点
                    incremental_start = _yyyymmdd_to_ms(latest) + 86_400_000
                    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
                    if incremental_start >= min(end_ms, now_ms):
                        logger.info("year=%d 元数据已是最新，跳过", year)
                        continue
                    start_ms = incremental_start

            try:
                raw_records = self.fetcher.fetch_metadata(year, start_ms, end_ms)
            except FetchError as e:
                logger.error("year=%d 元数据拉取失败: %s", year, e)
                continue

            if not raw_records:
                logger.info("year=%d 无新记录", year)
                continue

            structured = self.structurer.structure(raw_records)
            if structured:
                saved = self.storage.save(structured, year=year)
                total_saved += saved
                logger.info("year=%d 已保存 %d 条", year, saved)

        return {"years_processed": len(years), "records_saved": total_saved}

    # ── Phase 2: 文档下载 ────────────────────────────────────────────

    def run_documents(
        self,
        max_download: int | None = None,
    ) -> dict[str, Any]:
        """
        下载缺失的研报 Markdown 文件（每篇消耗 3 积分）。

        :param max_download: 最多下载数量，None=全部缺失
        :returns: {"downloaded": N, "failed": M, "stopped_by_points": bool}
        """
        missing_ids = self.recognizer.find_missing_docs()
        if not missing_ids:
            logger.info("所有研报 Markdown 已下载，无需操作")
            return {"downloaded": 0, "failed": 0, "stopped_by_points": False}

        target_ids = missing_ids[:max_download] if max_download else missing_ids
        total = len(target_ids)
        downloaded = failed = 0
        stopped_by_points = False

        for i, report_id in enumerate(target_ids, 1):
            try:
                content = self.fetcher.fetch_document(report_id)
                self.storage.save_document(report_id, content)
                downloaded += 1
            except FetchError as e:
                if "积分不足" in str(e):
                    logger.warning("积分不足，停止下载。已下载 %d 篇", downloaded)
                    stopped_by_points = True
                    break
                logger.error("下载失败 report_id=%s: %s", report_id, e)
                failed += 1

            if i % 10 == 0 or i == total:
                logger.info("下载进度 %d/%d（已成功=%d 失败=%d）", i, total, downloaded, failed)

        return {
            "downloaded": downloaded,
            "failed": failed,
            "stopped_by_points": stopped_by_points,
        }

    # ── 完整流程 ─────────────────────────────────────────────────────

    def run(self, task_id: str | None = None, **kwargs: Any) -> dict[str, Any]:
        """
        执行元数据拉取 + 文档下载完整流程。

        kwargs:
          years (list[int]): 指定年份，None=按 config
          download_docs (bool): 是否下载文档，默认 True
          max_docs (int): 最多下载文档数
          incremental (bool): 增量模式，默认 True
        """
        from data.pipeline.base.pipeline import _short_id
        task_id = task_id or _short_id()
        self.pl._logger.info("Pipeline 开始 %s task_id=%s", self.source_name, task_id)

        meta_result = self.run_metadata(
            years=kwargs.get("years"),
            incremental=kwargs.get("incremental", True),
        )

        doc_result: dict[str, Any] = {}
        if kwargs.get("download_docs", True):
            doc_result = self.run_documents(max_download=kwargs.get("max_docs"))

        summary: dict[str, Any] = {
            "task_id": task_id,
            "records_saved": meta_result["records_saved"],
            "years_processed": meta_result["years_processed"],
        }
        if doc_result:
            summary["docs_downloaded"] = doc_result["downloaded"]
            summary["docs_failed"] = doc_result["failed"]
            summary["docs_stopped_by_points"] = doc_result["stopped_by_points"]

        self.pl._logger.success("Pipeline 完成 %s: %s", self.source_name, summary)
        return summary
