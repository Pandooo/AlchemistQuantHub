"""向后兼容转发层 — 真实实现已独立迁至 ``agent.skills.data.matrix.scripts.store``。"""

import importlib as _importlib

_target = _importlib.import_module("agent.skills.data.matrix.scripts.store")
globals().update({k: v for k, v in vars(_target).items() if k not in ("__name__", "__file__", "__package__", "__spec__", "__loader__")})
