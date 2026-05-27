# 物理因子 SPEC Header 模板

> 在标准 BaseFactor 8 字段之后追加以下物理因子扩展字段.
> 复制到 SPEC.md header 区域 (紧跟 `> - **description**: ...` 之后).

```markdown
> - **来源类型**: `physics_paper` 或 `physics_theory`
> - **物理分支**: `stochastic_process` / `thermodynamics` / `wave_equation` / `fractal` / `information_theory` / `other`
> - **模型假设**: (简述物理模型对市场的类比假设, 如"价格≈粒子位置, 波动率≈温度")
> - **频率退化预检**: `PASS` / `WARN` / `FAIL` + 理由
> - **arXiv ID**: `XXXX.XXXXX` (有论文时必填; physics_theory 可省略)
```

## 字段说明

| 字段 | 必填条件 | 合法值 | 下游消费 |
|------|---------|--------|---------|
| 来源类型 | 必填 | `physics_paper` / `physics_theory` | physics-align: 决定是否需要论文对齐 |
| 物理分支 | 必填 | 6 枚举 | physics-improve: 按分支路由改进策略 |
| 模型假设 | 必填 | 自由文本 | physics-align: 对照论文假设检查 |
| 频率退化预检 | 必填 | PASS/WARN/FAIL + 理由 | physics-construct: 读取 FDP 结论 |
| arXiv ID | physics_paper 必填 | `XXXX.XXXXX` | arxiv-fetch: 论文获取 |
