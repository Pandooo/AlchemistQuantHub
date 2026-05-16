# model 域端到端验证

> 位置说明: 项目顶层 `tests/` 被 .gitignore 排除 (历史决策), 本目录是 model 域专属测试.

## 运行

```bash
cd ~/Projects/AlchemistQuantHub
.venv/bin/pytest model/_e2e_tests/test_model_e2e.py -v
```

## 覆盖

23 个 fixture / 测试函数, 覆盖 quant_core.model 与 quant_core.scorer / experience 全链路:

| 域 | 测试 |
|---|---|
| BaseModel + validate | `test_basemodel_validate` / `test_basemodel_missing_semantics_fails` |
| ModelRunner 4 stage | `test_modelrunner_with_stub_factor_loader` (注入合成数据) |
| scorer.transform | `test_transform_zscore` / `test_transform_rank` / `test_transform_raw` |
| LinearScorer.score_panel | `test_linear_scorer_fit_score_panel` (last + walk_forward) |
| TreeScorer / NNScorer | `test_tree_scorer_sklearn` / `test_nn_scorer_sklearn` |
| CombineScorer 4 method | `test_combine_scorer_equal_weight` / `_ic_weighted` |
| forward_returns 公共 | `test_compute_forward_returns` |
| write_hyperparameters AST | `test_write_hyperparameters_roundtrip` |
| ModelRegistry 大小写 | `test_model_registry_case_insensitive` |
| ExperienceStore + Retriever | `test_experience_store_and_retrieve` |
| peer_delta_ic_top3 计算 | `test_peer_delta_logic` |

## 真实数据端到端跑通清单 (venv 内手动)

合成数据测试不能覆盖真实 matrix / FactorRegistry, 以下手动验证清单 (有真实数据时跑):

```bash
# 1. spec validate
.venv/bin/python3 agent/skills/model/spec/scripts/validate_model_spec.py \
    model/research/panyue/example_linear_combo/SPEC.md

# 2. scaffold (重新渲染验证模板与 SPEC 解析对得上)
.venv/bin/python3 agent/skills/model/construct/scripts/scaffold_model.py \
    model/research/panyue/example_linear_combo/SPEC.md \
    --output /tmp/scaffolded.py --force
diff /tmp/scaffolded.py model/research/panyue/example_linear_combo/exploration/model.py

# 3. CP0/1/2 (FactorRegistry 含真实 standard factors 时不 skip)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/construct/scripts/run_checkpoints.py \
    model/research/panyue/example_linear_combo/exploration/model.py \
    --round-dir model/research/panyue/example_linear_combo/rounds/r1/

# 4. train (LinearScorer + SearchRunner + write_hyperparameters)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/train/scripts/run_train.py \
    model/research/panyue/example_linear_combo/exploration/model.py \
    --train-start 2018-01-01 --train-end 2022-12-31 \
    --search-space agent/skills/model/train/scripts/example_space.yaml \
    --output-dir model/research/panyue/example_linear_combo/rounds/r1/

# 4b. rolling train (滚动训练, 可选)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/train/scripts/run_rolling_train.py \
    model/research/panyue/example_linear_combo/exploration/model.py \
    --train-start 2018-01-01 --train-end 2022-12-31 \
    --window-months 24 --step-months 6 \
    --output-dir model/research/panyue/example_linear_combo/rounds/r1/

# 5. evaluate (自动跑 sanity_check + charts)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/evaluate/scripts/run_evaluate.py \
    model/research/panyue/example_linear_combo/exploration/model.py \
    --start 2023-01-01 --end 2024-12-31 \
    --horizons 1,5,21 --universe UNIV.A_ALL \
    --output-dir model/research/panyue/example_linear_combo/rounds/r1/

# 5b. Phase B simple (top_k 等权 PnL)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/evaluate/scripts/run_phase_b.py \
    model/research/panyue/example_linear_combo/exploration/model.py \
    --start 2023-01-01 --end 2024-12-31 \
    --top-k 50 --rebalance-freq M \
    --output-dir model/research/panyue/example_linear_combo/rounds/r1/

# 6. align 5 check
PYTHONPATH=. .venv/bin/python3 agent/skills/model/align/scripts/run_align.py \
    --spec model/research/panyue/example_linear_combo/SPEC.md \
    --model-path model/research/panyue/example_linear_combo/exploration/model.py \
    --round-dir model/research/panyue/example_linear_combo/rounds/r1/ \
    --mode pre-standard

# 7. standard 入库 (8 步 + 9 项 verify)
PYTHONPATH=. .venv/bin/python3 agent/skills/model/standard/scripts/standardize_model.py \
    --model-path model/research/panyue/example_linear_combo/exploration/model.py \
    --version v1 \
    --round-dir model/research/panyue/example_linear_combo/rounds/r1/

# 8. 验证 cache 第三层 + catalog 派生
ls -la .data/cache/model/momentum_x_volatility/example_linear_combo/
cat model/catalog.yaml
```

## sandbox 跳过策略

- 缺 pandas: 所有 fixtures 与依赖 fixture 的测试自动 skip (`pytest.importorskip`)
- 缺 sklearn: TreeScorer / NNScorer / LinearScorer.fit 相关测试 skip
- 缺 scipy: ic_weighted CombineScorer 测试 skip

sandbox 内 `pytest --collect-only tests/test_model_e2e.py` 应仍 collect 全部 19 testfn.
