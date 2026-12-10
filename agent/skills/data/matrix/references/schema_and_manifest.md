# Matrix 数据规约、双轴 PIT 契约与 `_manifest.json` 规范

> 本参考文档随 `matrix` skill 一并分发，不依赖任何外部项目文档。

---

## 1. 双轴 PIT 矩阵物理结构

标准 Matrix 在物理层是一张二维宽表：

```text
Row Index : MultiIndex(ann_date, biz_date)   # 两层均为 datetime64[ns]
Columns   : symbol                           # A 股统一 Wind 格式 (.SH / .SZ / .BJ)；非 A 股原样透传
Values    : 标量（推荐 float32 / float64 / bool）
```

- **`ann_date`（可见日 / 公告日）**：数据在历史上首次对市场/策略可见的日期，也是消费端 PIT 切片（`ann_date <= T`）的唯一截断轴。
- **`biz_date`（业务日 / 报告期）**：数据归属的业务日期或财报期。
  - 日频行情/状态类：`ann_date == biz_date`；
  - 财报/公告修订类：`ann_date >= biz_date`（同一 `biz_date` 可对应多条不同 `ann_date` 的修订记录；消费时按 `ann_date <= T` 截断后对 `biz_date` 逐列取最后非空观测）。
- **硬门校验（`pit.validate_pit_frame`）**：
  1. 必须为非空 `pandas.DataFrame`；
  2. 行索引必须为 2 层 `MultiIndex("ann_date", "biz_date")`，两层均为 `datetime64`；
  3. 默认禁止 `ann_date` 含 `NaT`（`ann_date <= T` 对 `NaT` 恒为假，会导致静默丢数据）；
  4. 禁止重复 `(ann_date, biz_date)` 索引键与重复列名；
  5. 默认要求 `ann_date >= biz_date`（预告/预测类数据可显式传 `check_ann_ge_biz=False`）。

---

## 2. 目录式分区布局（年块 + 水位年逐日）

```text
<target_matrix_root>/<matrix_name>/
├── 2018.parquet                 # 非水位年：按年聚合的不可变年块
├── ...
├── 2024.parquet
├── 2025-12-30.parquet           # 水位年：逐日 append-only 热区
├── 2025-12-31.parquet           # 水位 = max(日文件名)，O(1) 判定
├── _manifest.json               # 同位唯一机器事实源
└── README.md                    # 由 _manifest.json 自动渲染的人读文档
```

- 读取路径自动忽略 `_` 或 `.` 开头文件，只认 `YYYY.parquet` 与 `YYYY-MM-DD.parquet`。
- 增量追加（`mode="append"`）自动对列集取并集保持 schema 单调增长，旧年份年块零字节触碰。

---

## 3. 证券代码标准化与风格翻译

- **物理存储默认 Wind 格式**：
  - 上交所：`6xxxxx.SH`、`900xxx.SH`
  - 深交所：`0xxxxx.SZ`、`2xxxxx.SZ`、`3xxxxx.SZ`
  - 北交所/新三板：`920xxx.BJ`（必须在 `9` 开头判定之前优先归 `.BJ`）、`43/83/87/88xxxx.BJ`
  - 指数：`399xxx.SZ`，其余 `xxxxxx.SH`
  - 兼容输入：`000001.XSHE` / `600519.XSHG` / `430047.BJSE` / `SH600519` / `600519SH` / 纯 6 位数字。
  - 美股、港股、期货合约、宏观指标等非 A 股代码原样透传，不做破坏性改写。
- **消费出口翻译**：`MatrixAdapter(..., code_style="wind" | "ricequant" | "secucode")` 在数据出口统一翻译，默认 `"wind"`（也可通过环境变量 `MATRIX_CODE_STYLE` 指定）。

---

## 4. 命名 3 条硬底线与 `_manifest.json` 维度分工

表名保持简短可读（建议 ≤ 64 字符），复杂多源与分类维度结构化写入同目录 `_manifest.json`：

1. **字符安全**：非空，禁止空白字符与路径分隔符（`/`、`\`）；
2. **禁止研究轮次号**：禁止独立段 `r1`、`r5`、`R12` 等（调用方也可传入 `forbidden_tokens` 拦截自定义禁用词）；
3. **涉及常见指数范围一律采用 Wind `{code}`**：禁止 `hs300` / `zz500` / `csi1000` / `sse50` 等模糊别名，须改为 `000300` / `000905` / `000852` / `000016` / `932000`。

可选参考七段模板（非强制）：`{source}_{region}_{asset_class}_{indicator}[_{variant}][_{constraint}][_{note}]`

- `region`：`cn` / `hk` / `us` / `eu` / `gb` / `ea`
- `asset_class`：`eq_stock` / `eq_index` / `fund` / `fi_cb` / `fi_bond` / `edb`
- `variant`：`TTM` / `QOQ` / `YOY`

### `_manifest.json` 结构示例

```json
{
  "schema_version": "matrix-asset-manifest/v1",
  "identity": {
    "name": "vendor_cn_stock_close",
    "layer": "matrix",
    "version": "v1",
    "status": "stable",
    "sources": ["vendor"],
    "region": "cn",
    "asset_class": "eq_stock",
    "variant": "",
    "description": "全市场日收盘名义价"
  },
  "contract": {
    "code_style": "wind",
    "calendar": "CN_SSE",
    "tz": "Asia/Shanghai",
    "bar_anchor": "close",
    "adj_mode": "none",
    "unit": "CNY",
    "missing_policy": "nan",
    "dtype": "float32",
    "constraints": []
  },
  "state": {
    "date_min": "2015-01-05",
    "date_max": "2025-12-31",
    "n_dates": 2670,
    "n_symbols": 5400,
    "null_rate": 0.012
  },
  "lineage": {
    "owner": "<user>",
    "build_script": "vendor_cn_stock_close.py",
    "upstream": [{"name": "vendor_daily_quote"}]
  }
}
```

### 数值语义红线

- **严禁存前复权（`adj_mode="forward"`）**：价格类统一存「名义价 + 独立复权因子」或稳定后复权（`backward`）。
- **严禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）**：缺失统一保留 `NaN`。
