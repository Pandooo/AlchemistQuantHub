# US ABCM r2 — 阿里云 2×H20 部署运行手册

> 目标：只训练 weekly 等价路径 us_abcm_r2_r3_aligned；2019 为冷启动预滚年，2020–2026 为正式发布年。  
> 远端代码事实源：ECS 与 GPU Pod 统一使用 /lakebase/panyue/aqh。  
> 本轮数据：FMP raw 事实源固定在 /lakebase/data/raw/fmp，个人 overlay 以相对 symlink 接入；ECS class-first matrix 写个人 /lakebase/panyue/aqh-data/matrix。  
> 本文只记录稳定部署契约；一次性的网络、MFA、Pod 重建或 PolarFS 波动只留当次日志。

## 训练契约

- 路径：weekly，一条 variant us_abcm_r2_r3_aligned；不得带 daily、intraday 或 Stage2。
- seeds：990203、3407、1729、1447、42。
- 年链：每个 seed 严格按 2019→2026 串行；2019 clean-start，后续年份只承接上一年同 seed。
- 正式发布：只允许 2020–2026，2019 serving 仅作内部预滚审计。
- 模型训练输入仍是以下 7 个动态 FMP matrix；另有 1 个官方 calendar 支持 matrix，只定义公共 session 轴，不进入 `d_in`。上市日期仅作审计信息，不得作为 eligibility 硬门。

| 角色 | matrix |
|---|---|
| 支持 calendar（不进模型） | fmp_us_all_market_trading_calendar_1d_is_open |
| high | fmp_us_acs_eod_1d_high |
| open | fmp_us_acs_eod_1d_open |
| low | fmp_us_acs_eod_1d_low |
| close | fmp_us_acs_eod_1d_close |
| vwap | fmp_us_acs_eod_1d_vwap |
| volume | fmp_us_acs_eod_1d_volume |
| marketCap | fmp_us_acs_mkt_cap_1d_market_cap |

8 项都必须满足 canonical 目录式 store、双 index ann_date/biz_date、覆盖起点不晚于 2006-01-04、水位不早于 2026-07-08。正式门要求 2006–2026 每年 8/8 分区存在且非空；2006-01-01～2026-07-08 官方 calendar 恰为 5,159 个 session；7 张训练输入 index 精确等于 calendar 限制轴；EOD 六张 columns 一致，marketCap 保留自身 symbol 列。run_r2_aliyun.sh 会重新核验 refilter audit + 原始 tar，再跑 trainer data-preflight 与 validate_required_matrices.py 全水位扫描；抽样 DQ 不能通过训练门。

## 稳定访问与写入边界

1. 通过 auto-compute:aliyuncs 的持久 PTY 完成 MFA，进入资产 launch-advisor-20260626。
2. 已知目标 Pod 时直接使用 `gpu --pod sample-test-deploy-test-7b4cd7d77c-sk92v`，不先查列表；只有精确 Pod 确认已失效时才显式走 discover 并重新核验。
3. 进入 demo container 后确认 /lakebase/panyue/aqh 与 /lakebase/panyue/aqh-data 均可见，并确认恰好两张 H20。
4. ECS 与 Pod 都从 /lakebase/panyue/aqh 使用同一份代码，并通过相对链接 ../aqh-data 消费同一份个人数据。
5. 禁止上传本地 matrix。`/lakebase/data` 默认只读；本轮用户明确批准的唯一写例外是由注册 FMP pipeline 刷新 `/lakebase/data/raw/fmp/us_exchange_calendar` 与冻结 7,681 候选的 `us_acs_info` 字段，禁止写其他共享源、其他用户目录或 Pod 临时盘。

当前精确 Pod 入口由 aliyuncs 持久 PTY 驱动：

    .venv/bin/python3 agent/skills/compute/aliyuncs/scripts/bastion.py \
      gpu --pod sample-test-deploy-test-7b4cd7d77c-sk92v --remote panyue

若精确入口失效，先保留当次证据，再显式使用 `gpu --discover`；不把 Pod 列表权限当成 exec 权限的前置条件。

## 代码包与数据链接

代码上传范围应是可运行的最小 AQH 代码包，至少包含 config、quant_core、matrix、factor/panyue/us_abcm_research 及项目依赖声明；不得携带 .data、既有 rounds/r2 产物或本地私密 config/settings.yaml。数据只上传白名单 FMP raw（年度 EOD/mkt_cap parquet、info snapshot 与必要元数据），明确排除 _symbol_cache、_state*.json、无关 FMP 数据集及本地 matrix。

ECS 和 Pod 的个人项目目录采用同一个相对数据链接：

    cd /lakebase/panyue/aqh
    ln -s ../aqh-data .data

