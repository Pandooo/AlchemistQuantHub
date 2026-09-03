"""aliyuncs H20 镜像的窄路径 stdlib 兼容层。

当前镜像的 Alibaba CUDA torch 绑定 CPython 3.10，而 AQH matrix 路径只命中一个
3.11 stdlib 新名：``datetime.UTC``。CPython 3.11 将它定义为 ``timezone.utc`` 的
别名；这里仅在旧解释器缺失时补同一对象，不修改任何数值、随机数或 GPU 语义。
"""

from __future__ import annotations

import datetime

UTC_SHIM_APPLIED = not hasattr(datetime, "UTC")
if UTC_SHIM_APPLIED:
    datetime.UTC = datetime.timezone.utc  # type: ignore[attr-defined]  # noqa: UP017
