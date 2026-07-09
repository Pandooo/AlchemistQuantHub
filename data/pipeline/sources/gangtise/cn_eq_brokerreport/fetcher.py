"""gangtise 券商研报 Fetcher — 拉取元数据列表 + 下载 Markdown。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from data.pipeline.base.fetcher import BaseFetcher, FetchError
from data.pipeline.clients.gangtise_client import (
    GangtiseClient,
    GangtiseFetchError,
    GangtisePointsError,
)

logger = logging.getLogger(__name__)


def year_to_ms_range(year: int) -> tuple[int, int]:
    """将年份转为毫秒时间戳范围 [年初, 年末]。"""
    start = int(datetime(year, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
    end = int(datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)
    return start, end


class BrokerReportFetcher(BaseFetcher):
    """从 gangtise 拉取券商研报列表元数据，以及按需下载 Markdown 正文。"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        fetch_cfg = (config or {}).get("fetch", {})

        access_key = fetch_cfg.get("access_key", "")
        secret_key = fetch_cfg.get("secret_key", "")
        if not access_key or not secret_key:
            from data.pipeline.base.config import get_config
            gangtise_cfg = get_config().get("gangtise") or {}
            access_key = access_key or gangtise_cfg.get("access_key", "")
            secret_key = secret_key or gangtise_cfg.get("secret_key", "")

        self.client = GangtiseClient(
            access_key=access_key,
            secret_key=secret_key,
            retry=fetch_cfg.get("retry", 3),
            rate_limit_sleep=fetch_cfg.get("rate_limit_sleep", 0.5),
        )
        self.page_size: int = fetch_cfg.get("page_size", 50)

    def fetch(self, **kwargs: Any) -> Any:
        """
        通用入口，根据 mode 分发：

        mode="metadata": 拉取研报列表元数据
          - year (int): 年份
          - start_ms (int, optional): 起始毫秒时间戳（覆盖 year 起点）
          - end_ms (int, optional): 结束毫秒时间戳（覆盖 year 终点）

        mode="document": 下载单篇 Markdown
          - report_id (str)
          - file_type (int, default=2): 1=PDF, 2=Markdown
        """
        mode = kwargs.get("mode", "metadata")
        if mode == "metadata":
            return self.fetch_metadata(
                year=kwargs["year"],
                start_ms=kwargs.get("start_ms"),
                end_ms=kwargs.get("end_ms"),
            )
        elif mode == "document":
            return self.fetch_document(
                report_id=kwargs["report_id"],
                file_type=kwargs.get("file_type", 2),
            )
        else:
            raise FetchError(f"未知 fetch mode: {mode!r}")

    def fetch_metadata(
        self,
        year: int,
        start_ms: int | None = None,
        end_ms: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        拉取指定年份内全部研报元数据（自动分页）。

        :param year: 目标年份
        :param start_ms: 可选起点（覆盖 year 默认起点，用于增量续拉）
        :param end_ms: 可选终点（覆盖 year 默认终点）
        :returns: 原始 API 记录列表
        """
        default_start, default_end = year_to_ms_range(year)
        s_ms = start_ms if start_ms is not None else default_start
        e_ms = end_ms if end_ms is not None else default_end

        logger.info("拉取 %d 年研报元数据（%d ~ %d）", year, s_ms, e_ms)
        try:
            records = self.client.get_all_broker_reports(
                start_time=s_ms,
                end_time=e_ms,
                page_size=self.page_size,
            )
            logger.info("  year=%d 获取 %d 条", year, len(records))
            return records
        except GangtiseFetchError as e:
            raise FetchError(f"[brokerreport] 元数据拉取失败 year={year}: {e}") from e

    def fetch_document(self, report_id: str, file_type: int = 2) -> bytes:
        """
        下载单篇研报（消耗 3 积分），返回原始字节。

        :param report_id: 研报 ID
        :param file_type: 2=Markdown（默认），1=原始PDF
        :raises FetchError: 下载失败或积分不足
        """
        try:
            content = self.client.download_broker_report(report_id, file_type=file_type)
            if not content:
                raise FetchError(
                    f"[brokerreport] 下载返回空内容 report_id={report_id}"
                )
            return content
        except GangtisePointsError as e:
            raise FetchError(f"[brokerreport] 积分不足，停止下载: {e}") from e
        except GangtiseFetchError as e:
            raise FetchError(
                f"[brokerreport] 下载失败 report_id={report_id}: {e}"
            ) from e
