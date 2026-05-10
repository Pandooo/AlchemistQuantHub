"""Runner — deterministic runner ABC (P1)

任何 runner 子类调用 .run() 后产出 RunRecord; 内部建议用 with self.tracking() context 自动:
- 记录 duration_ms
- 异常 → status=FAILED + error_message + 落地

接口:
    class MyRunner(Runner):
        runner_name = "my_runner"
        version = "1.0.0"
        def run(self, **kwargs) -> RunRecord:
            with self.tracking(inputs_hash=..., outputs_path=...) as record:
                # 业务逻辑
                record.lineage["data_sources"].append("matrix_xxx")
            return record
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from quant_core.runtime.run_record import RunRecord
from quant_core.runtime.task_state import TaskState


class Runner(ABC):
    runner_name: str = "unnamed"
    version: str = "0.0.0"
    core_version: str = "1.0.0a0"

    @abstractmethod
    def run(self, **kwargs) -> RunRecord:
        """执行 deterministic 计算, 返回 RunRecord"""

    @contextmanager
    def tracking(
        self,
        *,
        inputs_hash: str,
        outputs_path: str,
        caller: str = "unknown",
        emit_root: Path | str = ".platform",
        emit: bool = True,
    ) -> Iterator[RunRecord]:
        """Context manager: 自动计时 + 异常 → FAILED + 退出时落地 RunRecord。"""
        record = RunRecord(
            runner=self.runner_name,
            version=self.version,
            core_version=self.core_version,
            inputs_hash=inputs_hash,
            outputs_path=outputs_path,
            caller=caller,
            status=TaskState.RUNNING,
        )
        start = time.perf_counter()
        try:
            yield record
            if record.status in (TaskState.RUNNING, TaskState.PENDING):
                record.status = TaskState.SUCCEEDED
        except Exception as exc:  # noqa: BLE001
            record.status = TaskState.FAILED
            record.error_message = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            record.duration_ms = int((time.perf_counter() - start) * 1000)
            if emit:
                try:
                    record.write(emit_root)
                except Exception:  # noqa: BLE001
                    # 落地失败不淹原异常
                    pass

    def emit(self, record: RunRecord, root: Path | str = ".platform") -> Path:
        """显式落地 RunRecord。"""
        return record.write(root)
