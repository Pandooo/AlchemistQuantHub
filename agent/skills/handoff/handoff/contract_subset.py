"""contract_subset — 按 matrix 名过滤导出 matrix_contract 子集 yaml。

注册层唯一事实源是统一状态库 (P12); 本模块只做读取过滤 + yaml 导出,
不动 registry_sync.export_registry 的全量语义 (DESIGN.md §7)。
导出的 yaml 可被接收侧 `registry-import matrix <file> --stage draft` 直接消费。
"""

from __future__ import annotations

from pathlib import Path

import yaml

from quant_core.data.matrix.executor import (
    MatrixBuildRegistry,
    PLANNED_STATUSES,
    supports_custom_build,
)


def load_registry(
    registry_path: str | Path | None = None, *, project_root: str | Path | None = None
) -> MatrixBuildRegistry:
    return MatrixBuildRegistry(registry_path, project_root=project_root)


def find_contract(registry: MatrixBuildRegistry, matrix_name: str) -> tuple[dict | None, str]:
    """按 matrix 名匹配契约 (含 matrix_regex 多指标规则)。

    build 节缺失不直接否决: custom builder 路径契约 (universe membership /
    trading calendar / 行业矩阵等) 由 MatrixBuildExecutor 按 CUSTOM_BUILDER_CONTRACTS
    白名单重建, 同样可走 contract 交付; 白名单外 (event-stream 等依赖 owner 管线,
    executor 返回 skipped_unsupported_external) 接收侧无法自动回放, 返回 None
    触发降级 bundle (status 复用注册层既有词汇 blocked_custom_builder)。

    Returns:
        (contract_payload | None, status) — None 表示无契约或不可自动回放
    """
    matched = registry.match(matrix_name)
    if matched.id in ("", "default"):
        return None, matched.status or "blocked_contract_missing"
    if matched.build_spec is None and matched.status in PLANNED_STATUSES:
        # status 声称可自动构建但无标准 build 节 → 仅 executor custom 白名单可在接收侧重建
        # (derived_auto_ready 缺 build_spec 时 executor.build 直接报错, 同样不可回放)
        if matched.status == "derived_auto_ready" or not supports_custom_build(matched.id):
            return None, "blocked_custom_builder"
    return matched.contract, matched.status


def contract_auto_ready(status: str) -> bool:
    """contract 模式交付前置: 接收侧可凭契约自动重建。"""
    return status in PLANNED_STATUSES


def export_contracts_yaml(contracts: list[dict], out_file: Path) -> int:
    """contract 子集 → 单 yaml (按 id 去重保序), 返回导出数。"""
    seen: set[str] = set()
    items: list[dict] = []
    for contract in contracts:
        cid = str(contract.get("id") or "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        items.append(contract)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(
        "# handoff matrix_contract 子集 — 接收侧: registry-import matrix <此文件> --stage draft\n"
        + yaml.safe_dump({"contracts": items}, allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8",
    )
    return len(items)
