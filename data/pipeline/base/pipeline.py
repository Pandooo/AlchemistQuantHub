"""完整 Pipeline 编排基类。"""

from __future__ import annotations

import uuid
from typing import Any

from data.pipeline.base.fetcher import BaseFetcher
from data.pipeline.base.recognizer import BaseRecognizer
from data.pipeline.base.structurer import BaseStructurer
from data.pipeline.base.storage import BaseStorage
from data.pipeline.base.logger import PipelineLogger


class BasePipeline:
    """
    数据管线编排基类，将 fetch -> recognize -> structure -> store 串联为完整流程。

    子类通常只需：
      1. 在 __init__ 中实例化 fetcher / recognizer / structurer / storage
      2. 将它们赋给对应属性

    各步骤都有独立的 run_xxx() 方法，便于 CLI 单步调用和调试。

    用法：
        class MyPipeline(BasePipeline):
            def __init__(self):
                super().__init__("my_source")
                self.fetcher = MyFetcher()
                self.recognizer = MyRecognizer()
                self.structurer = MyStructurer()
                self.storage = BaseStorage.create("my_source")
    """

    source_name: str = "unknown"

    def __init__(self, source_name: str | None = None) -> None:
        if source_name:
            self.source_name = source_name
        self.pl = PipelineLogger(self.source_name)

        # 子类在 __init__ 中赋值
        self.fetcher: BaseFetcher | None = None
        self.recognizer: BaseRecognizer | None = None
        self.structurer: BaseStructurer | None = None
        self.storage: BaseStorage | None = None

    # ── 各步骤独立方法 ─────────────────────────────────────────────

    def run_fetch(self, task_id: str | None = None, **kwargs: Any) -> Any:
        assert self.fetcher, "fetcher 未初始化"
        task_id = task_id or _short_id()
        with self.pl.step("fetch", task_id=task_id):
            return self.fetcher.fetch(**kwargs)

    def run_recognize(self, raw_data: Any, task_id: str | None = None, **kwargs: Any) -> Any:
        assert self.recognizer, "recognizer 未初始化"
        task_id = task_id or _short_id()
        with self.pl.step("recognize", task_id=task_id):
            return self.recognizer.recognize(raw_data, **kwargs)

    def run_structure(self, recognized_data: Any, task_id: str | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        assert self.structurer, "structurer 未初始化"
        task_id = task_id or _short_id()
        with self.pl.step("structure", task_id=task_id):
            return self.structurer.structure(recognized_data, **kwargs)

    def run_store(self, records: list[dict[str, Any]], task_id: str | None = None, **kwargs: Any) -> int:
        assert self.storage, "storage 未初始化"
        task_id = task_id or _short_id()
        with self.pl.step("store", task_id=task_id):
            return self.storage.save(records, **kwargs)

    # ── 完整流程 ───────────────────────────────────────────────────

    def run(self, task_id: str | None = None, **kwargs: Any) -> dict[str, Any]:
        """
        执行完整 Pipeline：fetch -> recognize -> structure -> store。

        :returns: 执行摘要 {"task_id": ..., "records_saved": ...}
        """
        task_id = task_id or _short_id()
        self.pl._logger.info(f"Pipeline 开始 task_id={task_id}")

        raw = self.run_fetch(task_id=task_id, **kwargs)
        recognized = self.run_recognize(raw, task_id=task_id, **kwargs)
        records = self.run_structure(recognized, task_id=task_id, **kwargs)
        saved = self.run_store(records, task_id=task_id, **kwargs)

        self.pl._logger.success(f"Pipeline 完成 task_id={task_id} records_saved={saved}")

        # OSS 同步: 管线写入完成后推送 .cache
        if saved > 0:
            try:
                from gateway.oss_sync import sync_push
                sync_push("cache", background=True)
            except Exception:
                pass

        return {"task_id": task_id, "records_saved": saved}


def _short_id() -> str:
    return str(uuid.uuid4())[:8]
