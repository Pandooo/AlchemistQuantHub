# factor_swing_r5 Standalone — TEST_PY004 双策略

> 上游: [[../SPEC.md|factor_swing_reversal SPEC v0.5.0]] · [[../../factor_swing_ew3/SPEC.md|factor_swing_ew3 SPEC v1.0.0]] · 底本: [[../../factor_momentum_tracking/standalone/factor_momentum_r12.py|factor_momentum_r12.py (TEST_PY003)]]

factor_swing_reversal 研究线两个 standard 定版策略的实盘落地脚本 (单文件双引擎)。
零 AQH 依赖 (pandas 1.x + numpy + sqlalchemy + cx_Oracle), 数据源 = 实盘因子目录
(FACTOR_ROOT) + Wind Oracle, 落库 MKT.CN_EQ_INDEX_MEMBERS。

| alias (落库 INDEX_CODE, 后缀 W10 = 周度微调 10%, 沿 TEST_PY003 惯例; RWPD 窗口=20 不进 alias) | engine | 对应 standard 包 | 策略 |
|---|---|---|---|
| `TEST_PY004_TRI_300_W10` | TRI | factor_swing_reversal/v1 (FSR_300_TRI_VOTE2_K15_W20) | 三信号融合 (ICCALMAR+RAWNAV/EXNAV 摆动, ≥2票过滤) → IC加权共识 top30 + W10 |
| `TEST_PY004_EW3_300_W10` | EW3 | factor_swing_ew3/v1 (FSR_300_EW3_K15_W20) | 三腿等权 (R12 动量 / EXNAV RGM 相位切换+Hveto / RAWNAV XS 反转), 腿级共识+W10 swap, 持仓层 1/3 合并月末再平衡 |

## 与 TEST_PY003 (R12) 底本的差异

- **新增 §4A**: RWPD 摆动检测 + 因子多头净值序列构造 (每次运行全量重算, main [5.5] 步,
  ~10-30s; PIT 由 confirmed_at 保证) + TRI_VOTE2 三信号融合打分
- **新增 §4B**: EW3 三腿引擎 (腿级选因子/共识/swap, 持仓层合并归一输出;
  swap 用研究版语义 freed=n_swap/N 不归一保持漂移)
- **live 状态扩展**: EW3 的 state[alias].legs 持久化 per-leg (frozen/target/last_signal)
- **close 加载提前量**: 2 年 → 3 年 (SERIES_BUFFER_YEARS, 序列 warm-up)
- 其余 (staleness 水位 / live 状态机 / pending-executed 落库口径 / 因子注册表) 与底本
  逐行一致, 底本的运维修复全部继承
- 共识权重: 两引擎均为 |过去 LB 月 IC 均值| (FSR SPEC.4.6 口径, 非 TEST_PY003 的
  |blend_calmar 分|) — 与 research/standard 版数值对齐口径一致

## 用法

```bash
# 全量历史回算 (双策略)
python factor_swing_r5.py --mode full --start 2020-01-01

# 只跑单个策略
python factor_swing_r5.py --mode full --universes TRI_300_W10

# 增量定时 (cron 每4h)
python factor_swing_r5.py --mode live

# 水位检查
python factor_swing_r5.py --mode live --dry-run
```

部署配置改 §0 (FACTOR_ROOT / WIND_DSN / OUTPUT_DSN); 状态文件 fsr_tri_state.json,
日志 factor_swing_r5.log (脚本同目录)。

## 验证状态 (2026-07-07)

- 语法 + 合成数据双引擎冒烟通过 (TRI 打分 / EW3 三腿月末链路+合并归一 / frac_down /
  周末缺截面安全跳过)
- research 侧数值对齐事实源: TRI = rounds/r5 (42.1%/2.13); EW3 = factor_swing_ew3
  rounds/r1 (39.9%/2.12/-16.9%), 单腿等价性 trades 1092/1092
- ⚠ 未在实盘数据环境 (FACTOR_ROOT + Wind) 联调 — 部署时先 `--mode full --dry-run`
  验水位, 再 full 模式与 research 回测抽样比对月末选因子
