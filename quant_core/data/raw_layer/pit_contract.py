"""PITContract — 单 raw dataset 的 Point-In-Time 合约 (D2 数据合约层, Plan E M1).

防未来信息泄露的元数据声明. AQH 现状: matrix 4 节 .md 缺 PIT 三元组 (披露日字段 /
可用滞后 / pit_safe 标志), 研报复现因子靠 SPEC §6 前视清单兜底 — 批量搜索时人审过不来.
D2 把 PIT 提升到 dataset-level 元数据 (registry.yaml) + matrix-level 元数据 (matrix .md §5),
由 MatrixAdapter.get_matrix(pit_at=...) (M2 落地) 在消费时强制 as-of 切片.

设计要点:
- disclosure_date_col 与 pit_anchor_dataset 互斥: 披露日要么是 dataset 内的列 (前者),
  要么是另一个 OTV dataset (后者, e.g. gild_cn_eq_stock_fininfo_is_q 的披露日在
  gild_cn_eq_stock_fininfo_is_q_infopubldate_days)
- availability_lag_days = T → T+lag 可用 (财报披露当日收盘后入库, T+1 才能用 → lag=1)
- pit_safe=True 表示该 dataset 已具备 PIT 消费手段; False = 财报/事件类因子不应直接消费
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PITContract:
    """单 raw dataset 的 PIT 合约 (派生自 RawSpec 的 5 个 PIT 字段)."""
    dataset: str
    disclosure_date_col: str | None = None
    pit_anchor_dataset: str | None = None
    availability_lag_days: int = 1
    pit_safe: bool = False
    rationale: str = ""

    def __post_init__(self) -> None:
        if self.disclosure_date_col and self.pit_anchor_dataset:
            raise ValueError(
                f"PITContract({self.dataset}): disclosure_date_col 与 pit_anchor_dataset "
                f"互斥 (披露日要么在 dataset 内, 要么走独立 OTV anchor), 不能都填"
            )
        if self.pit_safe and not (self.disclosure_date_col or self.pit_anchor_dataset):
            raise ValueError(
                f"PITContract({self.dataset}): pit_safe=True 但既无 disclosure_date_col "
                f"也无 pit_anchor_dataset — 无法做 as-of 切片, 不可声明 pit_safe"
            )

    @property
    def has_disclosure_source(self) -> bool:
        """True = 该 dataset 具备披露日来源 (内列或外锚)."""
        return bool(self.disclosure_date_col) or bool(self.pit_anchor_dataset)


def assert_pit_safe(contract: PITContract, *, context: str = "") -> None:
    """断言 contract.pit_safe=True, 否则抛 PITViolation.

    用于因子 / 策略消费 dataset 前的预检. context 用于错误消息上下文 (e.g. 因子名).
    """
    if not contract.pit_safe:
        raise PITViolation(
            f"dataset '{contract.dataset}' 未声明 pit_safe (rationale: {contract.rationale!r}) — "
            f"{context or '消费方'} 不应直接消费, 需先在 registry.yaml 补齐 PIT 字段 + 走 "
            f"MatrixAdapter.get_matrix(pit_at=...) 切片 (M2 落地)"
        )


class PITViolation(RuntimeError):
    """PIT 合约违反: dataset 未声明 pit_safe 或消费时未做 as-of 切片."""
