# SPEC.md 头部模板 (复制到策略 SPEC.md 第 1 块)

> **使用**: 创建 `strategy/research/{user}/{category}/{strategy_name_snake}/SPEC.md` 时, 把以下块复制到文件开头, 替换 `{...}` 占位符. 8 字段与 `quant_core.strategy.StrategyBase` 子类 class 字段强制一一对应, construct skill `scaffold.py` 直接从 header 提取生成 strategy.py.

```markdown
# SPEC — {strategy_name_snake}

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `BF_STOCK_SELECTION`       ← UPPER_SNAKE, 全局唯一索引, cache / standard 入库 key
> - **strategy_name**: `巴菲特选股策略`            ← 中文名, web 前端展示
> - **author**: `panyue`                           ← 策略作者 (与 strategy/research/{user}/ 目录一致)
> - **version**: `0.1.0`                            ← SemVer, SPEC 每次 fork 同步 bump
> - **category**: `timing`/`selection`/`rotation`/`multifactor`/`cta`/`hybrid`  ← 影响 standard 入库 strategy/standard/{category}/
> - **market**: `CN_STOCK`/`CN_FUT`/`CN_OPT`/`CN_BOND`/`MULTI`   ← 资产类型
> - **frequency**: `D`/`W`/`M`                      ← 调仓频率 (D=日频, W=周频, M=月频)
> - **description**: `一句话策略逻辑`               ← ≤ 80 字, web 前端摘要
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `research_replication` / `self_research`   ← research_replication=研报复现; self_research=自研
> - **来源报告**: `{报告简称}（{机构}）`              ← 研报复现必须; 自研留空
> - **文献ID**: `{doc_id}`                            ← 研报复现必须; 从 prompt 透传
> - **策略族**: `{family_id}`                         ← 可选; 同机构系列策略标注
```

## 命名规则

- `strategy_name_snake` (目录名 + SPEC 文件名) 用 snake_case 全小写
- `strategy_code` (StrategyBase 字段) 用 UPPER_SNAKE_CASE — 二者派生关系: `strategy_code = strategy_name_snake.upper()`
- 例: 目录 `strategy/research/panyue/selection/bf_stock_selection/` ↔ `strategy_code = "BF_STOCK_SELECTION"`

## prepare() hook 说明

- strategy.py 采用单文件 + `prepare()` hook 模式 (无 run.py)
- `prepare(context)` 在 rqalpha 启动前调用, 接收 `context = {"spec_params": {...}, "matrix_root": "...", "data_loader": ...}`
- 数据预加载 (universe / 因子值 / matrix 预读) 在 prepare() 完成, 存储到 `self._xxx` 属性供 handle_bar 消费
