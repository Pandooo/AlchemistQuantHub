# strategy/research — 第 1 层 策略研究

## 用途

非标策略探索 (主动量化 / 资产轮动 / 指数增强 / 仓位择时). 每个策略一个 `<user>/<cat>/<name>/`.

## 内部结构 (与 factor/research 对齐)

```
<user>/<cat>/<name>/
├── SPEC.md
├── ALIGN_REPORT.md
├── rounds/r{N}/{BACKTEST,DEBUG,ALIGN}_REPORT.md + results + snapshots
└── exploration/
    ├── strategy.py
    ├── notebook.ipynb
    └── notes.md
```

## 关注

风险收益 + 换手率 + 资产比例 + 标签化 (与 standard 对齐, 便于晋升).

## 三步飞轮

- forward: strategy / construct / backtest / debug (设计参考 AAQ research.timing; 物理复制改造 P11)
- align: align (7 层审计)
- backward: experience

## 状态

M0 骨架; M2 演练 5 个 (carry_cta / 红利低波 / sector_rotation / ...)
