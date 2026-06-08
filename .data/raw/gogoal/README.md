---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 源级/总览 README 仅用于导航和字段索引；ann/biz 角色以 leaf raw dataset README 为准。
---

# `.data/raw/gogoal/` — 朝阳永续 (GoGoal) 数据缓存

> 导航: [[MOC|← 数据总览]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

数据源: GoGoal Oracle RAC (`hqdb_cs / GOGOAL2`)
运维 skill: `/auto-data:gogoal`
当前已搬运目录: **84 个**

---

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"** — 必须先扫 `FIELD_INDEX.md` 再读单表 README.

**gogoal 特例**: 该数据源设计模式是 **主表 (中心趋势 mean) + 衍生表 (离散度 std/dev / 关注度 focus / 强度 strength) 分立** — 标准差 / 覆盖机构数 / 调整速度等"统计指标"位于 `sentiment_*` / `stat_*` 衍生表, **不在 `consensus` / `report` 主表**. 历史教训案例见 CLAUDE.md.

## 报告类 PIT 可见性字段

GoGoal 报告明细类 raw 同时存在两类时间语义:

- `create_date` / `current_create_date`: 报告撰写日或本次预测日期, 适合做业务事件窗口。
- `entrytime`: GoGoal 系统入库时间, 是更接近下游可见性的 PIT 过滤字段。

严格复现报告明细、盈利预测调整、卖方预测超预期等因子时, 不应只用 `create_date <= T` 或 `current_create_date <= T`。推荐做法是同时约束业务日期和入库可见时间, 例如旧 WHF 口径使用 `entrytime <= next_session(T) 09:00` 兜住 T 日盘后/次日早间入库边界。

当前已落地的 84 个 GoGoal raw parquet 早期均来自旧 export，曾缺 `id`, `entrytime`, `updatetime`, `tmstamp`。2026-06-08 首批 PIT patch 已为 [[raw/gogoal/report/README|report]]、[[raw/gogoal/earnings_adjust/README|earnings_adjust]]、[[raw/gogoal/report_event/README|report_event]] 补入系统列；其中 `report_event` 有 4 行因补丁缺少 `stock_code` 无法安全对齐, 系统列仍为空。其余 GoGoal raw 若涉及 PIT 可见性复核，仍需使用新版 `gogoal_export.py` 重拉或补列。

---

## 表分类导航 (84 表)

| 类别                | 含义                                                                                                                                                          | 关键表                                                                                                                                                                                                                      |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **一致预期** (5)      | 个股 mean / 滚动 mean / 评级 / 目标价 / 指数滚动                                                                                                                                          | `consensus`, `consensus_roll`, `consensus_roll_idx`, `consensus_rating`, `consensus_target_price`                                                                                                                                                                |
| **情绪/统计衍生** (37)  | 离散度 (`*_dev`), 关注度 (`*_focus`), 分歧度 (`*_diver`), 信心度 (`*_conf`), 调整速度 (`*_adjust_speed`), 评级强度 (`*_rating_strength`); 个股+citic/idx/sw 行业版本; 统计排名 (`stat_*`) | `sentiment_con_dev` (标准差), `sentiment_focus` (机构覆盖数), `sentiment_diver` (分歧度), `stat_report_num`, `stat_forecast_rank`                                                                                                   |
| **研究员/卖方报告** (17) | 卖方原始预测 / 评级调整 / 报告事件 / 研究员档案                                                                                                                                | `report`, `rating_adjust`, `earnings_adjust`, `target_price_adjust`, `report_event`, `prob_below/excess`, `author_*`                                                                                                     |
| **基础/财务** (16)    | 股票/行业/指数基础 + 主财指 + 业绩预告/快报 + 机构                                                                                                                             | `stk_info`, `stk_daily`, `fin_main`, `perf_forecast`, `perf_express`, `idx_constituents`, `indus_*`, `organ_*`, `core_author`, `crystalball_author`, `new_fortune_author`, `trade_date`, `cap_structure`, `distribution` |
| **风险标签** (5)      | 公告/退市/违约/经营/业绩风险                                                                                                                                            | `risk_ann`, `risk_delisting`, `risk_dflt`, `risk_mgmt`, `risk_perf`                                                                                                                                                      |

---

## 完整目录列表 (84, 按字母序)

`author_acc_eval` `author_honor` `author_info` `author_rating_eval` `cap_structure` `consensus` `consensus_idx` `consensus_rating` `consensus_roll` `consensus_roll_idx` `consensus_target_price` `core_author` `crystalball_author` `distribution` `earnings_adjust` `excess` `fin_main` `gogoal_rating` `idx_constituents` `indus_categories` `indus_constituents` `new_fortune_author` `organ_forecast` `organ_info` `perf_express` `perf_forecast` `prob_below` `prob_excess` `rating_adjust` `rating_compare` `report` `report_author` `report_capital` `report_event` `report_reliability` `report_type` `risk_ann` `risk_delisting` `risk_dflt` `risk_mgmt` `risk_perf` `sentiment_adjust_speed_citic` `sentiment_adjust_speed_idx` `sentiment_adjust_speed_sw` `sentiment_con_dev` `sentiment_con_dev_citic` `sentiment_con_dev_idx` `sentiment_con_dev_roll` `sentiment_con_dev_roll_citic` `sentiment_con_dev_roll_idx` `sentiment_con_dev_roll_sw` `sentiment_con_dev_sw` `sentiment_conf` `sentiment_conf_citic` `sentiment_conf_idx` `sentiment_conf_sw` `sentiment_const_adjust_citic` `sentiment_const_adjust_idx` `sentiment_const_adjust_sw` `sentiment_diver` `sentiment_diver_citic` `sentiment_diver_idx` `sentiment_diver_sw` `sentiment_focus` `sentiment_focus_citic` `sentiment_focus_idx` `sentiment_focus_sw` `sentiment_organ_focus_citic` `sentiment_organ_focus_idx` `sentiment_organ_focus_sw` `sentiment_rating_strength_citic` `sentiment_rating_strength_idx` `sentiment_rating_strength_sw` `stat_forecast_adjust_num` `stat_forecast_rank` `stat_forecast_roll_rank` `stat_rating_adjust_num` `stat_rating_strength_rank` `stat_report_extre` `stat_report_num` `stk_daily` `stk_info` `target_price_adjust` `trade_date`

> 全库 141 张表, 当前已搬运 84 张. 缺失目录请通过 `/auto-data:gogoal` 走搬运流程补.

---

## 本库与其他数据源关系

- **shennan-mkt** (`/auto-data:shennan-mkt`) 仅含朝阳永续 TTM 滚动一致预期子集 (`con_forecast_roll_stk`). 本库为完整版.
- **RiceQuant** 提供 A 股财务 / 财务因子主线数据；本库提供 GoGoal 一致预期、情绪/统计衍生与研究员数据。`fin_main` 仅保留为 GoGoal 侧基础财务参考，不作为主线财务源。

详见 `agent/plugins/auto-data/skills/gogoal/SKILL.md`.
