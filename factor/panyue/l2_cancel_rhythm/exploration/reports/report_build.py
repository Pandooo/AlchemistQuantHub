"""「撤单指纹」最终结论报告构建: 四章 (TWAP 撤单统计规律 / TWAP 撤单因子 / VWAP 约束提升 / 大盘择时) + 附.
输入: fp_old_body.html (旧页骨架+第一章) · fp_ch1_data.js · fp_ch1_render.js · factor_report_data.json · domain_report_data.json · vwap_report_data.json · timing_report_data.json
输出: logs/runs/fingerprint_report.html"""
import json, re, pathlib, datetime
R = pathlib.Path("logs/runs")
old = (R / "fp_old_body.html").read_text()
style = re.search(r"<style>.*?</style>", old, re.S).group(0)
i1, i2 = old.find("<!-- ═══════════════════ 第一章"), old.find("<!-- ═══════════════════ 第二章")
ch1 = old[i1:i2]
header = old[old.find("<h1>"):i1]
ch1_data = (R / "fp_ch1_data.js").read_text()
ch1_js = (R / "fp_ch1_render.js").read_text(); ch1_js = ch1_js[:ch1_js.find("// ── 第二章 / 第三章 占位")]
ch1_js = ch1_js.replace("倍数 = 该格笔数 ÷ 前后各 5 格的中位数。", "倍数 = 该格笔数 ÷ 0–30 秒内全部 10 ms 格的均值 (全局本底), 只列节拍点 (¼ 秒的整数倍)。")
D2 = json.load(open(R / "factor_report_data.json")); DOM = json.load(open(R / "domain_report_data.json"))
D3 = json.load(open(R / "vwap_report_data.json")); D4 = json.load(open(R / "timing_report_data.json"))
for k, h in D3["hist"].items():  # 计数表是 1 ms 索引 (10 ms 分辨率), 图按 10 ms 格取样 → 1001 点
    h["pct"] = [round(sum(h["pct"][i:i + 10]), 4) for i in range(0, 10001, 10)]
# ratio_compare 里的 numpy 字符串转数值
for r in D4["ratio_compare"]:
    r["逐年ρ"] = {k: float(v) for k, v in re.findall(r"(\d{4}): np\.float64\(([-\d.]+)\)", str(r.get("逐年ρ", "")))}
    r["档均值"] = [float(x) for x in re.findall(r"np\.float64\(([-\d.]+)\)", str(r.get("档均值", "")))]
J = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))

NAV = '''<nav><div class="inner">
  <span class="brand">撤单指纹</span>
  <a href="#ch1">一 · TWAP 撤单统计规律</a>
  <a href="#ch2">二 · 撤单因子构建与表现</a>
  <a href="#ch3">三 · VWAP 约束下的提升</a>
  <a href="#ch4">四 · 大盘择时</a>
  <a href="#method">附 · 口径与产物</a>
</div></nav>'''

CH2 = '''
<!-- ═══════════════════ 第二章 ═══════════════════ -->
<section class="chapter" id="ch2">
<div class="chap-head">
  <span class="num">第二章</span><h2>TWAP 撤单因子的构建与表现</h2>
  <p class="goal">把第一章的标签做成标的级截面因子, 在全市场 / 中证1000 / 沪深300 三个域上同口径回测, 回答"撤单信息对定价有没有意义、对谁有意义"。
    本章的终点是两个「正式因子」和一个备选。</p>
</div>

<h3><span class="k">2.1</span>从标签到因子: 口径体系与三轮网格</h3>
<div class="prose">
<p>身份验证阶段 (第二章旧稿, 见附录) 的结论是: 第一章从统计差异归纳出的"机构 / 高频"标签, 在<b>市场级时序</b>上没有与公认的低频身份指标同步 —— 笔数跟着活跃度走, 占比≈活跃度的倒数, 两者都不是身份。
  因此因子挖掘不再以身份为逻辑支撑, 改以<b class="hl">截面检验</b>为准: 每个格子 (时段 × 体量 × 节拍 / 距离) 做成标的级日频因子, 十组月末等权、T+1 收盘、单边千 1.5, 主判据取<b>多头端年化减空头端年化 (多空价差)</b>, 因为基准 (万得全A / 中证1000) 是市值加权而组合是等权, 2020–2026 小盘占优, 单看多头端相对年化会把"等权赢了市值加权"误判成 alpha。</p>
<p>口径消融给出了本章最重要的结构性结论: <b class="hl">水平量口径 (笔数 / 委托金额 / 已成交金额 / 单笔委托额) 是 beta</b> —— 全市场 IC 全为负、多头端在低值侧、与市值和流动性的秩相关中位数 0.5 上下, 买的是小微盘;
  <b class="hl">比例量与差值型口径是 alpha 候选</b> —— IC 全为正、风格载荷降到 0.2 以下。把水平量换成比例量, 换掉的是规模暴露; 再做成两格相减除以全天, 换掉的是时段以外的一切共同项。
  第三章旧稿的冠军是差值型且不含任何节拍条件: (开盘小单撤单 − 尾盘小单撤单) ÷ 全天小单撤单, 四域多空价差最小 11.8%。</p>
<p>此后三轮网格把口径推到 VWAP 维度: 第三轮 (VWAP 方向网格, 848 个)、第四轮 (距离细化为 8 档 + 十秒内高频口径, 192 个)、第五轮 (存活档 × 距离时点, 224 个), 合计 1264 个因子在三个域上跑完。</p>
</div>

<h3><span class="k">2.2</span>流动性梯度: 撤单因子的选股能力止于大盘股</h3>
<figure>
  <figcaption><span class="fig">图 07</span><span class="t">三域多空价差 · 按体量 / 按 VWAP 距离</span><span class="src">三域齐全的 322 个因子, 多空价差年化均值</span></figcaption>
  <div class="sub">全市场 0.155 &gt; 中证1000 0.124 &gt; 沪深300 0.063, 按体量、按距离每条线都单调下降; 沪深300 四个体量档都 ≈ 0.06, 没有差异。</div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><div class="chart" id="c21a"></div><div class="chart" id="c21b"></div></div>
</figure>
<figure>
  <figcaption><span class="fig">图 08</span><span class="t">同一批因子在两个域里的排序是否一致</span><span class="src">横轴全市场多空价差, 纵轴另一域</span></figcaption>
  <div class="sub">全市场 vs 中证1000 秩相关 <b>0.876</b> —— 同一个世界; 全市场 vs 沪深300 <b>0.148</b>, 中证1000 vs 沪深300 0.170 —— 另一个世界。</div>
  <div class="chart" id="c22"></div>
</figure>
<div class="prose">
<p><b>流动性定位</b>: 用户的判断是撤单因子本质上是流动性因子 —— 小盘因高频提供流动性而有溢价, 大盘的流动性不是主要定价因素。检验结果: 撤单远档因子与换手率的截面秩相关 0.55, 但把换手率在秩空间回归掉之后仍保留约七成的多空价差, 说明它<b>与换手率同源但不等于换手率</b>;
  梯度 (全市场 &gt; 中证1000 &gt; 沪深300) 成立且单调, 是机制不是样本问题。中证800 域 (沪深300 + 中证500) 的定价对这类高频流动性信息不敏感。</p>
<p><b>逻辑上的一处瑕疵与解释</b>: 直觉上大票是机构的战场, 既然能分清哪些订单是机构行为, 为什么没有反映在大票因子上? 两点: ① 小单里虽然有明显的机构痕迹且订单足够多, 但参与者身份众多, 单纯的"订单额 + 撤单行为"拆不出对大票足够的定价权; ② 纯粹的机构行为更多集中在 &gt;100 万的单笔大单上, 而这类订单稀薄 (覆盖率 9–27%), 做不成稳定的因子 —— 但可以做成<b>择时指标</b> (第四章)。</p>
</div>

<h3><span class="k">2.3</span>正式因子 (无 VWAP 增强)</h3>
<div class="prose">
<p>本章的正式因子从<b>不含 VWAP 距离条件</b>的 161 个口径因子里选, 两域 (全市场 + 中证1000) 各按 <b>20 组</b>回测。筛选规则 (用户最终版): <b>硬约束 —— 多头组的累计收益必须是 20 组中的第一名</b> (两域都要); 然后按 <b>单调性 &gt; 年化超额 &gt; IC &gt; 回撤</b> 排 (放松时先放回撤, 再 IC, 再年化, 单调性最后); 每章 2 个, 第二名与第一名的截面秩相关 &lt;0.6。多头超额同时给「对市值加权基准」与「对同池等权」两口径 (等权多头组对市值加权基准的超额里混着 6–8% 的小盘溢价)。</p>
</div>
<div class="tablewrap"><table id="f2-t"><thead></thead><tbody></tbody></table></div>
<div class="labels" id="f2-cards"></div>
<figure>
  <figcaption><span class="fig">图 09</span><span class="t">十组相对基准净值 (扇形)</span><span class="src">20 组 · 月末调仓 · 等权 · T+1 收盘 · 千 1.5 · 组净值 ÷ 基准净值</span></figcaption>
  <div class="toolbar"><span>因子</span><select id="f2-f"></select>
    <button class="tg" id="f2-d1" aria-pressed="true">全市场</button><button class="tg" id="f2-d2" aria-pressed="false">中证1000</button></div>
  <div class="sub" id="f2-sub"></div>
  <div class="chart tall" id="f2-c1"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 10</span><span class="t">多头端 · 基准 · 多空</span><span class="src">20 组; 多头端 = 单调性为负时因子值最低的一组 (5%); 多空 = 多头相对净值 ÷ 空头相对净值</span></figcaption>
  <div class="chart" id="f2-c2"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 11</span><span class="t">累计 IC</span><span class="src">21 日 IC, 按多头方向取号 (向上 = 方向正确)</span></figcaption>
  <div class="chart" id="f2-c3"></div>
</figure>
<div class="tablewrap"><table id="f2-y"><thead></thead><tbody></tbody></table></div>
<div class="prose" id="f2-p"></div>
</section>'''

