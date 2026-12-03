# lhb_branch_follow / exploration

> 上游: [SPEC.md](../SPEC.md) · 上游研究 [factor/panyue/lhb_l2_fingerprint](../../../../../factor/panyue/lhb_l2_fingerprint/SPEC.md) §4.28 (分营业部强度)

| 脚本 | SPEC | 做什么 | 运行 |
|---|---|---|---|
| `branch_strategy.py` | §4 / E1 | 营业部「持仓」(近 W 日估计净买入) → 118 个营业部组合 → 按月选营业部 (版本 A 先选营业部再选个股 / 版本 B 相似度惩罚优化) → 与「不选营业部」、沪深300 等权一起回测 → `rounds/r1/{nav, branch_nav_W*, picks, metrics, yearly, start, turnover}` | `PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/branch_strategy.py` |
| `turnover_control.py` | E1 (事后加) | 只按近 W 日成交额选沪深300 前 M 只的对照 → `rounds/r1/{nav_ctrl, turnover_ctrl}.parquet` | `PYTHONPATH=$PWD … turnover_control.py` (需先跑 `branch_strategy.py`) |
| `report.py` + `report.html` | E1 | 可视化报告: 相对指数净值 / 相对对照 / 绝对净值 / 分年 / 入选营业部月度构成 / 12 个配置总表; 结论手写在 `logs/runs/lhb_branch_follow/report/notes.json` | `PYTHONPATH=$PWD … report.py` → `logs/runs/lhb_branch_follow/report/index.html` |

上游数据读的是 research 结果域 (`.data/factor/result/research/panyue/lhb_l2_fingerprint/branch/`), 入库前须改为 matrix 或 standard 产物 (SPEC §5)。
| `branch_strategy_r2.py` | §4.7 / §4.8 / §11 r2 r3 | 营业部强度改用按月滚动模型 (上游 branch_monthly), 回看 360 日 · 版本 A; 无参数 = r2 (持仓 20 日) → `rounds/r2/`; 带参数 `<持仓窗口> <上游后缀> <子目录>` = r3 变种 → `rounds/r3/<子目录>/` | `PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/branch_strategy_r2.py [60 "" W60]` |
| `r4_report.py` + `r4_report.html` | §4.9 / §11 r4 | 新基准 (全历史训练 · 持仓 120 日) 的净值 / 相对沪深300 指数走势 / 指标 / 分年 + 营业部暴露因子 20 组回测 → `logs/runs/lhb_branch_follow/r4_report/index.html` | `PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/r4_report.py` |
| `r3_summary.py` | §11 r3 | r2 基线与 r3 各变种放到共同区间比较 (含扣风格回归) → `rounds/r3/summary.csv`、`summary_yearly.csv` | `PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/r3_summary.py` |
