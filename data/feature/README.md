# Feature 构建脚本目录 (`data/feature/`)

> 导航: [../README.md](../README.md) · 独立引擎与规范见 [agent/skills/data/feature/SKILL.md](../../agent/skills/data/feature/SKILL.md)

## 定位与边界

本目录存放 **Class-Based 特征集 / 深度学习离线张量包（Feature）构建脚本**（继承 `BaseFeature`）：

- **代码放这里**：按数据源或特征族放置 `data/feature/<source>/<name>.py` 或 `data/feature/<name>.py`；
- **数据落目标位置**：执行脚本时通过 `--root` 指定数据输出目录（本地可放自定义目录；在阿里云 Lakebase 环境下落 `/lakebase/<user>/private/features/`）；
- **零框架强耦合**：构建与读取全部由 `agent/skills/data/feature/scripts/` 独立原子引擎驱动，**暂不接入 `quant_core` 治理**，与同事共享 `feature` skill 后可按同一目录约定直接使用。

## 快速上手

```bash
# 1. 生成 Class-Based Feature 脚本模板（支持 panel 面板 或 tensor 离线张量包）
python3 agent/skills/data/feature/scripts/cli.py scaffold --name vendor_alpha158_1d_v1 --output-dir data/feature --storage-mode tensor

# 2. 编辑 data/feature/vendor_alpha158_1d_v1.py 实现 build() 后执行落盘
python3 agent/skills/data/feature/scripts/cli.py run data/feature/vendor_alpha158_1d_v1.py --root /lakebase/<user>/private/features

# 3. 核查元数据或叠加 pool_mask 预览
python3 agent/skills/data/feature/scripts/cli.py inspect --name vendor_alpha158_1d_v1 --root /lakebase/<user>/private/features --json
python3 agent/skills/data/feature/scripts/cli.py get --name vendor_alpha158_1d_v1 --root /lakebase/<user>/private/features --pool-mask /lakebase/<user>/private/pools/vendor_000300
```

## 核心纪律

- **最大化适用性**：默认全市场（全 A）+ 全历史构建，不按单一股票池预裁剪；确需收窄必须同时写明 `constraints` 与 `narrowed_reason`；
- **数值红线**：严禁存前复权（`adj_mode="forward"`）、严禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）；
- **防覆盖保护**：默认禁止原地覆盖已存在版本目录（修订请升版本号写 `_v2`），消费时经 `FeatureReader` 动态叠加 `pool_mask`。
