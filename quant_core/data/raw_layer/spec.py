"""RawSpec — 单数据集的 raw 层 schema (借鉴 AAQ data_pipeline/registry.yaml 字段)。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class RawSpec:
    """单 raw 数据集的元数据 schema。

    Args:
        dataset: 全局唯一名 (如 'gild_cn_eq_stock_quote_1d', 'tushare_daily')
        source: 数据源 (gild / tushare / ricequant / ifind / wind / mysteel / internal)
        table: 数据集内部表名 (源原生命名, 如 cn_eq_stock_quote_1d)
        cache_dir: 相对 .data/raw/ 的存放路径
        backend: 存储后端 (parquet / pkl / csv_gz)
        date_col: 日期列名 (None = 无时序快照)
        asset_col: 资产列名 (None = 不按资产组织)
        unique_key: 唯一键 (用于去重 / 上汇主键)
        exchange: 交易日历 ('cn_eq' / 'us_eq' / null = 不校验)
        fields: 字段清单 (None = 全字段, 否则白名单)
        description: 业务描述 (用于 RawCatalog.suggest 语义匹配)
        tags: 业务标签 ['行情', '财报', '资金流', ...] 用于检索
        partition_pattern: 分片命名模式 (如 '{year}.parquet', 'incr.parquet')
    """

    dataset: str
    source: str
    table: str
    cache_dir: str
    backend: str = "parquet"
    date_col: str | None = None
    asset_col: str | None = None
    unique_key: tuple[str, ...] = ()
    exchange: str | None = None
    fields: tuple[str, ...] | None = None
    description: str = ""
    tags: tuple[str, ...] = ()
    partition_pattern: str = "{year}.parquet"

    def absolute_cache_dir(self, raw_root: str | Path = ".data/raw") -> Path:
        """解析为绝对路径 (raw_root + cache_dir)。"""
        return Path(raw_root) / self.cache_dir

    def to_dict(self) -> dict:
        return {
            "dataset": self.dataset,
            "source": self.source,
            "table": self.table,
            "cache_dir": self.cache_dir,
            "backend": self.backend,
            "date_col": self.date_col,
            "asset_col": self.asset_col,
            "unique_key": list(self.unique_key),
            "exchange": self.exchange,
            "fields": list(self.fields) if self.fields else None,
            "description": self.description,
            "tags": list(self.tags),
            "partition_pattern": self.partition_pattern,
        }

    @classmethod
    def from_dict(cls, payload: dict, *, dataset: str | None = None) -> "RawSpec":
        """从 registry.yaml 单条目解析。"""
        return cls(
            dataset=str(dataset or payload["dataset"]),
            source=str(payload.get("source", "")),
            table=str(payload.get("table", "")),
            cache_dir=str(payload.get("cache_dir", "")),
            backend=str(payload.get("backend", "parquet")),
            date_col=payload.get("date_col"),
            asset_col=payload.get("asset_col"),
            unique_key=tuple(payload.get("unique_key") or ()),
            exchange=payload.get("exchange"),
            fields=tuple(payload["fields"]) if payload.get("fields") else None,
            description=str(payload.get("description", "")),
            tags=tuple(payload.get("tags") or ()),
            partition_pattern=str(payload.get("partition_pattern", "{year}.parquet")),
        )
