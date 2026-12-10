# 因子更新示例

这些示例分层使用，不是从上到下自动执行的脚本。尖括号占位符须替换；写入步骤必须得到对应授权。

## A. 普通研究员：只读公共快照

在本人 CPU shell，固定真实共享根与 release 后读清单及已有元数据：

```bash
shared_root=$(readlink -f /lakebase)
release_dir=$(readlink -f "$shared_root/public/current")
case "$release_dir" in
    "$shared_root"/public/releases/*)
        cat "$release_dir/DATA_RELEASE.json"
        cat "$release_dir/factors/result/size/sm_mkt_cap/meta.md"
        cat "$release_dir/matrix/gild_cn_eq_stock_valuation_1d_totalmv.md"
        ;;
    *) printf '%s\n' '公共 release 路径异常，停止' ;;
esac
```

仅当清单准入该因子并包含这些文件时读取；缺失如实报告，不自动 init/update。记录 release 与 target_date，而不是写“已更新到今天”。不从公共 raw 自写因子计算。

## B. 获批准的本人项目：检查隔离

先进入管理员交付的本人 AQH 项目根，人工确认源码/环境不借用他人项目；配置片段只合并到本人项目，不覆盖已有 settings.yaml。检查 Matrix、standard code 和个人注册状态已按批准流程准备，不复制生产状态库。

下例只检查路径和后端，不构造 Pipeline、不连接数据库、不创建目录；需项目依赖已经就绪：

```bash
.venv/bin/python3 --version
.venv/bin/python3 - <<'PY'
import os
import pwd
from pathlib import Path
from sqlalchemy.engine import make_url
from quant_core.runtime import paths
from quant_core.state_index import db

if os.geteuid() == 0:
    raise SystemExit('禁止 root 个人研究入口')
user = pwd.getpwuid(os.geteuid()).pw_name
private_root = Path('/lakebase') / user
if private_root.is_symlink() or private_root.stat().st_uid != os.geteuid():
    raise SystemExit('个人顶层路径或属主异常，停止')
workspace = (private_root / 'workspace').resolve()
root = paths.REPO_ROOT.resolve()
if not root.is_relative_to(workspace):
    raise SystemExit('项目不在本人 workspace 内')
state_url = make_url(db._configured_url())
if state_url.get_backend_name() != 'sqlite' or not state_url.database:
    raise SystemExit('未确认个人 SQLite 隔离，停止')
if Path(state_url.database).resolve() != db.DB_PATH.resolve():
    raise SystemExit('SQLite 不是本人项目默认状态文件，停止')
resolved = {
    'data_root': paths.data_root(),
    'factor_code': paths.factor_code_root(),
    'factor_result': paths.factor_result_root(),
    'factor_analysis': paths.factor_analysis_root(),
    'misc_cache': paths.misc_cache_root(),
    'state_fallback': db.DB_PATH,
}
for name, value in resolved.items():
    target = value.resolve()
    if not target.is_relative_to(root):
        raise SystemExit(f'{name} 指向本人项目之外，停止')
    print(f'{name}: {target}')
print('路径检查通过；不代表已登记、依赖就绪或获准更新')
PY
```

此检查使用有效 UID 对应的用户名，不依赖登录终端；读取当前版本内部配置解析函数 `_configured_url` 但不连接状态库。版本接口变化时停止核对，不跳过检查。还需人工确认 workspace 和项目不是异常软链、属主/写权限正确。不能把路径检查通过当作完整运行环境验收，不打印完整连接串或配置密钥。

## C. 已授权计划检查

确认路径、状态库、因子登记和允许的副作用后，使用同一项目解释器：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli status SM_MKT_CAP
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan SM_MKT_CAP
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli watermark SM_MKT_CAP --json
```

plan 可能自动修 StateIndex，不是公共只读查询。mode=init/blocked/requires_training 时停止，说明需补的数据/登记/模型，不直接执行更新或改窗口。

## D. 已批准小范围更新

仅在 C 的计划为可执行增量、同根 writer 已排除、结果/状态有一致备份且预算获批时：

```bash
.venv/bin/python3 -m data.pipeline.sources.factor_standard.cli update-all SM_MKT_CAP --strict --parallel 2 --factor-timeout 300
```

并行度及 300 秒须符合实际任务预算；超时不能自动拉长或改成全池。记录每因子 result 和退出码，再按 C 检查新水位/缺口/StateIndex，验收 raw score 与历史段。skipped 看 reason，不能只看 rc=0。默认不回测，不生成新的公共 release。

## E. 生产维护交接

请求：“只核对公共快照和因子缺口，给维护者准备显式因子名单、输入水位与阻断原因，不触发生产任务。”

只有获得生产维护授权且管理员提供当前已审核的候选根内配置，维护者才考虑：

```bash
.venv/bin/python3 -m quant_core.scheduler run-receipt --config <已审核候选根内配置.json>
```

此命令执行真实阶段，并非查询；参数替换前不得运行。不附可执行生产配置、不编造摘要、不启动第二个 daemon、不自行发布 current。

## 结果报告模板

```text
操作层级：公共消费 / 本人更新 / 授权维护
身份、项目、CPU 解释器与代码版本：...
因子显式名单：...
发布代/目标日期：...
更新前后：StateIndex.last_date / score_end / dependency_end / calendar_end
结果：done / skipped（原因）/ blocked / failed / requires_training
缺口与历史段验收：...
本人产物路径：...
公共发布：未执行（除非有独立授权及完成证据）
未完成项与下一步：...
```
