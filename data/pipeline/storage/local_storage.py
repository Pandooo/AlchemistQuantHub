"""本地文件存储后端（JSON Lines 格式）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common.config import get_config
from data.pipeline.base.storage import BaseStorage, StorageError


class LocalStorage(BaseStorage):
    """
    将结构化记录保存到本地 JSON Lines 文件。

    文件路径：<local_storage_path>/<source_name>/records.jsonl
    追加写入，每行一条 JSON 记录。

    适合：
      - 开发 & 调试阶段
      - 数据量不大、不需要复杂查询的场景
    """

    def __init__(self, source_name: str, config: dict[str, Any] | None = None) -> None:
        super().__init__(source_name, config)
        cfg = get_config()
        base_path = Path(self.config.get("base_path", "") or cfg.local_storage_path)
        self._data_dir = base_path / source_name
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._records_file = self._data_dir / "records.jsonl"

    def save(self, records: list[dict[str, Any]], append: bool = True, **kwargs: Any) -> int:
        """
        保存记录到 JSON Lines 文件。

        :param records: 标准记录列表
        :param append:  True=追加，False=覆盖整个文件
        :returns:       写入的记录数
        """
        if not records:
            return 0
        mode = "a" if append else "w"
        try:
            with self._records_file.open(mode, encoding="utf-8") as f:
                for record in records:
                    f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except OSError as exc:
            raise StorageError(f"写入本地文件失败: {exc}") from exc
        return len(records)

    def load(self, limit: int | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        """
        读取所有记录。

        :param limit: 最多返回多少条（None=全部）
        """
        if not self._records_file.exists():
            return []
        records: list[dict] = []
        with self._records_file.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records[-limit:] if limit else records

    def clear(self, **kwargs: Any) -> None:
        """清空记录文件（保留目录）。"""
        if self._records_file.exists():
            self._records_file.unlink()

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def records_file(self) -> Path:
        return self._records_file
