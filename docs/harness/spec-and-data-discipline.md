# SPEC 强制对齐、数据妥协禁令与数据层消费纪律

> 与根 `CLAUDE.md` 同级的最高优先级研究硬约束。

---

## 一、SPEC 强制对齐（因子 / 策略代码专项，最高优先级）

任何研究项目下的代码修改前，**无例外**：

1. **Read `SPEC.md` 全文** — 每次动代码前重新读
2. **逐条比对** — 公式、参数值、流程顺序、数据合约与 SPEC 对照
3. **发现偏差 → 停止** — `AskUserQuestion` 说明：SPEC 定义 / 修改意图 / 差异
4. **确认后先改 SPEC** — 先更新 SPEC（含版本记录），再动代码

禁止：以「实现细节」绕过检查 / 自行解释歧义 / 先改代码后补 SPEC。

---

## 二、数据问题不得绕道改策略参数（硬约束，与 SPEC 对齐同级）

任何因**数据缺失 / 起点截断 / 字段缺失 / matrix 越界**而产生的「妥协方案」——降参数 / 缩窗口 / 改频率 / 改字段 / 改区间——**一律禁止 agent 自行决定**，无例外。

### 正确流程（任何场景，含云上训练越界 / smoke 报错 / dry-load FAIL）

1. **立即停下**，不动 SPEC 数值，不动 `factor.py` 数值，不动训练超参。
2. **`AskUserQuestion`** 必须包含：
   - 数据问题的**具体范围**（matrix 名 / 起止日期 / 截断点 / 影响哪些 symbol）
   - **对 SPEC 哪个参数有影响**（引用 `SPEC §N` 参数名）
   - 至少 3 个可选方案：
     - **(a) 修数据** — 路由到 `aliyun-data-build`（或本地数据源 skill + `matrix`）补齐/重建（默认推荐）
     - **(b) 改区间** — 缩 `backtest_start`，不动训练超参
     - **(c) 改参数** — 标 `[数据妥协, 待修复]`
3. 用户选 `(c)` 才能改，改完必须：
   - bump SPEC version
   - 在 `SPEC.3` 参数表对应行标 `[数据妥协]` + 注明「原 SPEC 值 X，因 Y 数据问题改 Z，待数据修复后改回」
   - 在 `SPEC.1` 或 `ALIGN_REPORT.md` 中显式记录妥协事件

### 触发判断信号（任一命中即停下询问）

- 报错含 `matrix ... 不存在` / `在 ... 窗口内存在缺失日期`
- `dry-load FAIL` / `data-align` 缺失
- 远端训练越界 / panel shape 不足
- 发现自己准备写「降 window / 缩 seq_len / 改 backtest_start / 跳过 NN 走 fallback」类代码

> **历史教训**：`abcm r1` 上云时因 vwap matrix 起点 2010 导致 `HISTORY_WINDOW=3000` 越界，agent 擅自改成 1700（训练窗口被悄悄砍半）且未询问标注；同类错误等同于引入复现偏差 bug。

---

## 三、数据层消费纪律（先读元数据，再做判断/消费）

| 层 | 前置必读 | 规则 | 反模式 |
|---|---|---|---|
| 云上公共区 | `/lakebase/public/DATA_RELEASE.json` + `/lakebase/public/docs/DATA_CATALOG.md` | 锁定 `releases/<ver>` 消费，不混读变动中的软链；公共目录存在 ≠ 已发布数据 | 看到目录名就假设全历史到货 |
| matrix（云上 & 本地） | 同名 `<name>.md`（4 节强制） | 消费任何 matrix 前必先读同名 `.md`，确认分区、时间覆盖、使用限制与字段语义 | 只看 matrix 名就写入 SPEC §5 或 `Dependency` |
| PolarDB / 本地 raw | `gild` / `gogoal` 离线字典或 `.data/raw/<source>/FIELD_INDEX.md` | 判断某源有无 X 字段前必须查全库字典 / `grep FIELD_INDEX.md`，不凭单表 README 外推 | 只看 `ls \| head` 或单表 README 下结论 |

> **历史教训**：曾因只读 `gogoal/consensus/README.md` 错判「无 EPS 标准差」（实际在衍生表）；曾因不读 1min matrix `.md` 漏掉「按年分块 / 每日 241 根 / 跨午间断点」约束，导致数据合约错配。
