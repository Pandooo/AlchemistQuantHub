"""raw 数据路径集中管理模块。

所有需要访问 .data/raw/ 的代码统一从此模块导入路径常量或使用工具函数，
避免各处硬编码 raw 路径。

缓存根目录可通过 settings.yaml 配置:
    storage:
      cache_root: ".data/raw"          # 默认相对项目根目录
      # cache_root: "/mnt/oss-mkt"  # 绝对路径 (OSS 挂载等场景)

数据源分层结构:
    {cache_root}/
    ├── gild/           聚源数据 (主数据源)
    ├── ifind/          同花顺 iFinD 数据
    ├── wind/           Wind 数据
    ├── ricequant/      米筐 RQData 数据
    ├── mysteel/        钢联 Mysteel 商品数据
    └── mkt/            内部市场数据

质检报告不落 cache_root (避免污染数据源 / 被 OSS 同步)，统一落项目根
logs/dq_reports/<type>/ (gitignore 非持久化)，见下方 DQ_REPORTS_DIR。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

# ── 从 settings.yaml 读取 raw cache root，避免循环导入用延迟加载 ──

def _resolve_cache_root() -> Path:
    """读取 storage.cache_root 配置，支持相对/绝对路径。"""
    from data.pipeline.base.config import get_config
    cfg_root = get_config().get("storage", "cache_root", default=".data/raw")
    p = Path(cfg_root)
    return p if p.is_absolute() else ROOT / p

CACHE_ROOT = _resolve_cache_root()

# ── 便捷常量 ──

TUSHARE_CACHE = CACHE_ROOT / "tushare"  # 已退役, 仅存量数据待迁移
GILD_CACHE = CACHE_ROOT / "gild"
IFIND_CACHE = CACHE_ROOT / "ifind"
WIND_CACHE = CACHE_ROOT / "wind"
MYSTEEL_CACHE = CACHE_ROOT / "mysteel"
RICEQUANT_CACHE = CACHE_ROOT / "ricequant"
MKT_CACHE = CACHE_ROOT / "mkt"
MAC_CACHE = CACHE_ROOT / "mac"
GOGOAL_CACHE = CACHE_ROOT / "gogoal"
FMP_CACHE = CACHE_ROOT / "fmp"
STRAT_CACHE = CACHE_ROOT / "strat"

# ── 质检报告落项目根 logs/ (不落 .data, 避免污染数据源 / 被 OSS 同步) ──
# logs/ 为 gitignore 非持久化目录; 报告按 <type> 子目录分组 (dq / provenance / align ...)
LOGS_ROOT = ROOT / "logs"
DQ_REPORTS_DIR = LOGS_ROOT / "dq_reports"

# ── 数据源层级映射 ──
# pipeline source_name → cache source tier

PIPELINE_SOURCE_MAP: dict[str, str] = {
    # tushare pipeline 已全面退役; 仅存量 1min 高频数据保留在 .data/raw/tushare/
    # (cn_cm_contract_mktinfo_1min / cn_cm_index_mktinfo_1min / cn_cm_index_factors /
    #  cn_eq_stock_mktinfo_1min) 由 loader 直读, 无 pipeline 映射需求
    # ifind 数据
    "ifind_cn_fund": "ifind",
    "ifind_cn_eq_stock": "ifind",
    "ifind_cn_eq_index": "ifind",
    "ifind_edb_tree": "ifind",
    "ifind_edb": "ifind",
    # gild 衍生 pipeline (wind schema 视图)
    "cn_eq_stock_fininfo_wind": "gild",
    "cn_eq_stock_fininfo_x": "gild",
    # mysteel 数据
    "mysteel_catalog": "mysteel",
    # ricequant 数据
    "ricequant": "ricequant",
    # gogoal 数据
    "gogoal": "gogoal",
    # fmp 数据
    "fmp": "fmp",
}


# cache 目录名 → source tier（用于迁移脚本和反向查找）
CACHE_DIR_SOURCE_MAP: dict[str, str] = {
    # tushare 源 (存量 1min 高频数据, 已停止扩展)
    "cn_cm_contract_mktinfo_1min": "tushare",
    "cn_cm_index_factors": "tushare",
    "cn_cm_index_mktinfo_1min": "tushare",
    "cn_eq_stock_mktinfo_1min": "tushare",
    # ifind 数据
    "cn_fund_basicinfo_ifind": "ifind",
    "cn_eq_stock_basicinfo_ifind": "ifind",
    "cn_eq_index_basicinfo_ifind": "ifind",
    "edb_tree": "ifind",
    "edb_data": "ifind",
    # mysteel 数据
    "_catalog": "mysteel",
}

# 根级保留条目（不迁移）
ROOT_LEVEL_KEEP = {"README.md", "BLUEPRINT.md", "FIELD_INDEX.md"}


def get_source_cache_root(source: str = "gild") -> Path:
    """返回 .data/raw/{source}/ 路径，不存在时自动创建。"""
    p = CACHE_ROOT / source
    p.mkdir(parents=True, exist_ok=True)
    return p