CH3 = '''
<!-- ═══════════════════ 第三章 ═══════════════════ -->
<section class="chapter" id="ch3">
<div class="chap-head">
  <span class="num">第三章</span><h2>VWAP 约束下的撤单因子提升</h2>
  <p class="goal">三轮网格里最稳的参数族都带着"委托价偏离当日 VWAP 2% 以上"这个条件。本章回答三件事: 这个条件在物理上是什么; 它过滤掉了谁; 为什么过滤之后因子和择时都变强。</p>
</div>

<h3><span class="k">3.1</span>"偏离 VWAP ≥4%" 不是把单挂到 4 个点外, 是股票已经走出了 4 个点</h3>
<div class="prose">
<p>定义: 距离 = |被撤委托的限价 − 撤单时刻已收盘分钟的累计 VWAP| ÷ VWAP, 4% 就是价格的 4 个百分点。用户的直觉是"把单挂到 4 个点以外是匪夷所思的行为", 于是拆开看: 六个样本日 (2022-03-15 / 2023-06-08 / 2024-02-06 / 2024-09-30 / 2025-04-08 / 2025-08-20) 全 A 大单 (≥100 万) · 存活 ≤10 秒 · 早午开盘各 30 分, 共 76,597 笔, 其中 15.4% 偏离 ≥4%。</p>
</div>
<div class="kpis" id="k31"></div>
<figure>
  <figcaption><span class="fig">图 12</span><span class="t">远档大单快撤的两个拆解</span><span class="src">左: 订单离当时市价多远 (限价 − 该分钟成交均价); 右: 股票本身离当日 VWAP 多远</span></figcaption>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><div class="chart" id="c31a"></div><div class="chart" id="c31b"></div></div>
</figure>
<div class="prose">
<p>结论: 远档单 <b class="hl">82.5% 是股票本身已偏离当日 VWAP ≥3%</b> (中位 4.5–5%), 订单本身 44% 贴市、62% 在 2% 以内; 2020 年深市订单对 (有真实盘口档距) 里 <b>80–87% 挂在第 0 档</b>, 只有 8–9% 在 10 档以外 (近 VWAP 对照组第 0 档只有 59–72%)。方向极不对称: <b>88.5% 是买单且委托价高于 VWAP</b>, 卖单 8.4%。占位价委托 (深市市价 / 本方最优) 只占 1.1%, 不是假象。
  所以"远离 VWAP 的撤单" = 在当天已拉升 4% 以上的强势股上, 大单贴着盘口快速挂撤, 九成是买单 —— 追涨型试探, 不是 VWAP 算法的远距离挂单。</p>
</div>

<h3><span class="k">3.2</span>VWAP 过滤掉了谁: 所有对标 VWAP/TWAP 的切片算法</h3>
<figure>
  <figcaption><span class="fig">图 13</span><span class="t">撤单时长直方图 · 近 VWAP vs 远 VWAP</span><span class="src">六个交易日 · 连续竞价 · 存活 ≤30 秒 · 10 ms 分辨率 · 各自按 0–30 秒总量归一, 展示 0–10 秒</span></figcaption>
  <div class="toolbar">
    <span>池</span><button class="tg" id="c32-p1" aria-pressed="true">全 A</button><button class="tg" id="c32-p2" aria-pressed="false">沪深300 成分</button>
    <span>体量</span><button class="tg" id="c32-s1" aria-pressed="true">大单 ≥100 万</button><button class="tg" id="c32-s2" aria-pressed="false">小单 &lt;4 万</button>
    <span style="margin-left:auto"></span>
    <button class="tg" id="c32-zoom" aria-pressed="false">放大 0–1.5 秒</button>
    <button class="tg" id="c32-log" aria-pressed="true">对数纵轴</button>
  </div>
  <div class="sub" id="c32-sub"></div>
  <div class="chart tall" id="c32"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 14</span><span class="t">3/6/9 秒整撤单的抬升倍数随 VWAP 距离单调下降</span><span class="src">抬升倍数 = 该 10 ms 格笔数 ÷ 0–30 秒内全部 10 ms 格的均值 (全局本底); 样本 &lt;1000 的格不画</span></figcaption>
  <div class="toolbar"><span>池</span><button class="tg" id="c33-p1" aria-pressed="true">全 A</button><button class="tg" id="c33-p2" aria-pressed="false">沪深300 成分</button></div>
  <div class="chart" id="c33"></div>
</figure>
<div class="tablewrap"><table id="t34"><thead></thead><tbody></tbody></table></div>
<div class="prose">
<div id="p32"></div>
</div>

<h3><span class="k">3.3</span>过滤之后因子变强了多少</h3>
<figure>
  <figcaption><span class="fig">图 15</span><span class="t">第四轮网格: 多空价差随 VWAP 距离档的梯度</span><span class="src">占全天撤单比口径 (S1), 每档 2 个因子 (全天 / 开盘) 均值</span></figcaption>
  <div class="toolbar"><span>存活</span><button class="tg" id="c35-a" aria-pressed="true">全部</button><button class="tg" id="c35-h" aria-pressed="false">≤10 秒高频</button>
    <span>体量</span><button class="tg" id="c35-s" aria-pressed="true">小单 ≤4 万</button><button class="tg" id="c35-x" aria-pressed="false">大单 &gt;100 万</button></div>
  <div class="chart" id="c35"></div>
</figure>
<div class="tablewrap"><table id="t36"><thead></thead><tbody></tbody></table></div>
<div class="prose">
<p>无 VWAP 条件的第三章口径因子 (178 个) 多空价差中位数 0.078、前 10% 0.19; 加上 VWAP 距离后, 第四轮 0.127 / 0.24, 第五轮 0.184 / 0.285; |IC| 中位数 0.025 → 0.065 → 0.091。距离梯度是 U 形: 贴着 VWAP (≤0.3%) 和远离 VWAP (2–8%) 两端都强, 中间 (0.5–1%) 最弱 —— 近端与远端是同一信息的两面 (占比互补), 远端更干净。</p>
<p><b>alpha 来源的逆向推演</b> (用户): 一个可能是这个条件<b>剔除了围绕 VWAP 下单的群体</b>, 并且选出了实际价格大幅偏离 VWAP 的标的 —— 相当于剔除了机构玩家之后, 非机构的大额订单主导了宽基指数的方向。3.2 的节拍证据支持前半句 (被滤掉的是对标 VWAP 的算法执行, 不分机构还是高频私募); 3.1 的拆解支持后半句 (留下的是强势股上贴市的大单追涨闪撤)。
  尚未闭合的一环: 截面上"远档占比高的个股后续跑输"与日内过热 / 反转效应同向, 撤单信息比纯价格版 (个股当日偏离 VWAP ≥4% 的持续度) 多出多少, 需要一次增量对照 —— 这是收尾后第一件要补的事。</p>
</div>

<h3><span class="k">3.4</span>正式因子 (VWAP 增强)</h3>
<div class="prose"><p>同一套规则 (20 组 · 多头组 TOP1 硬约束 · 单调性 &gt; 年化超额 &gt; IC &gt; 回撤 · 第二名相关 &lt;0.6), 从带 VWAP 距离条件的三轮网格 (1264 个) 里选。</p></div>
<div class="tablewrap"><table id="f3-t"><thead></thead><tbody></tbody></table></div>
<div class="labels" id="f3-cards"></div>
<figure>
  <figcaption><span class="fig">图 16</span><span class="t">十组相对基准净值 (扇形)</span><span class="src">20 组 · 月末调仓 · 等权 · T+1 收盘 · 千 1.5 · 组净值 ÷ 基准净值</span></figcaption>
  <div class="toolbar"><span>因子</span><select id="f3-f"></select>
    <button class="tg" id="f3-d1" aria-pressed="true">全市场</button><button class="tg" id="f3-d2" aria-pressed="false">中证1000</button></div>
  <div class="sub" id="f3-sub"></div>
  <div class="chart tall" id="f3-c1"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 17</span><span class="t">多头端 · 基准 · 多空</span><span class="src">20 组; 多头端 = 单调性为负时因子值最低的一组 (5%); 多空 = 多头相对净值 ÷ 空头相对净值</span></figcaption>
  <div class="chart" id="f3-c2"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 18</span><span class="t">累计 IC</span><span class="src">21 日 IC, 按多头方向取号 (向上 = 方向正确)</span></figcaption>
  <div class="chart" id="f3-c3"></div>
</figure>
<div class="tablewrap"><table id="f3-y"><thead></thead><tbody></tbody></table></div>
<div class="prose" id="f3-p"></div>

</section>'''

