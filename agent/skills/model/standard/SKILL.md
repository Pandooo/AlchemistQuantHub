---
name: model-standard
description: research → standard 标准化 model 入库 (含 catalog rebuild). 触发词：/auto-model:standard
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 6
depends-on: ["align (PASS)"]
produces:
  - "model/standard/{cat}/{name}/v{N}/{model.py, SPEC.md, tags.yaml, metrics.json, MANIFEST.json}"
  - "model/catalog.yaml (rebuild)"
next: /auto-model:experience (backward 飞轮)
skip-allowed: false  # 入库流程不可省
---

# /auto-model:standard — model 标准化入库 (Phase 6, beta)

## 概述

把 `model/research/{user}/{name}/` 收束为 `model/standard/{cat}/{name}/v{N}/` 5 文件包,
跑双层质控 (validate_model FAIL + WARN 全清 + align PASS), rebuild catalog.yaml.

## §0 双层质控 (hard gate)

| 层 | 工具 | 阻塞条件 |
|---|---|---|
| 1. 代码合规 | `validate_model(cls)` FAIL 级 | 8 metadata + factor_deps≥1 + predict 重载 任一 FAIL |
| 1. 代码合规 | `validate_model_warnings(cls)` WARN 级 | M2 D5: WARN 不阻塞但需用户 AskUserQuestion 确认; schema 1.1.0+: 升 FAIL |
| 2. 业务对齐 | `ALIGN_REPORT.md` 状态 | 任一类别 FAIL |
| 2. 业务对齐 | source_factors 版本固定到 standard | 引用 research factor 直接 FAIL |

## §1 流程 (6 步)

1. **入库前置检查**: align PASS + EVAL_REPORT 含 peer_delta_ic_top3 + source_factors 全 standard
2. **复制 model.py** → `model/standard/{cat}/{name}/v{N}/model.py` (只 model.py 移植, 不带 rounds/exploration)
3. **复制 SPEC.md** → `v{N}/SPEC.md` (允许版本号升一档)
4. **生成 tags.yaml**:
   ```yaml
   category: <SPEC §2.1 category>
   style: <SPEC §2.2 theme + sub_logic 派生>
   horizon: <SPEC §4 horizons 主导值>
   training_window: <SPEC §4 训练窗长度>
   factor_count: <len(factor_dependencies)>
   market: <SPEC §2.1 market>
   ```
5. **生成 metrics.json**: 把 EVAL_REPORT 数值导出 (ic_mean / ir / annualized_icir / peer_delta_ic_top3 per horizon)
6. **生成 MANIFEST.json**:
   ```json
   {
     "core_version": "<quant_core/__init__.py __version__>",
     "schema_version": "1.0.0a0",
     "source_factors": [
       {"factor_code": "MOM_20", "version": "v2", "normalize": "rank"},
       ...
     ],
     "origin": "<SPEC §0>",
     "audited_by": "<user>",
     "align_report_path": "model/research/{user}/{name}/ALIGN_REPORT.md"
   }
   ```
7. **rebuild catalog.yaml**: 扫 `model/standard/*/*/v*/MANIFEST.json` 重新生成 catalog.yaml#models

## §2 catalog.yaml schema

```yaml
schema_version: "1.0.0a0"
models:
  EQ_MULTI_LINEAR_V1:
    path: "model/standard/equity/EQ_MULTI_LINEAR_V1/v1/"
    category: equity
    market: cn_eq
    horizon: 21
    source_factors: ["MOM_20:v2", "VOL_60:v1"]
    peer_delta_ic_top3: {1: 0.012, 5: 0.008, 21: 0.005}
    audited_at: "2026-XX-XX"
```

## §3 反模式

- ❌ align FAIL 直接入库 — hard gate 不可绕
- ❌ source_factors 引用 research factor — 版本未冻结, model 不可复算
- ❌ 跳过 tags.yaml / metrics.json — 与 factor / strategy standard 不对齐, web 展示断裂
- ❌ 不 rebuild catalog — 派生索引脱节, 后续 model 检索失败

## §4 输出

`model/standard/{cat}/{name}/v{N}/{model.py, SPEC.md, tags.yaml, metrics.json, MANIFEST.json}`
+ `model/catalog.yaml` (rebuild)

下一步 → `/auto-model:experience {model_name}` (backward 飞轮 — 经验沉淀)
