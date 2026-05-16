"""端到端验证 model 域 (venv pytest, 合成数据不依赖 matrix).

跑法:
    .venv/bin/pytest tests/test_model_e2e.py -v

覆盖:
- BaseModel + validate_model 接口完整性
- ModelRunner 4 stage 跑通 (用 stub factor_loader 注入合成 pd.DataFrame)
- LinearScorer.fit + score_panel (last + walk_forward)
- TreeScorer / NNScorer / CombineScorer 全 fit/score/score_panel 跑通
- scorer.transform (zscore / rank / raw)
- write_hyperparameters AST roundtrip (read → write → read)
- factor.forward_returns.compute_forward_returns 与 FactorRunner 内部一致
- ModelRegistry.discover + load 大小写不敏感
- ExperienceStore + ExperienceRetriever 三级结构

sandbox 缺 pandas / sklearn 时跳过对应测试.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")


# ── fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def synth_factor_panel():
    """合成 60 期 × 30 资产 因子值 panel (固定 seed 可复现)."""
    np.random.seed(42)
    dates = pd.date_range("2024-01-01", periods=60, freq="B")
    symbols = [f"S{i:03d}" for i in range(30)]
    return pd.DataFrame(np.random.randn(60, 30), index=dates, columns=symbols)


@pytest.fixture
def synth_returns(synth_factor_panel):
    """合成 returns matrix (与 factor panel 同 index/columns)."""
    np.random.seed(123)
    return pd.DataFrame(
        np.random.randn(60, 30) * 0.02,
        index=synth_factor_panel.index,
        columns=synth_factor_panel.columns,
    )


@pytest.fixture
def two_factor_dict(synth_factor_panel):
    """模拟 2 个 source factor (MOM_20 + VOL_60)."""
    np.random.seed(7)
    f1 = synth_factor_panel
    f2 = pd.DataFrame(
        np.random.randn(*f1.shape), index=f1.index, columns=f1.columns
    )
    return {"MOM_20": f1, "VOL_60": f2}


# ── BaseModel / validate_model ─────────────────────────────────────────────


def test_basemodel_validate():
    from quant_core.model import BaseModel, ModelFactorDep, validate_model

    class GoodModel(BaseModel):
        model_code = "GOOD"
        model_name = "测试 model"
        author = "test"
        version = "0.1.0"
        category = "test"
        market = "cn_eq"
        frequency = "daily"
        description = "测试"
        theme = "momentum"
        sub_logic = "trend"
        variable_classes = ("price",)
        factor_structure = "linear"
        factor_dependencies = (ModelFactorDep("MOM_20", normalize="rank"),)

        def predict(self, factors, data=None):
            return factors["MOM_20"]

    ok, errs = validate_model(GoodModel)
    assert ok, errs
    assert GoodModel.semantics_signature() == ("momentum", "trend", frozenset({"price"}), "linear")


def test_basemodel_missing_semantics_fails():
    from quant_core.model import BaseModel, ModelFactorDep, validate_model

    class BadModel(BaseModel):
        model_code = "BAD"
        model_name = "bad"
        author = "test"
        version = "0.1.0"
        category = "test"
        market = "cn_eq"
        frequency = "daily"
        description = "bad"
        # theme / sub_logic / variable_classes / factor_structure 全空
        factor_dependencies = (ModelFactorDep("X"),)

        def predict(self, factors, data=None):
            return factors["X"]

    ok, errs = validate_model(BadModel)
    assert not ok
    assert any("theme" in e for e in errs)
    assert any("variable_classes" in e for e in errs)


# ── ModelRunner stage 完整性 ───────────────────────────────────────────────


def test_modelrunner_with_stub_factor_loader(two_factor_dict, synth_returns):
    """注入 stub factor_loader → ModelRunner 4 stage 跑完."""
    from quant_core.model import BaseModel, ModelFactorDep, ModelRunner

    class StubModel(BaseModel):
        model_code = "STUB"
        model_name = "stub"
        author = "test"
        version = "0.1.0"
        category = "test"
        market = "cn_eq"
        frequency = "daily"
        description = "stub"
        theme = "momentum"
        sub_logic = "trend"
        variable_classes = ("price",)
        factor_structure = "linear"
        factor_dependencies = (
            ModelFactorDep("MOM_20", normalize="rank"),
            ModelFactorDep("VOL_60", normalize="zscore"),
        )

        def predict(self, factors, data=None):
            return 0.6 * factors["MOM_20"] - 0.4 * factors["VOL_60"]

    def loader(code, version):
        return two_factor_dict[code]

    runner = ModelRunner(model_class=StubModel, factor_loader=loader)
    result = runner.run(
        start="2024-01-01", end="2024-12-31",
        horizons=(1, 5, 20),
        returns=synth_returns,
    )
    assert result.metrics.get("evaluator") == "ic_score"
    assert set(result.source_factor_values.keys()) == {"MOM_20", "VOL_60"}
    assert all(h in result.ic for h in (1, 5, 20))
    assert all(h in result.peer_delta_ic_top3 for h in (1, 5, 20))


# ── scorer.transform ───────────────────────────────────────────────────────


def test_transform_zscore(synth_factor_panel):
    from quant_core.scorer.transform import transform
    z = transform(synth_factor_panel, "zscore")
    # zscore 后每行均值 ≈ 0
    assert z.shape == synth_factor_panel.shape
    assert abs(z.mean(axis=1).mean()) < 1e-6


def test_transform_rank(synth_factor_panel):
    from quant_core.scorer.transform import transform
    r = transform(synth_factor_panel, "rank")
    assert r.shape == synth_factor_panel.shape
    # rank pct → 每行 max 应接近 1, min 接近 0
    assert (r.max(axis=1) <= 1.0 + 1e-9).all()
    assert (r.min(axis=1) >= 0.0 - 1e-9).all()


def test_transform_raw(synth_factor_panel):
    from quant_core.scorer.transform import transform
    raw = transform(synth_factor_panel, "raw")
    pd.testing.assert_frame_equal(raw, synth_factor_panel)


# ── LinearScorer.score_panel ────────────────────────────────────────────────


def test_linear_scorer_fit_score_panel(two_factor_dict, synth_returns):
    sklearn = pytest.importorskip("sklearn")
    from quant_core.scorer.linear_scorer import LinearScorer

    s = LinearScorer()
    s.fit(two_factor_dict, synth_returns)
    panel_last = s.score_panel(two_factor_dict, coef_mode="last")
    assert panel_last.shape[1] == 30
    panel_wf = s.score_panel(two_factor_dict, coef_mode="walk_forward")
    assert panel_wf.shape[1] == 30


# ── TreeScorer / NNScorer / CombineScorer ───────────────────────────────────


def test_tree_scorer_sklearn(two_factor_dict, synth_returns):
    pytest.importorskip("sklearn")
    from quant_core.scorer.tree_scorer import TreeScorer

    s = TreeScorer(max_depth=3, n_estimators=20)
    s.fit(two_factor_dict, synth_returns)
    panel = s.score_panel(two_factor_dict)
    assert panel.shape[1] == 30
    assert s._last_coef is not None


def test_nn_scorer_sklearn(two_factor_dict, synth_returns):
    pytest.importorskip("sklearn")
    from quant_core.scorer.nn_scorer import NNScorer

    s = NNScorer(hidden_units=(16,), max_iter=50)
    s.fit(two_factor_dict, synth_returns)
    panel = s.score_panel(two_factor_dict)
    assert panel.shape[1] == 30


def test_combine_scorer_equal_weight(two_factor_dict, synth_returns):
    from quant_core.scorer.combine_scorer import CombineScorer

    s = CombineScorer(method="equal_weight")
    s.fit(two_factor_dict, synth_returns)
    panel = s.score_panel(two_factor_dict)
    assert panel.shape == (60, 30)
    assert s._last_coef["MOM_20"] == pytest.approx(0.5)


def test_combine_scorer_ic_weighted(two_factor_dict, synth_returns):
    pytest.importorskip("scipy")
    from quant_core.scorer.combine_scorer import CombineScorer

    s = CombineScorer(method="ic_weighted")
    s.fit(two_factor_dict, synth_returns)
    assert abs(s._last_coef.abs().sum() - 1.0) < 1e-6


# ── forward_returns 公共函数 ────────────────────────────────────────────────


def test_compute_forward_returns(synth_returns):
    from quant_core.factor.forward_returns import compute_forward_returns
    close = (1 + synth_returns).cumprod() * 100  # 合成 close
    fr = compute_forward_returns(close, horizons=(1, 5, 20))
    assert set(fr.keys()) == {1, 5, 20}
    assert fr[1].shape == close.shape
    # forward return 末尾 N 行应该 NaN (shift(-h))
    assert fr[5].iloc[-5:].isna().all().all()


# ── hyperparameters AST roundtrip ───────────────────────────────────────────


def test_write_hyperparameters_roundtrip(tmp_path):
    from quant_core.model import read_hyperparameters, write_hyperparameters

    model_py = tmp_path / "model.py"
    model_py.write_text("""\
