<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 个人算子区路标 (`ops/`)

## 1. 用途
P8 个人级纯函数算子库（`ops/<user>/`），供本人研究脚本按显式函数名引用，发布提交时自动内联。

## 2. 允许写入与命名规范
- 在 `ops/panyue/` 编写无副作用的纯 pandas / numpy / torch 数学与截面算子函数

## 3. 禁止事项
- [硬] 禁止文件 I/O、网络/数据库访问或 `import quant_core` / `import factor` / `import strategy`
- [软] 不在此存放特定研究项目的硬编码配置或业务状态

## 4. 必用 Skill
- 提交自动内联检查：`auto-aliyun:aliyun-submit`（`pack_submit.py`）

## 5. 校验命令
```bash
.venv/bin/python3 -c 'import ops.panyue; print("ops import ok")'
```

## 6. 下一路口
在 `factor/<name>/exploration/` 引用；经 `aliyun-submit` 提交时内联为 standalone 代码。
