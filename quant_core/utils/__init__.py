"""quant_core.utils — 场景专属辅助工具 (非核心计算 / 非数据 / 非策略引擎)

约定:
- 工具只服务特定场景 (如因子/策略 research 流程的 rounds 目录管理)
- 工具**不进入 quant_core 公开 API** (quant_core/__init__.py 不 re-export)
- 调用方按需 `from quant_core.utils.<module> import ...`

已实现:
- round_manager: 因子/策略 research 流程的 rounds/r{N} 迭代目录管理
- split_binary_package: 将压缩包切割成带 sha256 manifest 的二进制分片
"""