from quant_core.model import BaseModel, ModelFactorDep

class M(BaseModel):
    model_code = "M"
    model_name = "x"
    author = "t"
    version = "0.1.0"
    category = "c"
    market = "cn_eq"
    frequency = "daily"
    description = "x"
    theme = "momentum"
    sub_logic = "trend"
    variable_classes = ("price",)
    factor_structure = "linear"
    factor_dependencies = (ModelFactorDep("F"),)
    hyperparameters = {"weights": {"F": 0.5}}

    def predict(self, factors, data=None):
        return factors["F"]
""", encoding="utf-8")

    hp = read_hyperparameters(model_py)
    assert hp == {"weights": {"F": 0.5}}

    write_hyperparameters(model_py, {"weights": {"F": 0.8, "G": 0.2}, "alpha": 1.0})
    hp2 = read_hyperparameters(model_py)
    assert hp2["weights"] == {"F": 0.8, "G": 0.2}
    assert hp2["alpha"] == 1.0


# ── ModelRegistry 大小写不敏感 ─────────────────────────────────────────────


def test_model_registry_case_insensitive(tmp_path, monkeypatch):
    """ModelRegistry.discover 用目录名 (snake), load 用 UPPER_SNAKE 也找得到."""
    from quant_core.model.registry import ModelRegistry

    research = tmp_path / "model_research"
    code_dir = research / "tester" / "my_test_model" / "exploration"
    code_dir.mkdir(parents=True)
    (code_dir / "model.py").write_text("""\
