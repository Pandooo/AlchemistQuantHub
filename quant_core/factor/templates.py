"""factor templates — 新建因子的骨架模板

DEFAULT_TEMPLATE 是 BaseFactor 风格的默认骨架, 用于 factor-construct / factor-standard skill
新建研究因子时的初始代码.

P5: research 路径下骨架来自这里; standard 入库后骨架不再可见 (代码即事实)。
"""

from __future__ import annotations


DEFAULT_TEMPLATE = """from quant_core.factor import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = \"{factor_code}\"
    factor_name = \"{factor_name}\"
    author = \"{author}\"
    version = \"{version}\"
    category = \"{category}\"
    market = \"{market}\"
    frequency = \"{frequency}\"
    description = \"{description}\"
    origin = \"{origin}\"
    dependencies = (
        Dependency(\"close\", window=20),
        Dependency(\"turnover_d\", window=20),
    )

    def calc(self, data):
        close = data[\"close\"]
        turnover = data[\"turnover_d\"]

        momentum = close.iloc[-1] / close.iloc[0] - 1.0
        avg_turnover = turnover.iloc[-20:].mean()
        return momentum * avg_turnover
"""


def render_default_template(
    *,
    factor_code: str,
    factor_name: str,
    author: str,
    category: str,
    market: str,
    frequency: str,
    description: str,
    version: str = "0.1.0",
    origin: str = "matrix_derived",
) -> str:
    """渲染 DEFAULT_TEMPLATE 为具体因子骨架代码 (单因子)。"""
    return DEFAULT_TEMPLATE.format(
        factor_code=factor_code,
        factor_name=factor_name,
        author=author,
        version=version,
        category=category,
        market=market,
        frequency=frequency,
        description=description,
        origin=origin,
    )


# ── 多因子模式 (单 factor.py 多 Factor 类) ──────────────────

MULTI_FACTOR_HEADER = """from quant_core.factor import BaseFactor, Dependency


"""

MULTI_FACTOR_CLASS_TEMPLATE = """class {class_name}(BaseFactor):
    factor_code = "{factor_code}"
    factor_name = "{factor_name}"
    author = "{author}"
    version = "{version}"
    category = "{category}"
    market = "{market}"
    frequency = "{frequency}"
    description = "{description}"
    origin = "{origin}"
    dependencies = (
        Dependency("close", window=20),
    )

    def calc(self, data):
        close = data["close"]
        # TODO: 实现 {factor_code} 计算逻辑
        return close.iloc[-1] / close.iloc[0] - 1.0


"""


def render_multi_factor_template(
    *,
    factor_specs: list[dict],
    author: str,
    market: str,
    version: str = "0.1.0",
    origin: str = "matrix_derived",
) -> str:
    """渲染多因子模板 (单 factor.py 内多 Factor 类).

    Args:
        factor_specs: list of dict, 每项含 class_name / factor_code / factor_name /
                      category / frequency / description [/ origin]. 主类 class_name 必须为 'Factor'.
                      每项可单独覆盖 origin, 否则用外层 origin 默认.
        author / market / version / origin: 全部 Factor 类共享 (origin 可被 spec 覆盖)

    Returns:
        多因子 factor.py 源码 (header + N 个 class 定义)
    """
    if not factor_specs:
        raise ValueError("factor_specs 不能为空")
    main_classes = [s for s in factor_specs if s.get("class_name") == "Factor"]
    if len(main_classes) != 1:
        raise ValueError(
            f"必须恰好一个主类命名为 'Factor' (主因子), 实际 {len(main_classes)} 个 "
            f"(class_names: {[s.get('class_name') for s in factor_specs]})"
        )

    # 主类排首, 其他按定义顺序
    ordered = sorted(factor_specs, key=lambda s: s.get("class_name") != "Factor")

    blocks = [MULTI_FACTOR_HEADER]
    for spec in ordered:
        blocks.append(MULTI_FACTOR_CLASS_TEMPLATE.format(
            class_name=spec["class_name"],
            factor_code=spec["factor_code"],
            factor_name=spec["factor_name"],
            author=author,
            version=version,
            category=spec["category"],
            market=market,
            frequency=spec.get("frequency", "D"),
            description=spec["description"],
            origin=spec.get("origin", origin),
        ))
    return "".join(blocks)
