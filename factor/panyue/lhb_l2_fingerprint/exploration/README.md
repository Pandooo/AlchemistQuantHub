# lhb_l2_fingerprint · exploration (可行性试算)

所有脚本从项目根运行; 中间产物落 `logs/runs/lhb_l2_trial/` (非持久, 不入 git)。规约见 [`../SPEC.md`](../SPEC.md)。

| 脚本 | 对应规约 | 做什么 | 运行 |
|---|---|---|---|
| `sample.py` | §3 / §4.1 | 样本清单: 深市的上榜票-日 + 每日 100 只对照, 连同 8 个席位标签与当日状态 (全部取自 matrix) → `bags.parquet`; 区间由脚本里的起止月份定 (现为 2023-07 ~ 2026-03); 量化通道标签一并读入, 已在清单里的日期原样保留、只追加新日期 | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/sample.py` |
| `extract.py` | §4.2 | 委托重建: NAS 侧只挑样本股票的行 → SSH 回传 → 本地把成交配对与撤单对拼成「每笔委托一行」 → `orders_<日>.parquet` / `px_<日>.parquet` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extract.py --all` |
| `features.py` | §4.3–4.5 / §8 | 3 秒格净意外放量判定 + 10 个票-日特征 + 9 个预设方向的检验 → `qreg.json` / `features.parquet` / `tests.csv` / `tests_all.csv` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/features.py` |
| `robust.py` | §11 E1 | 事后稳健性复核: 把「前五席位集中度」与「前五内部构成」拆开重测 → `tests_robust.csv` / `tests_all_comp.csv` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/robust.py` |
| `rolling.py` | §4.6 / §11 E2 | 全年扩展 + 滚动验证: 两遍扫描全年委托 (各训练窗的分位数基准 + 特征) → 全年重复 E1 (`e2a.csv`) → 过去 3 个月学、预判下 1 个月 (`e2b_*.csv`); `--tests` 只重跑检验, `--robust` 做加厚状态与新股票复核 (`e2c_*.csv`) | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rolling.py` |
| `dims.py` | §4.7 | 九个扩展维度的票-日特征 (三秒整撤单 / 撤前价格走向 / 撤后重挂 / 连发链 / 整数偏好 / 成交后价格走向 / 价格跳动响应 / 买卖同步 / 时段与集合竞价), 只读本地缓存, 每天约 7 秒 → `dims_<日>.parquet` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims.py --all` |
| `dims_eval.py` | §4.7 / §11 E3 | 九个维度的全年相关检验 + 预设方向核对 (`e3a*.csv`) 与滚动增量检验 (`e3b_*.csv`) | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims_eval.py` |
| `dims2.py` | §4.8 | 新增 16 个家族 63 个假设特征 (成交记录类型 / 孤立成交 / 成交与委托流不平衡 / 价格路径 / 流动性 / 存活与尺寸分布 / 委托价位 / 成交结局 / 大单后跟随 / 涨跌停价撤单 / 日内路径 / 对手结构 / 整数秒与亚秒节拍), 只读本地缓存, 每天约 5 秒 → `dims2_<日>.parquet` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims2.py --all` |
| `screen.py` | §4.8 / §11 E4 | 107 个特征的三步过滤: 单特征滚动样本外筛选 (`e4_single*.csv`) → 去冗余 (`e4_kept.csv`) → 合并验证对比 E3 最好模型 (`e4_merged.csv`) | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/screen.py` |
| `full.py` | §4.9 / §11 E5 | 全周期四项检验 (检验月分 留出段 / 选择段 / 过渡段): A 清单冻结后的留出验证 (`e5_merged.csv`) · B 单特征筛选在两段的对比 (`e5_single*.csv`) · C 方向在 2024 年以外是否同号 (`e5_directions.csv`) · D 只在选择段上做逐步前向选择、留出段评价 (`e5_forward*.csv`); 冻结的清单取自 `snapshot_2024/` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/full.py` |
| `extrap.py` | §4.10 / §11 E6 | 外推到非上榜日: 各检验月只用之前 3 个月的上榜票-日训练, 给全部票-日打分 (`e6_scores.parquet`) → A 沪深股通真值检验 (深股通逐日持股, `e6_connect_monthly.csv`) · B 同一只股票内部的区分力 (`e6_within_stock.csv`) · C 相邻日一致性与距离衰减 (`e6_adjacent.csv` / `e6_distance.csv`) · D 打分分布; `--tests` 只重跑检验 | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extrap.py` |
| `quant.py` | §4.11 / §11 E7 | 量化通道席位 (中金上海分公司 + 华鑫上海分公司) 的日级指纹: 滚动样本外 AUC · 同一只股票内部的区分力 · 与机构专用二选一 · 特征方向 (`e7q_*.csv`) | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/quant.py` |
| `intraday.py` | §4.11 / §4.12 | 分时段特征, 28 个 (定义与全天版相同, 委托按挂单时刻归时段), 只读本地缓存, 每天约 5–10 秒 → `win_<日>.parquet` (主键 日 × 股票 × 方向 × 时段编号)。`feat`: 7 个滚动一小时 (编号 0–6) + 全天 (9), 单日运行时与已有全天特征逐值核对; `fine`: 把 30 分钟 8 个 (100–107) 与 10 分钟 24 个 (200–223) 作为新行追加到同一文件 (已含的日子跳过), 单日运行时核对「加总等于全天」; `full <起> <止>`: 按日期范围把三层一次补齐 (只追加不覆盖) | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py feat --all` / `... fine --all` |
| `market.py` | §4.14 / §11 E10 | 窄口特征集 + 市场级参与者强度序列。`select`: 只在 2024 年上从 29 个时段特征里逐步前向选择 (买入榜只用买单特征, 卖出榜只用卖单特征) → `e10_select.json`; `score`: 全部检验月滚动打分 (最近 3 个月度模型平均), 产出留出段评价 / 每个票-日 × 时段的打分 / 市场级序列 / 校验点 / 月初台阶检查 / 方向表 (`e10_*`) | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py select` / `... score` |
| `market_report.py` + `market_report.html` | §4.14 / §11 E10 | 把 `market.py` 的产出打包成一张可交互页面 (日度 / 小时 / 半小时强度叠加指数 + 校验点 + 特征方向表) → `e10_report.html` | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market_report.py` |
| `intraday_test.py` | §4.11 / §11 E7 | 一小时层的检验 (2024 年): 甲 精简特征基准 · 乙 每个时段单独识别 · 丙 全天模型用到各小时后加总与全天打分的契合 · 丁 集中度与涨停时刻锚点 (`e7_*.csv`) | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday_test.py` |
| `intraday_fine.py` | §4.12 / §11 E8 | 更短两层 (30 分钟 / 10 分钟) 的检验: 一 可用率 · 二 单个时段单独识别与提升保留比例 · 三 加总契合 · 四 涨停触板的 10 分钟事件对齐 (`e8_*.csv`) | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday_fine.py` |
| `pilot_ic.py` | §4.13 / §11 E9 | 因子化前的零成本预检: 用 E6 已有打分, 看方向 / 强度信号对 T+1 收盘买入后 1 / 5 / 10 / 20 日收益的逐日截面秩相关 (去当日状态残差为主判据), 附事后核对 (风格代理 / 分 5 组 / 分半年 / 相对已披露席位的增量 / 合成信号) (`e9_*.csv`) | `PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/pilot_ic.py` |
| `fetch.py` | §4.15 / §11 E11 | 按清单里的 (日期, 市场) 从 NAS 只读取样本股票的成交配对与撤单对到本地缓存 (深市 `trade_pair_<日>.parquet`, 沪市 `trade_pair_sh_<日>.parquet`); 可分片 `fetch.py k/n`; 已有的跳过; 不在 NAS 落文件 |
| `intraday.py work k/n` / `open_orders()` | §4.15 | 跟在 `fetch.py` 后面算时段特征; **沪市先做原单还原** (`sh_restore`: 即时全部成交的订单从成交记录归并, 进簿订单原单量 = 进簿量 + 进簿前成交量) 并逐日写出验收量 → `winsh_<日>.parquet`。`open_orders()` 返回建好「每笔委托一行」临时表的连接, 时段特征与订单格子共用 |
| `market_checks.py` | §4.15 / §11 E11 | `lookback`: 回看 3 / 6 / 12 个月 / 全部历史 的对比 (准确度 / 权重稳定性 / 月初台阶) → `e11_lookback_*.csv`; `kcurve`: 前向选择走到 15 个, 在留出段逐个前缀评价 → `e11_kcurve.csv` |
| `market.py <命令> <SZ\|SH> e11` | §4.15 / §11 E11 | 同一脚本加了市场与标签两个参数: `e11` = 分市场建模、回看 6 个月、特征清单读 `e11_select.json` (11 个)、样本自 2021-08; 产出前缀 `e11_<市场>_`。不带参数仍是 E10 原口径 (深市 / 3 个月 / 7 个) |
| `market_report.py e11` | §4.15 / §11 E11 | 多文件页面: `e11_report/{index.html, data_SZ.json, data_SH.json, data_ALL.json}` (两市合并 / 深市 / 沪市 可切换, 数据按需加载); 发布时三个数据文件随页面一起传 |
| `cells.py` | §4.16 (E12) | 订单格子: 每笔委托落入 金额 5 档 × 结局 13 类 = 65 格, 按 10 分钟块汇总笔数与金额 → `cell_<市场>_<日>.parquet` (键: 股票 × 方向 × 10 分钟块 × 格子)。只读本地缓存, 每个 (日期, 市场) 约 1.5 秒; `day <日> <市场>` 带核对 (与时段特征表的笔数 / 金额逐票一致), `work k/n` 分片补齐 |
| `compare.py` | §4.16 (E12) | 三类模型的同口径对照 (逐月滚动, 回看 6 个月, 单模型): 现行线性 (11 / 29 个特征) · 树与小型神经网络 (同输入) · 订单格子可加模型 (金额 / 笔数 / 并用 × 两档正则)。`run <市场> [进程数]` 落 `e12_<市场>_{auc,jump,contrast,add}.csv` (日度与短时段识别 / 月初台阶 / 买卖对照 / 可加性); `report` 按预先写下的规则出判定 |
| `pilot_confirm.py` | §4.17 / §11 E13 | E9「强度有预测力」在新样本上的确认: 信号与收益口径照搬 `pilot_ic.py`, 打分换成 E11 两市的全天打分, 分 深市 E9 窗口内 / 窗口外 / 沪市 三块, 未上榜对照与上榜票-日各算一遍 → `e13_{ic.csv, groups.csv, ic_daily.parquet}` |
| `cagg.py` | §4.18 (E14) | **第一层: 细颗粒度计数表** (全市场, 半小时块)。逐日从 NAS 把成交配对与撤单表流到本地临时文件 → 建「每笔委托一行」(沪市先做原单还原) → 汇总成十张低维计数表 (撤单存活时间 / 委托金额 / 结局 / 委托价位 ×2 / 等待成交 / 成交笔数 / 对手结构 ×2 / 委托类型与时段) → 删临时文件。产出 `.data/tmp/lhbfp_grid/<表>/<表>_<市场>_<日>.parquet`, 只追加日期。带磁盘余量守卫与连续失败熔断 | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cagg.py work 0/2` (长跑分片) / `... day <日> [成交配对文件 撤单文件]` (单日) |
| `dagg.py` | §4.18 (E14) | **第二层: 特征**。只读第一层, 聚合出 29 个时段特征 (滚动一小时 / 全天 / 半小时), 与旧时段特征表同形; `check <日>` 与旧逐笔特征文件对账, `build` 逐 (日, 市场) 落 `.data/tmp/lhbfp_grid/feat/` | `.venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dagg.py check 20240618` / `... build` |