from quant_core.model import BaseModel, ModelFactorDep

class MyTestModel(BaseModel):
    model_code = "MY_TEST_MODEL"
    model_name = "test"
    author = "tester"
    version = "0.1.0"
    category = "test"
    market = "cn_eq"
    frequency = "daily"
    description = "test"
    theme = "momentum"
    sub_logic = "trend"
    variable_classes = ("price",)
    factor_structure = "linear"
    factor_dependencies = (ModelFactorDep("X"),)
    def predict(self, factors, data=None):
        return factors["X"]
""", encoding="utf-8")

    reg = ModelRegistry(research_root=research, catalog_path=tmp_path / "catalog.yaml")
    cls = reg.load("MY_TEST_MODEL", layer="research")  # UPPER
    assert cls.model_code == "MY_TEST_MODEL"
    cls2 = reg.load("my_test_model", layer="research")  # lower
    assert cls2.__name__ == cls.__name__


# ── ExperienceStore + Retriever ─────────────────────────────────────────────


def test_experience_store_and_retrieve(tmp_path):
    """走 main API (与 factor 域 experience skill 共用底座):
    ExperienceStore(root, domain).ensure_structure(user) +
    ExperienceRetriever(store).retrieve(user, phase, concern, max_results, cross_user).
    """
    from quant_core.experience import ExperienceStore, ExperienceRetriever

    store = ExperienceStore(root=tmp_path, domain="model")
    store.ensure_structure("t")
    assert (tmp_path / "model/t/entries").exists()
    assert (tmp_path / "model/t/factors").exists()  # main API 默认子目录名
    assert (tmp_path / "model/t/SUMMARY.md").exists()

    # 用 main 的 yaml frontmatter 格式 (search 按 tag + keywords 字段评分)
    entry = tmp_path / "model/t/entries/lesson1.md"
    entry.write_text(
        "---\n"
        "tag: momentum_linear\n"
        "category: 成功经验\n"
        "keywords: [momentum, linear, LinearScorer]\n"
        "---\n\n"
        "# 经验 1\n\nLinearScorer 在 trend 主题表现好.",
        encoding="utf-8",
    )
    r = ExperienceRetriever(store=store)
    hits = r.retrieve(user="t", phase="spec", concern="momentum linear", max_results=3)
    assert len(hits) >= 1
    assert hits[0]["tag"] == "momentum_linear"
    assert hits[0]["title"] == "经验 1"


# ── peer_delta_ic_top3 计算 ────────────────────────────────────────────────


def test_peer_delta_logic():
    from quant_core.model.runner import _compute_peer_delta

    ic_model = {
        1: {"ic_mean": 0.05},
        5: {"ic_mean": 0.06},
    }
    ic_source = {
        "F1": {1: {"ic_mean": 0.03}, 5: {"ic_mean": 0.04}},
        "F2": {1: {"ic_mean": 0.025}, 5: {"ic_mean": 0.035}},
        "F3": {1: {"ic_mean": 0.02}, 5: {"ic_mean": 0.03}},
        "F4": {1: {"ic_mean": 0.015}, 5: {"ic_mean": 0.025}},
    }
    delta = _compute_peer_delta(ic_model, ic_source, horizons=(1, 5))
    # top3 of F1/F2/F3/F4 = F1, F2, F3 → mean = (0.03+0.025+0.02)/3 ≈ 0.025
    # peer_delta[1] = 0.05 - 0.025 = 0.025
    assert delta[1] == pytest.approx(0.025, abs=1e-6)
    assert delta[5] == pytest.approx(0.06 - (0.04 + 0.035 + 0.03) / 3, abs=1e-6)
