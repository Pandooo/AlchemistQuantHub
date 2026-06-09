# EXPERIENCE NOTE — kuramoto_sync / v1

> 导航: [[../SUMMARY|← 经验摘要]]
>
> 本文件记录该因子版本在复现完成后的经验沉淀。
> 由 `/auto-factor-physics:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。
> 论文: arXiv:2510.22597 — Cluster-Mediated Synchronization Dynamics in Globally Coupled Oscillators with Inertia

## 成功经验

1. **Hilbert 变换截面聚合有效消解单股噪音**: 虽然日收益率是宽带信号（不满足 Hilbert 窄带假设），但 Kuramoto 序参量 $Z = (1/N)\sum\exp(i\phi_j)$ 对 ~5000 只 A 股做截面聚合后，单股相位噪音被稀释，截面排序信号（cos 投影）ICIR=2.26，因子有效。结论：物理模型中"从微观到宏观的统计聚合"思路可直接迁移到截面因子——即使单股信号噪声大，截面序参量仍可提取有效结构。[[entries/截面聚合消噪|截面聚合消噪]]

2. **scipy.signal.hilbert 向量化高效**: 对 (60, 5000+) 的 2D 数组沿 axis=0 批量做 Hilbert 变换，比逐列循环快约 100x。A 股全市场 15 年月频回测仅需 ~45 秒。适用于所有需要相位提取的物理因子。[[entries/hilbert向量化|Hilbert 向量化]]

3. **spec-only 理论审计发现关键描述错误**: physics-align --mode spec-only 发现 THEORY §2.3 简化步骤 #4 "惯性修正线性化"的描述与实际信号公式不符（实际完全省略了惯性修正）。若不审计直接进 construct，这一描述错误会误导后续改进方向。结论：物理因子的 SPEC/THEORY 应在 construct 前做一次理论审计，物理假设的简化描述比代码更容易悄悄偏离。

## 失败经验

1. **"拥挤"假说被证伪——同步 ≠ 拥挤**: SPEC v0.1.0 预期高同步 → 拥挤 → 低预期收益（负向 IC），但 r1 回测 IC=+0.071（正向），方向完全相反。根因：Kuramoto 相位同步捕获的不是"资金拥挤度"，而是"与市场主旋律的节奏一致性"——更接近动量效应。教训：从物理模型到金融映射时，"同步"的经济学含义需要独立论证，不能简单等同于"拥挤"。[[entries/同步不等于拥挤|同步 ≠ 拥挤]]

2. **KURAMOTO_SYNC_ENERGY 与 COS 高度冗余**: Energy = -R × cos(phi_i - Phi)，本质上是 COS 乘以市场同步度 R 再翻转符号。两者 IC 方向相反、绝对值接近（0.071 vs 0.074），Energy 被标 SUSPECT。教训：构造多信号变体时，先检查信号间的线性依赖度（相关系数 > 0.9 的变体不值得保留）。

## 理论经验

1. **Kuramoto 序参量 → 截面动量因子的理论桥梁**: 二阶 Kuramoto 模型中，被市场耦合力"锁入同步"的振子在惯性效应下持续跟随主频——这与动量效应的微观机制高度一致。物理模型为动量因子提供了一个非统计的、基于动力学的解释框架。推论：其他非线性同步模型（如 Winfree、Stuart-Landau）也可能产生类似的截面动量信号，值得探索。[[entries/kuramoto动量桥梁|Kuramoto 动量桥梁]]

2. **物理因子的 FDP 需要额外验证窄带假设**: 传统 FDP 只检查"特征时间尺度 vs 目标频率"，但物理因子中常用的 Hilbert/FFT 变换有额外的窄带/平稳假设。金融时序通常不满足这些假设，需在 FDP 中显式评估并给出缓解措施（截面聚合 / 带通滤波 / 增大窗口）。[[entries/fdp需验证窄带假设|FDP 需验证窄带假设]]