在 ECS 与 Pod 中该链接必须原样显示为 ../aqh-data，解析后必须恰好是个人数据根：

    cd /lakebase/panyue/aqh
    test "$(readlink .data)" = "../aqh-data"
    test "$(readlink -f .data)" = "/lakebase/panyue/aqh-data"

如果 .data 已存在但不满足以上条件，先停止部署并人工核对；不得由自动脚本删除或覆盖未知目录。

先在 ECS 用注册管线刷新方案 1 raw；脚本不执行 clean/delete，`us_acs_info` 精确冻结既有 7,681 个 symbol：

    cd /lakebase/panyue/aqh
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
    RAW_LOG_ROOT=logs/us_abcm_scheme1_raw/runs
    RAW_LOG_DIR="${RAW_LOG_ROOT}/${RUN_ID}"
    mkdir -p "${RAW_LOG_ROOT}"
    mkdir "${RAW_LOG_DIR}"  # 已存在即失败，禁止复用或覆盖旧 run
    nohup env \
      PY_BIN=/root/.venvs/aqh-cpu/bin/python \
      US_ABCM_SCHEME1_RAW_LOG_DIR="${RAW_LOG_DIR}" \
      bash factor/panyue/us_abcm_research/cloud_deploy/prepare_fmp_scheme1_aliyun.sh \
      > "${RAW_LOG_DIR}/launcher.log" 2>&1 </dev/null &

每次启动或重试都必须生成新的 `RUN_ID`，使 `US_ABCM_SCHEME1_RAW_LOG_DIR` 始终落在 `logs/us_abcm_scheme1_raw/runs/<run_id>`；不得复用旧目录或覆盖既有日志。

raw 合约通过后，在 ECS 按 `calendar → close → 其余 EOD → marketCap` 顺序强制全量构建 8 张 matrix（单写者，不并发重复扫描 raw）：

    cd /lakebase/panyue/aqh
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
    MATRIX_LOG_ROOT=logs/us_abcm_matrix_build/runs
    MATRIX_LOG_DIR="${MATRIX_LOG_ROOT}/${RUN_ID}"
    mkdir -p "${MATRIX_LOG_ROOT}"
    mkdir "${MATRIX_LOG_DIR}"  # 已存在即失败，禁止复用或覆盖旧 run
    nohup env \
      PY_BIN=/root/.venvs/aqh-cpu/bin/python \
      US_ABCM_SCHEME1_MATRIX_LOG_DIR="${MATRIX_LOG_DIR}" \
      bash factor/panyue/us_abcm_research/cloud_deploy/build_fmp_matrices_aliyun.sh \
      > "${MATRIX_LOG_DIR}/master.log" 2>&1 </dev/null &

每次启动或重试都必须生成新的 `RUN_ID`，使 `US_ABCM_SCHEME1_MATRIX_LOG_DIR` 始终落在 `logs/us_abcm_matrix_build/runs/<run_id>`；不得复用旧目录或覆盖既有日志。运行中该目录的 `build.exitcode` 为 255；每张完成后写入 `markers/<matrix>.done`，全部完成后 exitcode=0 并生成 `build.complete`。启动器会验证个人 overlay、唯一 `/lakebase` systemd 挂载、EOD/mkt_cap/calendar 各 22 个年度 parquet及 calendar sidecar，并要求构建期间 `NRestarts` 不增长。

构建完成后在 ECS 跑 class↔md↔store 对齐、全水位 DQ 与 trainer data-preflight：

    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
    GATE_LOG_ROOT=logs/us_abcm_data_gates/runs
    GATE_LOG_DIR="${GATE_LOG_ROOT}/${RUN_ID}"
    mkdir -p "${GATE_LOG_ROOT}"
    mkdir "${GATE_LOG_DIR}"  # 已存在即失败，禁止复用或覆盖旧 run
    nohup env \
      PY_BIN=/root/.venvs/aqh-cpu/bin/python \
      US_ABCM_SCHEME1_GATE_LOG_DIR="${GATE_LOG_DIR}" \
      US_ABCM_SCHEME1_GATE_REPORT_ROOT="${GATE_LOG_DIR}/reports" \
      bash factor/panyue/us_abcm_research/cloud_deploy/run_fmp_data_gates_aliyun.sh \
      > "${GATE_LOG_DIR}/master.log" 2>&1 </dev/null &

每次启动或重试都必须生成新的 `RUN_ID`，使 gate 日志与 align/DQ 报告分别落在 `logs/us_abcm_data_gates/runs/<run_id>` 及其 `reports/` 子目录；不得复用旧目录或覆盖既有日志。只有当次 `gates.run_id` 与 `gates.complete` 中的 run_id 一致、`gates.complete.state=COMPLETE`、`gates.exitcode=0`、raw contract/refilter audit/对齐报告通过、DQ `training_gate_passed=true`，且 ECS Lakebase `NRestarts` 从启动时实际基线（本轮已知 3）未增长，才可进入 GPU Pod。`gates.complete` 在每次启动时会原子覆盖为 RUNNING，失败时覆盖为 FAILED，不得用历史 COMPLETE 判断当次状态。

