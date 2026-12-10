"""paths — factor/strategy 两域 (code|result) 路径统一解析

数据池布局 (2026-06-10 重构, 见 .platform/design_docs/2026-06-10_repo_restructure_standard_to_data_plan.md):

- paths.factor.code   → .data/factor/code/<cat>/<name>/v{N}/          standard 因子包 (factor.py + SPEC + meta; 模型类含 artifacts/)
- paths.factor.result → .data/factor/result/<cat>/<name>/             standard raw score (score.parquet + meta.md, 锚定 code v{N})
                        .data/factor/result/research/<author>/<name>/  探索期临时结果 (research 为保留字)
- paths.factor.analysis → .data/factor/analysis/<cat>/<name>/<cell>/  参数网格回测缓存 (可重建派生物; cell 扁平命名见
                        quant_core.factor.analysis_store, 产物 group_nav/ic_series 等序列)
- paths.strategy.code|result|analysis → 对称
- paths.cache         → .data/cache                                    仅 factor/strategy 之外的杂项临时

唯一事实源是 config/settings.yaml#paths (fallback settings.example.yaml)。
本模块是 quant_core / web / skill 脚本所有 code|result 域寻址的唯一入口, 禁止再散布硬编码。
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
_USER_PLACEHOLDERS = {"", "<user>", "<用户名>", "<author>", "<本人cpu用户名>"}


def current_user(*, required: bool = False) -> str:
    """解析当前项目用户标识（零个人名硬编码）。

    优先级: 环境变量 ``AQH__PROJECT__USER`` > ``AQH_USER`` >
    ``config/settings.yaml#project.user`` > ``config/settings.example.yaml#project.user``。
    """
    for env_key in ("AQH__PROJECT__USER", "AQH_USER"):
        val = (os.environ.get(env_key) or "").strip()
        if val and val.lower() not in _USER_PLACEHOLDERS:
            return val
    for fname in ("settings.yaml", "settings.example.yaml"):
        p = REPO_ROOT / "config" / fname
        if not p.exists():
            continue
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        val = str(((cfg.get("project") or {}).get("user") or "")).strip()
        if val and val.lower() not in _USER_PLACEHOLDERS:
            return val
    if required:
        raise ValueError(
            "未解析到项目用户标识: 请设置环境变量 AQH__PROJECT__USER / AQH_USER，"
            "或在 config/settings.yaml 中配置 project.user"
        )
    return ""


def _paths_cfg() -> dict:
    """合并 settings.example.yaml + settings.yaml 的 paths 节 (后者覆盖前者)。

    不做进程级缓存: settings 文件小、读取频率低, 实时读取保证测试/运维改配置即生效。
    """
    merged: dict = {}
    for fname in ("settings.example.yaml", "settings.yaml"):
        p = REPO_ROOT / "config" / fname
        if not p.exists():
            continue
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        paths = cfg.get("paths") or {}
        for key, value in paths.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = value
    return merged


def _resolve(value: str | None, default: str) -> Path:
    raw = value or default
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


def data_root() -> Path:
    """数据池根: {paths.data_root}, 默认 .data — raw/matrix/experience/literature
    等非 code|result|analysis 域的物理父目录 (web 与脚本消费侧统一从这里派生,
    支持 worktree / 外置数据池等绝对路径配置)。"""
    value = _paths_cfg().get("data_root")
    return _resolve(value if isinstance(value, str) else None, ".data")


def factor_code_root() -> Path:
    """standard 因子包根: {paths.factor.code}/<category>/<name>/v{N}/"""
    return _resolve((_paths_cfg().get("factor") or {}).get("code"), ".data/factor/code")


def factor_result_root() -> Path:
    """standard 因子结果根: {paths.factor.result}/<category>/<name>/score.parquet"""
    return _resolve((_paths_cfg().get("factor") or {}).get("result"), ".data/factor/result")


def factor_analysis_root() -> Path:
    """因子参数网格回测缓存根: {paths.factor.analysis}/<category>/<name>/<cell>/

    可重建派生物 (区别于 result 域 raw score 事实源), 由 factor_standard
    analysis 跑批维护; cell 命名与网格定义见 quant_core.factor.analysis_store。
    """
    return _resolve((_paths_cfg().get("factor") or {}).get("analysis"), ".data/factor/analysis")


def strategy_code_root() -> Path:
    """standard 策略包根: {paths.strategy.code}/<category>/<name>/v{N}/"""
    return _resolve((_paths_cfg().get("strategy") or {}).get("code"), ".data/strategy/code")


def strategy_result_root() -> Path:
    """standard 策略结果根: {paths.strategy.result}/<category>/<name>/"""
    return _resolve((_paths_cfg().get("strategy") or {}).get("result"), ".data/strategy/result")


def strategy_analysis_root() -> Path:
    """策略参数网格回测缓存根 (与 factor_analysis_root 对称)。"""
    return _resolve((_paths_cfg().get("strategy") or {}).get("analysis"), ".data/strategy/analysis")


def research_result_dir(module: str, author: str = "", name: str = "") -> Path:
    """research 探索期临时结果: .data/<module>/result/research/<name>/ (兼容旧 <author>/<name>).

    module 仅接受 factor / strategy; 其余杂项临时缓存走 misc_cache_root()。
    """
    if module == "factor":
        root = factor_result_root()
    elif module == "strategy":
        root = strategy_result_root()
    else:
        raise ValueError(f"module 必须是 factor/strategy, 收到: {module!r}")
    if not name and author:
        # 新签名兼容: research_result_dir("factor", "my_factor")
        name, author = author, ""
    if not name:
        raise ValueError("name 不能为空")
    return (root / "research" / author / name) if author else (root / "research" / name)


def _expand_user_templates(obj, user: str):
    if isinstance(obj, str):
        return obj.replace("{user}", user) if user else obj
    if isinstance(obj, list):
        return [_expand_user_templates(x, user) for x in obj]
    if isinstance(obj, dict):
        return {k: _expand_user_templates(v, user) for k, v in obj.items()}
    return obj


def lakebase_layout(user: str | None = None) -> dict:
    """读取云上 Lakebase 路径契约单一事实源 config/lakebase_layout.yaml 并展开 {user}."""
    p = REPO_ROOT / "config" / "lakebase_layout.yaml"
    if not p.exists():
        return {}
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    resolved_user = (
        (user or "").strip()
        or current_user()
        or str(((raw.get("default_ecs") or {}).get("user") or "")).strip()
    )
    return _expand_user_templates(raw, resolved_user)


def misc_cache_root() -> Path:
    """factor/strategy 之外的杂项临时 cache 根 (.data/cache)。"""
    value = _paths_cfg().get("cache")
    if isinstance(value, dict):
        # 兼容旧 schema paths.cache.factor|strategy (dict 形态) — 杂项回退默认值
        value = None
    return _resolve(value, ".data/cache")
