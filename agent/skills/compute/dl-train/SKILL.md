---
name: dl-train
description: 量化研究深度学习训练方法（准备特征/标签包 → 数据常驻 GPU → 训练循环 → 逐轮中继与检查点 → 预测集成 → 多卡调度）。用于新写或审查 factor/strategy 研究目录下的 train_*.py、上云前自检、显存预算、多任务抢卡排程。触发词：/auto-compute:dl-train、神经网络训练、GPU 训练器、训练封装、显存预算、训练上云自检
argument-hint: "[train_*.py ...] (不传参数时按流程指引执行)"
---

# /auto-compute:dl-train — 深度学习训练方法

> 把一次研究中验证过的训练写法整理成可复用步骤。目标三个: 快、把卡用满、任何时候被杀都不丢状态。
> 训练器写完先过静态门禁, 再上云:

```bash
.venv/bin/python3 agent/skills/compute/dl-train/scripts/check_trainer.py factor/<author>/<name>/exploration/train_*.py   # 有 FAIL 不上云
.venv/bin/python3 agent/skills/compute/dl-train/scripts/gpu_budget.py factor/<author>/<name>/rounds/<round>/cache/pack/meta.json [--features feat_raw.npy]
```

参考实现在 `factor/panyue/prism_vq_research/exploration/`: `train_r1.py` (日线包、通用训练循环)、`train_r4.py` (分钟线特征按时间分片常驻多卡)。读代码时的索引见 [references/implementation_map.md](references/implementation_map.md)。

## 流程

| 步 | 做什么 | 完成标志 |
|---|---|---|
| 1 | 准备特征包与标签包 (§1) | `cache/pack/` 下 `meta.json` + `.npy` 文件, `meta.json` 记录来源、日期轴、股票轴、标准化口径 |
| 2 | 算显存预算, 决定常驻哪几张卡 (§2) | `gpu_budget.py` 给出"放得下"或所需分片卡数 |
| 3 | 写训练器: 常驻 → 取样 → 训练循环 → 中继 (§3–§5) | `check_trainer.py` 无 FAIL |
| 4 | 本地小样本自测 (合成数据, CPU 路径) | 训练器自带的 selftest 通过, 断点续训后结果一致 |
| 5 | 上云排程与运行身份 (§6) | 调度器以本人账号运行, 任务产物齐全 |
| 6 | 预测、核对、集成 (§7) | 每个预测文件有同名 json, 重叠期逐值对账通过 |

## §1 准备特征包与标签包

- 一次性离线构建, 输出 `.npy` 固定形状数组 + `meta.json`。训练器只读包, 不在训练时查 matrix。
- 特征放 `[日期, 股票, 特征]` 的 float32 数组, 标签放 `[日期, 股票, 预测期]`; 成员掩码 `member.npy` 与"每个股票首个有效日下标" `first_idx.npy` 同形状对齐日期轴和股票轴。
- `meta.json` 记录: 日期轴、股票轴、来源文件与构建时间、测试段末日限制。包延伸后 `dates[-1]` 必须等于推理截止日。
- 训练样本的成员规则 (有效历史、标签不缺、窗口够长) 写在包读取代码里一处, 训练和推理共用同一个类。
- 标签变换只作用于训练/验证段, 测试段保留原始收益。

## §2 数据常驻显存

- 整包一次性上卡: `torch.from_numpy(np.ascontiguousarray(...)).to(device)`。上卡后训练循环不再从主机读任何数组。
- 每日样本下标 (`日期 → 股票下标数组`) 也预先上卡, 训练循环里只做索引。
- 取样用高级索引在显存内完成: `didx = max(d + steps, first_idx[s])` 后 `feat[didx, s[:, None]]` 得到 `[N, T, F]`, 窗口不足的股票用首行补齐。
- 单卡放不下的大特征按**不重叠的时间行**切到多张卡, 只把当前窗口需要的行搬到模型所在卡 (`train_r4.py` 的 `_TimeShardedBars`)。分片前用 `torch.cuda.mem_get_info` 预检, 容量不足就加卡。
- 不用降精度、减样本、缩回看窗口来省显存。

## §3 标准化

- 训练段拟合、全段应用; 统计量随检查点保存, 推理时直接读检查点里的统计量, 不重新拟合。
- 逐列稳健标准化: 中位数、`1.4826 × MAD`, 截断到 ±3, 缺失填 0。
- 多卡分片时逐列拟合再回到各卡原位标准化, 不整包复制到主卡。

