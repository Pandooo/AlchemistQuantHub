---
name: pool
description: 股票池 / 研究域（Pools）标准化构建规则定义（短小命名 3 条硬底线与 Wind {code}、_manifest.json 承载完整维度、时间最大化、Wind 代码风格、原子落盘、PIT 成分回放与动态交集最佳实践）。本 skill 负责「怎么构建池」的业务与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:pool、股票池构建、建 pool、全 A 池、成分股池。插件：auto-data
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-data:pool — 股票池 / 域（Pools）标准化构建规则

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-data`）**负责：股票池/域的**统一命名规约、时间最大化原则、Wind 代码与 PIT 契约、目录内 `_manifest.json` 原子落盘与动态交集最佳实践**。
> - **云上落盘位置与写盘执行** → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（落 `/lakebase/panyue/private/pools/`）。
> - 相关标准化规则：[[agent/skills/data/matrix/SKILL.md|matrix]] · [[agent/skills/data/feature/SKILL.md|feature]] · [[agent/skills/data/dq/SKILL.md|dq]]。

---

## 一、命名原则与范围定位

### 1.1 短小命名（3 条硬底线）与 `_manifest.json` 分工

`pool` 本身就是高度概括的标的范围表，表名应**越短越顺手**（建议 ≤ 64 字符），不再硬拼冗长前缀；完整维度（`sources[]`、`region`、`asset_class`、`constraints[]`）全部由目录内同位 **`_manifest.json`** 承载，供 `CATALOG.json` 精确检索。

代码层强制校验 3 条硬底线：
1. **严禁包含项目名或轮次号**（如 `factorgcl` / `r5` / `r6`）；
2. **涉及指数范围一律用 Wind `{code}`**（如 `000300` / `000905` / `000852`，严禁 `hs300` / `zz500` 等非标别名）；
3. **字符集安全**：无空格与路径分隔符。

### 1.2 Pool 专属命名示例与范围原则

1. **主观清晰优先，精简短标**：在守住 3 条硬底线前提下，具体命名以作者清晰表达业务意图为准；若固化了组合过滤条件，命名中只需加 1~2 个可读短标（如 `_clean`、`_ipo365`），精确规则逐条写入 `_manifest.json#contract.constraints`：
   - **全 A 通用池**：`ALL`（如 `pools/ALL/` 或 `pools/ALL.parquet`）；
   - **基础指数成分池（推荐精简形式）**：`gild_000300`、`gild_000905`、`gild_000852`（或单源唯一时直接 `000300`、`000905`；如需跨市场/全路径展开也兼容七段参考模板 `gild_cn_eq_index_universe_000300`）；
   - **带收窄范围约束的参考命名（确需固化高频复用域时）**：`ALL_clean`、`gild_000300_clean`、`ALL_ipo365`。
2. **时间最大化原则**：`pool` 虽然在**资产维度**负责收窄范围，但在**时间维度**必须遵循**最大化覆盖原则**——尽可能覆盖引用源的全历史交易日，保证不同回测区间的研究都能直接复用同一份股票池。
3. **组合过滤最佳实践（基础 Pool + 原子 Matrix 代码层求交集）**：
   - `features` 统一按全市场全历史构建，不区分 pool；`pool` 优先维护基础且稳定的研究域（如全 A 或主流 Wind 指数成分）。
   - **典型示例**：若模型回测需要在沪深 300 域内同时满足「剔除 ST、剔除停牌、上市天数 > 500 天」，最佳实践是从 `pools/` 读取 `gild_000300`（或 `gild_cn_eq_index_universe_000300`），从 `matrix/` 分别读取 ST、停牌、上市天数等原子状态矩阵，**经 `quant_core.matrix.load_universe_mask()` 在代码中动态求交集**（自动统一 Wind 代码风格并在有效票数骤降/空交集时告警），而不是为每种临时过滤组合新建专用 `matrix` 或大量一次性派生池。

---

## 二、数据结构、Wind 代码与 PIT 契约

- **标准宽表形态**：`index = trading_date`（`datetime64[ns]` 交易日，单调递增），`columns = symbol`（**统一 Wind 风格**：`000001.SZ` / `600519.SH` / `430047.BJ`，含北交所 `920xxx.BJ`），`values = bool`（`True` 一律表示在池内；或成分权重 `float32/float64` + 布尔在池定义）。
- **严格 PIT（杜绝前视偏差）**：
  - 指数成分必须按成分生效日/变动表回放，严禁拿最新一期成分反推历史；
  - ST/*ST、停牌、退市、次新（如上市满 N 个交易日/自然日）、板块过滤均须使用 T 日已知状态（`ann_date <= T`）。

---

## 三、统一 `_manifest.json` 原子落盘与版本演进

- **唯一同位机器事实源**：统一通过 `quant_core.matrix.save_pool(...)` 落盘，自动校验命名与合约、归一化列名为 Wind 风格、计算实际起止日期/有效票数/缺失率，并原子写入目录内 **`_manifest.json`**（同时自动渲染人读 `README.md`，且在 Parquet Footer 写入 `b"aqh_manifest"`；不将状态事实源写入 PolarDB）。
- **版本演进纪律**：
  - 纯时间追加（历史成分不变）允许 append-only 追加并用 `append_watermark()` 原子推进水位；
  - 任何过滤口径修正必须升版本号建新路径（`allow_overwrite=False` 防 PolarFS `stale dentry`），旧版本标 `status="deprecated"` + `replaced_by` 留冷静期再清理。
- **最小共享元数据与扫盘索引**：`_manifest.json` 强制包含 `owner`、`status`（`experimental`/`stable`/`deprecated`）、`build_script`、`git_commit`、`upstream` 与 `known_limitations`；更新后执行 `rebuild_asset_catalog()` 刷新轻量 `CATALOG.json`/`CATALOG.md`。

---

## 四、质量检查清单（落盘前必过）

1. 交易日历连续性：与基准交易日历逐日核对，无缺失交易日、无非交易日脏行。
2. Wind 代码唯一性：归一化 Wind 后缀后无重复列、无非标后缀混入。
3. 截面覆盖度趋势：每日有效成分数变化平滑合理（如 `000300` ≈ 300、`000905` ≈ 500、全 A 随年份单调上升无断崖）。
4. 可复现脚本留痕：保留确定性构建脚本与 `_manifest.json`，后续按需经 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 与成品一起打包发布。
