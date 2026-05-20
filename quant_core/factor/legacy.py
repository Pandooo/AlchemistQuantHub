"""BaseFactor — AQH 唯一因子声明范式 (命令式, class-based 继承)

★ 本文件是因子结构定义的单一事实源. construct skill / templates.py 均引用本文件.

核心组件:
    BaseFactor      因子基类 (8 metadata + dependencies + post_processing + calc)
    Dependency      数据依赖声明 (matrix 字段 / 上游 factor_code / PIT / OTV sparse_ffill / 1min intraday)
    FieldMeta       数据字段 resample 元信息 (was_resampled / resample_method / original_index)
    PostProcess     后处理步骤声明 (winsorize / neutralize / standardize)

风格:
    class MyFactor(BaseFactor):
        factor_code = "MOM_20"
        dependencies = (Dependency("close", window=21),)
        post_processing = (WINSORIZE_3SIGMA, STANDARDIZE_RANK)
        def calc(self, data):                           # 旧签名, 向后兼容
            return data["close"].pct_change(20).iloc[-1]
        # 或: def calc(self, data, *, data_meta=None)   # 新签名, 可获取 FieldMeta

执行流程:
    1. execute_factor 逐 bar 调 calc(data) 或 calc(data, data_meta=field_meta_map) → 原始因子值 (前视安全, 物理切片)
    2. FactorRunner 按 post_processing 声明逐步执行后处理 (winsorize → neutralize → standardize)
       每步产出中间产物, Web 前端可 toggle on/off (通过 skip_post 参数)
    3. scorer 对最终 (或指定步骤的) 因子值算 IC / 分组

后处理管线说明:
    calc() 只算原始因子值, 不做中性化/标准化.
    后处理在 FactorRunner 内逐 bar 截面执行 (不跨期, 前视安全).
    post_processing = () 表示不做后处理 (FactorRunner 直接用 calc 输出).
    预定义步骤: WINSORIZE_3SIGMA / NEUTRALIZE_INDUSTRY_DEMEAN(field) / NEUTRALIZE_SIZE_OLS(field) / STANDARDIZE_RANK
    自定义: PostProcess(name="my_step", method="winsorize", params={...}, index=5)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


# ─── PostProcessing Pipeline ─────────────────────────────────────────────────
# 因子后处理管线: 声明式配置, 由 FactorRunner 按 index 顺序逐步执行.
# calc() 只算原始因子值, 后处理 (winsorize / neutralize / standardize) 在管线中完成.
# 每步产出中间产物 (score_{step_name}.parquet + IC), 供 Web 前端对比.

@dataclass(frozen=True)
class PostProcess:
    """单个后处理步骤.

    Attributes:
        name: 步骤唯一标识 (e.g. "winsorize_3sigma" / "neutralize_industry" / "standardize_rank")
        method: 处理类别 — "winsorize" / "neutralize" / "standardize"
        params: method 参数 (dict, 各 method 接口不同, 见下方约定)
        index: 执行顺序 (越小越先; 相同 index 按声明顺序)

    method 参数约定:
        winsorize:
            sigma: float = 3.0          — ±Nσ 阈值
            mode: str = "drop"          — "drop" (整行删除) / "clip" (截尾到边界)
        neutralize:
            field: str                  — 中性化变量的 matrix 名 (行业 / 市值)
            method: str = "demean"      — "demean" (组内减均值) / "ols_residual" (OLS 取残差)
            transform: str | None       — 对 field 的预变换 ("log" / None)
            as_industry_dummy: bool     — True 时 field 是行业分类, 展开为 dummy
        standardize:
            method: str = "rank_pct"    — "rank_pct" / "zscore" / "minmax"
    """
    name: str
    method: str
    params: dict = field(default_factory=dict)
    index: int = 0


# 预定义常用后处理步骤 (因子作者直接引用, 不用每次手写 dict)
# 推荐 index 区间: 0-9 winsorize / 10-29 neutralize / 90-99 standardize / 95-99 ts_standardize
# 框架不强制此顺序, 偏离时建议在 SPEC §3 说明理由
WINSORIZE_3SIGMA = PostProcess(
    "winsorize_3sigma", "winsorize", {"sigma": 3.0, "mode": "drop"}, index=0,
)
NEUTRALIZE_INDUSTRY_DEMEAN = lambda matrix_field: PostProcess(
    "neutralize_industry", "neutralize",
    {"field": matrix_field, "method": "demean", "as_industry_dummy": True},
    index=10,
)
NEUTRALIZE_SIZE_OLS = lambda matrix_field: PostProcess(
    "neutralize_size", "neutralize",
    {"field": matrix_field, "method": "ols_residual", "transform": "log"},
    index=20,
)
STANDARDIZE_RANK = PostProcess(
    "standardize_rank", "standardize", {"method": "rank_pct"}, index=90,
)
STANDARDIZE_TS_RANK = lambda window=None: PostProcess(
    f"standardize_ts_rank{'_' + str(window) if window else ''}",
    "ts_standardize",
    {"method": "ts_rank_pct", "window": window},
    index=95,
)


@dataclass(frozen=True)
class FieldMeta:
    """单个数据字段的元信息 (由 execute_factor 在数据准备阶段自动收集).

    用途: calc 中按需还原 resample 前的数据频率, 或获取数据侧属性.

    Attributes:
        was_resampled: 该字段是否经过频率变换 (非日频 → 日频)
        resample_method: 变换方式 — "cq_ffill" / "sparse_ffill" / "industry_dummy" / "pit_asof" / ""
        original_index: resample 前的原始 index (仅 was_resampled=True 时非空)
    """
    was_resampled: bool = False
    resample_method: str = ""
    original_index: pd.Index | None = None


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
    # ★ 2026-05-12: 因子来源 (与 MANIFEST.json / registry.yaml 中 origin 字段对应).
    # 取值: 'research_replication' (研报复现) / 'matrix_derived' (matrix 字段直接公式衍生) / 'self_built' (自研).
    origin: str = "matrix_derived"


@dataclass(frozen=True)
class Dependency:
    """数据依赖声明.

    数据源选择 (gild/ricequant/wind 等) 由因子作者决定, 框架不强制排序.
    dependencies[0].field 的 columns 被 execute_factor 用作 symbols 对齐基准,
    建议把覆盖最广的日频 matrix 字段放在首位.
    """
    field: str
    window: int = 1
    # ★ DEPRECATED (双 index 架构下不再需要):
    #   双 index matrix MultiIndex(ann_date, biz_date) 天然包含 PIT 信息,
    #   execute_factor 加载时自动扁平化. 新因子不应再声明 pit_anchor.
    #   保留仅为兼容旧单 index matrix (如 gild 旧格式).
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
    # research/standard 因子在 factor.py 内显式覆盖, 与 MANIFEST/registry 中 origin 字段保持一致.
    # 取值: 'research_replication' / 'matrix_derived' / 'self_built'.
    origin: str = "matrix_derived"
    dependencies: tuple[Dependency | str, ...] = ()
    # ★ 后处理管线 (因子作者声明, FactorRunner 按 index 顺序执行).
    # calc() 只算原始因子值; 后处理 (winsorize / neutralize / standardize) 在此声明.
    # 空 tuple = 不做后处理 (FactorRunner 直接用 calc 输出).
    # Web 前端可 toggle 每步 on/off (通过 FactorRunner skip_post 参数).
    post_processing: tuple[PostProcess, ...] = ()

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

    def calc(self, data: Any, *, data_meta: dict[str, FieldMeta] | None = None) -> Any:
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 calc(self, data)"
        )
