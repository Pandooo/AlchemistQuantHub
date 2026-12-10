# ALIGN REPORT — fundamental_factor_recon r5

> generated_at: 2026-06-01T18:56:06+08:00
> mode: full, single-factor-only
> status: DONE_WITH_WARNINGS_DATA_GATE
> scope: 13 个 `RECON_*` 单因子; 不包含 MFE、复合因子、中证 500 指数增强 strategy

## §0 结论

r5 是 r4 之后的评价域修正轮: 因子值构造逻辑未改, 只按 2026-06-01 用户裁决把 backtest 层二次预处理关闭。

本轮已完成 13 个单因子的 score 与标准 backtest:

- artifact validation: PASS, 13/13 产物齐全。
- preprocess duplicate gate: PASS, 13/13 的 `preprocess_lineage.json` 均为 `winsorize_sigma=null`, `standardize=none`, `duplicates=[]`, `duplicate_check=PASS`。
- leakage/suspect: `backtest_suspect=false`, 无 hard fail。
- 指标基本与 r4 一致, 说明 r4 的 duplicate WARN 主要是评价域合规问题, 对当前指标数值影响极小。

仍不能 standard:

- `RECON_CON_EP` 仍显著低于原文: IC 0.0238 vs 0.051, ICIR 1.19 vs 2.67。
- 运行日志确认 `RECON_CON_EP` 当前加载的 FY0/FY1 一致预期 matrix 只有 21 个 `biz_date` 行, 不是 2010-2023 日频 `Con_np_roll` 面板。
- `.data/raw/gogoal/consensus_roll/` 当前只有 `2026.parquet`; `.data/matrix/` 仍无 `con_np_roll` / `consensus_roll` 历史 matrix。

