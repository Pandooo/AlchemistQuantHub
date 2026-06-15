"""BaseFactor — AQH 唯一因子声明范式 (命令式, class-based 继承)

★ 本文件是因子结构定义的单一事实源. construct skill / templates.py 均引用本文件.

核心组件:
    BaseFactor      因子基类 (8 metadata + dependencies + masks + post_processing + calc)
    Dependency      数据依赖声明 (matrix 字段 / 上游 factor_code / PIT / OTV sparse_ffill / 1min intraday)
    Mask            数据过滤器 (calc 前注入, 把 ST/停牌/涨跌停等 (date,symbol) 在 dep 中 NaN 化)
    FieldMeta       数据字段 resample 元信息 (was_resampled / resample_method / original_index)
    PostProcess     后处理步骤声明 (winsorize / neutralize / standardize)
    FactorArtifact  CLI 手工调度请求/响应 (可选 hook, 默认 no-op)

风格:
    class MyFactor(BaseFactor):
        factor_code = "MOM_20"
        dependencies = (Dependency("close", window=21),)
        masks = (Mask("st_flag", rule="eq", value=1),)  # 可选: ST/停牌等过滤
        post_processing = (MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK)
        def calc(self, data):                           # 旧签名, 向后兼容
            return data["close"].pct_change(20).iloc[-1]
        # 或: def calc(self, data, *, data_meta=None)   # 新签名, 可获取 FieldMeta

执行流程:
    1. execute_factor 逐 bar 取 dep window (前视安全, 物理切片)
    2. ★ 若声明 masks, 在 calc 前把命中 (date, symbol) 在 dep window 中 NaN 化
       (mask 字段本身不进 calc data dict — "left-join right 项" 仅写值不改结构)
    3. 调 calc(data) 或 calc(data, data_meta=field_meta_map) → 原始因子值
    4. FactorRunner 按 post_processing 声明逐步执行后处理 (winsorize → neutralize → standardize)
       每步产出中间产物, Web 前端可 toggle on/off (通过 skip_post 参数)
    5. scorer 对最终 (或指定步骤的) 因子值算 IC / 分组

Mask vs PostProcess 职责区分:
    Mask         作用在 calc 输入 (二维 T×symbols DataFrame), 防脏数据进入计算.
    PostProcess  作用在 calc 输出 (一维截面 Series), 调整因子值分布.
    两者职责正交, 可叠加. Mask 详见 Mask dataclass 文档.

后处理管线说明:
    calc() 只算原始因子值, 不做中性化/标准化.
    后处理在 FactorRunner 内逐 bar 截面执行 (不跨期, 前视安全).
    post_processing = () 表示不做后处理 (FactorRunner 直接用 calc 输出).
    预定义步骤: WINSORIZE_3SIGMA / MAD_WINSORIZE_3SIGMA / NEUTRALIZE_INDUSTRY_DEMEAN(field) /
        NEUTRALIZE_INDUSTRY_GROUP_ZSCORE(field) / NEUTRALIZE_SIZE_OLS(field) / STANDARDIZE_ZSCORE / STANDARDIZE_RANK
    自定义: PostProcess(name="my_step", method="winsorize", params={...}, index=5)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Callable

import pandas as pd


MODEL_UNIVERSE_FIELD = "__model_universe__"
"""Optional calc(data) context key injected by execute_factor when a factor opts in.

It is an in-memory date × symbol boolean panel derived from a Universe view
(preferably a per-universe membership matrix; interval views are fallback).
It is not a factor dependency and is only injected as current execution context.
"""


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
        common:
            source: str | None           — 可选, 从 "raw" 或任一前序 step 分叉执行;
                                           默认接上一执行步骤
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
MAD_WINSORIZE_3SIGMA = PostProcess(
    "mad_winsorize_3sigma", "mad_winsorize", {"sigma": 3.0, "tail_sigma": 3.5}, index=0,
)
NEUTRALIZE_INDUSTRY_DEMEAN = lambda matrix_field: PostProcess(
    "neutralize_industry", "neutralize",
    {"field": matrix_field, "method": "demean", "as_industry_dummy": True},
    index=10,
)
NEUTRALIZE_INDUSTRY_GROUP_ZSCORE = lambda matrix_field: PostProcess(
    "neutralize_industry_group_zscore", "neutralize",
    {"field": matrix_field, "method": "group_zscore", "as_industry_dummy": True},
    index=10,
)
NEUTRALIZE_SIZE_OLS = lambda matrix_field: PostProcess(
    "neutralize_size", "neutralize",
    {"field": matrix_field, "method": "ols_residual", "transform": "log"},
    index=20,
)
STANDARDIZE_ZSCORE = PostProcess(
    "standardize_zscore", "standardize", {"method": "zscore"}, index=90,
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
        resample_method: 变换方式 — "cq_ffill" / "sparse_ffill" / "calendar_fill" /
            "industry_dummy" / "pit_asof" / ""
        original_index: resample 前的原始 index (仅 was_resampled=True 时非空)
    """
    was_resampled: bool = False
    resample_method: str = ""
    original_index: pd.Index | None = None


