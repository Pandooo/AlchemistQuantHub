# factor/research — 第 1 层 因子研究

## 用途

agent 驱动的因子探索. 每个因子一个 `<user>/<name>/` 目录, 内部结构对齐 AAQ.research:

```
<user>/<name>/
├── manifest.json                  研究项目机读元信息 (pipeline_method 等)
├── SPEC.md                       规约
├── ALIGN_REPORT.md               全局 SPEC 对齐
├── rounds/r{N}/                  多轮迭代
│   ├── BACKTEST_REPORT.md       含业务嗅探节 (单调性 / 极端 IC/Sharpe SUSPECT)
│   ├── ALIGN_REPORT.md
│   ├── results/
│   └── snapshots/
└── exploration/
    ├── factor.py
    ├── notebook.ipynb
    └── notes.md
```

## 关注

IC + 简单因子策略化回测; 不缓存到 .data/cache/.

## 流水线方法

每个研究目录必须有 `manifest.json`, 其中 `pipeline_method` 记录驱动该研究的 private plugin 与方法:

```json
{
  "plugin": "auto-factor-replicate",
  "method": "research_replication",
  "workflow_kind": "replication",
  "entry_command": "/auto-factor-replicate:factor"
}
```

research 项目状态由 StateIndex 聚合 (`scanner.scan_research()`), 从 `manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` 扫描写入。当前默认由 `auto-factor-replicate` 维护; 后续 `auto-factor-*` plugin 只需要写自己的 `pipeline_method`。

## 三步飞轮

- forward: factor-research / factor-quick-test
- align: factor-align (本轮 + 全局)
- backward: factor-experience

## 状态

M0 骨架; M2 演练 5 个因子.
