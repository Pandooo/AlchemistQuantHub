"""文献库共享模块 (skill 间复用)。

代码: agent/skills/literature/literature/
数据: .data/literature/

供 auto-literature 插件下的 literature-screen / literature-review skill
共同调用, 也可被 web/agent 入口直接 import。
"""

from .pool_manager import PoolManager  # noqa: F401
from .catalog.unified_view import UnifiedCatalog, CatalogEntry  # noqa: F401