**路由**: r5 关闭了 duplicate preprocess 门, 但 `standard` 继续 blocked。下一步必须补齐朝阳永续 `consensus_roll.con_np_roll` 2010-2023 raw, 走 matrix-build 生成 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll`, 再改 `RECON_CON_EP` 的 SPEC.4/5 与 factor.py 后重跑。

## §1 运行产物

| 阶段 | 状态 | 证据 |
|---|---|---|
| SPEC 校验 | PASS | `validate_spec.py` |
| SPEC 回检 | PASS_WITH_WARN | 3 条既有 WARN, 不阻塞本轮评价域验证 |
| factor score | done | `rounds/r5/factors/*/score.parquet`: 13/13 |
| backtest | done | `rounds/r5/BACKTEST_REPORT.md`: 13/13 |
| artifact validation | PASS | `validate_artifacts.py rounds/r5 --rebalance-period 20` |
| preprocess lineage | PASS | 13/13 `duplicate_check=PASS` |

运行期数据 WARN:

- `gild_cn_eq_stock_dividinfo_ttm_totalcashdivicomrmb`: raw mtime > matrix mtime, 建议后续走 matrix update。
- Arrow `sysctlbyname` 为沙箱 CPU 信息读取警告, 不影响 parquet 读写和回测结果。

## §2 终态指标对账

| factor_code | IC | 原文IC | IC偏差 | ICIR | 原文ICIR | ICIR偏差 | preprocess | suspect |
|---|---:|---:|---:|---:|---:|---:|---|---|
| RECON_QUART_EP | +0.0812 | 0.069 | +18% | +3.76 | 4.39 | -14% | PASS | False |
| RECON_QUART_NP_YOY | +0.0644 | 0.055 | +17% | +3.02 | 3.21 | -6% | PASS | False |
| RECON_EPTTM | +0.0532 | 0.055 | -3% | +2.52 | 2.81 | -10% | PASS | False |
| RECON_QUART_SP | +0.0559 | 0.041 | +36% | +2.12 | 1.45 | +46% | PASS | False |
| RECON_QUART_CFP | +0.0330 | 0.027 | +22% | +2.90 | 2.98 | -3% | PASS | False |
| RECON_BP | +0.0590 | 0.045 | +31% | +2.06 | 1.40 | +47% | PASS | False |
| RECON_CASH_VAL | +0.0411 | 0.036 | +14% | +2.11 | 1.77 | +19% | PASS | False |
| RECON_DIV_YIELD_TTM | +0.0345 | 0.042 | -18% | +1.80 | 2.71 | -34% | PASS | False |
| RECON_CON_EP | +0.0238 | 0.051 | -53% | +1.19 | 2.67 | -55% | PASS | False |
| RECON_QUART_ROE | +0.0501 | 0.046 | +9% | +2.10 | 2.16 | -3% | PASS | False |
| RECON_DELTA_ROE | +0.0571 | 0.049 | +17% | +3.65 | 3.61 | +1% | PASS | False |
| RECON_EPTTM_ZSCORE | +0.0889 | 0.070 | +27% | +4.49 | 3.63 | +24% | PASS | False |
| RECON_PB_ROE | +0.0895 | 0.076 | +18% | +3.87 | 3.70 | +5% | PASS | False |

## §3 SPEC.7 裁决验证

SPEC.7 当前回测参数:

- `winsorize_sigma=None`
- `standardize=none`
- `neutralize_industry=false`
- `neutralize_size=false`

13 个 `preprocess_lineage.json` 的 backtest stage 均与上述参数一致。factor stage 仍保留原文图10要求的 `winsorize_mad_1 / zscore_1 / neutralize_size / neutralize_industry / winsorize_mad_2 / zscore_2`, 因此本轮不是跳过原文预处理, 而是避免 backtest 端重复处理。

## §4 RECON_CON_EP 数据门

原文 p35 定义为:

```text
slog(Con_np_roll) = beta * ln(MV) + alpha + epsilon
```

当前实现仍为 r4 替代口径:

- `Dependency("gogoal_cn_eq_stock_consensus_1d_con_np_fy0", window=1)`
- `Dependency("gogoal_cn_eq_stock_consensus_1d_con_np_fy1", window=1)`
- `con_np_roll = (12 - m) / 12 * fy0 + m / 12 * fy1`

r5 运行证据:

- `gogoal_cn_eq_stock_consensus_1d_con_np_fy0` 加载 shape 为 `[21, 5803]`。
- `gogoal_cn_eq_stock_consensus_1d_con_np_fy1` 加载 shape 为 `[21, 5803]`。
- 因子执行输出 168 个截面, 说明稀疏 FY0/FY1 行被执行层对齐到月度输出, 但原始一致预期输入不是日频滚动 TTM 面板。

数据事实:

- `.data/raw/gogoal/consensus_roll/2026.parquet` 已存在原生 `con_np_roll`, 但只覆盖 2026 年。
- `.data/raw/gogoal/consensus_roll/README.md`, `.data/raw/gogoal/FIELD_INDEX.md`, `data/registry.yaml` 已补注册, 等待历史分区导入。
- `.data/matrix/` 当前没有 `con_np_roll` / `consensus_roll` matrix。

审计结论: `RECON_CON_EP` 的主要差异仍归因于 `[DATA_CONSUME] + [FACTOR_SPEC]`, 不是 backtest 层重复预处理。需要原生 `con_np_roll` 历史数据后才能关闭。

## §5 下一步

1. 保留 r5 作为 `SPEC.7` 评价域修正证据。
2. `standard` 继续 blocked。
3. 在远端 GoGoal Oracle 环境导出 `consensus_roll` 2010-2023, 本机导入后用 matrix-build 生成原生 `con_np_roll` matrix。
4. 数据到位后先改 SPEC.4/5, 再改 factor.py 的 `RECON_CON_EP`, 新开 r6 重跑 13 单因子。

远端导出入口:

```bash
# 本机复制脚本到剪贴板后, 粘贴/传输到有 GoGoal Oracle 权限的远端环境
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/gogoal/scripts/gogoal_export.py")'

# 远端执行
python3 gogoal_export.py --only consensus_roll --year-start 2010 --year-end 2023

# 本机收到导出包后导入
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py /path/to/received/
```
