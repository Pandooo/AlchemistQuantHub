"""gangtise 券商研报 Structurer — API 字段标准化。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from data.pipeline.base.structurer import BaseStructurer

logger = logging.getLogger(__name__)


def _ms_to_yyyymmdd(ms: Any) -> int | None:
    """毫秒时间戳 → YYYYMMDD 整数，转换失败返回 None。"""
    if not ms:
        return None
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)
        return int(dt.strftime("%Y%m%d"))
    except Exception:
        return None


def _extract_security_codes(security_list: Any) -> str:
    """
    securityList: [{securityCode: "09992.HK", securityName: "...", rating: "buy", ...}, ...]
    → "09992.HK,000001.SZ"
    """
    if not security_list or not isinstance(security_list, list):
        return ""
    codes = []
    for s in security_list:
        if isinstance(s, dict):
            code = (
                s.get("securityCode")
                or s.get("tsCode")
                or s.get("ts_code")
                or s.get("code")
                or ""
            )
        else:
            code = str(s)
        if code:
            codes.append(str(code))
    return ",".join(codes)


def _extract_first_security_field(security_list: Any, field: str) -> str:
    """从 securityList 第一个元素取指定字段（如 rating, ratingChange）。"""
    if not security_list or not isinstance(security_list, list):
        return ""
    first = security_list[0]
    if isinstance(first, dict):
        return str(first.get(field) or "")
    return ""


def _list_to_str(v: Any) -> str:
    """列表 → 逗号分隔字符串，None/空值 → 空串。"""
    if not v:
        return ""
    if isinstance(v, list):
        return ",".join(str(x) for x in v if x)
    return str(v)


class BrokerReportStructurer(BaseStructurer):
    """将 gangtise API 原始研报记录标准化为统一 schema。"""

    def structure(
        self, recognized_data: Any, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """
        :param recognized_data: list[dict] — Fetcher 返回的 API 原始记录
        :returns: 标准化记录列表
        """
        if not recognized_data:
            return []

        records: list[dict[str, Any]] = []
        for raw in recognized_data:
            if not isinstance(raw, dict):
                continue

            report_id = str(
                raw.get("reportId") or raw.get("report_id") or ""
            ).strip()
            if not report_id:
                logger.debug("跳过无 report_id 的记录")
                continue

            security_list = raw.get("securityList") or raw.get("security_list") or []
            publisher = raw.get("publisher") or {}
            broker_name = (
                publisher.get("brokerName") if isinstance(publisher, dict)
                else str(raw.get("brokerName") or raw.get("broker_name") or "")
            ) or ""

            industry_list = raw.get("industryList") or raw.get("industry_list") or []
            industry_name = _list_to_str(
                [i.get("industryName") or i.get("name") if isinstance(i, dict) else str(i)
                 for i in industry_list]
                if isinstance(industry_list, list) else []
            )

            record: dict[str, Any] = {
                "report_id": report_id,
                "title": str(raw.get("title") or ""),
                "publish_date": _ms_to_yyyymmdd(
                    raw.get("publishTime") or raw.get("publish_time")
                ),
                "security_codes": _extract_security_codes(security_list),
                "broker_name": str(broker_name),
                "industry_name": industry_name,
                # rating / ratingChange 在 securityList 各元素内
                "rating": _extract_first_security_field(security_list, "rating"),
                "rating_change": _extract_first_security_field(security_list, "ratingChange"),
                "report_pages": int(raw.get("pageNumber") or raw.get("reportPages") or 0),
                "tags": _list_to_str(raw.get("llmTagList") or raw.get("llmTags") or []),
                "category": str(raw.get("category") or ""),
            }
            records.append(record)

        logger.info("结构化完成: %d 条", len(records))
        return records
