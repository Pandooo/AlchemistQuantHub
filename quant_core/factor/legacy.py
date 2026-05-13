"""BaseFactor — AQH 唯一因子声明范式 (命令式, class-based 继承)

风格:
    class MyFactor(BaseFactor):
        factor_code = "MOM_20"
        dependencies = (Dependency("close", window=21),)
        def calc(self, data):
            return data["close"].pct_change(20).iloc[-1]

求值由 quant_core.factor.execute.execute_factor 处理 (逐日回放 + frequency 语义).
DAG 路径已于 1.0.0a8 移除, 算子表达需求改为在 calc 内手写 pandas / 参考 ops/operators/*.md 公式 (P8).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FactorMetadata:
    factor_code: str
    factor_name: str
    author: str
    version: str
    category: str
    market: str
    frequency: str
    description: str
    # ★ 2026-05-12: 因子来源 (与 MANIFEST.json / tags.yaml / registry.yaml 中 origin 字段对应).
    # 取值: 'research_replication' (研报复现) / 'matrix_derived' (matrix 字段直接公式衍生) / 'self_built' (自研).
    origin: str = "matrix_derived"


@dataclass(frozen=True)
class Dependency:
    field: str
    window: int = 1
    # ★ PIT 重采样配套 matrix 名 (None=日频 matrix, 直接消费;
    #   非空=季度/年度 matrix, FactorRunner 调 pit_resampler.asof_resample_to_daily
    #   按公告日 backward merge_asof 重采样到目标日历再传入 calc).
    # 典型: Dependency("gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners", window=21,
    #       pit_anchor="gild_cn_eq_stock_fininfo_is_q_infopubldate_days")
    pit_anchor: str | None = None
    # ★ industry membership 按需展开 (True 时 execute_factor 调 MatrixAdapter
    #   _otv_to_industry_dummy, 把稀疏 OTV (调整事件存储, 节省资源) 展开为 dense
    #   OOTV one-hot dummy (column=MultiIndex(industry, stock), value=1.0),
    #   同时 reindex+ffill 到目标日历. 存储不变, 消费层按需展开.
    # 典型: Dependency("gild_cn_eq_stock_industry_zx1_firstindustrycode", window=21,
    #       as_industry_dummy=True)
    # 与 pit_anchor 互斥; target_calendar 自动取首个日频字段 index.
    as_industry_dummy: bool = False
    # ★ 稀疏 OTV 按需 ffill 到日历 (True 时 execute_factor 调 MatrixAdapter
    #   _otv_sparse_ffill_to_calendar, 把任意稀疏 OTV (任意 est_dt, 非空率<10%)
    #   reindex+ffill 到目标日历 — 不做 OOTV dummy 转换, 列结构不变).
    # 典型: Dependency("wind_cn_eq_stock_consensus_eps_avg_fy1_90d", window=252,
    #       sparse_ffill=True)
    # 与 pit_anchor / as_industry_dummy 互斥; target_calendar 自动取首个日频字段 index.
    sparse_ffill: bool = False
    # ★ 日内分钟级 dep (True 时 execute_factor 把按年分块的 1min matrix 拼接为跨年 1min DataFrame,
    #   在 _build_window_data 阶段按 current_date 切出"当 bar 当日 + 前 window-1 个交易日的全部 1min 行"
    #   传入 calc, 而非按 daily index 切 window 行).
    # field 必须是 glob pattern, e.g. "manual_cn_eq_stock_quote_1m_*_close" —
    # execute_factor 调 Path.glob 找到所有匹配 matrix 加载并 concat.
    # 典型: Dependency("manual_cn_eq_stock_quote_1m_*_close", window=1, intraday_1min=True)
    # 与 pit_anchor / as_industry_dummy / sparse_ffill 互斥.
    intraday_1min: bool = False


@dataclass(frozen=True)
class FactorDefinition:
    dependencies: tuple[Dependency, ...]


class BaseFactor:
    factor_code: str = ""
    factor_name: str = ""
    author: str = ""
    version: str = ""
    category: str = ""
    market: str = ""
    frequency: str = ""
    description: str = ""
    # ★ 2026-05-12: 因子来源 (类属性, 默认 'matrix_derived').
    # research/standard 因子在 factor.py 内显式覆盖, 与 MANIFEST/tags/registry 中 origin 字段保持一致.
    # 取值: 'research_replication' / 'matrix_derived' / 'self_built'.
    origin: str = "matrix_derived"
    dependencies: tuple[Dependency | str, ...] = ()

    @classmethod
    def metadata(cls) -> FactorMetadata:
        return FactorMetadata(
            factor_code=cls.factor_code,
            factor_name=cls.factor_name,
            author=cls.author,
            version=cls.version,
            category=cls.category,
            market=cls.market,
            frequency=cls.frequency,
            description=cls.description,
            origin=cls.origin,
        )

    @classmethod
    def definition(cls) -> FactorDefinition:
        deps = cls.dependencies
        if isinstance(deps, str):
            deps = (deps,)
        normalized: list[Dependency] = []
        for item in deps:
            if isinstance(item, Dependency):
                normalized.append(item)
            else:
                normalized.append(Dependency(field=str(item), window=1))
        return FactorDefinition(dependencies=tuple(normalized))

    def calc(self, data: Any) -> Any:
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 calc(self, data)"
        )
