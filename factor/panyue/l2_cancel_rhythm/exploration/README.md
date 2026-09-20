# l2_cancel_rhythm · exploration (收尾精简包, 2026-09-21)

| 目录 / 文件 | 内容 | 运行 |
|---|---|---|
| `factor.py` | **正式因子** A / B + 备选 (3 个类 + 助手), 与 SPEC §6 一致 | 走 `/auto-factor-replicate:backtest` |
| `factor_grid_full.py` | 三轮网格全量 1732 个类 (待删, git 891726a3 亦有) | 不再运行 |
| `timing/` | 沪深300 择时: `timing_vol_panel.py` 扫撤单对建面板 (cache `panyue_timing_hs300_vol_daily`) → `timing_ratio.py` 信号 + 分子分母平滑对比 → `timing_n_compare.py` 5/10/20 日 × 8 组标准检验 → `timing_export.py` 报告数据 | 项目根 `.venv/bin/python3 <脚本>` |
| `vwap/` | VWAP 距离语义 (`vwap_dist_semantics.py`: 贴市 / 股票偏离 / 方向; 订单对档距二次验证在脚本注释) · 节拍过滤 (`vwap_filter_rhythm*.py`) · 报告数据 (`vwap_export.py`) | 同上 |
| `selection/` | 三域指标表 (`four_domain_data.py` + `vg_data.py`) → 正式因子筛选 (`official_select.py` 相关矩阵 → `official_select2.py` 字典序阶梯) → `factor_export.py` 报告数据; 流动性定位 (`liquidity_check.py` / `build_liq_controls.py`) | 同上 |
| `reports/` | `report_build.py` 拼「撤单指纹」最终报告 (输入在 `logs/runs/`: 第一章旧页拆件 `fp_*` + 四个 `*_report_data.json`); `cleanup_plan.py` 生成清理清单与 dry-run 删除脚本 | 同上 |

所有脚本从项目根运行, 中间产物 (json / csv / png / html) 落 `logs/runs/` (非持久, 不入 git)。