CH4 = '''
<!-- ═══════════════════ 第四章 ═══════════════════ -->
<section class="chapter" id="ch4">
<div class="chap-head">
  <span class="num">第四章</span><h2>撤单因子的大盘择时</h2>
  <p class="goal">大单撤单在截面上做不成稳定因子 (太稀), 但它的市场级总量是一个择时指标: 剔除对标 VWAP 的算法执行之后, 剩下的大单追涨闪撤热度, 指向沪深300 的方向。</p>
</div>
<h3><span class="k">4.1</span>信号定义与检验方法</h3>
<div class="note" id="sig-box"></div>
<div class="prose">
<p><b>标准择时检验</b> (用户指定): 任意周期的量指标 → 相对过去 120 个交易日的滚动分位 → 切 5 档 → 每档触发的日子 T+1 收盘做多指数、静止持有 5 根 (持有期内不再触发, 样本非重叠) → 看各档收益随分位是否单调, 且<b>必须逐年看</b>。不用阈值空仓, 不做纯数据导向的分段规则 (如"80–90% 分位加空", 已撤回)。
  起点 2021-09: 2021-07-23 之前上交所没有逐笔委托, 沪深300 七成成分在沪市, 更早的信号是残缺的。</p>
<p><b>平滑</b>: 对分子 (撤单笔数) 与分母 (成交额) 各自做 5 日平滑再相除, 不是先除再平滑; 分母用成交额抵掉市场活跃度的水平变化 (2024-09 后成交额暴涨, 绝对量的分位失真)。不平滑的基线全期 ρ 0.7 是各年混合的假象, 逐年只有 0.1 / 0.3 / −0.1 / −0.1。</p>
</div>
<h3><span class="k">4.2</span>指数与信号</h3>
<figure>
  <figcaption><span class="fig">图 19</span><span class="t">沪深300 与信号分位</span><span class="src">上: 指数收盘; 下: 信号相对过去 120 日的分位, 颜色 = 档位</span></figcaption>
  <div class="chart tall" id="c41"></div>
</figure>
<h3><span class="k">4.3</span>分档检验: 逐年单调性与各档净值</h3>
<figure>
  <figcaption><span class="fig">图 20</span><span class="t">各档触发后持有 5 根的均值收益 · 逐年</span><span class="src">120 日分位 5 档 · 非重叠; 图例里的 ρ 是该年五档均值收益与档位的 Spearman 相关</span></figcaption>
  <div class="chart" id="c43"></div>
</figure>
<figure>
  <figcaption><span class="fig">图 21</span><span class="t">各档触发后持有 5 根的累计净值</span><span class="src">仅持仓期复利 (各档一年只持约 50–70 天), 虚线 = 同机制无条件持有</span></figcaption>
  <div class="chart tall" id="c42"></div>
</figure>
<div class="prose" id="p43"></div>
<h3><span class="k">4.4</span>稳健性: 8 组参数 × 平滑窗口</h3>
<div class="tablewrap"><table id="t44"><thead></thead><tbody></tbody></table></div>
<div class="tablewrap"><table id="t45"><thead></thead><tbody></tbody></table></div>
<div class="prose">
<p>5 日与 20 日的逐年单调性打平 (0.47 vs 0.51), 但 20 日平滑配 5 根持有是错配: 信号平均 6 天才换档, 非重叠规则把连续触发都丢掉, 样本少 24%, 趋势年顶档只剩 3–4 笔评不了; 5 日每档每年 ≥9 笔、价差 t 最高。10 日在 2023 年四组参数全负, 但只靠顶档 5 笔交易 —— 每档 ≤5 笔的年份 ρ 不可信, 这是所有粘滞信号在趋势年的共同弱点。
  <b>多重检验自检</b>: 单年 5 档 ρ 的噪声 σ≈0.5, 测过 32 个配置后最优格的期望就有 ≈0.5, 所以 0.75 只算中等偏强证据; 更可信的是全家族同向 —— 27 个平滑配置逐年 ρ 均值全部为正 (中位 0.45)。</p>
</div>
</section>'''

APPX = '''
<section class="chapter" id="method">
<div class="chap-head"><span class="num">附</span><h2>口径、限制与产物</h2></div>
<div class="note" id="method-body"></div>
<ol class="caveats" id="caveats"></ol>
<h3>产物清单 (收尾精简包)</h3>
<div class="tablewrap"><table id="t-assets"><thead></thead><tbody></tbody></table></div>
<h3>研究过程报告 (附录, 不再维护)</h3>
<div class="note" id="appendix-links"></div>
</section>'''

OVERRIDE_JS = r'''
// ── 尖峰倍数口径统一改为「全局本底」: 该格笔数 ÷ 0–30 秒内全部 10 ms 格的均值 (用户 2026-09-21 指定; 原口径为邻格中位数, 3 秒峰周围也厚故被低估)
{
  const meanOf = a => a.reduce((x,y)=>x+y,0)/a.length;
  const gl = (a, ms, cell=DATA.binA) => { const m = meanOf(a); const v = a[Math.round(ms/cell)]; return m>0 && v!=null ? v/m : null; };
  const avg = xs => { const v = xs.filter(x=>x!=null); return v.length? v.reduce((a,b)=>a+b,0)/v.length : null; };
  const rhythmCells = []; for (let ms=250; ms<=30000; ms+=250) rhythmCells.push(ms);
  const topPeaks = a => rhythmCells.map(ms=>({ms, n:a[Math.round(ms/DATA.binA)]||0, ratio:+((gl(a,ms)||0).toFixed(2))})).sort((x,y)=>y.ratio-x.ratio).slice(0,12);
  for (const y of DATA.years) {
    DATA.peaksA[y] = topPeaks(DATA.A[y]);
    for (const sz of DATA.sizes) DATA.peaksD[y][sz] = topPeaks(DATA.D[y][sz]);
    for (let i=0;i<DATA.sizes.length;i++) { const a = DATA.D[y][DATA.sizes[i]], R = DATA.facts.size_year[y][DATA.short[i]];
      R.lift1=gl(a,1000); R.lift2=gl(a,2000); R.lift3=gl(a,3000); R.lift5=gl(a,5000); R.lift6=gl(a,6000); R.lift9=gl(a,9000);
      R.lift_half = avg(Array.from({length:30},(_,j)=>gl(a,500+1000*j))); R.lift_quarter = avg(Array.from({length:60},(_,j)=>gl(a,250+500*j))); }
    for (const b of DATA.bands) for (const s of DATA.sessions) { const h = DATA.hist[y][b][s]; if(!h||!h.length) continue; const P = DATA.peaks[y][b][s]; const cell = 10000/h.length;
      P.sec = Array.from({length:9},(_,k)=>gl(h,(k+1)*1000,cell)); P["整数秒"]=avg(P.sec); P["3/6/9 秒"]=avg([P.sec[2],P.sec[5],P.sec[8]]);
      P["半秒"]=avg(Array.from({length:10},(_,j)=>gl(h,500+1000*j,cell))); P["1/4 秒"]=avg(Array.from({length:20},(_,j)=>gl(h,250+500*j,cell))); }
  }
}
'''