@dataclass(frozen=True)
class FactorArtifactRequest:
    """Manual artifact scheduling request passed from CLI/runner to factor.py.

    The request is intentionally generic: each factor owns its accepted command
    vocabulary (for example ``train:2020`` or ``infer:checkpoint``). Factors
    that need manual scheduling should document accepted ``--artifact`` commands
    in a top-of-file comment and override ``BaseFactor.handle_artifacts``.
    """

    commands: dict[str, tuple[str, ...]] = field(default_factory=dict)
    raw: tuple[str, ...] = ()
    start: str | None = None
    end: str | None = None
    factor_code: str = ""
    stage: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    data_loader: Callable[[str], pd.DataFrame] | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe summary for logs and artifact_result.json."""

        return {
            "commands": {k: list(v) for k, v in self.commands.items()},
            "raw": list(self.raw),
            "start": self.start,
            "end": self.end,
            "factor_code": self.factor_code,
            "stage": self.stage,
            "context": {k: str(v) for k, v in self.context.items()},
        }


@dataclass(frozen=True)
class FactorArtifactResponse:
    """Result returned by ``BaseFactor.handle_artifacts``.

    ``skip_score=True`` means the artifact command finished a script-level task
    (for example training checkpoints) and the runner should not call
    ``calc``/write score for this invocation.
    """

    skip_score: bool = False
    message: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "skip_score": bool(self.skip_score),
            "message": self.message,
            "metrics": dict(self.metrics),
        }


def parse_factor_artifact_commands(
    value: str | Iterable[str] | Mapping[str, Any] | None,
) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
    """Normalize free-form ``--artifact COMMAND:VALUE`` inputs.

    Repeated commands are preserved as ordered tuples. A mapping can be passed
    by Python callers directly; CLI callers should pass one or more
    ``COMMAND:VALUE`` strings.
    """

    if value is None:
        return {}, ()
    if isinstance(value, Mapping):
        commands: dict[str, tuple[str, ...]] = {}
        raw_items: list[str] = []
        for key, raw_value in value.items():
            command = str(key).strip()
            if not command:
                raise ValueError("artifact command 不能为空")
            if raw_value is None:
                values = ("",)
            elif isinstance(raw_value, str):
                values = (raw_value,)
            elif isinstance(raw_value, Iterable):
                values = tuple(str(item) for item in raw_value)
            else:
                values = (str(raw_value),)
            commands[command] = tuple(str(item).strip() for item in values)
            raw_items.extend(f"{command}:{item}" for item in commands[command])
        return commands, tuple(raw_items)

    if isinstance(value, str):
        items = [value] if value.strip() else []
    else:
        items = [str(item) for item in value if str(item).strip()]

    commands: dict[str, list[str]] = {}
    raw_items = []
    for item in items:
        raw = str(item).strip()
        if ":" not in raw:
            raise ValueError(f"--artifact 必须使用 COMMAND:VALUE 格式, 收到 {raw!r}")
        command, command_value = raw.split(":", 1)
        command = command.strip()
        command_value = command_value.strip()
        if not command:
            raise ValueError(f"--artifact command 不能为空: {raw!r}")
        commands.setdefault(command, []).append(command_value)
        raw_items.append(raw)
    return {k: tuple(v) for k, v in commands.items()}, tuple(raw_items)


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
    # ★ 2026-05-12: 因子来源 (与 StateIndex 中 origin 字段对应).
    # 取值: 'research_replication' (研报复现) / 'matrix_derived' (matrix 字段直接公式衍生)
    #      / 'self_built' (自研) / 'third_party_score' (第三方已交付 score-only 因子).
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
    #   as_industry_dummy, 把行业状态展开为 dense OOTV one-hot dummy
    #   (column=MultiIndex(industry, stock), value=1.0)。普通稀疏 OTV 走列级
    #   as-of; event_state_snapshot 走完整事件行 row-level merge-asof, 不覆盖显式 NaN.
    # 典型: Dependency("gild_cn_eq_stock_industry_zx1_firstindustrycode", window=21,
    #       as_industry_dummy=True)
    # 与 pit_anchor 互斥; target_calendar 自动取首个日频字段 index.
    as_industry_dummy: bool = False
    # ★ 稀疏 OTV 按需对齐到日历 (True 时 execute_factor 调 MatrixAdapter
    #   load_state_panel)。普通稀疏观测按列 as-of 到目标日历; event_state_snapshot
    #   按完整事件行 row-level merge-asof 到目标日历 — 不做 OOTV dummy 转换, 列结构不变.
    # 典型: Dependency("wind_cn_eq_stock_consensus_eps_avg_fy1_90d", window=252,
    #       sparse_ffill=True)
    # 与 pit_anchor / as_industry_dummy 互斥; target_calendar 自动取首个日频字段 index.
    sparse_ffill: bool = False
    # ★ 日内分钟级 dep (True 时 execute_factor 把按年分块的 1min matrix 拼接为跨年 1min DataFrame,
    #   在 _build_window_data 阶段按 current_date 切出"当 bar 当日 + 前 window-1 个交易日的全部 1min 行"
    #   传入 calc, 而非按 daily index 切 window 行).
    # field 必须是 glob pattern, e.g. "ricequant_cn_eq_stock_quote_1m_*_close" —
    # execute_factor 调 Path.glob 找到所有匹配 matrix 加载并 concat.
    # 典型: Dependency("ricequant_cn_eq_stock_quote_1m_*_close", window=1, intraday_1min=True)
    # 与 pit_anchor / as_industry_dummy / sparse_ffill 互斥.
    intraday_1min: bool = False
    # ★ 日历补齐填充值。用于日频状态矩阵: 原始矩阵只在命中状态处有值,
    #   缺失日期/股票表示未命中 (如 ST=1 / suspended=1), 消费端需要按主
    #   交易日历 reindex 后用 0 补齐, 而不是 ffill。
    # 典型: Dependency("ricequant_cn_cs_st", window=1, calendar_fill_value=0.0)
    # 与 sparse_ffill 的“状态持续到下一次公告/事件”不同, 此处表示“缺失即默认值”。
    calendar_fill_value: float | int | str | None = None
    # ★ PIT 历史观测保留。用于财报类因子需要在 calc 内按公告日 + 报告期重建
    #   last_n_q / TTM / 年报过滤等业务序列的场景。True 时 execute_factor 不把
    #   MultiIndex(ann_date, biz_date) 扁平化/日频化, 而是在每个 bar 保留
    #   ann_date <= T 的完整可见 PIT 历史后传给 calc。window 不作为公告日下界,
    #   避免删掉仍可见的旧报告期版本；报告期窗口由 calc 按 biz_date 处理。
    # 典型: Dependency("ricequant_cn_eq_stock_fininfo_is_basic_earnings_per_share",
    #       window=1100, preserve_pit_history=True)
    preserve_pit_history: bool = False
    # ★ 保留依赖原始列。用于指数/宏观/市场基准等非股票截面矩阵:
    #   执行器仍按日期窗口切片, 但不按当前股票 universe 裁 columns, calc 可读取
    #   如 881001.WI / 000905.SH 这类基准列。默认 False, 旧因子行为不变。
    preserve_columns: bool = False


@dataclass(frozen=True)
class Mask:
    """因子计算前的 dependency 数据过滤器 (★ "left-join right 项": 不改 dependency 的
    index / columns 结构, 仅把命中规则的 (date, symbol) 位置改 NaN, calc 对此无感知).

    生效位点: execute_factor 在 _build_window_data 之后、calc 之前注入. mask 字段本身
    不会出现在 calc 接收的 data dict 里 — 它只是过滤器.

    Attributes:
        field: mask matrix 名 (与 Dependency.field 同一命名空间; 走 MatrixAdapter 加载,
            复用双 index PIT / sparse_ffill / 日历对齐路径).
        rule: 把 mask 矩阵转换为 bool 掩码的规则:
            - str method: "eq" / "ne" / "gt" / "lt" / "ge" / "le" / "isin" / "notna" / "isna"
              语义统一为 "True → 该 (date,symbol) 在 dep 中被 NaN 化".
              例: rule="eq", value=1 → 当 mask[T,s]==1 时, dep[T,s] 改 NaN.
            - Callable[[pd.DataFrame], pd.DataFrame]: 接收 mask 字段的 (window×symbols)
              切片 DataFrame, 返回同形状 bool DataFrame (True = mask 掉).
        value: rule 为 scalar method (eq/ne/gt/lt/ge/le) 时的比较值;
            rule="isin" 时为 list/tuple/set; rule="notna"/"isna" / Callable 时忽略.
        applies_to: 限定 mask 作用的 Dependency.field 集合; 空 tuple () = 全局 (默认),
            即对 BaseFactor.dependencies 中所有字段生效 (mask 字段自身永远不被 mask).
        name: 调试用名称, 默认取 field; 出现在错误信息和日志中.

    作用窗口: mask 按 dep 的同 dates 窗口对齐 — Dependency.window=w 时, mask 也切到
    [T-w+1, T] 窗口, 同 (date, symbol) 位置 NaN 化 dep. T-5 当天 ST 仅 mask 当天的
    window 切片, 不影响 T-4..T (NaN 在 calc 内的 pct_change/rank 等会自然传播).

    与 PostProcess 的区分:
        - Mask 作用在 calc 输入 (二维 T×symbols DataFrame), 防脏数据进入计算.
        - PostProcess 作用在 calc 输出 (一维截面 Series), 调整因子值分布.
        - 二者职责正交, 可叠加.
    """
    field: str
    rule: str | Callable[[pd.DataFrame], pd.DataFrame]
    value: Any = None
    applies_to: tuple[str, ...] = ()
    name: str = ""


@dataclass(frozen=True)
class FactorDefinition:
    dependencies: tuple[Dependency, ...]
    masks: tuple[Mask, ...] = ()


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
    # research/standard 因子在 factor.py 内显式覆盖, 与 StateIndex 中 origin 字段保持一致.
    # 取值: 'research_replication' / 'matrix_derived' / 'self_built' / 'third_party_score'.
    origin: str = "matrix_derived"
    dependencies: tuple[Dependency | str, ...] = ()
    # ★ Mask 过滤器 (因子作者声明, execute_factor 在 calc 前注入).
    # 把 ST / 停牌 / 涨跌停 等 (date, symbol) 在 dep 数据中 NaN 化, calc 内对此无感知.
    # 默认 () = 不做 mask. mask 字段本身不出现在 calc 接收的 data dict 里.
    # 详见 Mask dataclass 文档.
    masks: tuple[Mask, ...] = ()
    # ★ 后处理管线 (因子作者声明, FactorRunner 按 index 顺序执行).
    # calc() 只算原始因子值; 后处理 (winsorize / neutralize / standardize) 在此声明.
    # 空 tuple = 不做后处理 (FactorRunner 直接用 calc 输出).
    # Web 前端可 toggle 每步 on/off (通过 FactorRunner skip_post 参数).
    post_processing: tuple[PostProcess, ...] = ()
    inject_universe: bool = False
    universe: str | None = None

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
        masks = tuple(cls.masks) if cls.masks else ()
        return FactorDefinition(dependencies=tuple(normalized), masks=masks)

    def calc(self, data: Any, *, data_meta: dict[str, FieldMeta] | None = None) -> Any:
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 calc(self, data)"
        )

    def handle_artifacts(
        self,
        request: FactorArtifactRequest,
    ) -> FactorArtifactResponse | dict[str, Any] | None:
        """Optional manual scheduling hook for model/checkpoint/artifact work.

        Default is no-op so ordinary factors are unaffected. A factor that
        accepts artifact commands should override this method and document the
        accepted ``--artifact COMMAND:VALUE`` vocabulary at the top of factor.py.
        """

        return None
