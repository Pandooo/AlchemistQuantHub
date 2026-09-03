# Feature cache compatibility audit

- 审计日期：2026-07-21
- 结论：PASS；允许 v0.1.7 在正式评价截止日 `2026-06-02` 下复用 v0.1.6 构建至 `2026-06-24` 的特征缓存超集。
- 缓存契约：`.data/factor/result/research/panyue/price_turbulence_hazard_linear/build_contract__20100331__20260624.parquet`
- 原 SPEC：v0.1.6，`c0fc6f871d830cfc43cf86a0e151cfef630483e39887fee070264bdc6e8a9fe6`
- 当前 SPEC：v0.1.7，`6b632914b8fe7b12c7342ade96ad20736bb5183ec4bbf62d79d711ec50992792`
- 特征 schema：101列，哈希均为 `5ee3d9febb92ac13c091281ae74a8b6a23bf9147130ba0d8a854f6ac8e938bb9`

## 等价性验证

v0.1.7 只做三类不改变缓存数值的修改：版本字符串、SPEC 哈希、正式 score/评价/回测截止日由 `2026-06-24` 缩至 `2026-06-02`。将这些文本变更逆变换后：

| 检查 | 逆变换后哈希 | v0.1.6 缓存契约哈希 | 结果 |
|---|---|---|---|
| `exploration/factor.py` | `ca8c3a04e44e2887234deb9c084ae4c8619661124e8bb9128d2c0a408bcd9bcb` | 同左 | PASS |
| `exploration/train_linear.py` | `70d6d50a90b984b3dc58e52f38a3dea61df1f31270e1d8966f43199a0c4672c5` | 同左 | PASS |

缓存覆盖 `2010-03-31` 至 `2026-06-24`，是当前正式区间 `2018-01-02` 至 `2026-06-02` 的严格超集。逐日标签状态实际到 `2026-07-06`，对应最后一个未来20日标签完整的全局5日锚点为 `2026-06-02`。

### 月度拟合器后续修订

完成上述缓存等价性验证后，`train_linear.py` 又做了两处仅作用于月度
Hazard 拟合的数值工程修复：收敛判断从线程全局的
`warnings.catch_warnings` 改为读取各模型实例的 `n_iter_`，并将同一
L-BFGS 优化问题的最大迭代预算由 4,000 提升至 12,000；损失函数、
`tol=1e-10`、C 网格、样本、特征、标签和权重均未改变。当前训练器哈希为
`e192b91de51930a3f397c5cb1de9dcca86a62c5a17412b6f5dc7a2cb72c47eed`。
这些改动位于 `_fit_hazard_head` 的模型拟合阶段，不参与 `build_features`
或缓存内容生成，因此不推翻上面的特征缓存兼容结论；102 个月度 artifact
已全部按当前训练器统一重训，不混用旧训练器产物。

## 消费约束

1. 月度训练可复用全历史缓存，训练/验证/purge/20日标签规则不变。
2. score、主要预测评价和次要收益回测必须统一截断到 `2026-06-02`。
3. 不修改 v0.1.6 原始 build contract；保留真实构建来源，不伪造为 v0.1.7 重建。
4. 数据补齐至至少 `2026-07-22` 后，应按届时 SPEC 重新构建并恢复原定 `2026-06-24` 评价截止日。
