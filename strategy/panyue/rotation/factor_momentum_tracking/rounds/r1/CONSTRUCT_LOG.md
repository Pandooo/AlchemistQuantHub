# Construct CP Log — FMT_H3_N2_IK_NV_W6_C6_V1

- 跑时间: 2026-06-12T15:46:31
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 54
- nav_end: 0.962221
- total_returns: -0.03777894833868112
- elapsed: 4.63s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 2778
- trades: 28030
- nav_end: 0.456868
- total_returns: -0.5431324773546533
- elapsed: 12.83s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 2778
- trades: 28091
- nav_end: 0.718256
- total_returns: -0.2817435867533655
- elapsed: 407.80s
- error: —

## 附录 A — 预计算面板 (rounds/r1, SPEC.4.5 两段架构)

- metrics: 554 standard 因子 × 2 universe, METRIC_START=2010-01-01, 耗时 518s
- sim: 144 组合 (6 维矩阵), 16 块 2715s; 全部 targets 非空
- 衰减替换频率谱系 (周度替换均值): NV 308.3 > CI 194.9 > DU 106.0 — 符合敏感→稳健设计意图
- 锚点自检 (SPEC.9 a/b/c): hs300 72 组合 PASS + csi800 72 组合 PASS
  (a 池规模≤20 + 抽样月池内 mean|corr|≤0.6; b 权重和=k/top_n 且满额率≥95%; c 替换因子全部溯源当月候选池)

## 附录 B — 变体抽检 (主类外 2 个远端组合, 同进程双 run)

| class | 维度覆盖 | rows | trades | nav_end |
|---|---|---|---|---|
| FmtC8N1ICCIW3C1 | csi800/N1/ic/cum_ic/W3/C1 | 32 | 194 | 0.8305 (2015 股灾窗口) |
| FmtH3N3IKDUW6C1 | hs300/N3/ic_calmar/dual/W6/C1 | 32 | 167 | 0.7826 (同上) |

## 附录 C — 本轮平台级修复 (quant_core)

- `rqalpha_runner.py` 新增 `_reset_rqalpha_api_dispatch_cache()`: 修复 rqalpha 5.x
  instype_singledispatch 闭包缓存首轮 DataProxy 导致同进程第二次 run 起
  universe 外标的全部 RQInvalidArgument 的 bug (CP1→CP2 与多策略类顺序回测均触发)。
  PoC: 同进程 run1 54 trades → run2 0 trades (复现) → reset 后 56 trades (修复)。

## 附录 D — 对抗审查 (workflow 4 视角, 10 发现 → 7 确认, 全部修复)

详见 SPEC v0.2.1 确认记录: 扫描上限移除 / 相关性最小样本条款 / METRIC_START 对齐 /
幸存者偏差如实声明 / benchmark 类属性 / Wn=1/top_n 固定 / (METRIC_START 连带重算)。
