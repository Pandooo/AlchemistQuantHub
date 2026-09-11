"""BacktestConstraints — 回测约束参数化配置.

设计:
- **数据驱动 + 按需开关**: 用户给数据则该约束生效, 不给则降级 (NaN/False/None), 不会"伪造约束"
- **每种约束有独立子 Config**: mode = "off" | "matrix" | "derived" (部分约束支持派生)
- **rqalpha 端开关由本对象推断**: RQAlphaPlusRunner.run 自动据此设
  `sys_simulation.price_limit / inactive_limit / volume_limit / volume_percent / slippage`

约束覆盖:

| 约束 | matrix 模式数据需求 | derived 模式 (无新数据) | rqalpha 集成点 |
|---|---|---|---|
| price_limit | limit_up_field + limit_down_field (date×secucode) | prev_close × board 板别百分比规则 | BarObject.limit_up/down → matcher._price_reaches_limit |
| suspension | field (date×secucode bool) | volume==0 / NaN 推断 | inactive_limit + is_suspended() |
| st | field (date×secucode bool) | — | is_st_stock() |
| delist | field (snapshot, secucode→delist 日) | — | Instrument.de_listed_date |
| dividend | matrix_name (事件流 OTIV) | — | get_dividend() → sys_accounts 复权/分红入账 |
| split | matrix_name (事件流 OTIV) | — | get_split() |

非数据型 (rqalpha 原生支持):
- volume_limit_pct: 单笔成交量 ≤ 当日总量比例; None=关闭, 0.25=rqalpha 默认
- slippage_bps: 价格滑点 bps (千分之一是 10 bps); 0=关闭
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

# 平台统一单边综合费率 (买卖对称, 含印花税, 纯比例). 回测铁律 (CLAUDE.md P13); 事实源在此
# (不依赖 rqalpha), `rqalpha_bridge.cost` 与 `quant_core.lightbacktest` 都从这里读。
SINGLE_SIDE_COST: float = 0.0015


# ---- 子配置 -----------------------------------------------------------
@dataclass
class PriceLimitConfig:
    """涨跌停限价配置.

    - mode='off' (默认): BarObject.limit_up/down = NaN, 撮合不限价
    - mode='matrix': 从两个 matrix 字段读涨/跌停价
    - mode='derived': 用 prev_close × board_pcts 推算 (依赖 prev_close matrix 字段, 已默认有)

    board_pcts 形态: {board_type: (up_pct, down_pct)}, 由 Instrument.board_type 选档.

    buy_check / sell_check: 买/卖侧涨跌停是否分别生效.
      - buy_check=True (默认): 买单在涨停时被拒 (limit_up 正常)
      - sell_check=True (默认): 卖单在跌停时被拒 (limit_down 正常)
      - sell_check=False: 卖单不受跌停限制 (limit_down 置 NaN → matcher 不拦)
        典型场景: 研报复现中原始框架可自由卖出 (如 Wind/ricequant 内部回测器)
    """

    mode: str = "off"
    limit_up_field: str | None = None      # matrix unique_name (CS)
    limit_down_field: str | None = None
    buy_check: bool = True                 # 买侧涨停是否生效
    sell_check: bool = True                # 卖侧跌停是否生效
    board_pcts: dict[str, tuple[float, float]] = field(
        default_factory=lambda: {
            "MainBoard": (0.10, 0.10),
            "ChiNext":   (0.20, 0.20),     # 创业板 (300/301)
            "STAR":      (0.20, 0.20),     # 科创板 (688/689)
            "BJ":        (0.30, 0.30),     # 北交所
        }
    )


@dataclass
class SuspensionConfig:
    """停牌识别配置.

    - mode='off' (默认): is_suspended 永远 False, history_bars 不过滤
    - mode='matrix': 读 matrix 字段 (date×secucode, bool 或 0/1)
    - mode='derived_zero_volume': volume == 0 或 NaN 推断为停牌
    """

    mode: str = "off"
    field: str | None = None               # matrix unique_name (CS)


@dataclass
class STConfig:
    """ST 标识配置 (仅 matrix 模式).

    - mode='off' (默认): is_st_stock 永远 False
    - mode='matrix': 读 matrix 字段
    """

    mode: str = "off"
    field: str | None = None


@dataclass
class DelistConfig:
    """退市日配置 (snapshot, 仅 matrix 模式).

    数据形态: matrix snapshot, columns=secucode, value=encoded delist date.
    encoding: 'days_since_epoch' | 'iso' (Timestamp/字符串).
    """

    mode: str = "off"
    field: str | None = None
    encoding: str = "days_since_epoch"
    epoch: str = "1990-01-01"


@dataclass
class DividendConfig:
    """现金分红事件流 (仅 matrix 模式).

    数据形态: 事件流 (OTIV 形), 字段:
        order_book_id / ex_dividend_date / book_closure_date / payable_date /
        dividend_cash_before_tax / round_lot
    """

    mode: str = "off"
    matrix_name: str | None = None


@dataclass
class SplitConfig:
    """拆股事件流 (仅 matrix 模式).

    数据形态: 事件流, 字段:
        order_book_id / ex_date / split_factor
    """

    mode: str = "off"
    matrix_name: str | None = None


# ---- 主配置 -----------------------------------------------------------
@dataclass
class BacktestConstraints:
    """回测约束总配置.

    默认全关 = 当前 M2 简化版行为 (向后兼容).
    用 .realistic() / .strict() 一行起开常用组合.
    """

    price_limit: PriceLimitConfig = field(default_factory=PriceLimitConfig)
    suspension: SuspensionConfig = field(default_factory=SuspensionConfig)
    st: STConfig = field(default_factory=STConfig)
    delist: DelistConfig = field(default_factory=DelistConfig)
    dividend: DividendConfig = field(default_factory=DividendConfig)
    split: SplitConfig = field(default_factory=SplitConfig)
    volume_limit_pct: float | None = None      # None=关闭; rqalpha 默认 0.25
    slippage_bps: float = 0.0                  # 价格比例滑点 (bps, 1 bps = 0.0001)

    # ---- 工厂方法 ----
    @classmethod
    def realistic(cls) -> "BacktestConstraints":
        """实战默认: derived 模式优先 (无新数据可用), volume_limit=5%, slippage=2bps.

        - price_limit: derived (按板别 prev_close × % 推算)
        - suspension: derived_zero_volume (volume==0/NaN 推停牌)
        - volume_limit_pct: 0.05 (单笔 ≤ 当日 5% 成交量)
        - slippage_bps: 2 (千分之 0.2)
        """
        return cls(
            price_limit=PriceLimitConfig(mode="derived"),
            suspension=SuspensionConfig(mode="derived_zero_volume"),
            volume_limit_pct=0.05,
            slippage_bps=2.0,
        )

    @classmethod
    def optimistic(cls) -> "BacktestConstraints":
        """乐观全关 (= 默认; M2 当前实测口径)."""
        return cls()

    @classmethod
    def strict(
        cls,
        *,
        limit_up_field: str | None = None,
        limit_down_field: str | None = None,
        suspension_field: str | None = None,
        st_field: str | None = None,
        delist_field: str | None = None,
        dividend_matrix: str | None = None,
        split_matrix: str | None = None,
        volume_limit_pct: float = 0.05,
        slippage_bps: float = 2.0,
    ) -> "BacktestConstraints":
        """严格 matrix 模式 (要求用户提供全部数据 matrix unique_name).

        任一参数不给 → 该约束降级 'off'.
        """
        return cls(
            price_limit=PriceLimitConfig(
                mode="matrix" if (limit_up_field and limit_down_field) else "off",
                limit_up_field=limit_up_field,
                limit_down_field=limit_down_field,
            ),
            suspension=SuspensionConfig(
                mode="matrix" if suspension_field else "off",
                field=suspension_field,
            ),
            st=STConfig(mode="matrix" if st_field else "off", field=st_field),
            delist=DelistConfig(mode="matrix" if delist_field else "off", field=delist_field),
            dividend=DividendConfig(
                mode="matrix" if dividend_matrix else "off", matrix_name=dividend_matrix
            ),
            split=SplitConfig(
                mode="matrix" if split_matrix else "off", matrix_name=split_matrix
            ),
            volume_limit_pct=volume_limit_pct,
            slippage_bps=slippage_bps,
        )

    # ClassVar: 不是 dataclass 字段, 不进 __init__/to_dict/__eq__
    PRESETS: ClassVar[tuple[str, ...]] = ("optimistic", "corporate_actions", "realistic", "strict")

    # A 股默认分红 / 拆股事件流 (米筐, 已在 matrix 层), 供 corporate_actions 预设与 realistic 组合使用
    CN_DIVIDEND_MATRIX: ClassVar[str] = "ricequant_cn_eq_stock_dividend_event"
    CN_SPLIT_MATRIX: ClassVar[str] = "ricequant_cn_eq_stock_split_event"

    def is_all_off(self) -> bool:
        """等价于历史默认 (乐观全关)。"""
        return self == BacktestConstraints()

    @classmethod
    def corporate_actions(cls, *, base: "BacktestConstraints | None" = None) -> "BacktestConstraints":
        """在 ``base`` (默认乐观全关) 之上接入分红 / 拆股事件流。

        RQAlpha 的账户估值用原始收盘价, 分红入账与送转加股只能靠 ``get_dividend`` /
        ``get_split`` 事件流; 桥接层在这两项为 off 时返回 None, 除权日跳空会被记成亏损
        (2026-09-11 实测沪深300 等权 15 个月少算 3.6%, 与除权日期分布同步)。
        """
        out = base or cls()
        out.dividend = DividendConfig(mode="matrix", matrix_name=cls.CN_DIVIDEND_MATRIX)
        out.split = SplitConfig(mode="matrix", matrix_name=cls.CN_SPLIT_MATRIX)
        return out

    @classmethod
    def resolve(
        cls, value: "BacktestConstraints | dict[str, Any] | str | None"
    ) -> "BacktestConstraints | None":
        """统一解析回测参数里的约束声明 (SPEC.7 / CLI / 代码三处共用)。

        - None / "" / "none" → None (调用方保持历史默认, 即 optimistic 全关)
        - "optimistic" / "realistic" / "strict" → 对应工厂 (strict 走全默认字段, 需 matrix 时自行传 dict)
        - dict → from_dict; 实例原样返回
        """
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            key = value.strip().lower()
            if key in ("", "none", "null"):
                return None
            if key == "optimistic":
                return cls.optimistic()
            if key == "corporate_actions":
                return cls.corporate_actions()
            if key == "realistic":
                return cls.corporate_actions(base=cls.realistic())
            if key == "strict":
                return cls.strict()
            raise ValueError(f"未知回测约束预设 {value!r}; 可选 {cls.PRESETS} 或 dict")
        if isinstance(value, dict):
            return cls.from_dict(value)
        raise TypeError(f"constraints 接受 None/str/dict/BacktestConstraints, 收到 {type(value)}")

    # ---- 序列化 (透传 mod_config 时用) ----
    def to_dict(self) -> dict[str, Any]:
        from dataclasses import asdict
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any] | "BacktestConstraints" | None) -> "BacktestConstraints":
        if d is None:
            return cls()
        if isinstance(d, cls):
            return d
        if not isinstance(d, dict):
            raise TypeError(f"BacktestConstraints.from_dict 接受 dict/None, 收到 {type(d)}")
        return cls(
            price_limit=PriceLimitConfig(**(d.get("price_limit") or {})),
            suspension=SuspensionConfig(**(d.get("suspension") or {})),
            st=STConfig(**(d.get("st") or {})),
            delist=DelistConfig(**(d.get("delist") or {})),
            dividend=DividendConfig(**(d.get("dividend") or {})),
            split=SplitConfig(**(d.get("split") or {})),
            volume_limit_pct=d.get("volume_limit_pct"),
            slippage_bps=d.get("slippage_bps", 0.0),
        )


# ---- 板别推断 (derived 模式用) ----------------------------------------
def infer_board_type(secucode: str) -> str:
    """根据 A 股编码规则推板别. 用于 PriceLimitConfig.derived 模式选档."""
    s = str(secucode).zfill(6)
    if s.startswith(("300", "301")):
        return "ChiNext"
    if s.startswith(("688", "689")):
        return "STAR"
    if s.startswith(("43", "82", "83", "87")):
        return "BJ"
    return "MainBoard"
