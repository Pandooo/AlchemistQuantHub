# Plugin: auto-quant-core

## 用途

quant_core 自迭代插件 — quant_core 是横向标准化收束模块, 改动会影响所有上层 (factor / strategy / data / agent skill). 本插件提供 quant_core 自身的三步飞轮闭环.

## 结构

```
auto-quant-core/
├── README.md                本文档
├── commands/quant_core.md   /quant_core 主入口指令 + 路由表
├── skills/                  软链 → agent/skills/core/{improve,align,archive}/
└── marketplace.json         Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (3 个)

- `improve` — 改 quant_core 子模块代码 (排除 ops markdown, 那走 `/auto-factor:ops`) — forward
- `align` — 改动后回归验证 (全单测 + standard 契约 + cache 复算 + Public Interfaces 不变性) — align
- `archive` — bump version + 沉淀经验 + emit 结果对象 (M3+) — backward

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | skill | 入口 |
|---|---|---|
| forward | improve | `/auto-quant-core:improve <submodule> [--bump major\|minor\|patch]` |
| align | align | `/auto-quant-core:align --scope all` |
| backward | archive | `/auto-quant-core:archive --bump <X> --topic <slug>` |

## 与其他 plugin 的关系

- **`/auto-factor:ops`** 改 `quant_core/factor/ops/operators/*.md` 公式 (P8 — 算子是公式不是代码), 与本插件**不重叠**
- **`/auto-factor:backtest` 业务嗅探 SUSPECT / `/auto-strategy:debug`** 反馈 quant_core bug → 路由本插件 improve
- **`/auto-data:dq`** 暴露 align 算法缺陷 → 路由本插件 improve
- **`/auto-scaffold:audit --check standard`** 暴露 standard 包不兼容 → 路由本插件 align
- **任何 quant_core 改动 archive 后**, 上游 standard 包 (factor/standard, strategy/standard) 在下次标准化时同步 core_version

## 与 quant_core 的依赖

本插件操作的对象就是 quant_core 自身:

```
auto-quant-core 路由
   ↓
agent/skills/core/{improve,align,archive}/scripts/*.py
   ↓
读/写 quant_core/<sub>/*.py
读 quant_core/version/{current,compatibility}.yaml + 9 个子模块单测
读 factor/standard + strategy/standard 契约测试
读 .data/cache/<key>/ 复算
   ↓
写 quant_core/version/current.yaml (archive)
写 .data/experience/core/ (archive)
写 .platform/scaffold_reports/core_align__*.json (align)
写 .data/cache/<user>_<module>_<name>/ (archive, M3+ gateway 接入后真正落)
```

## 状态

- ✅ M2: 3 skill 完整 (improve/align/archive), 4 项 align 检查 (cache 复算骨架待 M2.5+ 接入实算), bump version 规则完整
- ⬜ M2.5+: cache 复算实接 quant_core.factor.execute_factor + numpy.allclose
- ⬜ M3+: emit-record 接 gateway 异步队列