<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Pool 构建脚本区路标 (`data/pool/`)

## 1. 用途
Class-Based 股票池 / 研究域（Pool）构建脚本目录。由独立可分发的 `agent/skills/data/pool/scripts/`（7 文件，零 `quant_core` 依赖）完成原子写入与 PIT 读取；暂不在 `quant_core` 中增设治理支持。

## 2. 允许写入与命名规范
- 在此目录编写继承零依赖 `BasePool` 的构建脚本（`data/pool/<name>.py` 或 `data/pool/<source>/<name>.py`），可用 `cli.py scaffold` 生成、`cli.py run --root <target>` 执行
- 支持 `wide` 布尔宽表、`long` 成分长表与 `intervals` PIT 进出区间 `[entry_date, exit_date)` 回放；时间维度覆盖上游全历史
- 数据写入用户指定目标目录；阿里云环境下默认落 `/lakebase/<user>/private/pools/`

## 3. 禁止事项
- [硬] 禁止用最新一期成分反推历史；禁止非标指数别名（`hs300`/`zz500`）与研究轮次号
- [硬] 禁止原地覆盖既有股票池目录（口径修订须升版本号写新路径）
- [硬] 禁止在 `agent/skills/data/pool/scripts/` 引入 `quant_core` 依赖或宿主项目历史

## 4. 必用 Skill
- 源无关原子引擎 Skill：`auto-data:pool`（内置 7 文件 `scripts/`）
- 云上落地指引：`auto-aliyun:aliyun-data-build`

## 5. 校验命令
```bash
.venv/bin/python3 agent/skills/data/pool/scripts/cli.py --help
.venv/bin/pytest tests/test_asset_manifest_and_wind_style.py
```

## 6. 下一路口
通过 `PoolReader` 或 `load_universe_mask()` 与原子过滤矩阵动态求交集后供研究消费。
