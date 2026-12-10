# Pool 构建脚本目录 (`data/pool/`)

> 导航: [../README.md](../README.md) · 独立引擎与规范见 [agent/skills/data/pool/SKILL.md](../../agent/skills/data/pool/SKILL.md)

## 定位与边界

本目录存放 **Class-Based 股票池 / 研究域（Pool）构建脚本**（继承 `BasePool`）：

- **代码放这里**：按数据源或业务主题放置 `data/pool/<source>/<name>.py` 或 `data/pool/<name>.py`；
- **数据落目标位置**：执行脚本时通过 `--root` 指定数据输出目录（本地可放自定义目录；在阿里云 Lakebase 环境下落 `/lakebase/<user>/private/pools/`）；
- **零框架强耦合**：构建与读取全部由 `agent/skills/data/pool/scripts/` 独立原子引擎驱动，**暂不接入 `quant_core` 治理**，与同事共享 `pool` skill 后可按同一目录约定直接使用。

## 快速上手

```bash
# 1. 生成 Class-Based Pool 脚本模板（支持 intervals / long / wide）
python3 agent/skills/data/pool/scripts/cli.py scaffold --name vendor_000300 --output-dir data/pool --format intervals

# 2. 编辑 data/pool/vendor_000300.py 实现 build() 后执行落盘（以阿里云私有池目录为例）
python3 agent/skills/data/pool/scripts/cli.py run data/pool/vendor_000300.py --root /lakebase/<user>/private/pools

# 3. 核查覆盖度与任意交易日 PIT 成分
python3 agent/skills/data/pool/scripts/cli.py inspect --name vendor_000300 --root /lakebase/<user>/private/pools --json
python3 agent/skills/data/pool/scripts/cli.py members-at --name vendor_000300 --root /lakebase/<user>/private/pools --date 2025-12-31
```

## 核心纪律

- **时间最大化**：池在资产维度收窄范围，但时间维度应覆盖引用源全历史；
- **严格 PIT**：指数成分须按生效区间 `[entry_date, exit_date)` 回放，严禁用最新成分反推历史；
- **命名 3 条硬底线**：字符安全、禁轮次号（`r1`/`r5` 等）、涉及指数一律用 Wind `{code}`（如 `000300`/`000905`，禁 `hs300`/`zz500`）；
- **组合过滤动态交集**：基础池与 ST/停牌/IPO 天数等原子过滤矩阵在消费代码层经 `load_universe_mask()` 动态求交集。
