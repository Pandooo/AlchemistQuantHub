# 因子研究模块 (`factor/`)

> 个人自用、云上 Lakebase 优先架构（已去掉 `<user>` / `<author>` 层）。
> 本目录对应路标见 [factor/AGENTS.md](AGENTS.md)；研究流程总控入口 `/auto-factor`（终点为 `experience` 经验沉淀，不含标准化或自动提交；需交付公共流水线维护时，由用户显式调度 `/auto-aliyun:aliyun-submit`）。

---

## 一、目录结构与本地/云上分工

```text
factor/                                 # 本地代码与 SPEC 事实源（已去 <user> 层）
├── AGENTS.md                           # 拐角路标（由 signposts.yaml 生成）
├── README.md                           # 本文档（给人 + agent 共读）
└── <name>/                             # 每个因子研究独占一目录
    ├── manifest.json                   # 机读元信息（pipeline_method / gates 等，入 git）
    ├── SPEC.md                         # 规约（公式 / 数据层级合约 / 锚点 / 参数，入 git）
    ├── EVOLUTION.jsonl                 # 试验台账（只经 python -m quant_core.evolution 写入，入 git）
    ├── ALIGN_REPORT.md                 # 全局 SPEC 对齐审计（可选）
    ├── exploration/
    │   ├── factor.py                   # 因子实现（BaseFactor 子类 或 @factor_def 装饰函数）
    │   └── train_*.py                  # 深度模型训练脚本（须过 auto-compute:dl-train 门禁）
    └── rounds/
        └── r{N}/                       # 本地仅回拉轻量报告、指标 JSON 与图表；全量计算结果事实源在云上
```

- **云上映射**：`/lakebase/panyue/workspace/aqh/factor/<name>/`（全量 `rounds/r{N}/` 结果事实源落云上；作业日志/临时文件/临时测试落 `/lakebase/panyue/workspace/aqh/{logs,tmp,tests}/`）。
- **交付区（主线外）**：定版需提交公共流水线维护时，由用户显式调用 `/auto-aliyun:aliyun-submit` 打包至 `/lakebase/panyue/submit/factors/<name>/v<N>/`（要求 P5 standalone 代码，个人算子自动内联）。

---

## 二、Git 收录范围

研究目录仅**文档型与代码型文件入 git**，重型运行产物全部由 `.gitignore` 排除：

| 入库 | 排除 |
|---|---|
| `.py` `.md` `.sh` `.yaml` `.yml` `manifest.json` `EVOLUTION.jsonl` | `.parquet` `.pt` `.npz` `.npy` `.png` `.csv` `.log` `.html` 及除 `manifest.json` 外的 `.json` |

---

## 三、研究主线与三步飞轮（P7）

| 阶段 | 对应环节 | 负责 Skill |
|---|---|---|
| forward | 读报告 + 经验/知识库检索 → `SPEC.md` → 云上数据盘点/构建 → 代码构建 → 上云冒烟与正式回测 | `/auto-factor`（`spec` / `construct` / `backtest`）+ `auto-aliyun`（`aliyun-data-ops` / `aliyun-data-build` / `aliyun-cloud-run` / `aliyun-gpu-queue`） |
| align | SPEC 对齐审计 + 锚点结果差距归因 + 关口预检 | `auto-factor:align` + `agent/harness/research_preflight.py` |
| backward（终点） | 成功/失败/理论经验沉淀 + `EVOLUTION.jsonl` 与 StateIndex 刷新 | `auto-factor:experience` + `knowledge` |

---

## 四、`factor.py` 双形态（class / function 等价）

`factor.py` 支持两种等价声明形态，走同一执行路径（`FactorRunner` / `execute_factor` 全链路一致）：

| 维度 | class 形态 | function 形态（`@factor_def`） |
|---|---|---|
| 写法 | `class Factor(BaseFactor)`: 类属性 + `calc(self, data)` | `@factor_def(factor_code=..., dependencies=(...), ...)` 装饰纯函数 |
| 参数 | `data` = `dict[field → 窗口 DataFrame]` | 位置参数按 `dependencies` 顺序解包（或单一 `data` 参数） |
| 返回 | 当日截面 `pd.Series` | 同左 |
| 适用 | 需要 `handle_artifacts` / 多方法 / 中间基类 | 单表达式 / 无状态因子快速迭代 |

**静态可解析子集约束**（供 StateIndex AST 扫描与提交拆包检查）：`factor_code / factor_name / author / version / category / market / frequency / description / origin` 须为字符串字面量或模块级常量；`dependencies` 须为内联或模块级 tuple/list 常量。装饰后名字绑定生成类，不可被其他函数直调；因子间依赖走 `Dependency("<FACTOR_CODE>")`，逻辑复用抽 `_` helper 或 `ops/panyue/`。

---

## 五、算子分层（P8）与声明式 Mask 过滤器

- **公共级算子**：`quant_core/factor/ops/` 提供公式 markdown 参考，不做黑盒封装。
- **个人级算子**：`ops/panyue/` 放无副作用纯函数（禁 I/O、禁 import `quant_core` 与研究目录），`factor.py` 内通过 `from ops.panyue import fn` 引用；经 `aliyun-submit` 打包交付时通过 `quant_core.factor.ops_inline` 自动内联。
- **Mask 过滤器**：作用于 `calc` 输入端（`execute_factor` 在 `_build_window_data` 后、进入 `calc` 前将命中位置置 `NaN`，不改 columns/index 结构），与 `PostProcess`（作用于输出截面）职责正交。
  - 支持 `rule`：`"eq"` / `"ne"` / `"gt"` / `"lt"` / `"ge"` / `"le"` / `"isin"` / `"notna"` / `"isna"` / `Callable[[DataFrame], DataFrame]`。
  - mask 字段同样走 `MatrixAdapter` 加载（PIT 对齐），不可与 `Dependency.field` 重名，自动随 `Dependency.window` 切片对齐；mask 中 `NaN` 保守视为不屏蔽。

---

## 六、状态管理与红线纪律

1. **状态聚合**：`factor/<name>/manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` 由 `agent/plugins/auto-factor/scripts/rebuild_catalog.py` 与 `python -m quant_core.state_index rebuild --type factor_research` 同步至 StateIndex；试验历史统一经 `python -m quant_core.evolution` 写入 `EVOLUTION.jsonl`。
2. **`BaseFactor` 结构冻结**：未经用户明确指令，严禁修改 `BaseFactor` 契约或绕过逐 bar `calc()` 直接输出整段 `date × symbol` 面板（防止前视偏差）。
3. **数据红线（P3 + SPEC 纪律）**：
   - 严禁在研究代码中直读原始数据（`.data/raw`、PolarDB、`/lakebase/public/data/`）或绕过 `Dependency`；
   - 通用行情/股票池/特征一律落 `/lakebase/panyue/private/{matrix,pools,features}/`，严禁存进单项目 `cache/` 或命名带项目名/轮次号；
   - 遇数据缺失/截断/越界严禁擅自降窗口或改超参，必须先 `AskUserQuestion`。
4. **深度模型训练红线（P14）**：所有 `train_*.py` 须遵循 `/auto-compute:dl-train` 标准构建技巧并过本地两道硬门禁（`check_trainer.py` + `gpu_budget.py`），上云走 `aqh-gpu` 整卡队列。
5. **测试目录纪律**：禁止在 `factor/<name>/` 下建 `tests/`，临时测试统一落根目录 `tests/`（云上落 `/lakebase/panyue/workspace/aqh/tests/`）。
