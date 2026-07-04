"""render — settings.yaml 渲染 (deep_merge 覆盖链 + 生成头注释) 与 legacy 文本替换。

覆盖优先级 (低 → 高): example < project_config.settings_overlay
< profile.settings_overlay < [pool profile: secrets_overlay] < answers 层。
模块级仅标准库 — yaml 只在函数体内 import。
"""
from __future__ import annotations

GENERATED_HEADER = (
    "# 本文件由 `python -m AQH init` 生成 — 手工修改会在 `init --force` 重渲染时被覆盖\n"
    "# 键值语义注释见 config/settings.example.yaml (本文件为合并渲染产物, 不保留注释)\n"
    "# 加载优先级: 环境变量 AQH__SECTION__KEY > settings.yaml > settings.example.yaml\n"
)


def deep_merge(base: dict, *overlays: dict) -> dict:
    """递归字典合并: overlay 覆盖 base; dict 对 dict 递归, 其余类型整值替换。不改入参。"""
    out = dict(base or {})
    for overlay in overlays:
        for key, val in (overlay or {}).items():
            if isinstance(val, dict) and isinstance(out.get(key), dict):
                out[key] = deep_merge(out[key], val)
            else:
                out[key] = val
    return out


def render_settings(example_text: str, overlays: list, answers_overlay: dict) -> str:
    """example yaml + overlay 链 + answers 层 → settings.yaml 文本 (带生成头注释)。"""
    import yaml  # venv 内 (settings 步在 venv 步之后)

    base = yaml.safe_load(example_text) or {}
    merged = deep_merge(base, *overlays, answers_overlay)
    body = yaml.safe_dump(merged, allow_unicode=True, sort_keys=False, default_flow_style=False)
    return GENERATED_HEADER + body


def legacy_render(example_text: str, user: str, pool: str) -> str:
    """--no-cloud 离线模式: cp example + 文本替换 user / remote (沿 I1 init_cmd 原语义)。"""
    text = example_text.replace("user: panyue", f"user: {user}")
    text = text.replace('remote: ""', f'remote: "{pool}"')
    return text
