"""StateIndex — AQH 统一状态索引层.

顶层设计: config/entity_types.yaml 声明实体类型 + 产物契约.
SQLite (.data/state_index.sqlite) 是唯一状态事实源.
代码文件 (factor.py / strategy.py) 是代码事实源.
"""

from quant_core.state_index.db import ensure_db
from quant_core.state_index.scanner import scan_all, scan_entity
from quant_core.state_index import actions, drift, query

__all__ = ["ensure_db", "scan_all", "scan_entity", "actions", "drift", "query"]