## Python 3.10 / H20 环境

复用镜像自带 Alibaba PyTorch 2.3.0.3.post1+cu121 与 CUDA 12.1；个人 venv 必须启用 system-site-packages，不得重装 torch。

    cd /lakebase/panyue/aqh
    python3 -m venv --system-site-packages .venv
    .venv/bin/python3 -m pip install \
      numpy==1.26.4 pandas==2.2.3 pyarrow==18.1.0 \
      PyYAML==6.0.2 pytest==8.3.5 SQLAlchemy==2.0.49

sitecustomize.py 只为 Python 3.10 提供 datetime.UTC 等价别名，不改变 numpy、pandas、torch 或训练数值语义。启动器会 fail-closed 校验 Python、venv prefix、包版本、torch/CUDA 版本、sitecustomize 来源以及两张 GPU 型号。

将无密钥部署配置安装为远端运行配置：

    cp factor/panyue/us_abcm_research/cloud_deploy/settings.aliyuncs.yaml \
      config/settings.yaml

启动器要求两份文件逐字节一致，防止误用本地数据库、OSS 或数据源密钥配置。

## 两张 H20 的静态分配

| GPU / worker | seed 年链 |
|---|---|
| GPU0 worker0 | 990203、1729 |
| GPU0 worker1 | 1447 |
| GPU1 worker0 | 3407 |
| GPU1 worker1 | 42 |

每个 worker 内 max-parallel=1；同一 seed 的 2019→2026 不拆给不同 worker。四个 seed 集互斥，避免重复写 checkpoint，也避免未显式绑卡时所有进程落到 GPU0。

## 启动

每次正式启动或重试先创建全新的运行目录，因为 shell 会在脚本启动前打开重定向目标：

    cd /lakebase/panyue/aqh
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
    GPU_RUN_ROOT=logs/us_abcm_gpu/runs
    GPU_RUN_DIR="${GPU_RUN_ROOT}/${RUN_ID}"
    GPU_LOG_DIR="${GPU_RUN_DIR}/logs"
    mkdir -p "${GPU_RUN_ROOT}"
    mkdir "${GPU_RUN_DIR}"  # 已存在即失败，禁止复用或覆盖旧 run
    mkdir "${GPU_LOG_DIR}"

后台启动：

    nohup env \
      PYTHONOPTIMIZE=0 \
      PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3 \
      AQH_EXPECTED_DATA_ROOT=/lakebase/panyue/aqh-data \
      AQH_US_R2_RUN_STATE_DIR="${GPU_RUN_DIR}" \
      AQH_US_R2_LOG_DIR="${GPU_LOG_DIR}" \
      US_ABCM_SCHEME1_GATE_LOG_DIR=/lakebase/panyue/aqh/logs/us_abcm_data_gates/runs/REPLACE_WITH_APPROVED_RUN_ID \
      bash factor/panyue/us_abcm_research/cloud_deploy/run_r2_aliyun.sh \
      > "${GPU_RUN_DIR}/master.log" 2>&1 </dev/null &

`AQH_US_R2_RUN_STATE_DIR` 隔离 `run_r2.pid/run_r2.exitcode`，`AQH_US_R2_LOG_DIR` 隔离环境、门禁、worker、infer 与 formal 日志；两者不设置时仍保持旧行为（状态在 `rounds/r2/`，日志在 `rounds/r2/logs/`）。训练 artifact、pack、checkpoint、serving 与 formal 始终固定写 `rounds/r2/`，`--round r2` 与 seed 年链不受运行目录影响。所有运行目录仍共用固定的 `rounds/r2/run_r2.lock` 单-master 锁，不能靠换 `RUN_ID` 并发启动。`PYTHONOPTIMIZE` 只允许为空或 `0`，防止内嵌 Python 门禁的 `assert` 被禁用。

启动器顺序为：核验同 run_id 的 ECS scheme1 data gate → 运行时与双 H20 门 → **GPU idle 门（存在任何 CUDA compute 进程即拒绝叠加）** → trainer data-preflight → 7 输入+1 calendar 全水位 DQ → deterministic selftest → actual-data KNN CPU/CUDA parity → identity-bound pack → 2019 smoke → 四 worker 年链 → 40 checkpoint verify → serving infer → 80 serving verify → 2020–2026 formal → 最终 exact-set 门。

查看状态：

    tail -n 200 "${GPU_RUN_DIR}/master.log"
    cat "${GPU_RUN_DIR}/run_r2.pid"
    cat "${GPU_RUN_DIR}/run_r2.exitcode"
    nvidia-smi

