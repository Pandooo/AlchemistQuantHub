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

**真实 legacy ROE 系列迁移待 P2** —— 其原研究脚本
`factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py`
当前不在工作区磁盘 (factor/ 一级 gitignore), TTM-from-YTD + rolling_4q 财务口径需凭原脚本
逐字节复现, 不臆造。源脚本回归后按上例迁入本目录。