NEW_JS = r'''
// ═════════════════ 第二章 ═════════════════
const NS = (x,d=2)=> x==null||!isFinite(x)? "—" : (+x).toFixed(d);
const PC = (x,d=1)=> x==null||!isFinite(x)? "—" : (x*100).toFixed(d)+"%";
const lerp = (a,b,k)=>{const A=a.match(/\w\w/g).map(x=>parseInt(x,16)),B=b.match(/\w\w/g).map(x=>parseInt(x,16));return "#"+A.map((v,j)=>Math.round(v+(B[j]-v)*k).toString(16).padStart(2,"0")).join("");};
const DCOL = t => [t.accent, t.sizes[3], t.neg];
$("#lede").innerHTML = `本报告汇总 <b class="hl">${D8(M.start)} ~ ${D8(M.end)}</b> 共 ${M.days} 个交易日、<b class="hl">${fmtN(M.total)}</b> 条撤单配对记录上的全部工作, 四章递进:
  第一章从撤单的毫秒节拍、体量与时段辨认市场参与者 (TWAP 算法的整数秒指纹); 第二章把标签做成截面因子, 找到"小微盘有效、沪深300 失效"的流动性梯度并选出正式因子;
  第三章回答 VWAP 距离条件在物理上是什么、滤掉了谁、为什么过滤后变强; 第四章把剔除算法执行后的大单追涨热度做成沪深300 择时信号。`;
{
  const DM = ["全市场","中证1000","沪深300"];
  const mkBar = (id, obj, order, name) => reg(id, t=>({grid:{...grid(),left:56,bottom:40},tooltip:{...tip(t),valueFormatter:v=>PC(v)},
    legend:{data:DM,top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"category",data:order,...ax(t),axisLabel:{color:t.ink3,fontSize:11,interval:0}},
    yAxis:{type:"value",...ax(t),name:"多空价差年化",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}},
    series:DM.map((d,i)=>({name:d,type:"bar",data:order.map(k=>obj[k]? obj[k][d+"|ls"] : null),itemStyle:{color:DCOL(t)[i],borderRadius:[3,3,0,0]}}))}));
  mkBar("c21a", DOM.by_vol, ["小单","大单","中大单"]);
  mkBar("c21b", DOM.by_dist, ["无距离","0.1–0.3%","0.3–0.5%","0.5–1%","1–2%","2–4%","4–8%",">8%"].filter(k=>DOM.by_dist[k]));
  reg("c22", t=>({grid:{...grid(),left:60,bottom:44},tooltip:{...tip(t),trigger:"item",formatter:p=>`全市场 ${PC(p.value[0])} · ${p.seriesName.split(" ")[0]} ${PC(p.value[1])}`},
    legend:{data:[`中证1000 (秩相关 ${NS(DOM.rank_corr["全市场-中证1000"],2)})`,`沪深300 (秩相关 ${NS(DOM.rank_corr["全市场-沪深300"],2)})`],top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"value",name:"全市场 多空价差",nameLocation:"middle",nameGap:26,...ax(t),axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}},
    yAxis:{type:"value",name:"另一域 多空价差",...ax(t),axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}},
    series:[{name:`中证1000 (秩相关 ${NS(DOM.rank_corr["全市场-中证1000"],2)})`,type:"scatter",symbolSize:5,data:DOM.scatter,itemStyle:{color:t.accent,opacity:.5}},
            {name:`沪深300 (秩相关 ${NS(DOM.rank_corr["全市场-沪深300"],2)})`,type:"scatter",symbolSize:5,data:DOM.scatter_hs,itemStyle:{color:t.neg,opacity:.55}}]}));
}

function factorBlock(pfx, F, corrs, intro){
  const role = c => D2.roles[c] || ""; let fi = 0, dom = "全市场";
  const DEF = c => (F.find(f=>f.code===c)||{}).meta?.description || "";
  $("#"+pfx+"-t").innerHTML = `<thead><tr><th>角色</th><th class="tw">定义</th><th>域</th><th class="num">IC</th><th class="num">IC 胜率</th><th class="num">单调性 (20 组)</th><th class="num">多头超额<br><span class="small">对市值加权基准</span></th><th class="num">多头超额<br><span class="small">对同池等权</span></th><th class="num">多空年化</th><th class="num">多头最大回撤</th><th class="num">覆盖率</th><th class="num">两者相关</th></tr></thead><tbody>`
    + F.map((f,i)=>["全市场","中证1000"].map((d,j)=>{const m=f.metrics[d], s=f.domains[d].stats;
      return `<tr${j===0?' class="hl"':""}>${j===0?`<td rowspan="2"><b>${role(f.code)}</b><br><span class="small mono">${f.code}</span></td><td rowspan="2" class="tw">${f.meta.factor_name}<br><span class="small">${DEF(f.code)}</span><br><span class="small">选出层级: ${f.level}</span></td>`:""}
        <td>${d}</td><td class="num">${NS(Math.abs(m.ic),3)}</td><td class="num">${PC(s.ic_win,0)}</td><td class="num">${NS(Math.abs(m.mono),2)}</td><td class="num ${m.ann_rel>0?"pos":"neg"}">${PC(m.ann_rel)}</td><td class="num">${PC(m.ann_ew)}</td><td class="num">${PC(m.ls)}</td><td class="num neg">${PC(m.mdd_abs)}</td><td class="num">${PC(m.cov,0)}</td><td class="num">${j===0?(i===0?"—":NS(corrs,2)):""}</td></tr>`;}).join("")).join("") + `</tbody>`;
  $("#"+pfx+"-cards").innerHTML = F.map(f=>{const a=f.domains["全市场"].stats, b=f.domains["中证1000"].stats;
    return `<div class="label"><div class="who">${role(f.code)} · ${f.code}</div><div class="what">${f.meta.factor_name}</div>
      <div class="ev">全市场 IC ${NS(a.ic_mean,3)} 胜率 ${PC(a.ic_win,0)} · 多头超额 ${NS(a.long_ann_rel,1)}% · 多空 ${NS(a.ls_ann,1)}% · 回撤 ${NS(a.long_mdd_abs,1)}%<br>中证1000 IC ${NS(b.ic_mean,3)} 胜率 ${PC(b.ic_win,0)} · 多头超额 ${NS(b.long_ann_rel,1)}% · 多空 ${NS(b.ls_ann,1)}% · 回撤 ${NS(b.long_mdd_abs,1)}%</div></div>`;}).join("");
  const yfmt = (dates) => (v,i)=> (i===0 || dates[i-1].slice(0,4)!==v.slice(0,4))? v.slice(0,4) : "";
  const draw = () => {
    const f = F[fi], d = f.domains[dom], G = Object.keys(d.groups_rel);
    $("#"+pfx+"-sub").innerHTML = `<b>${role(f.code)}</b> · ${dom} · 多头端 = 第 ${d.long_group+1} 组。十组相对年化: ${d.group_ann_rel.map(v=>NS(v,1)+"%").join(" / ")}`;
    reg(pfx+"-c1", t=>({grid:{...grid(),right:26},tooltip:{...tip(t),valueFormatter:v=>NS(v,3)},legend:{data:G,top:0,type:"scroll",textStyle:{color:t.ink2,fontSize:11}},
      dataZoom:[{type:"inside"},{type:"slider",height:15,bottom:6,borderColor:t.line,textStyle:{color:t.ink3,fontSize:10}}],
      xAxis:{type:"category",data:d.dates,...ax(t),axisLabel:{color:t.ink3,fontSize:10,formatter:yfmt(d.dates)}},
      yAxis:{type:"log",...ax(t),name:"相对基准净值",min:"dataMin",max:"dataMax",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>NS(v,2)}},
      series:G.map((g,i)=>({name:g,type:"line",showSymbol:false,data:d.groups_rel[g],lineStyle:{width:i===d.long_group?2.4:1.2,color:lerp(t.pos,t.neg,i/(G.length-1))},itemStyle:{color:lerp(t.pos,t.neg,i/(G.length-1))}}))}));
    reg(pfx+"-c2", t=>({grid:{...grid(),right:26},tooltip:{...tip(t),valueFormatter:v=>NS(v,3)},legend:{data:["多头端 (绝对)","基准","多头相对基准","多空"],top:0,textStyle:{color:t.ink2,fontSize:11}},
      dataZoom:[{type:"inside"}],xAxis:{type:"category",data:d.dates,...ax(t),axisLabel:{color:t.ink3,fontSize:10,formatter:yfmt(d.dates)}},
      yAxis:{type:"log",...ax(t),name:"净值 (log)",min:"dataMin",max:"dataMax",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>NS(v,2)}},
      series:[{name:"多头端 (绝对)",type:"line",showSymbol:false,data:d.long_abs,lineStyle:{width:2,color:t.accent},itemStyle:{color:t.accent}},
              {name:"基准",type:"line",showSymbol:false,data:d.bench_abs,lineStyle:{width:1.2,color:t.ink3,type:"dashed"},itemStyle:{color:t.ink3}},
              {name:"多头相对基准",type:"line",showSymbol:false,data:d.long_rel,lineStyle:{width:1.6,color:t.pos},itemStyle:{color:t.pos}},
              {name:"多空",type:"line",showSymbol:false,data:d.ls,lineStyle:{width:1.6,color:t.mark},itemStyle:{color:t.mark}}]}));
    reg(pfx+"-c3", t=>({grid:{...grid(),right:26},tooltip:{...tip(t),valueFormatter:v=>NS(v,2)},xAxis:{type:"category",data:d.dates,...ax(t),axisLabel:{color:t.ink3,fontSize:10,formatter:yfmt(d.dates)}},
      yAxis:{type:"value",...ax(t),name:"累计 IC"},series:[{type:"line",showSymbol:false,data:d.cum_ic,areaStyle:{opacity:.12,color:t.accent},lineStyle:{width:1.8,color:t.accent},itemStyle:{color:t.accent}}]}));
    const Y = Object.keys(d.yearly);
    $("#"+pfx+"-y").innerHTML = `<thead><tr><th>${role(f.code)} · ${dom} · 年份</th>`+Y.map(y=>`<th class="num">${y}</th>`).join("")+`<th class="num">全期</th></tr></thead><tbody>`
      + [["IC 均值", y=>NS(d.yearly[y].ic,3), NS(d.stats.ic_mean,3)],["IC 胜率", y=>PC(d.yearly[y].ic_win,0), PC(d.stats.ic_win,0)],["多头相对基准收益", y=>PC(d.yearly[y].long_rel), NS(d.stats.long_ann_rel,1)+"% 年化"],["多头绝对收益", y=>PC(d.yearly[y].long_abs), NS(d.stats.long_ann_abs,1)+"% 年化"],["多空收益", y=>PC(d.yearly[y].ls), NS(d.stats.ls_ann,1)+"% 年化"]]
        .map(([n,fn,tot])=>`<tr><td>${n}</td>`+Y.map(y=>`<td class="num">${fn(y)}</td>`).join("")+`<td class="num"><b>${tot}</b></td></tr>`).join("") + `</tbody>`;
  };
  sel(pfx+"-f", F.map(f=>`${role(f.code)} · ${f.code}`), `${role(F[0].code)} · ${F[0].code}`, v=>{fi=F.findIndex(f=>v.endsWith(f.code));draw();});
  const setD = d=>{dom=d;$("#"+pfx+"-d1").setAttribute("aria-pressed",d==="全市场");$("#"+pfx+"-d2").setAttribute("aria-pressed",d==="中证1000");draw();};
  $("#"+pfx+"-d1").onclick=()=>setD("全市场"); $("#"+pfx+"-d2").onclick=()=>setD("中证1000");
  draw(); $("#"+pfx+"-p").innerHTML = intro(F);
}
{
  const F2 = D2.factors.filter(f=>f.chapter==="ch2"), F3 = D2.factors.filter(f=>f.chapter==="ch3");
  const S = (f,d)=>f.domains[d].stats;
  factorBlock("f2", F2, D2.corr_ch2, F=>`<p>215 个 20 组回测里, 多头组两域都是第一名的只有 ${D2.hard_pass["无VWAP"]+D2.hard_pass["VWAP"]} 个 (无 VWAP ${D2.hard_pass["无VWAP"]}、VWAP ${D2.hard_pass["VWAP"]}) —— 这条硬约束比任何阈值都狠, 它要求因子的最强一端恰好是我们要买的那一端。</p>
    <p><b>${D2.roles[F[0].code]}</b> ${F[0].meta.factor_name}: 全市场 20 组单调性 ${NS(Math.abs(F[0].metrics["全市场"].mono),2)}, IC ${NS(S(F[0],"全市场").ic_mean,3)} (胜率 ${PC(S(F[0],"全市场").ic_win,0)}), 多头超额 ${NS(S(F[0],"全市场").long_ann_rel,1)}% (对同池等权 ${PC(F[0].metrics["全市场"].ann_ew)}), 回撤 ${NS(S(F[0],"全市场").long_mdd_abs,1)}%; 中证1000 单调性 ${NS(Math.abs(F[0].metrics["中证1000"].mono),2)}, 多头超额 ${NS(S(F[0],"中证1000").long_ann_rel,1)}%。它是<b>水平量</b>口径 (存活 1–10 秒的小单撤单的单笔委托额, 越大越跑输): 因子值与流通市值秩相关 ${NS(D2.tilt[F[0].code].mv_rho,2)}, 多头组市值分位 ${NS(D2.tilt[F[0].code].long_mv_pct,2)} —— 有小盘倾斜但不重, 比 2.1 里典型的水平量 (秩相关 0.5 上下) 干净得多; 按规则入选, 倾斜在此标注。</p>
    <p><b>${D2.roles[F[1].code]}</b> ${F[1].meta.factor_name} (两者相关 ${NS(D2.corr_ch2,2)}): 20 组单调性 ${NS(Math.abs(F[1].metrics["全市场"].mono),2)} / ${NS(Math.abs(F[1].metrics["中证1000"].mono),2)}, 多头超额 ${NS(S(F[1],"全市场").long_ann_rel,1)}% / ${NS(S(F[1],"中证1000").long_ann_rel,1)}%, 多空 ${NS(S(F[1],"全市场").ls_ann,1)}%; 市值秩相关 ${NS(D2.tilt[F[1].code].mv_rho,2)}, 市值中性。它是第三章旧稿冠军 (开盘−尾盘小单差值) 在存活 10–30 分那一段上的版本, 时段结构 + 存活时长两个信息叠在一起。</p>`);
  factorBlock("f3", F3, D2.corr_ch3, F=>`<p><b>硬约束改写了第三章的答案。</b> 远离 VWAP 的占比因子 (2–4%、4–8%, IC 0.11–0.12) 全部被挡在外面: 它们的多头端是"远档占比最低"的一组, 但在 20 组里收益最高的不是这一组而是第 2–4 组 —— 它们的 alpha 在空头端 (被追涨过的股票随后跑输), 多头端只是平静。通过硬约束的只有两个, 都是<b>委托价贴近 VWAP (0.3–0.5%) 的小单撤单占比</b>, IC 为正: 贴着 VWAP 挂撤的比例越高 (算法执行、没有被追涨), 后续越强。</p>
    <p><b>${D2.roles[F[0].code]}</b> ${F[0].meta.factor_name}: 全市场 20 组单调性 ${NS(Math.abs(F[0].metrics["全市场"].mono),2)}, IC ${NS(S(F[0],"全市场").ic_mean,3)} (胜率 ${PC(S(F[0],"全市场").ic_win,0)}), 多头超额 ${NS(S(F[0],"全市场").long_ann_rel,1)}% (对同池等权 ${PC(F[0].metrics["全市场"].ann_ew)}), 回撤 ${NS(S(F[0],"全市场").long_mdd_abs,1)}%, 多空 ${NS(S(F[0],"全市场").ls_ann,1)}%; 中证1000 单调性 ${NS(Math.abs(F[0].metrics["中证1000"].mono),2)}, 多头超额 ${NS(S(F[0],"中证1000").long_ann_rel,1)}%; 市值中性 (秩相关 ${NS(D2.tilt[F[0].code].mv_rho,2)})。
    <b>${D2.roles[F[1].code]}</b> ${F[1].meta.factor_name} 是另一个通过硬约束的, 与 A 相关 ${NS(D2.corr_ch3,2)}, 不满足 &lt;0.6, 列出备查。</p>
    <p>与第二章并排: VWAP 条件给出的正式因子 IC ${NS(Math.abs(F[0].metrics["全市场"].ic),3)} vs 第二章第一名 ${NS(Math.abs(D2.factors.filter(f=>f.chapter==="ch2")[0].metrics["全市场"].ic),3)}, 回撤更浅 (${PC(F[0].metrics["全市场"].mdd_abs)} vs ${PC(D2.factors.filter(f=>f.chapter==="ch2")[0].metrics["全市场"].mdd_abs)}), 但多头超额更低 (${PC(F[0].metrics["全市场"].ann_rel)} vs ${PC(D2.factors.filter(f=>f.chapter==="ch2")[0].metrics["全市场"].ann_rel)}) —— 同一个结论: VWAP 约束提升的是排序质量与稳定性, 不是多头端的绝对收益。</p>`);
}
// ═════════════════ 第三章 ═════════════════
{
  const S = D3.semantics;
  $("#k31").innerHTML = [["远档 (≥4%) 占比", PC(S.far_share), `${S.n_far.toLocaleString()} / ${S.n_all.toLocaleString()} 笔`],["股票自身偏离 VWAP ≥3%", PC(S.stock_dev_bins["≥3%"]), `中位 ${PC(S.stock_dev_median)}`],
    ["订单贴市 (离当时市价 <0.5%)", PC(S.gap_bins["<0.5%"]), `2% 以内 ${PC(S.gap_bins["<0.5%"]+S.gap_bins["0.5–2%"])}`],["买单且高于 VWAP", PC(S.dir_sign["买·高于VWAP"]), `卖单合计 ${PC(S.dir_sign["卖·高于VWAP"]+S.dir_sign["卖·低于VWAP"])}`],
    ["订单对 · 挂在第 0 档", `${PC(S.orderpair_2020.touch0[0],0)} / ${PC(S.orderpair_2020.touch0[1],0)}`, `2020-08-03 / 04 深市; 近 VWAP 对照 ${PC(S.orderpair_2020.near_touch0_control[0],0)} / ${PC(S.orderpair_2020.near_touch0_control[1],0)}`],["占位价委托混入", PC(S.placeholder_share), "深市市价 / 本方最优"]]
    .map(([l,v,s])=>`<div class="kpi"><div class="l">${l}</div><b>${v}</b><div class="s">${s}</div></div>`).join("");
  const bar = (id, obj, name, col) => reg(id, t=>({grid:{...grid(),left:52,bottom:40},tooltip:{...tip(t),valueFormatter:v=>PC(v)},
    xAxis:{type:"category",data:Object.keys(obj),...ax(t),name:name,nameLocation:"middle",nameGap:28},yAxis:{type:"value",...ax(t),max:1,axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}},
    series:[{type:"bar",data:Object.values(obj),itemStyle:{color:col(t),borderRadius:[3,3,0,0]},label:{show:true,position:"top",color:t.ink2,fontSize:11,formatter:p=>PC(p.value)}}]}));
  bar("c31a", S.gap_bins, "订单限价离当时市价", t=>t.accent); bar("c31b", S.stock_dev_bins, "股票当时价格离当日 VWAP", t=>t.neg);
  // 直方图
  let pool="allA", size="big", zoom=false, useLog=true;
  const drawH = () => {
    const near=D3.hist[`${pool}_${size}_near`], far=D3.hist[`${pool}_${size}_far`], n = zoom? 151 : 1001;
    const xs = Array.from({length:n},(_,i)=>(i/100).toFixed(2));
    $("#c32-sub").innerHTML = `${pool==="allA"?"全 A":"沪深300 成分"} · ${size==="big"?"大单 ≥100 万":"小单 <4 万"}: 近 VWAP (≤0.3%) ${near.n.toLocaleString()} 笔, 远 VWAP (≥4%) ${far.n.toLocaleString()} 笔; 各自归一, 每格 10 ms。竖虚线在 ${zoom?"0.25 / 0.5 / 0.75 / 1 秒":"3 / 6 / 9 秒"}。`;
    reg("c32", t=>({grid:{...grid(),right:22},tooltip:{...tip(t),formatter:ps=>ps.length? `时长 <b>${ps[0].axisValue} 秒</b><br>`+ps.map(p=>`${p.marker} ${p.seriesName}: <b>${p.value==null?"—":p.value.toFixed(3)+"%"}</b>`).join("<br>") : ""},
      legend:{data:["近 VWAP ≤0.3% (算法执行区)","远 VWAP ≥4% (过滤后)"],top:0,textStyle:{color:t.ink2,fontSize:11}},
      dataZoom:[{type:"inside"}],xAxis:{type:"category",data:xs,...ax(t),name:"撤单时长 (秒)",nameGap:8,axisLabel:{color:t.ink3,fontSize:11,formatter:v=> zoom? (Math.round(+v*100)%10===0? v : "") : (+v%1===0? v : "")}},
      yAxis:{type:useLog?"log":"value",...ax(t),name:"每 10 ms 格占比",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>v.toFixed(2)+"%"}},
      series:[{name:"远 VWAP ≥4% (过滤后)",type:"line",showSymbol:false,data:far.pct.slice(0,n).map(v=>useLog&&v===0?null:v),lineStyle:{width:1,color:t.neg},itemStyle:{color:t.neg},z:2},
              {name:"近 VWAP ≤0.3% (算法执行区)",type:"line",showSymbol:false,data:near.pct.slice(0,n).map(v=>useLog&&v===0?null:v),lineStyle:{width:1,color:t.accent},itemStyle:{color:t.accent},z:3,
               markLine:{silent:true,symbol:"none",lineStyle:{color:t.mark,type:"dashed",width:1,opacity:.6},label:{show:false},data:(zoom?[25,50,75,100]:[300,600,900]).map(v=>({xAxis:(v/100).toFixed(2)}))}}]}));
  };
  const press=(a,b,on)=>{$("#"+a).setAttribute("aria-pressed",on);$("#"+b).setAttribute("aria-pressed",!on);};
  $("#c32-p1").onclick=()=>{pool="allA";press("c32-p1","c32-p2",true);drawH();}; $("#c32-p2").onclick=()=>{pool="hs300";press("c32-p1","c32-p2",false);drawH();};
  $("#c32-s1").onclick=()=>{size="big";press("c32-s1","c32-s2",true);drawH();}; $("#c32-s2").onclick=()=>{size="tiny";press("c32-s1","c32-s2",false);drawH();};
  toggle("c32-zoom",false,v=>{zoom=v;$("#c32-zoom").textContent=v?"看满 0–10 秒":"放大 0–1.5 秒";drawH();});
  toggle("c32-log",true,v=>{useLog=v;$("#c32-log").textContent=v?"对数纵轴":"线性纵轴";drawH();});
  drawH();
  // 抬升倍数
  const DL=["≤0.3%","0.3–1%","1–4%","4–8%","≥8%"], VB=["小单<4万","中间档","大单≥100万"]; let lp="全A";
  const drawL = () => reg("c33", t=>({grid:{...grid(),left:52,bottom:44},tooltip:{...tip(t),valueFormatter:v=>v==null?"样本<1000":NS(v,2)+"×"},legend:{data:VB,top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"category",data:DL,...ax(t),name:"|委托价 − VWAP| ÷ VWAP",nameLocation:"middle",nameGap:28},yAxis:{type:"value",...ax(t),name:"3/6/9 秒抬升倍数"},
    series:VB.map((v,i)=>({name:v,type:"bar",data:DL.map(d=>{const r=D3.lift.find(x=>x.池===lp&&x.体量===v&&x.距离===d);return r&&r.笔数>=1000? r.抬升369 : null;}),itemStyle:{color:[t.pos,t.mute,t.neg][i],borderRadius:[3,3,0,0]},label:{show:true,position:"top",fontSize:10,color:t.ink2,formatter:p=>p.value==null?"":NS(p.value,1)}}))
      .concat([{type:"line",silent:true,showSymbol:false,data:DL.map(()=>1),lineStyle:{color:t.ink3,type:"dashed",width:1},tooltip:{show:false}}])}));
  $("#c33-p1").onclick=()=>{lp="全A";press("c33-p1","c33-p2",true);drawL();}; $("#c33-p2").onclick=()=>{lp="沪深300";press("c33-p1","c33-p2",false);drawL();};
  drawL();
  const cols=[["lt100ms占比","<100 ms 占比","p"],["占比_100_500","100–500 ms","p"],["占比_500_1000","0.5–1 s","p"],["占比_1_3s","1–3 s","p"],["占比_3_10s","3–10 s","p"],["占比_10_30s","10–30 s","p"],["抬升_四分秒","¼ 秒抬升","x"],["抬升_半秒","半秒","x"],["抬升1","1 秒","x"],["抬升2","2 秒","x"],["抬升3","3 秒","x"],["抬升5","5 秒","x"],["抬升6","6 秒","x"],["抬升9","9 秒","x"]];
  $("#t34").innerHTML = `<thead><tr><th>池 · 体量</th><th>距离</th>`+cols.map(c=>`<th class="num">${c[1]}</th>`).join("")+`</tr></thead><tbody>`
    + [["全A","小单<4万"],["全A","大单≥100万"],["沪深300","小单<4万"],["沪深300","大单≥100万"]].map(([p,s])=>{const nr=D3.subsec.find(x=>x.池===p&&x.体量===s&&x.距离==="≤0.3%"), fr=D3.subsec.find(x=>x.池===p&&x.体量===s&&x.距离==="≥4%"); if(!nr||!fr) return "";
      const row=(r,lab)=>`<tr><td>${p} · ${s}</td><td>${lab}</td>`+cols.map(c=>`<td class="num">${c[2]==="p"?PC(r[c[0]]):NS(r[c[0]],2)}</td>`).join("")+`</tr>`;
      return row(nr,"近 ≤0.3%")+row(fr,"远 ≥4%")+`<tr class="hl"><td></td><td>远 ÷ 近</td>`+cols.map(c=>{const k=fr[c[0]]/nr[c[0]];return `<td class="num ${k<0.7?"pos":k>1.5?"neg":""}">×${NS(k,2)}</td>`;}).join("")+`</tr>`;}).join("") + `</tbody>`;

{
  const L = D3.lift; const g = (p,z,d)=>L.find(x=>x.池===p&&x.体量===z&&x.距离===d);
  const r = (p,z,k)=>{const a=g(p,z,"≤0.3%"), b=g(p,z,"≥4%"); return a&&b&&a[k]>0? b[k]/a[k] : null;};
  const AB=g("全A","大单≥100万","≤0.3%"), AF=g("全A","大单≥100万","≥4%"), HB=g("沪深300","大单≥100万","≤0.3%"), HF=g("沪深300","大单≥100万","≥4%"), SB=g("全A","小单<4万","≤0.3%"), SF=g("全A","小单<4万","≥4%");
  $("#p32").innerHTML = `
    <p><b>按节拍看</b> (倍数 = 该格 ÷ 0–30 秒全部格均值): 六个池 × 体量组合无一例外, 3/6/9 秒尖峰随距离档单调走弱 —— 小单 3 秒峰从 ${NS(SB.抬升3,1)} 倍降到 ${NS(SF.抬升3,1)} 倍 (×${NS(r("全A","小单<4万","抬升3"),2)}), 3/6/9 合计 ×${NS(r("全A","小单<4万","抬升369"),2)}。
      大单最说明问题: 近 VWAP 的大单里 <b>5 秒整撤单是本底的 ${NS(Math.min(AB.抬升5,HB.抬升5),0)}–${NS(Math.max(AB.抬升5,HB.抬升5),0)} 倍</b> (TWAP 切片的指纹), 远离 VWAP 后只剩 ${NS(Math.min(AF.抬升5,HF.抬升5),1)}–${NS(Math.max(AF.抬升5,HF.抬升5),1)} 倍; 整数秒撤单占比从 ${PC(AB.整数秒占比)} / ${PC(HB.整数秒占比)} 降到 ${PC(AF.整数秒占比)} / ${PC(HF.整数秒占比)} (全A / 沪深300)。</p>
    <p><b>按量看, 被滤掉最多的其实是 1 秒内的高频撤单</b> (用户观察): 100 ms–3 s 的算法切片区被掏空 —— 全A 小单 100–500 ms 占比 ×${NS(r("全A","小单<4万","占比_100_500"),2)}、1–3 s ×${NS(r("全A","小单<4万","占比_1_3s"),2)}; 沪深300 大单 0.5–1 s ×${NS(r("沪深300","大单≥100万","占比_500_1000"),2)}、1–3 s ×${NS(r("沪深300","大单≥100万","占比_1_3s"),2)}; 而 <b>&lt;100 ms 的闪撤反而暴涨</b>: 全A 大单 ${PC(AB.lt100ms占比,0)} → ${PC(AF.lt100ms占比,0)}, 沪深300 大单 ${PC(HB.lt100ms占比,0)} → ${PC(HF.lt100ms占比,0)}。
      沪深300 大单的亚秒节拍掉得比 3/6/9 更狠: 四分之一秒 ×${NS(r("沪深300","大单≥100万","抬升_四分秒"),2)}、半秒 ×${NS(r("沪深300","大单≥100万","抬升_半秒"),2)}、1 秒 ×${NS(r("沪深300","大单≥100万","抬升1"),2)}, 3/6/9 ×${NS(r("沪深300","大单≥100万","抬升369"),2)}; 5 秒 ×${NS(r("沪深300","大单≥100万","抬升5"),2)}。</p>
    <p>读法: VWAP 远档滤掉的是<b class="hl">所有对标 VWAP/TWAP 的切片算法</b> —— 机构的 3/6/9、5 秒, 和高频私募的 250/500 ms、1 秒, 后者在大票上被滤得更彻底; 留下来的是不对标基准的东西: &lt;100 ms 的追涨闪撤, 加无节拍的长命单。近涨停 (≥8%) 格里 &lt;100 ms 占比最高、1 秒整与 2 秒整反而冲高 (${NS(g("沪深300","小单<4万","≥8%").抬升1,0)} 倍 / ${NS(g("沪深300","小单<4万","≥8%").抬升2,0)} 倍), 是抢板软件"挂单一秒整撤单重挂"的指纹。</p>`;
}
  // 因子距离梯度
  const GD=["≤0.1%","0.1–0.3%","0.3–0.5%","0.5–1%","1–2%","2–4%","4–8%","≥8%"]; let gs="ALL", gv="VS";
  const drawG = () => reg("c35", t=>({grid:{...grid(),left:56,bottom:44},tooltip:{...tip(t),valueFormatter:v=>PC(v)},legend:{data:["全市场","中证1000","沪深300"],top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"category",data:GD,...ax(t),name:"|委托价 − VWAP| ÷ VWAP",nameLocation:"middle",nameGap:28,axisLabel:{color:t.ink3,fontSize:11,interval:0}},
    yAxis:{type:"value",...ax(t),name:"多空价差年化",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}},
    series:["全市场","中证1000","沪深300"].map((d,i)=>({name:d,type:"bar",data:GD.map(x=>{const r=D3.gradient.find(g=>g.surv===gs&&g.vol===gv&&g.stat==="S1"&&g.dist===x);return r? r[d+"_ls"] : null;}),itemStyle:{color:DCOL(t)[i],borderRadius:[3,3,0,0]}}))}));
  $("#c35-a").onclick=()=>{gs="ALL";press("c35-a","c35-h",true);drawG();}; $("#c35-h").onclick=()=>{gs="HF";press("c35-a","c35-h",false);drawG();};
  $("#c35-s").onclick=()=>{gv="VS";press("c35-s","c35-x",true);drawG();}; $("#c35-x").onclick=()=>{gv="VX";press("c35-s","c35-x",false);drawG();};
  drawG();
  $("#t36").innerHTML = `<thead><tr><th>因子族 (全市场)</th><th class="num">因子数</th><th class="num">有方向</th><th class="num">多空价差 中位</th><th class="num">前 10%</th><th class="num">最高</th><th class="num">|IC| 中位</th><th class="num">前 10%</th><th class="num">最高</th></tr></thead><tbody>`
    + D3.families.map((f,i)=>`<tr${i===0?"":' class="hl"'}><td>${f.family}</td><td class="num">${f.n}</td><td class="num">${f.n_dir}</td><td class="num">${PC(f.ls_median)}</td><td class="num">${PC(f.ls_p90)}</td><td class="num">${PC(f.ls_max)}</td><td class="num">${NS(f.aic_median,3)}</td><td class="num">${NS(f.aic_p90,3)}</td><td class="num">${NS(f.aic_max,3)}</td></tr>`).join("") + `</tbody>`;
}
// ═════════════════ 第四章 ═════════════════
{
  const SP=D4.spec, SR=D4.series, YS=D4.years;
  $("#sig-box").innerHTML = `<b>正式择时信号</b><br>分子 = ${SP.numerator}<br>分母 = ${SP.denominator}<br>规则 = ${SP.rule}<br>
    <span class="small">经济含义: 剔除对标 VWAP 的算法执行后, 沪深300 成分股上"大单贴市快速挂撤 (九成买单) 且股票已拉升 4% 以上"的热度, 按成交额归一。热度高 → 指数随后一周涨 (档 4), 热度消失 → 阴跌 (档 0)。样本 2021-09 起 (沪市逐笔委托 2021-07-23 接入)。</span>`;
  const bins = SR.bin, qs = SR.quantile, dates = SR.dates;
  const binCol = t => [t.neg, lerp(t.neg,t.mute,.6), t.mute, lerp(t.mute,t.pos,.6), t.pos];
  reg("c41", t=>({tooltip:{...tip(t),formatter:ps=>ps.length? `<b>${ps[0].axisValue}</b><br>`+ps.map(p=>`${p.marker} ${p.seriesName}: <b>${p.seriesName.includes("分位")? (p.value==null?"—":(p.value*100).toFixed(0)+"%") : NS(p.value,1)}</b>`).join("<br>") : "",axisPointer:{type:"line"}},
    axisPointer:{link:[{xAxisIndex:"all"}]},legend:{data:["沪深300 收盘","信号分位 (120 日)"],top:0,textStyle:{color:t.ink2,fontSize:11}},
    grid:[{left:64,right:22,top:34,height:"48%"},{left:64,right:22,top:"62%",height:"28%"}],
    dataZoom:[{type:"inside",xAxisIndex:[0,1]},{type:"slider",xAxisIndex:[0,1],height:14,bottom:4,borderColor:t.line,textStyle:{color:t.ink3,fontSize:10}}],
    xAxis:[{type:"category",data:dates,gridIndex:0,...ax(t),axisLabel:{show:false}},{type:"category",data:dates,gridIndex:1,...ax(t),axisLabel:{color:t.ink3,fontSize:10,formatter:(v,i)=>(i===0||dates[i-1].slice(0,4)!==v.slice(0,4))?v.slice(0,4):""}}],
    yAxis:[{type:"value",gridIndex:0,...ax(t),name:"沪深300",min:"dataMin",max:"dataMax",axisLabel:{color:t.ink3,fontSize:11}},{type:"value",gridIndex:1,...ax(t),name:"分位",min:0,max:1,axisLabel:{color:t.ink3,fontSize:11,formatter:v=>(v*100).toFixed(0)+"%"}}],
    visualMap:{type:"piecewise",show:true,seriesIndex:1,dimension:1,pieces:[{lt:.2,label:"档0 (<20%)",color:binCol(t)[0]},{gte:.2,lt:.4,label:"档1",color:binCol(t)[1]},{gte:.4,lt:.6,label:"档2",color:binCol(t)[2]},{gte:.6,lt:.8,label:"档3",color:binCol(t)[3]},{gte:.8,label:"档4 (≥80%)",color:binCol(t)[4]}],orient:"horizontal",right:22,top:"53%",textStyle:{color:t.ink2,fontSize:10},itemWidth:12,itemHeight:10},
    series:[{name:"沪深300 收盘",type:"line",showSymbol:false,data:SR.index_close,xAxisIndex:0,yAxisIndex:0,lineStyle:{width:1.6,color:t.ink},itemStyle:{color:t.ink}},
            {name:"信号分位 (120 日)",type:"bar",data:qs,xAxisIndex:1,yAxisIndex:1,barCategoryGap:"0%"}]}));
  const NAVK = Object.keys(D4.nav);
  reg("c42", t=>({grid:{...grid(),right:26,bottom:44},tooltip:{...tip(t),valueFormatter:v=>NS(v,3)},legend:{data:NAVK,top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"time",...ax(t)},yAxis:{type:"log",...ax(t),name:"累计净值 (仅持仓期)",min:"dataMin",max:"dataMax",axisLabel:{color:t.ink3,fontSize:11,formatter:v=>NS(v,2)}},
    series:NAVK.map((k,i)=>({name:k,type:"line",step:"end",showSymbol:false,data:D4.nav[k],lineStyle:k==="无条件持有"?{width:1.3,color:t.ink3,type:"dashed"}:{width:(i===0||i===4)?2.4:1.3,color:binCol(t)[i]},itemStyle:{color:k==="无条件持有"?t.ink3:binCol(t)[i]}}))}));
  const YRS=["2022","2023","2024","2025","全期"].filter(y=>YS[y]);
  reg("c43", t=>({grid:{...grid(),left:52,bottom:44},tooltip:{...tip(t),valueFormatter:v=>NS(v,2)+"%"},legend:{data:YRS.map(y=>`${y} (ρ ${YS[y].rho==null?"—":YS[y].rho.toFixed(1)})`),top:0,textStyle:{color:t.ink2,fontSize:11}},
    xAxis:{type:"category",data:[0,1,2,3,4].map(k=>`档${k}`),...ax(t),name:"信号分位档 (0 = 最低 20%)",nameLocation:"middle",nameGap:28},yAxis:{type:"value",...ax(t),name:"持有 5 根均值收益 (%)"},
    series:YRS.map((y,i)=>({name:`${y} (ρ ${YS[y].rho==null?"—":YS[y].rho.toFixed(1)})`,type:"bar",data:YS[y].mean_pct,itemStyle:{color:y==="全期"?t.ink:[t.sizes[0],t.sizes[1],t.sizes[3],t.sizes[4]][i],borderRadius:[3,3,0,0]}}))}));
  const F5=YS["全期"];
  $("#p43").innerHTML = `<p>全期五档均值收益 ${F5.mean_pct.map(v=>NS(v,2)+"%").join(" / ")} (ρ ${F5.rho}), 逐年 ρ ${YRS.filter(y=>y!=="全期").map(y=>`${y} ${YS[y].rho==null?"—":YS[y].rho}`).join(" · ")}, 四年全正。
    净值图上, 档 4 的收益集中在三段 —— 2024-02 反弹、2024-09 暴涨、2025 下半年; 档 0 的亏损集中在 2023 下半年到 2024-01 的阴跌; 2022 熊市两端接近中性。所以这个指标目前的画像是"参与上涨 + 避开阴跌", 不是预判拐点, 四年半的盈亏由大约四段驱动。</p>
    <p><b>多空天然不对称</b> (用户): 最低档撑起的是股票市场的常态 —— 空头缺乏玩家和工具, 使空头拥挤着大量 alpha 但无法获取; 多头信号应付不了快速上涨。于是不去改档位规则, 而是改指标 (分子分母各自平滑 + 成交额分母), 逐年单调性才立住。</p>`;
  const NC=D4.n_compare; const byN={};
  NC.forEach(r=>{(byN[r.N]=byN[r.N]||[]).push(r);});
  const mean=(a,k)=>{const v=a.map(r=>r[k]).filter(x=>x!=null&&isFinite(x));return v.length? v.reduce((s,x)=>s+x,0)/v.length : null;};
  $("#t44").innerHTML = `<thead><tr><th>平滑窗 N (8 组参数: 分位窗 120/250 × 档数 4/5 × 持有 4/5)</th><th class="num">逐年 ρ 均值</th><th class="num">逐年 ρ 下限均</th><th class="num">逐年正号</th><th class="num">顶−底价差 (每笔)</th><th class="num">t 均</th><th class="num">非重叠样本</th></tr></thead><tbody>`
    + Object.keys(byN).map(N=>{const a=byN[N];return `<tr${N==="5"?' class="hl"':""}><td>${N} 日</td><td class="num">${NS(mean(a,"rho_mean"),2)}</td><td class="num">${NS(mean(a,"rho_min"),2)}</td><td class="num">${a.reduce((s,r)=>s+(r.pos||0),0)} / ${a.reduce((s,r)=>s+(r.nyrs||0),0)}</td><td class="num">${NS(mean(a,"spread_mean"),2)}%</td><td class="num">${NS(mean(a,"t_mean"),2)}</td><td class="num">${Math.round(mean(a,"n_total"))}</td></tr>`;}).join("") + `</tbody>`;
  const RC=D4.ratio_compare.filter(r=>/不平滑 \(基线\)|20日均$|成交额\(亿\) · 分子分母各5日均|成交额\(亿\) · 先除再5日均|全天大单全撤单 · 分子分母各20日均/.test(r.信号));
  $("#t45").innerHTML = `<thead><tr><th>信号 (120 日分位 5 档 持 5 根)</th><th class="num">全期 ρ</th><th class="num">2022</th><th class="num">2023</th><th class="num">2024</th><th class="num">2025</th><th class="num">同号</th><th class="num">档0 年化</th><th class="num">档4 年化</th></tr></thead><tbody>`
    + RC.map(r=>`<tr${/各5日均/.test(r.信号)&&/成交额/.test(r.信号)?' class="hl"':""}><td>${r.信号}</td><td class="num">${NS(r["全期ρ"],1)}</td>`+["2022","2023","2024","2025"].map(y=>`<td class="num">${r["逐年ρ"][y]==null?"—":NS(r["逐年ρ"][y],1)}</td>`).join("")+`<td class="num">${r["逐年同号"]}</td><td class="num neg">${NS(r["档0年化"],1)}%</td><td class="num pos">${NS(r["档4年化"],1)}%</td></tr>`).join("") + `</tbody>`;
}
// ═════════════════ 附 ═════════════════
$("#method-body").innerHTML = `<b>数据</b>: 撤单配对表 <span class="mono">cn_eq_stock_l2_unknow_cancel_pair</span>, 由沪深交易所 level2 逐笔流自建 (深市取成交流的撤单记录, 沪市取委托流的删除记录, 与原始委托按委托号配对), ${D8(M.start)} ~ ${D8(M.end)} 共 ${M.days} 个交易日、${fmtN(M.total)} 条。
  分钟 VWAP 来自米筐分钟行情 (累计成交额 ÷ 累计成交量, 取撤单时刻所在分钟已收盘的最后一根 bar, 无未来信息)。<br><br>
  <b>撤单时长</b> = 撤单时间戳 − 下单时间戳, 分辨率 10 ms, 「整数秒」指恰好落在 N×1000 ms 的格; 抬升倍数 = 该格笔数 ÷ 邻格本底。<b>委托金额</b> = 委托价 × 原始委托量, 分档 4 万 / 20 万 / 100 万 / 500 万。<b>VWAP 距离</b> = |委托价 − 撤单 (或下单) 时刻累计 VWAP| ÷ VWAP。<br><br>
  <b>截面回测</b>: 十组月末等权调仓, T+1 收盘成交, 单边千 1.5 含印花税, 基准 全市场 = 万得全A (881001.WI), 中证1000 = 000852.SH, 沪深300 = 000300.SH; 多空价差 = 多头端相对年化 − 空头端相对年化; 单调性 = 十组终值与组序的 Spearman 相关。<br><br>
  <b>择时</b>: 相对过去 120 日的滚动分位 (只用过去), 5 档, T+1 收盘做多沪深300 静止持有 5 根, 非重叠; 年化按持仓时间折算。`;
$("#caveats").innerHTML = [
  `沪市逐笔委托 <b>2021-07-23 才接入</b>, 之前只有深市; 沪市只含进簿委托 (主动成交的委托不进流), 两市撤单基数口径不同。择时起点因此定在 2021-09。`,
  `委托价对<b>市价 / 本方最优委托</b>是交易所填的占位价 (深市为涨跌停价), 金额分档是量级口径; 在远档大单快撤里这类订单只占 1.1%。`,
  `正式因子的年化超额 (全市场 13% / 中证1000 10%) 没有达到 15% 的原始门槛 —— 三轮网格里没有因子达到, 这是数据的上限不是选择的问题; 沪深300 域三个因子都没有方向。`,
  `择时信号的逐年 ρ 建立在每档每年 9–22 笔非重叠样本上; 三十余个配置里挑出的最优格要按多重检验打折, 家族同向是更可信的证据; 收益由约四段行情驱动, 2022 年两端接近中性。`,
  `VWAP 远档的截面 alpha 与日内过热 / 反转效应同向, 撤单信息相对纯价格版的增量尚未做对照 —— 第三章的因果链在这一环上还是开放的。`,
  `订单对 (每笔委托一行, 含成交 / 档距 / 参考价) 落库到 2020-10-29 (200 / 1511 天) 后暂停; 本报告 3.1 的盘口档距证据用的是其中两天。`,
  `缺 2020-08-03 与 2021-07-06 两个交易日 (源归档损坏); 第一章各图是全市场汇总, 标的级交叉表另建。`,
].map(t=>`<li>${t}</li>`).join("");
$("#t-assets").innerHTML = `<thead><tr><th>类型</th><th class="tw">资产</th><th class="tw">落点</th></tr></thead><tbody>` + [
  ["正式因子 A", "L2C4_ALL_DAY_VS_F5_S1 · 小单 · 偏离 2–4% · 占全天撤单比 · 10 日", "factor/panyue/l2_cancel_rhythm/exploration/factor.py (依赖 4 个 vgf_* matrix)"],
  ["正式因子 B", "L2C5_G3_VS_F7_N10 · 小单 · 5–30 分存活 · 偏离 ≥8% · 占全天撤单比 · 10 日", "同上 (依赖 4 个 vg5_* matrix)"],
  ["备选", "L2C5_K1_VX_F6_N5 · 大单 · 10 秒–1 分 · 下单时刻偏离 4–8% · 5 日 (空头端 alpha)", "同上"],
  ["正式择时信号", "沪深300 成分 · 早午开盘 · ≤10 秒 · ≥4% · 大单撤单笔数 5 日均 ÷ 成交额 5 日均 → 120 日分位 5 档", "exploration/timing/ (面板扫表 + 标准检验脚本)"],
  ["L2 管线", "逐笔解析 / 订单簿重建 / 撤单对·订单对落库 / 分钟 VWAP / 9 张派生表构建器", "data/pipeline/sources/ugreen/l2_cancel_pair/"],
  ["数据事实源", "撤单对 1511 天 (NAS) · 订单对 200 天 · vwap_1m · vwdir (VWAP 距离网格底表) · sessband · intsec", ".data/raw/ugreen/ (NAS) · .data/raw/derived/ (本地副本)"],
  ["实验文档", "SPEC.md: 全部实验 (E1…En) 的设置、结果与用户评价", "factor/panyue/l2_cancel_rhythm/SPEC.md"],
].map(r=>`<tr><td>${r[0]}</td><td class="tw">${r[1]}</td><td class="tw mono">${r[2]}</td></tr>`).join("") + `</tbody>`;
$("#appendix-links").innerHTML = `研究过程中的分报告 (保留链接, 内容已并入本报告或被本报告修正): ` + [
  ["撤单节拍图谱","https://claude.ai/artifact/E1Ts4QkEuhzeFYPihruLiz"],["日内时段与参与者","https://claude.ai/artifact/2pFQNJf1n5jby5DdPM1xVY"],["没有撮合的十五分钟","https://claude.ai/artifact/UfAGCaWuk1CdLPgH7YcaPx"],
  ["撤单身份验证 (第二章旧稿)","https://claude.ai/artifact/2jf4Rd3ytqGuAzRje7UnEs"],["撤单口径因子化 (第三章旧稿)","https://claude.ai/artifact/NDjKxiSCRMF95z6XGEhFCT"],["没有说明书的因子 (广发对照)","https://claude.ai/artifact/KRFCTxg6HWbQizaGYboqtY"],
  ["撤单群体因子","https://claude.ai/artifact/EEm8RoAVTPn1C2GnqBQo8Y"],["撤单存活时长网格","https://claude.ai/artifact/1FCgSzaesrg7ku9poX6SMU"],["撤单 VWAP 网格","https://claude.ai/artifact/UsGXtQk1wA8FMD2zc9qgQz"],["撤单 VWAP 细网格","https://claude.ai/artifact/PY2kmd2kCBtg5P3N3NyWik"],["旧版撤单指纹","https://claude.ai/artifact/JHcXUfTRkbneP6MpP3jGnz"],
].map(([n,u])=>`<a href="${u}" target="_blank" rel="noopener" style="color:var(--accent)">${n}</a>`).join(" · ");
$("#foot").textContent = `撤单指纹 · 最终结论报告 · 数据 ${D8(M.start)} ~ ${D8(M.end)} · ${M.days} 个交易日 · ${M.total.toLocaleString()} 条撤单配对 · 收尾版 ${GEN}`;
'''

