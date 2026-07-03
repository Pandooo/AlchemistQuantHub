"""factor templates — 新建因子的骨架模板

DEFAULT_TEMPLATE 是 BaseFactor 风格的默认骨架, 用于 factor-construct / factor-standard skill
新建研究因子时的初始代码.

★ 字段定义实现详见 quant_core/factor/base.py (BaseFactor / Dependency / Mask / FieldMeta / PostProcess).
  factor.py 只通过 quant_core.factor 公开入口导入这些符号.

P5: research 路径下骨架来自这里; standard 入库后骨架不再可见 (代码即事实)。
"""

from __future__ import annotations


# Artifact commands:
#   None by default. If this factor accepts manual scheduling via
#   `--artifact COMMAND:VALUE`, document every accepted command/value here and
#   implement handle_artifacts() in the class below.

DEFAULT_TEMPLATE = '''from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse, Mask, PostProcess
from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK

# Artifact commands:
#   None by default. If this factor accepts manual scheduling via
#   `--artifact COMMAND:VALUE`, document every accepted command/value here and
#   implement handle_artifacts() in the Factor class.


class Factor(BaseFactor):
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
        Dependency("turnover_d", window=20),
    )

    # ★ Mask 过滤器 (可选, execute_factor 在 calc 前注入)
    # 把 ST / 停牌 / 涨跌停等 (date, symbol) 在 dep 中 NaN 化, calc 端无感知.
    # mask 字段不进 calc data dict, "left-join right 项" 仅写值不改 columns/index.
    # 默认空 tuple = 不做 mask. rule 支持: eq/ne/gt/lt/ge/le/isin/notna/isna 或 Callable.
    # applies_to=() = 全局; applies_to=("close",) = 仅 mask 该字段.
    masks = (
        # Mask(field="gild_cn_eq_stock_st_flag", rule="eq", value=1, name="st_excl"),
        # Mask(field="ricequant_cn_eq_stock_suspended_1d", rule="eq", value=1, name="suspend"),
    )

    # ★ 后处理管线 (可选, 由 FactorRunner 按 index 顺序执行, Web 前端可 toggle)
    # calc() 只算原始因子值, 不做中性化/标准化.
    # 空 tuple = 不做后处理.
    # 预定义步骤: WINSORIZE_3SIGMA / MAD_WINSORIZE_3SIGMA / NEUTRALIZE_INDUSTRY_DEMEAN(field) /
    #   NEUTRALIZE_INDUSTRY_GROUP_ZSCORE(field) / NEUTRALIZE_SIZE_OLS(field) / STANDARDIZE_ZSCORE / STANDARDIZE_RANK
    # 自定义: PostProcess(name, method, params, index)
    post_processing = (
        MAD_WINSORIZE_3SIGMA,
        STANDARDIZE_RANK,
    )

    # ★ Artifact 手工调度 hook (可选)
    # run_factor.py / factor_standard.cli 可传 `--artifact COMMAND:VALUE`.
    # 普通因子不需要覆盖此方法; 有模型训练/权重补齐/只推理等需求时, 先在文件顶部
    # Artifact commands 注释里声明 command/value 语义, 再取消注释并实现本 hook.
    # def handle_artifacts(self, request):
    #     if "train" in request.commands:
    #         years = request.commands["train"]
    #         # TODO: train checkpoints / write manifests / update progress logs
    #         return FactorArtifactResponse(
    #             skip_score=True,
    #             message=f"training done: {{','.join(years)}}",
    #             metrics={{"years": list(years)}},
    #         )
    #     return None

    def calc(self, data):
        # 若需 resample 元信息, 签名改为 calc(self, data, *, data_meta=None)
        close = data["close"]
        turnover = data["turnover_d"]

        momentum = close.iloc[-1] / close.iloc[0] - 1.0
        avg_turnover = turnover.iloc[-20:].mean()
        return momentum * avg_turnover
'''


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


# ── function 形态 (@factor_def 装饰器, XRQ 风格) ──────────────────

FUNCTION_FACTOR_TEMPLATE = '''from quant_core.factor import Dependency, factor_def
from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK

# function 形态: 纯函数收「逐 bar 只读窗口」返「当日截面 Series」。
# 位置参数按 dependencies 声明顺序一一对应 (或单一 data 参数收整包 dict)。
# 约束: 装饰器元数据 keyword 必须是 str 字面量或模块级常量 (StateIndex AST 可见);
# 需要 handle_artifacts hook 的因子请用 class 形态。个人算子: from ops.<user> import fn。


@factor_def(
    factor_code="{factor_code}",
    factor_name="{factor_name}",
    author="{author}",
    version="{version}",
    category="{category}",
    market="{market}",
    frequency="{frequency}",
    description="{description}",
    origin="{origin}",
    dependencies=(
        Dependency("close", window=20),
        Dependency("turnover_d", window=20),
    ),
    post_processing=(MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK),
)
def {fn_name}(close, turnover_d):
    """{description}"""
    # data 为窗口 DataFrame (window 行 × symbols 列); .iloc[-1] 取当日截面
    return close.iloc[-1] / close.iloc[0] - 1.0
'''


def render_function_factor_template(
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
    """渲染 FUNCTION_FACTOR_TEMPLATE 为装饰器因子骨架 (fn 名 = factor_code 小写)。"""
    return FUNCTION_FACTOR_TEMPLATE.format(
        factor_code=factor_code,
        factor_name=factor_name,
        author=author,
        version=version,
        category=category,
        market=market,
        frequency=frequency,
        description=description,
        origin=origin,
        fn_name=factor_code.lower(),
    )


# ── 多因子模式 (单 factor.py 多 Factor 类) ──────────────────

MULTI_FACTOR_HEADER = """from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse, PostProcess
from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK

# Artifact commands:
#   None by default. If any class in this file accepts manual scheduling via
#   `--artifact COMMAND:VALUE`, document every accepted command/value here and
#   implement handle_artifacts() on that class.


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
    # 如需 ST/停牌/涨跌停过滤, 在此声明 masks = (Mask(...), ...) — 见 base.py Mask dataclass.
    # 启用时需 `from quant_core.factor import Mask` 加到本文件顶部 import.
    post_processing = (
        MAD_WINSORIZE_3SIGMA,
        STANDARDIZE_RANK,
    )

    # Artifact 手工调度 hook (可选): 有训练/权重补齐/只推理需求时, 先在文件顶部
    # Artifact commands 注释里声明 command/value 语义, 再实现 handle_artifacts().
    # def handle_artifacts(self, request):
    #     if "train" in request.commands:
    #         values = request.commands["train"]
    #         return FactorArtifactResponse(skip_score=True, message=f"artifact done: {{','.join(values)}}")
    #     return None

    def calc(self, data):
        # 若需 resample 元信息, 签名改为 calc(self, data, *, data_meta=None)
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
