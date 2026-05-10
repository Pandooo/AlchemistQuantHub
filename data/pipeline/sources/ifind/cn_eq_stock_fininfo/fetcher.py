"""iFinD 财务报表获取器 — 每次最多 50 指标, chunk 级获取。

每次 API 调用 = active_codes × min(50, remaining) 指标 × 1日期
  BS(186): 4 chunks (50+50+50+36)
  IS(105): 3 chunks (50+50+5)
  CF(123): 3 chunks (50+50+23)
  Meta(3): 1 chunk
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

CHUNK_SIZE = 50


def chunk_list(lst: list, size: int) -> list[list]:
    """将列表拆分为固定大小的子列表。"""
    return [lst[i : i + size] for i in range(0, len(lst), size)]


class FininfoFetcher:
    """财务报表 THS_DS 获取器。"""

    def __init__(self, client: Any, config: dict[str, Any]) -> None:
        self.client = client
        self.api_cfg = config["api"]

    def fetch_chunk(
        self,
        codes: list[str],
        date: str,
        chunk_key: str,
        indicators: list[str],
        indiparams: list[str],
    ) -> tuple[list[dict[str, Any]], int]:
        """单次 API 请求: codes × indicators(≤50) × 1 date。

        :return: (tables, dataVol)
        """
        indipara = [
            {"indicator": indi, "indiparams": list(indiparams)}
            for indi in indicators
        ]

        payload = {
            "codes": ",".join(codes),
            "indipara": indipara,
            "startdate": date,
            "enddate": date,
            "functionpara": self.api_cfg["functionpara"],
        }

        est_vol = len(codes) * len(indicators)
        logger.info(
            "[%s] date=%s codes=%d indis=%d est_vol=%d",
            chunk_key, date, len(codes), len(indicators), est_vol,
        )

        resp = self.client._post(self.api_cfg["endpoint"], payload)

        if resp.get("errorcode", 0) != 0:
            raise RuntimeError(
                f"[{chunk_key}] errorcode={resp.get('errorcode')} "
                f"errmsg={resp.get('errmsg')}"
            )

        tables = resp.get("tables", [])
        vol = resp.get("dataVol", 0)
        logger.info("[%s] done: %d tables, vol=%d", chunk_key, len(tables), vol)
        return tables, vol
