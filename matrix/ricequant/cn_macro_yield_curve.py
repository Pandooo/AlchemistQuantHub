"""ricequant cn_macro_yield_curve 中债登国债收益率曲线 matrix (raw_direct, 宽表 melt 后 OTV pivot)。

产出: ricequant_cn_macro_yield_1d_tenor (dtlc_rl market_env#1 国内利率消费, 10Y 列)。

考证源: 原为 ``zhang_cn_macro_yield_1d_tenor`` (命名违规), 2026-06-12 正名迁移为本名,
迁移脚本未留存; 配方以状态库已发布契约 ``zhang_macro_yield_tenor`` (同 raw 同 build 节:
melt id_col=date / var_col=tenor / value_col=yield / value_columns=21 期限列 /
dropna_subset=[yield]) 为事实源, 与 ``.data/matrix/ricequant_cn_macro_yield_1d_tenor.md``
§1/§2 记载一致:

- melt(id_vars=['date'], value_vars=[0S..50Y 21 期限列], var_name='tenor',
  value_name='yield') + dropna(subset=['yield']) — raw 另有 trading_date 辅助列不参与;
- OTVHandler.fit (ann==biz=date) + normalize_columns (tenor 标签透传) + float32。

parity 结论 (2026-07-02): 全量重建 6078 x 21 中全部 6077 条 dated 行与现存 parquet
逐字节一致 (assert_frame_equal check_exact); 唯一差异是 1 条 (NaT, NaT) 杂行 —
raw 存在 date=NaT / 仅 trading_date 有值的新架构行 (melt id=date 下坍缩为单条 NaT
survivor), 2026-06-29 raw 刷新整体重写了该代行 (现存杂行值在当前 raw 已不存在) —
属 raw 漂移非逻辑差, 配方考证成立, PASS(dated-rows exact)。

★ 上游隐患 (顺带发现, 建库配方如实复刻不修): raw 双架构并存 — date 代行止于
2026-04-29, 此后增量仅以 trading_date 代 (date=NaT) 落盘, 本配方 (id=date) 无法
吸收 2026-04-29 后新数据; 需上游 ricequant pipeline 修复列漂移后重建。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_TENORS = (
    "0S", "1M", "2M", "3M", "6M", "9M", "1Y", "2Y", "3Y", "4Y", "5Y",
    "6Y", "7Y", "8Y", "9Y", "10Y", "15Y", "20Y", "30Y", "40Y", "50Y",
)


class MacroYieldTenorMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_macro_yield_1d_tenor"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_macro_yield_curve (中债登国债收益率曲线)"
    transform_desc = "宽表期限列 melt 为长表后 OTV pivot; tenor 当 symbol 维"
    scope = "中国国债收益率曲线全期限, 2002 至今"
    adjusted = "不适用 (利率数据)"
    frequency = "1d"
    known_limitations = (
        "收益率为年化小数 (0.025=2.5%); tenor 维是期限标签非证券代码, "
        "不参与 universe/复权语义",
        "raw 双架构并存: date 代行止于 2026-04-29, 后续增量仅有 trading_date 代 "
        "(date=NaT) — 本配方 melt(id=date) 吸收不到, 产物含 1 条 (NaT,NaT) 杂行 "
        "(消费端 PIT 切片 ann<=T 天然排除); 待上游修复列漂移后重建",
    )
    same_type_diff_source = (
        {
            "path": "matrix/zhang_cn_macro_yield_1d_tenor",
            "diff_desc": "不同源 (同 region/category/indicator): zhang_cn_macro_yield_1d_tenor",
        },
    )

    form = "OTV"
    raw_cache_dir = "ricequant/cn_macro_yield_curve"
    date_col = "date"
    fields_spec = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "tenor",
        "field": "yield",
    }
    loader = {  # noqa: RUF012 — BaseMatrix 类级声明契约
        "melt": {
            "id_col": "date",
            "var_col": "tenor",
            "value_col": "yield",
            "value_columns": list(_TENORS),
        },
        "dropna_subset": ["yield"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_macro_yield_curve",
            ref_type="raw",
            fields=("date", *_TENORS),
        ),
    )
