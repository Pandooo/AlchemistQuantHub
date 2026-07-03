# ops/ — 个人级算子命名空间 (author 直隔离)

> 定位: **研究员自编自管的个人算子函数库**。正确性 / 合理性 / 计算效率全部由研究员个人负责,
> 平台不评审、不做统一管理、不保证跨人兼容。
> 公共级公式仍走 `quant_core/factor/ops/operators/*.md` (P8: 算子=公式文档, 不封装代码)。

## 目录结构

```
ops/
├── README.md          # 本文件 (入 git)
├── __init__.py        # 命名空间包声明 (入 git)
└── <user>/            # 个人命名空间 (gitignored — 不入主仓库)
    ├── __init__.py    # 研究员自建, 建议 re-export 常用函数
    └── *.py           # 算子模块, 自由组织
```

- **一人一命名空间**: 只在 `ops/<你的user>/` 下写; 禁止写他人命名空间
- **顶层只有 README + `__init__.py`**: 不在 ops/ 根放任何算子代码
- 骨架由 `aqh init` / `python -m AQH init` 自动创建 (`ops/<user>/__init__.py`)

## 引用方式 (唯一合法形态)

```python
from ops.<user> import my_apb          # ✅ 显式名 from-import
from ops.<user>.ta import my_rsi       # ✅ 子模块显式名
```

禁止 (standard 内联工具不支持, 入库会被拒):

```python
import ops.panyue                      # ❌ 属性链式引用
from ops.panyue import *               # ❌ 通配
from ops.panyue import my_apb as apb   # ❌ as 重命名
```

## 编写约束 (standard 内联 + P1 前视防御的兼容底线)

1. **只写纯函数** — pandas/numpy 入 → 出; 禁止任何 I/O (读盘 / 网络 / 数据库 / print 副作用)
2. **禁止 import**: `quant_core` / `factor` / `strategy` / `web` / `agent` / `common` / `data`
   research 目录 — 算子必须可独立内联, 否则 standard 内联产物会牵连内核或 workspace 代码
3. **允许三方库**: numpy / pandas / scipy 等 (内联时 import 语句自动合并去重)
4. **前视纪律与 validate_factor 同律**: 禁 `.shift(负数)` / `bfill` — 内联进 factor.py 后
   会被 standard 门禁扫到
5. **禁止 module-level 副作用语句与全局可变状态** — 顶层只放函数定义与字面量常量

## 三个平台边界 (平台唯一介入点)

| 边界 | 行为 |
|---|---|
| **standard 入库** | `quant_core.factor.ops_inline` 把被引函数/常量自动内联进 factor.py (P5 standalone); 类 / 被装饰函数 / re-export / 名字冲突等复杂形态**直接报错**要求手工处理 (宁拒绝不错内联) |
| **handoff 交付** | `/handoff-pack` 扫描 research 代码的 ops import, 被引模块随包携带; 接收方解包落到同名命名空间, 冲突落 `.incoming` 不覆盖 |
| **dist 分发** | 只分发本 README + `__init__.py` 骨架; 个人算子代码绝不进 dist |

## 上下游

- 上游: [[../factor/README.md|factor research]] — factor.py 是 ops 的唯一消费场景
- 相关: `quant_core/factor/ops/catalog.yaml` — 公共公式文档 (P8, 与本目录互补)
