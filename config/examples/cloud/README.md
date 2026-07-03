# config/examples/cloud — 云端引导配置示例 (管理员参考)

`python -m AQH init` 云端配置的**管理员侧模板**。研究员不消费本目录 —
init 只读 `<cloud_root>` (团队云盘/SMB 挂载) 上的正式副本。

## 云盘布局

```
<cloud_root>/                        # 例 /Volumes/AQH-CLOUD (SMB 挂载; oss:// v2 再支持)
└── aqh/
    ├── bootstrap/
    │   ├── init_config.yaml         # 引导主配置 (本目录 init_config.yaml 为示例)
    │   └── init_config.yaml.sha256  # sidecar: hex digest (允许 "digest  filename" 两段式)
    └── config/
        ├── project_config.yaml      # 项目级 settings 覆盖 (本目录 project_config.yaml 为示例)
        └── project_config.yaml.sha256
```

## 三重门 (init cloud 步校验, 任一不过即报错停 — 可续跑)

1. **sha256 sidecar** — 防半写/篡改; 管理员更新配置后必须重生成:
   ```bash
   shasum -a 256 init_config.yaml | awk '{print $1}' > init_config.yaml.sha256
   ```
2. **schema_version == 1** — 配置结构版本门 (结构演进时 bump, 旧 CLI 明确报错)
3. **min_cli_version <= AQH.__version__** — 强制研究员先 `aqh upgrade` 再 init

## 字段速览 (详见示例文件内注释)

| 文件 | 关键字段 | 语义 |
|------|---------|------|
| init_config.yaml | `defaults.profile` | 默认安装形态 (workstation / pool) |
| | `data_pool.remote` | 数据池路径 (研究员 settings data_pool.remote 的来源) |
| | `data_pool.core_matrix` | 空 = 沿用 settings.example 清单; 非空 = 覆盖 |
| | `mounts[]` | 声明式挂载; dst 只允许 `.data/` 下一级子目录 |
| | `profiles.<name>` | state_db_url / data_root / settings_overlay 分形态覆盖 |
| | `machines` | 与 config/auto_compute.yaml 同构, init machines 步原样落盘 |
| project_config.yaml | `settings_overlay` | 与 settings.yaml 同 schema 的稀疏覆盖 (全 profile 生效) |
| | `secrets_overlay` | 仅 pool profile 合并 (工作站不落 secret) |

## settings.yaml 渲染覆盖链 (低 → 高)

```
settings.example.yaml
  < project_config.settings_overlay
  < profiles.<profile>.settings_overlay
  < [仅 pool] project_config.secrets_overlay
  < answers 层 (project.user / data_pool.remote / state_db.url / paths.data_root)
```

端到端验证: `bash scripts/dist/verify_init_e2e.sh --offline` (本示例即 fixture 模板)。
