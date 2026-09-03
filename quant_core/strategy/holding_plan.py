"""与业务无关的目标持仓事件契约。

上游可以来自因子、指数成分、人工名单或任意选股逻辑；本模块只描述“哪一天希望
持有什么”，不解释信号如何产生。样本名单本身没有仓位含义，必须显式经过
``PositionSizer`` 转为权重或数量。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

import pandas as pd


class TargetType(StrEnum):
    """目标持仓的数值含义。"""

    WEIGHT = "weight"
    QUANTITY = "quantity"


def _as_date(value: date | datetime | str | pd.Timestamp) -> date:
    return pd.Timestamp(value).date()


def _canonical_hash(payload: object) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class HoldingEvent:
    """一个执行日的完整目标持仓快照。

    ``targets={}`` 是有意义的显式清仓事件；没有新事件则继续持有上一目标。
    """

    execution_date: date | datetime | str | pd.Timestamp
    targets: Mapping[str, float]
    target_type: TargetType | str = TargetType.WEIGHT
    event_id: str = ""

    def __post_init__(self) -> None:
        execution_date = _as_date(self.execution_date)
        target_type = TargetType(self.target_type)
        normalized: dict[str, float] = {}
        for raw_symbol, raw_value in self.targets.items():
            symbol = str(raw_symbol).strip()
            if not symbol:
                raise ValueError("目标持仓包含空证券代码")
            value = float(raw_value)
            if not math.isfinite(value):
                raise ValueError(f"{symbol} 的目标值不是有限数: {raw_value!r}")
            if target_type is TargetType.WEIGHT and not 0.0 <= value <= 1.0:
                raise ValueError(f"{symbol} 的目标权重必须位于 [0, 1]")
            if target_type is TargetType.QUANTITY and not value.is_integer():
                raise ValueError(f"{symbol} 的目标数量必须是整数")
            normalized[symbol] = value
        if target_type is TargetType.WEIGHT and sum(normalized.values()) > 1.0 + 1e-10:
            raise ValueError("目标权重之和不能超过 1")

        payload = {
            "execution_date": execution_date.isoformat(),
            "target_type": target_type.value,
            "targets": sorted(normalized.items()),
        }
        object.__setattr__(self, "execution_date", execution_date)
        object.__setattr__(self, "target_type", target_type)
        object.__setattr__(self, "targets", MappingProxyType(normalized))
        object.__setattr__(self, "event_id", self.event_id or _canonical_hash(payload)[:24])

    @property
    def fingerprint(self) -> str:
        return _canonical_hash(self.to_dict(include_event_id=False))

    def to_dict(self, *, include_event_id: bool = True) -> dict[str, object]:
        payload: dict[str, object] = {
            "execution_date": self.execution_date.isoformat(),
            "target_type": self.target_type.value,
            "targets": dict(sorted(self.targets.items())),
        }
        if include_event_id:
            payload["event_id"] = self.event_id
        return payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> HoldingEvent:
        return cls(
            execution_date=str(payload["execution_date"]),
            targets=dict(payload.get("targets", {})),
            target_type=str(payload.get("target_type", TargetType.WEIGHT.value)),
            event_id=str(payload.get("event_id", "")),
        )


@dataclass(frozen=True)
class HoldingPlan:
    """按执行日排序、每天至多一个完整目标快照的事件流。"""

    events: Sequence[HoldingEvent]
    plan_id: str = "default"

    def __post_init__(self) -> None:
        ordered = tuple(sorted(self.events, key=lambda event: event.execution_date))
        dates = [event.execution_date for event in ordered]
        if len(dates) != len(set(dates)):
            raise ValueError("同一执行日只能有一个目标持仓事件")
        object.__setattr__(self, "events", ordered)

    @property
    def fingerprint(self) -> str:
        return _canonical_hash(self.to_dict())

    @property
    def universe(self) -> tuple[str, ...]:
        return tuple(sorted({symbol for event in self.events for symbol in event.targets}))

    @property
    def start_date(self) -> date | None:
        return self.events[0].execution_date if self.events else None

    @property
    def end_date(self) -> date | None:
        return self.events[-1].execution_date if self.events else None

    def events_between(
        self,
        start: date | datetime | str | pd.Timestamp,
        end: date | datetime | str | pd.Timestamp,
        *,
        include_start: bool = True,
    ) -> tuple[HoldingEvent, ...]:
        lower = _as_date(start)
        upper = _as_date(end)
        return tuple(
            event
            for event in self.events
            if (event.execution_date >= lower if include_start else event.execution_date > lower)
            and event.execution_date <= upper
        )

    def state_at(
        self,
        when: date | datetime | str | pd.Timestamp,
    ) -> HoldingEvent | None:
        target_date = _as_date(when)
        latest = None
        for event in self.events:
            if event.execution_date > target_date:
                break
            latest = event
        return latest

    def earliest_difference(self, other: HoldingPlan) -> date | None:
        """返回两条事件流首次不同的执行日；完全相同时返回 ``None``。"""

        left = {event.execution_date: event.fingerprint for event in self.events}
        right = {event.execution_date: event.fingerprint for event in other.events}
        for execution_date in sorted(set(left) | set(right)):
            if left.get(execution_date) != right.get(execution_date):
                return execution_date
        return None

    def to_dict(self) -> dict[str, object]:
        return {
            "plan_id": self.plan_id,
            "events": [event.to_dict() for event in self.events],
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> HoldingPlan:
        raw_events = payload.get("events", [])
        if not isinstance(raw_events, list):
            raise TypeError("HoldingPlan.events 必须是列表")
        return cls(
            events=[HoldingEvent.from_dict(event) for event in raw_events],
            plan_id=str(payload.get("plan_id", "default")),
        )

    @classmethod
    def from_memberships(
        cls,
        schedule: Mapping[date | datetime | str | pd.Timestamp, Iterable[str]],
        *,
        sizer: PositionSizer,
        plan_id: str = "default",
    ) -> HoldingPlan:
        events = []
        for execution_date, members in schedule.items():
            target_type, targets = sizer.size(tuple(members))
            events.append(
                HoldingEvent(
                    execution_date=execution_date,
                    targets=targets,
                    target_type=target_type,
                )
            )
        return cls(events=events, plan_id=plan_id)


class PositionSizer(Protocol):
    """把不带仓位含义的样本名单显式转换为目标持仓。"""

    def size(self, members: Sequence[str]) -> tuple[TargetType, Mapping[str, float]]: ...


@dataclass(frozen=True)
class EqualWeightSizer:
    """显式等权转换器；现金缓冲由 ``gross_weight`` 控制。"""

    gross_weight: float = 1.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.gross_weight <= 1.0:
            raise ValueError("gross_weight 必须位于 [0, 1]")

    def size(self, members: Sequence[str]) -> tuple[TargetType, Mapping[str, float]]:
        unique = tuple(dict.fromkeys(str(member).strip() for member in members if str(member).strip()))
        if not unique:
            return TargetType.WEIGHT, {}
        weight = self.gross_weight / len(unique)
        return TargetType.WEIGHT, {member: weight for member in unique}


__all__ = [
    "EqualWeightSizer",
    "HoldingEvent",
    "HoldingPlan",
    "PositionSizer",
    "TargetType",
]
