# 因子更新参考

## 真实 CLI

在已授权 AQH 项目根，用该项目 `.venv/bin/python3` 执行 `-m data.pipeline.sources.factor_standard.cli`。下面只说明参数，不代表授权执行。

| 子命令 | 参数与含义 | 风险/限制 |
|---|---|---|
| list | 注册因子清单 | 非公共快照准入清单；Pipeline 构造可能 mkdir |
| status / state | 可选 factor_code | 状态/投影不等于全部健康；可能触发其他计划逻辑 |
| state-summary | 全池状态聚合 | 不在普通查询时默认跑全池 |
| watermark | 可选显式代码列表、--json | score_end / dependency_end / calendar_end / recent_gaps |
| plan | 一个 factor_code | 下一次 init/update/skip/阻断计划；可能自动 repair StateIndex |
| plan-all | 全池拓扑计划 | 不支持在 CLI 追加因子子集；可能写登记 |
| affected-by-matrix | 一个或多个 Matrix 名，--direct-only 可选 | 反查依赖，不代表所有结果可计算或已获准入 |
| update | 一个 factor_code | 无 --start/--end/--dry-run；返回 0 不保证结果成功 |
| update-all | 显式 factor_codes...、--strict、--parallel/-j、--factor-timeout | 无名单可扩大到全池，禁止默认使用；strict 要求非空名单 |
| init | 一个代码、--start、--end、--time-strategy latest/spec、--force | 初始/全历史计算；force 覆盖风险，单独授权 |
| init-all | 全池初始化 | 不作为同事默认操作 |
| repair-registry | 一个代码、--force | 根据已有 score 修复/重写 StateIndex，不重算，不是只读 |
| plan-model | 一个代码、--write 可选 | 规划模型训练；plan 也可能修登记，write 会落计划 |
| analysis / backtest | 一个代码及分析参数 | 独立派生产物，耗资源；force 重跑需授权 |
| analysis-all / backtest-all | 可选显式代码列表 | 无名单扩大范围，不能默认运行 |

score 更新默认不跑分析；只有显式 `--with-backtest` 开启，`--skip-backtest` 仅兼容旧脚本。`--artifact COMMAND:VALUE` 是手工 artifact 调度，不是普通更新参数，禁止未经审核透传。

不能编造 `aqh factor update` 或 `python -m quant_core.factor`。当前 aqh 有其他数据/项目管理命令，但不是此标准因子更新入口；quant_core.factor 没有可用的模块主入口。

## 状态、水位和增量

标准 code 通过 StateIndex 注册与依赖声明识别，文件存在不等于已登记/可计算。Pipeline 当前结果根是 `paths.factor.result`，不是杂项 paths.cache。

`plan_update` 从 `factor_standard` 实体的 `StateIndex.last_date` 开始：
1. 来源/生命周期/依赖/模型门禁不通过则 blocked/failed/requires_training，不绕过双库来源验收。
2. 存在旧 score 但缺 StateIndex 运行水位时自动 repair；无有效水位可能进入 init。
3. 增量 start = last_date + 1 自然日；具体可用日期还受实际交易日与依赖数据约束。
4. dependency_end 无法解析必须 blocked，禁止 fallback 到 today()。
5. start > dependency_end 时 skip，仅代表对当前输入已经到位。

存在上游声明时可能需要先处理上游；部分来源门禁会直接阻断尚未获验收的上游 score。不能把 blocked 当作无关欠账而给指定更新任务判成功。

watermark 区分 `at_watermark`、`data_bounded`、`lagging`、`blocked`、`no_cache`，同时看近 60 交易日缺口。StateIndex 水位、score 末日和依赖水位须一致；末日新不代表中间完整。分析/模型状态与 raw score 状态分别验收。

`update-all --strict` 对 failed、blocked/requires_training、unknown、结果集合不匹配返回非零；仍须检查 skipped 的 reason。非 strict 可能在仅 blocked 时返回 0，单 update 也不能只看进程退出码。`--factor-timeout` 的强制超时由并行进程池实施，串行 update_all 不提供相同保证。

## 隔离配置与副作用

当前 `quant_core.runtime.paths` 和 `quant_core.state_index.db` 直接读取 settings YAML，不采用 common.config 的全部环境覆盖语义。仅改 `AQH__PATHS__...` 或 `AQH__STATE_DB__URL` 不足以保证隔离；修改本人项目的 YAML 后应启动新 CLI 进程，再核对实际路径。

个人配置片段使用相对 `.data`，解析到该 AQH 项目根，不是任意当前 shell 的 cwd。SQLite fallback 也是项目根 `.data/state_index.sqlite`；`paths.data_root` 改到外面并不自动搬动 SQLite fallback。`state_db.url: ""` 才显式选择本地 fallback；不把生产状态库复制到本人环境。

Pipeline.__init__ 可 mkdir 结果根；plan 可 repair 写 StateIndex；state/汇总也可能调用计划。scheduler plan、journal/status 的具体调用链和初始化副作用需按部署版本核对。因此“计划/状态查询”不一律等于零写入，不在只读公共消费路径执行它们。

使用既有个人注册/数据交付流程准备本地实体；未登记则停，不自动全池扫描/重建。模型资产、标准来源、Matrix 时间覆盖缺失也停，不为了可跑而删验证或改研究参数。

## 生产调度（仅已授权维护者）

真实入口：`python -m quant_core.scheduler`。

| 子命令 | 参数 | 注意 |
|---|---|---|
| preflight | --check-stale、--watermark、--json | blocked 返回非零；较重，不是因子更新执行 |
| plan | --line、--raw 数据集... | 当前配置生成计划；不能当作无副作用保证 |
| status | --run-id 整数、--limit | 运行记录不等于业务验收 |
| run | --line、--raw、--no-factor、--no-backtest、--backtest | 立即执行；partial 也可能返回 0 |
| trigger | --line、--by | 写入触发请求，daemon 下一轮消费，不表示完成 |
| daemon | 无附加参数 | 常驻调度，不能因为失败自行启动第二个 |
| run-receipt | --config 必填 | 在独立候选根执行已审核显式 argv 阶段 |

旧默认 DAG 的 run/trigger/daemon 与新显式候选回执是不同流程。远端实际 schedule.yaml、正在运行的服务、显式白名单与部署版本必须现场确认，本地文件不能代表生产配置。

ReceiptConfig 使用 JSON：candidate_root、target_date、bindings、stages、completion。配置须在无软链的绝对候选根内，输入相对路径绑定真实 SHA-256，stages 为经审核名称/argv/timeout，completion 路径留在候选根内。该配置可执行命令，不附可直接运行的生产模板，不伪造摘要或任意阶段。

维护前确认候选目录、输入和上代回执、同根 writer/锁、资源预算、一致备份；完成后核对每阶段、完成协议、产物/水位、输入摘要与历史段。公共快照发布需独立审批与验收，不能因 run-receipt 返回成功就自动切 public/current。

## 失败、回退与重建

- 超时/客户端断线：先查原任务与回执，不能换 ID 重复启动写入。
- blocked/requires_training：明确缺失 Matrix、来源、上游或模型计划；交授权维护者，GPU 训练另走队列。
- 回退 score：结果与 StateIndex 必须一起恢复。只回退 Parquet 而保留较新 last_date 会错误 skip；任何 repair-registry --force 都是单独写入操作，需备份和批准。
- 历史修正/模型版本变化：简单 append 不一定足够；先审批重建区间与 SPEC/口径，不擅自 init --force。
- 永不直接修改状态库 SQL、伪造最后日期、清锁、删公共文件或修改供数服务来“恢复健康”。
