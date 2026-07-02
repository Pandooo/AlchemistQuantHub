"""ricequant cn_macro_money_supply 中国货币供应量 M0/M1/M2 matrix (raw_direct, 双 id 列 melt 后 OTV pivot)。

产出: ricequant_cn_macro_money_supply_1d_indicator (dtlc_rl market_env#7 货币缺口消费,
m2_growth_yoy 列)。

考证源: 研究期一次性建库 (2026-06-29, dtlc_rl 数据缺口③), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_macro_money_supply_1d_indicator.md`` §1/§2 + 状态库
matrix_contract 草稿 ``auto_ricequant_cn_macro_money_supply_1d_indicator``
(fields_spec: ann=info_date / biz=effective_date / symbol=indicator / field=value)
记载配方重建:

- melt(id_vars=['info_date','effective_date'], value_vars=[m2,m1,m0,m2_growth_yoy,
  m1_growth_yoy,m0_growth_yoy], var_name='indicator', value_name='value');
- OTVHandler.fit (ann=info_date 公布日 PIT / biz=effective_date 月末数据期; dedup
  keep last — raw snapshot 存在重复 (info,effective) 行) + float32;
- 双 id 列 melt 超出声明式 loader.melt (单 id_col) 能力 → 覆盖 build() 返回宽表,
  语义仍是机械直转 (raw_direct)。

parity 结论 (2026-07-02, 同当前 raw): 全量重建 vs 现存 parquet 逐字节一致
(assert_frame_equal check_exact + 落盘 filecmp), shape 377 x 6。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_INDICATORS = ("m2", "m1", "m0", "m2_growth_yoy", "m1_growth_yoy", "m0_growth_yoy")


class MacroMoneySupplyIndicatorMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_macro_money_supply_1d_indicator"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_macro_money_supply (中国货币供应量 M0/M1/M2)"
    transform_desc = (
        "宽表 6 指标列 (m0/m1/m2 + 同比增速) melt 为长表后 OTV pivot; indicator 当 "
        "symbol 维; ann=info_date(公布日 PIT) / biz=effective_date(月末数据期)"
    )
    scope = "中国央行货币供应量月度数据, 1993 至今 (绝对量早期部分缺失)"
    adjusted = "不适用 (宏观存量/增速)"
    frequency = "1m"
    known_limitations = (
        "月频数据 (每月一条, effective_date 为月末); 消费端按 PIT (info_date<=T) 切片后"
        "前向填充; 1993~2006 部分月份绝对量 m2/m1/m0 缺失, 仅有同比增速; early "
        "info_date 批量回填 (2006 前统一 2006-10-31), 早期 PIT 精度有限; m0/m1/m2 单位"
        "为人民币万元; growth_yoy 为小数 (0.086=8.6%); indicator 维是指标标签非证券代码, "
        "不参与 universe/复权语义",
    )

    form = "OTV"
    raw_cache_dir = "ricequant/cn_macro_money_supply"
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_macro_money_supply",
            ref_type="raw",
            fields=("info_date", "effective_date", *_INDICATORS),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        if raw.empty:
            raise ValueError(f"empty raw after load: {dep.ref}")
        long = raw.melt(
            id_vars=["info_date", "effective_date"],
            value_vars=list(_INDICATORS),
            var_name="indicator",
            value_name="value",
        )
        fitted = OTVHandler().fit(
            long,
            {
                "date_col": "info_date",
                "ann_date_col": "info_date",
                "biz_date_col": "effective_date",
                "symbol_col": "indicator",
                "field": "value",
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))