所选运行状态目录中的 `run_r2.exitcode` 在运行中先写 255，正常完成后原子替换为 0。不要只凭进程存在或 GPU 利用率判断完成，也不要把旧 run 的 marker 当成新 run 状态。

## 中断续训

每个 epoch 末的 resume 文件由 trainer 原子写入，正式 checkpoint 成功后删除；同 seed 的下一年只能在上一年正式 checkpoint 已存在时开始。

如果 master 因 Pod 重建或已确认的瞬时故障退出，先确认无旧 master/worker 仍在运行，再为续训创建全新运行目录，并把旧 run 的日志目录仅作为重型前置门证据来源：

    PREVIOUS_GPU_RUN_DIR=logs/us_abcm_gpu/runs/REPLACE_WITH_PREVIOUS_RUN_ID
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
    GPU_RUN_ROOT=logs/us_abcm_gpu/runs
    GPU_RUN_DIR="${GPU_RUN_ROOT}/${RUN_ID}"
    GPU_LOG_DIR="${GPU_RUN_DIR}/logs"
    mkdir -p "${GPU_RUN_ROOT}"
    mkdir "${GPU_RUN_DIR}"
    mkdir "${GPU_LOG_DIR}"
    nohup env \
      PYTHONOPTIMIZE=0 \
      PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3 \
      AQH_EXPECTED_DATA_ROOT=/lakebase/panyue/aqh-data \
      AQH_US_R2_RUN_STATE_DIR="${GPU_RUN_DIR}" \
      AQH_US_R2_LOG_DIR="${GPU_LOG_DIR}" \
      AQH_US_R2_RESUME_SOURCE_LOG_DIR="${PREVIOUS_GPU_RUN_DIR}/logs" \
      US_ABCM_SCHEME1_GATE_LOG_DIR=/lakebase/panyue/aqh/logs/us_abcm_data_gates/runs/REPLACE_WITH_APPROVED_RUN_ID \
      AQH_US_R2_RESUME_TRAIN_ONLY=1 \
      bash factor/panyue/us_abcm_research/cloud_deploy/run_r2_aliyun.sh \
      > "${GPU_RUN_DIR}/master.log" 2>&1 </dev/null &

`AQH_US_R2_RESUME_SOURCE_LOG_DIR` 默认等于当前写入日志目录；只有显式续训时才应指向上一 run 的 `logs/`，启动器只读取其中的 preflight/DQ/selftest/KNN/pretrain gate，不向旧目录写入。resume-train-only 仍会把本次轻量 data-preflight 和后续 worker 日志写进新目录，并在 pack load、smoke/DAG、verify 中校验 path、variant、代码与 pack identity。缺任一既有前置门日志、门标记或固定 `rounds/r2/cache` 下的 pack 时会拒绝启动。代码变更后不得复用旧 pack/checkpoint；应保留故障证据并重新建立干净 round。

FMP raw 事实源固定为 `/lakebase/data/raw/fmp`；个人数据 overlay 使用 `/lakebase/panyue/aqh-data/raw/fmp -> ../../../data/raw/fmp`。重筛审计所需原始归档固定为 `/lakebase/data/raw/fmp/_archive/us_abcm_fmp_raw_2005_2026.tar.gz`，`/lakebase/panyue/transfer` 不是持久依赖。

## 完成判据

- 当次 `AQH_US_R2_RUN_STATE_DIR/run_r2.exitcode == 0`；当次 `AQH_US_R2_LOG_DIR` 下四个 worker exitcode 与 infer exitcode 均为 0。
- 5 seeds × 8 年 = 40/40 正式 checkpoint，variant 只能是 us_abcm_r2_r3_aligned。
- 5 seeds × 8 年 × score/weak = 80/80 serving 文件。
- 只有 1 个 formal_factor.parquet，且只覆盖 2020–2026；formal identity meta 的 variant 一致。
- checkpoint 树中 0 个 .resume.pt，整个 round 中 0 个临时文件残留。
- pack、resume、checkpoint、serving 与 formal 都通过原子写入及代码/pack identity 门。
- DQ 报告只在项目 logs/dq_reports/dq；不得写入 .data。

## 失败处理

- 环境、设置、Lakebase 路径、matrix 覆盖或 DQ 失败：立即停止，不得缩窗口、改训练年份、改字段或降模型参数。
- 数据不足：按数据流程修复 FMP raw/matrix，再重跑全水位 DQ；不得直读 raw，也不得把上市日期 matrix 临时加入 eligibility。
- worker 失败：保留对应 gpu*_worker*.log、exitcode 与 resume，查清原因后按中断续训流程恢复。
- exact-set 门失败：视为产物污染或链不完整；不得手工拼 formal 或跳过 verify。
- 单次网络、API 或 Pod 故障只记录在当次运行日志；只有管理员确认的长期拓扑变化才更新本文。
