# agent/plugins/public — 团队公开维护的标准研究范式

> 三层语义: **common** = 平台能力 (管理员维护, 随 dist 分发) / **public** = 团队公开维护的
> 标准范式 (本目录为编辑源, 经 aqh-plugins 注册表分发, 研究员 init 自动安装) /
> **private** = 个人自留范式 (作者自治, 不入注册表)。

## 当前 public plugins

| plugin | 定位 |
|---|---|
| auto-factor-replicate | 因子复现标准范式 (spec→construct→backtest→align→standard→experience) |
| auto-strategy-replicate | 策略复现标准范式 (4 步主线 + align 条件 + experience 旁路) |

## 发布流

本目录改版 → bump `plugin.json#version` → rsync -L 推 aqh-plugins 注册表 + tag `<name>@<ver>`
+ marketplace.json 登记 (研究员投稿则走 `aqh plugin publish` PR)。
**skills/ 若为 symlink, 推注册表必须 dereference (standalone 铁律)。**

## 升格规则 (治理方案 §3.4)

private → public: 范式被团队稳定使用后由管理员发起收编 (决定权在承担维护成本的人);
public → common: 跨研究范式复用且不携带业务假设时下沉。
