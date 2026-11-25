# macro_style_framework —— 宏观 → 风格 → 因子 → 产品 (总课题)

> 导航文件 (2026-11-24 整理)。规约是 [SPEC.md](SPEC.md), 先读它的 **4.0 阅读指引** (现行口径、被取代的条目、同物异名、未决事项)。
> 风格本身的定义在子项目 [style_index_monitor](../style_index_monitor/SPEC.md)。

## 现在做到哪了

| 阶段 | 轮次 | 结论在哪 |
|---|---|---|
| 验证: 宏观假设、四风格、因子标签 | r1–r3 | `rounds/VALIDATION_REPORT.md` |
| 验证追加: 高波低流的宏观基础、出口、国家风格、标签重做、宏观映射 | r4–r9 | `rounds/R4…R9_*_REPORT.md` |
| 风格轮动、滚动标签、多因子增强、分域增强、按验收标准重做 | r10–r16 | `rounds/R10…R13`、`R16` (r14–r16 合在 R16) |
| 统一到 2026-07-31; 风格增强三档、残差增强、基金复现 | r17–r19 | `rounds/R17`、`R18`、`R19` |
| 产业风格 (判负, 不加入五风格) | r20 | `rounds/R20` |
| 头部基金的选股与择时; 18 个投资域的域内增强 | r21–r25 | `rounds/R21`、`R22`、`R23`、`R24` (r25 合在 R24) |
| **现行模型**; 对 AI 类因子的依赖; 基金复现看板 | r26–r27 | `rounds/R26` (r27 合在其中) |
| 风格之间的风险配权 (与等权无差别; 不入看板) | r28 | `rounds/R28` |
| 宏观预期驱动的风格轮动 (不成立: 预期量同样落后于风格); 研报综述 | r29 | `rounds/R29` |
| 按指数风格暴露的指数增强 (中证 1000 通过验收; 大盘指数用个股约束优化最好) | r30 | `rounds/R30` |
| 大盘域指数增强: 研报五个手法逐步加 (按登记都未采纳; 成分内月频框架到顶, AI 类打分是主要来源) | r31 | `rounds/R31` |

**现行模型** (SPEC.4.51): 18 个投资域各建一套; 风格增强的因子全 A 选, 残差增强的因子域内选; 偏科域只做滚动偏向 ≥ 0.2 的风格 (五风格时 0.3); 每个组合等权持有 30 / 50 / 100 只。数字以 SPEC.4.52 为准, 六风格重跑后的变化见 SPEC.4.67。

**风格** (2026-11-25 用户裁定, SPEC.4.66 / 风格子项目 SPEC.4.46): 现为六个 —— 低波红利、小微 (原名高波低流, 只改名)、价值、成长、国家、大市值 (流通市值最大的 10%)。大市值的得分与指数已建 (`style_score_big.parquet`、风格指数日收益的 `big` 列); 第九轮与 r17 以后的下游产物已于 2026-11-25 全部按六风格重跑 (两个看板同步), 对照见 `rounds/R35_SIX_STYLE_RERUN_REPORT.md` (SPEC.4.67): 解释层更好, 但现行模型对头部基金年化少 1.4–1.7 个点, 用户 2026-11-25 裁定保留六风格 (模型侧也用六个)。重跑链 `logs/runs/rerun_six_style_20261125.sh`。

两个看板: [宏观与五风格](https://claude.ai/artifact/Ew3Ns5Wg6b5M1QVJWT8gnf) (`rounds/dashboard/`)、[风格增强与基金复现](https://claude.ai/artifact/5heFuHFWEHsmS6myzddkeA) (`rounds/fund_dashboard/`)。

定版结论的固定跟踪页 (frame) 计划: 四个跟踪页 (五风格与宏观现状、风格轮动、域内增强现行模型与头部基金、指数增强), 处理过程抽成独立代码封板, 见 [frame/README.md](../../../../frame/README.md) §12 (2026-11-25 设计稿, 未实施)。

## 目录

```
SPEC.md              规约 (按时间追加; 先读 4.0)
manifest.json        项目清单 (状态库扫描用)
LANDING_PLAN.md      验证阶段后写的落地方案 (只拆出了风格子项目; 轮动与产品搭配两个策略子项目未拆)
exploration/         全部脚本 (平铺, 互相按文件名 import, 不要挪动)
rounds/              冻结样本 (至 2026-06) 的结果 r1–r16、各轮报告 R*_REPORT.md、两个看板的页面与数据
live/rounds/         延伸样本 (统一到 2026-07-31) 的结果 r9–r28、缓存
```

`rounds/` 与 `live/rounds/` 的区别: 环境变量 `STYLE_LIVE=1` 时脚本读写 `live/rounds/` (SPEC.4.30、4.31)。r17 起的研究只在延伸样本上做, 结果只在 `live/rounds/`。

入库的只有 `.py`、`.md`、`manifest.json`; 结果文件、缓存、看板的页面与数据被忽略规则挡在 git 之外, 只在本地。`literature/` 里的研报摘录也不入库。

## 脚本

运行方式统一为 (在仓库根目录):

```bash
STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/<脚本>.py
```

**公共库** (被各轮 import, 改动会影响后面所有轮次)

| 文件 | 内容 |
|---|---|
| `panel.py` | 共用面板: 信号日历、股票域、持有期收益 |
| `port_lib.py` | 个股层面的月频组合回测 (`Ctx.run`: 毛收益、换手、单边千分之 1.5) |
| `enh_lib.py` | 读因子月末排序缓存; 因子在任意股票池内的月度秩相关; 合成打分 |
| `r17_lib.py`、`r17_sel.py` | 统一到 7 月底的截断、相对指标; 选因子的各种方案 (现行: `a7_pure`) |
| `fund_lib.py` | 基金池、周收益、收益法的风格配比、超额拆分 |
| `domain_lib.py` | 投资域的拆解与成分; 域内模型 (`build_domain` → `build_domain_styles` → **`build_domain_v2` 是现行**); AI 类因子的识别 (`ai_mask`) |
| `alloc_lib.py` | 按风险配权的数值求解 (r28) |

**各轮脚本**: `r<轮次>_*.py`, 一轮一个或几个 (带字母后缀的是同一轮的分步)。`r12a_factor_monthend_cache.py`、`live_factor_cache.py` 生成因子月末缓存; `live_update.py` 是延伸更新; `build_dashboard_data.py`、`build_fund_dashboard_data.py`、`build_validation_report.py` 汇出看板与报告的数据。

**依赖顺序** (重跑现行模型): `r17a` (滚动标签) → `r17b/c` (全市场三档) → `r18`、`r18b` → `r22` (建域) → `r24` → `r26` (定门槛) → `r27` (基金复现) → `build_fund_dashboard_data.py` → 发布看板 (步骤见记忆 `fund-replication-dashboard`)。`r28` 依赖 `r26` 的门槛。

## 缓存

| 位置 | 内容 | 能否删 |
|---|---|---|
| `.data/cache/panyue_macro_factor_monthend_live/` | 因子月末排序 (约 1.4 GB) | 重建要重读全部因子打分, 慢; 不要删 |
| `live/rounds/r22/cache/` | 域成分、`build_domain`、`build_domain_styles` 的结果 | 可重建 (几分钟) |
| `live/rounds/r26/cache/v4_*.pkl` | 现行域内模型 (含各组合的逐月持仓) | 可重建 (约 2 分钟) |

改了 `domain_lib.py` 里某个 `build_*` 的算法, 要给它的缓存文件名换版本号 (现在是 `v4_`), 否则会读到旧结果。
