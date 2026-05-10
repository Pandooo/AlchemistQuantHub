"""全局常量。"""

from pathlib import Path

# 项目根目录
PROJECT_ROOT: Path = Path(__file__).parent.parent

# 数据目录
DATA_DIR: Path = PROJECT_ROOT / "data"

# 日志目录
LOG_DIR: Path = PROJECT_ROOT / "logs"

# 数据管线各阶段名称
class PipelineStep:
    FETCH = "fetch"
    RECOGNIZE = "recognize"
    STRUCTURE = "structure"
    STORE = "store"
    RUN = "run"

    ALL_STEPS = [FETCH, RECOGNIZE, STRUCTURE, STORE]


# 任务执行状态
class TaskStatus:
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


# 存储后端类型
class StorageBackend:
    LOCAL = "local"
    DATABASE = "database"