## §4 训练循环

- **一批 = 一个交易日的截面**。截面内股票互相有依赖 (注意力) 时不能拆批; 截面独立的模型可以按显存再拆。
- 每轮按日期随机打乱; 优化器 AdamW; 学习率先线性预热再余弦衰减; 梯度裁剪 1.0。
- 损失和各分项在显存里用张量累加, 每轮结束同步一次到主机写日志。
- 验证损失按样本数加权; 早停看验证损失或验证期打分, `min_delta` 和 `patience` 写进超参数表。
- 最优权重在显存里留一份副本, 不写盘。

## §5 中继与检查点 (P14)

- 每轮结束原子写 `<检查点>.resume.pt`: 模型、优化器、学习率调度、早停状态、各随机数发生器状态。写入方式为先写临时文件再 `os.replace`。
- 启动时先找断点, 有就从下一轮续训并恢复随机数状态; 没有才冷启动。
- 随机数状态载入前要先 `.cpu()` (按显存载入时它是显存张量, 恢复函数只接受主机张量)。
- 训练结束写正式检查点后删除断点, 否则已完成的任务会被当成未完成。
- 正式检查点包含: 权重、最佳轮次、轮次历史、标准化统计量、种子、代码指纹。
- 重启同一命令即可续训。进程被杀、Pod 重建都不需要改参数。

## §6 多任务排程与运行身份

- 一个调度器按任务清单派发, 每个任务一个进程、一个日志、一个结果锁文件 (状态: 待跑 / 运行中 / 完成 / 失败)。
- 派发前查 `nvidia-smi` 的空闲显存, 按**任务预留量**判断: 每卡最多两个进程, 多卡任务独占它用的卡, 选空闲最多的一张卡。预留量按任务启动后稳定占用的实测值填写, 派发时即使显存尚未被占用也先扣减预留量。
- 每个检查周期最多起一个新任务, 错开上卡峰值。
- 调度器只派发, 不给子进程发信号; 收到终止信号后停止派发、等在跑任务结束。
- **身份**: `kubectl exec` 默认是 root。调度器和训练必须用本人账号启动 (`setpriv --reuid=<uid> --regid=<uid> --clear-groups setsid nohup ...`), 启动时校验主机名和 uid。以 root 启动会建出 root 属主的目录, 其他 Pod 上本人进程写不进去。
- 共享存储上被覆盖的文件在别的机器上可能长时间读成"不存在": 改代码后用新文件名部署。
- 推理只取完全空闲的整卡; 全市场 30 分钟线这类接近满显存的任务要等整卡空出再单独补, 并开启 `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`。

## §7 预测、核对与集成

- 预测用 `model.eval()` + `no_grad`; 预测文件写完并核对通过后, 最后才写同名 json 标志 (记录输入文件哈希、输出哈希、核对结果)。调度器以 json 标志为准判断完成。
- 重启时已完成的预测按哈希核对后跳过, 不重算。
- 新预测要与旧预测在重叠期逐值对账 (键一致、最大绝对差 ≤ 1e-5)。数据修复日旧预测没有这一天的行, 对账时单列这一天并写进核对结果。
- 多种子集成: 各种子预测先做截面秩, 再等权平均; 多频率版本同样秩等权合并。

## 上云前清单

- [ ] `check_trainer.py` 无 FAIL, WARN 逐条看过
- [ ] `gpu_budget.py` 的结论是单卡放得下, 或分片卡数够
- [ ] 检查点、日志、预测路径在个人共享目录下, 不在容器临时盘
- [ ] 调度器与训练进程以本人账号运行
- [ ] 任务清单里每个任务的产物齐全才算完成; 已完成任务重启后不重跑
- [ ] 训练与推理不抢同一张卡

## 关联资源

- 脚本: [scripts/check_trainer.py](scripts/check_trainer.py) (训练器静态门禁)、[scripts/gpu_budget.py](scripts/gpu_budget.py) (显存预算)
- 参考实现索引: [references/implementation_map.md](references/implementation_map.md)
- 踩坑记录: [references/pitfalls.md](references/pitfalls.md)
- 上云通道: [[agent/skills/compute/aliyuncs/SKILL.md|aliyuncs]] (团队 GPU Pod)、[[agent/skills/compute/featurize/SKILL.md|featurize]] (独立批处理)
- 项目约束: P13 回测口径、P14 深度学习训练工程标准 (见 `AGENTS.md`)
