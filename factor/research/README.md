# factor/research — 第 1 层 因子研究

## 用途

agent 驱动的因子探索. 每个因子一个 `<user>/<name>/` 目录, 内部结构对齐 AAQ.research:

```
<user>/<name>/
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

## 三步飞轮

- forward: factor-research / factor-quick-test
- align: factor-align (本轮 + 全局)
- backward: factor-experience

## 状态

M0 骨架; M2 演练 5 个因子.