注意:

- L2 事实源在 NAS `al2_store/derived` (AlchemistLevel2 产出), 本项目只读、不加工、不补建。
- **长跑运维 (2026-11-16)**: 启动 / 续跑 `logs/runs/lhb_l2_trial/cagg_chain.sh` (四个低优先级进程, 已有日期自动跳过); 单进程内存上限 3 GB (四个进程合计不得接近整机 24 GB); 停进程用 `kill -TERM` (会自行删掉在途文件); 逐环节计时与改动后的逐值比对用 `logs/runs/lhb_l2_trial/prof_day.py <日期>`。
- **存储架构 (用户 2026-11-15 裁定)**: NAS 不搬到本地, 本地计算也不重复读 NAS。逐笔只在 `cagg.py` 里读一次、算完即丢; 之后的特征 / 阈值 / 时段研究一律只读第一层 (`.data/tmp/lhbfp_grid/`)。`fetch.py` / `extract.py` + `nas_cache/` 那条「把样本股票的逐笔筛到本地」的旧路在第二层验收后退役。
- E10 的长跑链 (样本清单延到 2026-03 → NAS 取数 → 时段特征) 在 `logs/runs/lhb_l2_trial/e10_chain.sh`。
- 全周期长跑链 (提取两遍 → 两批特征并行 → 基准扫描) 的驱动脚本在 `logs/runs/lhb_l2_trial/full_chain.sh`; 2024 年版的汇总文件备份在 `logs/runs/lhb_l2_trial/snapshot_2024/`。
- `rolling.py` 的基准抽样是逐日独立、逐训练窗独立的随机数 (规约 §4.9), 追加日期不改变已有日期的结果。
- NAS 的文件共享通道在 L2 全历史补建期间极慢 (实测不足 1 MB/s), `extract.py` 走 SSH (约 20 MB/s): 在 NAS 侧用工作区现成的
  pyarrow 做只读筛选, 不在 NAS 落任何文件。
- 试算直接读事件级表是规约 §5 写明的阶段性做法; 特征定型后要落成日频面板 + matrix, 因子只从 matrix 取数。
