"""RawSpec — 单数据集的 raw 层 schema (与 data/registry.yaml 字段语义对齐)。"""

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

    D2 PIT 合约字段 (2026-05-15, Plan E M1 起步切片):
        disclosure_date_col: 该 dataset 内披露日列名 (与 pit_anchor_dataset 互斥)
        pit_anchor_dataset: 披露日所在的独立 OTV dataset 名 (如财报披露日在
            gild_cn_eq_stock_fininfo_is_q_infopubldate_days)
        availability_lag_days: T → T+lag 可用; 财报当日收盘后入库典型 lag=1
        pit_safe: True = 已具备 PIT 安全消费手段 (披露日来源 + factor runner 已遵循)
        pit_rationale: PIT 合约简短说明 (为何 safe / 为何 unsafe / 何时升级)

    全部 PIT 字段 optional 默认空, 老 dataset 可暂不补齐. M2 MatrixAdapter.get_matrix
    引入 pit_at kwarg 时, 未声明 pit_safe 的 dataset 调用方需走显式豁免.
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
    # ★ D2 PIT 合约 (2026-05-15)
    disclosure_date_col: str | None = None
    pit_anchor_dataset: str | None = None
    availability_lag_days: int = 1
    pit_safe: bool = False
    pit_rationale: str = ""

    def pit_contract(self) -> "PITContract":
        """派生 PITContract 视图 (defer import 避免循环)."""
        from quant_core.data.raw_layer.pit_contract import PITContract
        return PITContract(
            dataset=self.dataset,
            disclosure_date_col=self.disclosure_date_col,
            pit_anchor_dataset=self.pit_anchor_dataset,
            availability_lag_days=self.availability_lag_days,
            pit_safe=self.pit_safe,
            rationale=self.pit_rationale,
        )

    def absolute_cache_dir(self, raw_root: str | Path = ".data/raw") -> Path:
        """解析为绝对路径 (raw_root + cache_dir)。"""
        return Path(raw_root) / self.cache_dir

    def to_dict(self) -> dict:
        out: dict = {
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
        # ★ D2: PIT 字段仅在非默认值时序列化, 保持老 dataset 序列化稳定
        if self.disclosure_date_col is not None:
            out["disclosure_date_col"] = self.disclosure_date_col
        if self.pit_anchor_dataset is not None:
            out["pit_anchor_dataset"] = self.pit_anchor_dataset
        if self.availability_lag_days != 1:
            out["availability_lag_days"] = self.availability_lag_days
        if self.pit_safe:
            out["pit_safe"] = self.pit_safe
        if self.pit_rationale:
            out["pit_rationale"] = self.pit_rationale
        return out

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
            # ★ D2 PIT 合约 (老 dataset 未声明则全部走默认)
            disclosure_date_col=payload.get("disclosure_date_col"),
            pit_anchor_dataset=payload.get("pit_anchor_dataset"),
            availability_lag_days=int(payload.get("availability_lag_days", 1)),
            pit_safe=bool(payload.get("pit_safe", False)),
            pit_rationale=str(payload.get("pit_rationale", "")),
        )