gen = datetime.date.today().isoformat()
html = ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>撤单指纹</title>\n"
        "<link rel=\"stylesheet\" href=\"https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:wght@500;600&family=IBM+Plex+Mono:wght@400;500&display=swap\">\n"
        "<script src=\"https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js\"></script>\n" + style + "\n</head><body>\n" + NAV + "\n<div class=\"wrap\">\n"
        + header.replace("从撤单的时间节拍、体量与时段, 辨认 level2 数据里的市场参与者 —— 总报告", "从 TWAP 撤单的节拍指纹, 到小微盘撤单因子, 再到 VWAP 约束与沪深300 择时 —— 最终结论报告")
        + ch1 + CH2 + CH3 + CH4 + APPX + "\n<footer id=\"foot\"></footer>\n</div>\n<script>\n" + ch1_data + "\nconst D2=" + J(D2) + ";\nconst DOM=" + J(DOM) + ";\nconst D3=" + J(D3) + ";\nconst D4=" + J(D4) + ";\nconst GEN=" + J(gen) + ";\n"
        + OVERRIDE_JS + ch1_js + "\n" + NEW_JS + "\n</script></body></html>")
assert "</script>" not in J(D2) + J(DOM) + J(D3) + J(D4)
out = R / "fingerprint_report.html"; out.write_text(html)
print("写出", out, f"{len(html)/1e6:.2f} MB")
