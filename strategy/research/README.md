# strategy/research — 第 1 层 策略研究

## 用途

非标策略探索 (主动量化 / 资产轮动 / 指数增强 / 仓位择时). 每个策略一个 `<user>/<cat>/<name>/`.

## 内部结构 (与 factor/research 对齐)

```
<user>/<cat>/<name>/
├── manifest.json
├── SPEC.md
├── ALIGN_REPORT.md
├── rounds/r{N}/{BACKTEST,ALIGN}_REPORT.md + results + snapshots
└── exploration/
    ├── strategy.py
    ├── notebook.ipynb
    └── notes.md
```

## 关注

风险收益 + 换手率 + 资产比例 + 标签化 (与 standard 对齐, 便于晋升).

## 流水线方法

每个研究目录必须有 `manifest.json`, 其中 `pipeline_method` 记录驱动该研究的 private plugin 与方法。当前默认:

```json
{
  "plugin": "auto-strategy-replicate",
  "method": "research_replication",
  "workflow_kind": "replication",
  "entry_command": "/auto-strategy-replicate:strategy"
}
```

research 项目状态由 StateIndex 聚合 (`scanner.scan_research()`), 从 `manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` 扫描写入。

## 三步飞轮

- forward: strategy / construct / backtest (debug 逻辑并入 backtest 业务嗅探与 align 归因)
- align: align (7 层审计)
- backward: experience

## 状态

M0 骨架; M2 演练 5 个 (carry_cta / 红利低波 / sector_rotation / ...)
