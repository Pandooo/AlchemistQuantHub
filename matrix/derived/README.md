# matrix/derived/ — factor-derived matrix (不来自数据源)

> 上游: [[README|← matrix/ harness]]

本目录收 **不来自单一数据源的 matrix** —— 上游是其他 matrix 而非 raw:
- factor-derived (现 `build_factor_frame`, 如 ROE 系列, owner=`legacy_single_factors_daily`)
- 远端因子池 (`remote_*`) / 历史模型输出 (`whf_*` / `mamba_*`)

## 组织

- 一个 `<owner_code>.py` 一个维护者, 内含多个 `class(BaseMatrix, matrix_class="factor")`。
- 类必填 `owner_code` + `rebuild_hint`, 依赖用 `MatrixDependency(ref="<上游 matrix 名>", ref_type="matrix")`。
- `build(ctx)` 用 `ctx.load_matrix("<上游名>")` 读上游, 返回 `MultiIndex(ann_date, biz_date)` 宽表;
  runner 走 `MatrixBuilder.build_factor_frame` 落盘 (owner_code/rebuild_hint/upstream 注入 .md §1/§2)。
- **例外 — 远端因子池 (`remote_*`)**: 按 broker 分 5 文件 `remote_{gf,zxjt,hy,df,fz}.py`
  (共 264 类, `matrix_class="source_normalized"`, 上游是 `.data/raw/remote_factor/` 而非 matrix)。
  每文件自带同一份 `_RemoteScoreBase` (registry 逐文件独立 load, 跨文件 import 不可靠),
  **改基类须 5 份同步**; raw 水位由 `remote_factor.refresh_standard_seeds` 维护, 类只做直转。

```python
class RoeTtmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_profit_1d_roe_ttm"
    matrix_class = "factor"
    owner_code = "legacy_single_factors_daily"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build ricequant_cn_eq_stock_profit_1d_roe_ttm"
    derivation = "ROE_TTM = TTM(net_profit_deduct) / rolling_4q_mean(equity_parent)"
    dependencies = (
        MatrixDependency(ref="ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl", ref_type="matrix"),
        MatrixDependency(ref="ricequant_cn_eq_stock_fin_bs_all_equity_parent_company", ref_type="matrix"),
    )
    def build(self, ctx):
        num = ctx.load_matrix(self.dependencies[0].ref, keep_ann=True)
        den = ctx.load_matrix(self.dependencies[1].ref, keep_ann=True)
        ...  # TTM / rolling_4q / 派生
        return wide   # MultiIndex(ann_date, biz_date) 宽表
```

## 迁移状态 (P1 pilot)

factor-derived 执行路径 (`build_factor_frame` 分派 + owner_code/rebuild_hint/upstream 注入) 已由
`tests/matrix/test_matrix_runner_dispatch.py` 合成单测确定性验证。

**已迁 — `mamba_factorvae.py`** (2026-07-02): `mamba_fvae_intraday_*` 22 产出单类
(owner=`MAMBA_FVAE_INTRADAY`, 上游 ricequant 1m raw 按年分块 + 1d open/close matrix),
原研究脚本 `factor/panyue/mamba_factorvae/exploration/build_intraday_matrix.py` 逻辑真搬;
parity: 2005 短窗口旧 vs 新 22/22 逐字节 + 生产 2005 切片 22/22 exact (SAMPLED, 全量重建数小时未跑)。
1m raw 单帧 concat 不可行 (~50 亿行), build 内按年文件分块装载 — 属"文件级 raw 选择"允许场景, 见类 docstring。

**已迁 — `legacy_single_factors_daily.py`** (2026-07-02 孤儿消融): ROE/ROA/ROIC 6 类
(`ricequant_cn_eq_stock_profit_1d_{roe,roa,roic}_{q,ttm}`, owner=`legacy_single_factors_daily`)。
源脚本 `factor/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py` 已回归磁盘,
TTM-from-YTD + rolling_4q + 扣非组合 + DEBT 8 项口径按原脚本真搬; parity: 旧脚本 vs 新类
同当前上游双 scratch `assert_frame_equal(check_exact)` + sha256 逐字节一致 6/6 PASS。

**已迁 — `legacy_whf_factors_daily.py` 追加 WHF 基础财务指标 27 类** (2026-07-02 孤儿消融):
`whf_cn_eq_stock_{profit,growth}_1d_*` (ttm 5 / 单季 5 / TTM 同比 5 / 单季同比 4 / 增速 zscore 4 /
单季比率 4, owner=`legacy_whf_factors_daily`), 源脚本
`factor/panyue/legacy_whf_factors_daily/exploration/build_factor_matrices.py` 真搬,
`_Base + __init_subclass__` 同构展开; parity 双 scratch 逐字节 27/27 PASS。
同批 ricequant 源内 3 个 (connect_1d 2 个 + dividend_event_cash_before_tax_per_share) 迁至
`matrix/ricequant/cn_cs_connect_1d.py` / `matrix/ricequant/cn_cs_dividend.py` (非 derived)。
