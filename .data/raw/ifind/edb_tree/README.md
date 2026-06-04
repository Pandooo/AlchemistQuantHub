---
matrix_schema:
  form: INDEX
  raw_structure: metadata_tree_json
  matrix_conversion: not_direct_dataset
  conversion_note: EDB 指标树 JSON 元数据, 用于发现指标, 不是可直接转 matrix 的观测数据。
---
# EDB 指标分类树缓存

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

> 自动生成于 2026-04-29 09:50

## Matrix 转换状态

- raw 结构标签: `metadata_tree_json`
- 转换状态: `not_direct_dataset`
- 说明: EDB 指标树 JSON 元数据, 用于发现指标, 不是可直接转 matrix 的观测数据。

## 缓存状态

| 分类 | dir_name | ID | 指标数 | 文件 |
|------|----------|----|-------|------|
| 中国宏观数据 | `china_macro` | 2136504 | 535 | china_macro.json |
| 行业经济数据 | `industry_economy` | 2078812 | 195179 | industry_economy.json |
| 全球宏观数据 | `global_macro` | 2560088 | 1092 | global_macro.json |
| 利率走势分析 | `interest_rate` | 2134031 | 36135 | interest_rate.json |
| 世界经济数据 | `world_economy` | 3994481 | 0 | ❌ 待获取 |
| 区域宏观数据 | `regional_macro` | 3573325 | 0 | ❌ 待获取 |
| 公司数据 | `company` | 4 | 0 | ❌ 待获取 |
| **合计** | — | — | **232941** | — |

## 如何探索分类树

### 1. 搜索指标

```bash
# 按名称关键词搜索
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "CPI"
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "国债收益率"
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "PMI"

# 按指标代码搜索
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "M002826730"
```

### 2. 浏览 JSON 文件

每个 `{dir_name}.json` 文件包含完整的嵌套指标树：

```
tree[] → 一级分类节点
  ├── type=1 (文件夹) → children[] 递归
  └── type=2 (叶子指标) → code, name, frequency, unit, datebegin, dateend, ...
```

用 Python 加载并浏览：

```python
import json
with open('.cache/ifind/edb_tree/interest_rate.json') as f:
    data = json.load(f)

# 查看顶层分类
for node in data['tree']:
    print(f"{node['name']} (id={node['id']})")

# 递归查找叶子指标
def find_leaves(nodes, path=''):
    for n in nodes:
        p = f"{path}/{n['name']}" if path else n['name']
        if n.get('type') == 2:
            yield {'code': n['code'], 'name': n['name'], 'path': p}
        elif 'children' in n:
            yield from find_leaves(n['children'], p)
```

### 3. 补充缓存

```bash
# 抓取缺失的分类 (需 Chrome CDP 在线)
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run

# 强制重新抓取某个分类
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run --category 2136504 --force
```

### 4. 获取数据

找到指标代码后，添加到 `edb/config.yaml` 并运行数据管线：

```bash
.venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --group <group_name>
```

详见 `data_pipeline/sources/ifind/edb/README.md`。
