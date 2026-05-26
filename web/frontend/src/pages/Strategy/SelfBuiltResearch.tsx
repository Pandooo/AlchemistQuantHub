import React, { useMemo, useState } from 'react';
import {
  Alert, Button, Card, Col, DatePicker, Divider, Dropdown, Empty, Form, Input, InputNumber,
  Modal, Row, Select, Space, Spin, Steps, Tabs, Tag, Tooltip, Typography, message,
} from 'antd';
import {
  ArrowLeftOutlined, ArrowRightOutlined, CopyOutlined, DownOutlined, ReloadOutlined,
  SearchOutlined, SendOutlined,
} from '@ant-design/icons';
import dayjs, { Dayjs } from 'dayjs';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text } = Typography;
const { TextArea } = Input;
const { RangePicker } = DatePicker;

interface FactorCatalogItem {
  factor_code: string;
  factor_name: string;
  style?: string;
  category?: string;
  standard_path?: string;
}

interface FundCategory {
  code: number;
  label: string;
  count: number;
}

interface FundItem {
  secucode: string;
  secuabbr: string;
  fundtypecode: number | null;
  fundtype: string;
  establishmentdate: string;
}

interface FundDetail {
  secucode: string;
  secuabbr: string;
  fundtype: string;
  performancebenchmark: string;
  riskreturncharacter: string;
  investtarget: string;
  investfield: string;
  briefintro: string;
  establishmentdate: string;
}

interface DispatchResponse {
  task_id: string;
  pid: number;
  session_id: string;
  worktree: string;
  branch: string;
  log_file: string;
  target_dir: string;
  resume_command: string;
  resume_hint: string;
}

const CATEGORY_OPTIONS = [
  { value: 'active', label: '主动选股' },
  { value: 'rotation', label: '行业轮动' },
  { value: 'timing', label: '择时' },
  { value: 'enhancement', label: '指数增强' },
  { value: 'cta', label: 'CTA / 趋势' },
  { value: 'arbitrage', label: '套利 / 对冲' },
];

const BENCHMARK_OPTIONS = [
  { value: '000300.XSHG', label: '沪深300 (000300)' },
  { value: '000905.XSHG', label: '中证500 (000905)' },
  { value: '000852.XSHG', label: '中证1000 (000852)' },
  { value: '000985.XSHG', label: '中证全指 (000985)' },
  { value: '000016.XSHG', label: '上证50 (000016)' },
  { value: '399006.XSHE', label: '创业板指 (399006)' },
  { value: '000688.XSHG', label: '科创50 (000688)' },
];

const FREQ_OPTIONS = [
  { value: 'D', label: '日频 (每日调仓)' },
  { value: 'W', label: '周频 (每周一调仓)' },
  { value: 'M', label: '月频 (每月初调仓)' },
  { value: 'Q', label: '季频 (每季初调仓)' },
];

const ASSET_OPTIONS = [
  { value: 'stock', label: '股票' },
  { value: 'sector', label: '板块' },
  { value: 'bond', label: '债券' },
  { value: 'commodity', label: '商品' },
  { value: 'multi_asset', label: '多资产' },
];

const OPTIMIZER_OPTIONS = [
  {
    value: 'equal_weight',
    label: '等权 (Top-N)',
    desc: '按因子打分取 Top-N 等权持有, 无显式优化器. 适合快速验证因子有效性.',
  },
  {
    value: 'mv_optimize',
    label: '均值方差 (Mean-Variance)',
    desc: 'quant_core.optimizer.mv_optimize — 给定预期收益+协方差, 求最大效用解.',
  },
  {
    value: 'risk_parity_optimize',
    label: '风险平价 (Risk Parity)',
    desc: 'quant_core.optimizer.risk_parity_optimize — 各资产风险贡献相等, 适合稳健配置.',
  },
  {
    value: 'index_enhancement_optimize',
    label: '指数增强 (Index Enhancement)',
    desc: 'quant_core.optimizer.index_enhancement_optimize — 跟踪基准 + 行业/风格中性约束下最大化 alpha.',
  },
  {
    value: 'tracking_error_optimize',
    label: '跟踪误差最小',
    desc: 'quant_core.optimizer.tracking_error_optimize — 最小化与基准的跟踪误差.',
  },
  {
    value: 'cvxpy_general_optimize',
    label: '通用 CVXPY',
    desc: 'quant_core.optimizer.cvxpy_general_optimize — 自定义目标 + 约束, 灵活度最高.',
  },
];

const SelfBuiltResearch: React.FC = () => {
  const [step, setStep] = useState(0);

  const [strategyName, setStrategyName] = useState('');
  const [category, setCategory] = useState('active');
  const [dateRange, setDateRange] = useState<[Dayjs, Dayjs]>([
    dayjs('2018-01-01'),
    dayjs().subtract(1, 'day'),
  ]);
  const [factorCodes, setFactorCodes] = useState<string[]>([]);
  const [benchmark, setBenchmark] = useState('000905.XSHG');
  const [initialCash, setInitialCash] = useState<number>(10_000_000);
  const [commissionBps, setCommissionBps] = useState<number>(3);
  const [stampBps, setStampBps] = useState<number>(10);
  const [slippageBps, setSlippageBps] = useState<number>(2);
  const [rebalanceFreq, setRebalanceFreq] = useState('M');
  const [holdingCount, setHoldingCount] = useState<number>(50);
  const [asset, setAsset] = useState('stock');

  const [optimizer, setOptimizer] = useState('equal_weight');

  const [profileMode, setProfileMode] = useState<'text' | 'fund'>('text');
  const [riskReturnText, setRiskReturnText] = useState('');
  const [fundCategory, setFundCategory] = useState<number | null>(null);
  const [fundQuery, setFundQuery] = useState('');
  const [selectedFund, setSelectedFund] = useState<FundItem | null>(null);

  const [promptContent, setPromptContent] = useState('');
  const [dispatching, setDispatching] = useState(false);

  const { data: factorData, isLoading: factorsLoading } = useQuery({
    queryKey: ['factor-catalog'],
    queryFn: () =>
      apiFetch<{ factors: FactorCatalogItem[]; total: number }>('/factor/catalog'),
  });
  const factorOptions = useMemo(() => {
    const factors = factorData?.factors || [];
    return factors.map((f) => ({
      value: f.factor_code,
      label: `${f.factor_code} — ${f.factor_name || f.factor_code}${f.style ? ` [${f.style}]` : ''}`,
    }));
  }, [factorData]);

  const { data: fundCategoriesData } = useQuery({
    queryKey: ['fund-categories'],
    queryFn: () =>
      apiFetch<{ categories: FundCategory[]; total_live: number; warning?: string }>(
        '/strategy/funds/categories',
      ),
    enabled: profileMode === 'fund',
  });

  const { data: fundSearchData, isLoading: fundSearchLoading } = useQuery({
    queryKey: ['fund-search', fundCategory, fundQuery],
    queryFn: () => {
      const p = new URLSearchParams();
      if (fundCategory !== null) p.set('category', String(fundCategory));
      if (fundQuery) p.set('q', fundQuery);
      p.set('limit', '40');
      return apiFetch<{ items: FundItem[]; total: number }>(
        `/strategy/funds/search?${p.toString()}`,
      );
    },
    enabled: profileMode === 'fund' && fundCategory !== null,
  });

  const { data: fundDetailData, isLoading: fundDetailLoading } = useQuery({
    queryKey: ['fund-detail', selectedFund?.secucode],
    queryFn: () =>
      apiFetch<FundDetail>(`/strategy/funds/${selectedFund!.secucode}`),
    enabled: !!selectedFund,
  });

  const buildPrompt = (): string => {
    const cn = `${(initialCash / 10000).toFixed(0)} 万元`;
    const factorsLine = factorCodes.length
      ? factorCodes.join(', ')
      : '(未选择, 由 agent 在 SPEC 阶段补全)';
    const freqLabel = FREQ_OPTIONS.find((o) => o.value === rebalanceFreq)?.label || rebalanceFreq;
    const benchLabel = BENCHMARK_OPTIONS.find((o) => o.value === benchmark)?.label || benchmark;
    const catLabel = CATEGORY_OPTIONS.find((o) => o.value === category)?.label || category;
    const assetLabel = ASSET_OPTIONS.find((o) => o.value === asset)?.label || asset;
    const optName = OPTIMIZER_OPTIONS.find((o) => o.value === optimizer)?.label || optimizer;
    const optDesc = OPTIMIZER_OPTIONS.find((o) => o.value === optimizer)?.desc || '';

    const profileBlock =
      profileMode === 'fund' && fundDetailData
        ? [
            '### 目标风险收益特征 (拆解自基金)',
            `- 参考基金: \`${fundDetailData.secucode}\` ${fundDetailData.secuabbr} (${fundDetailData.fundtype})`,
            `- 业绩比较基准: ${fundDetailData.performancebenchmark || '(无)'}`,
            `- 风险收益特征 (原文): ${fundDetailData.riskreturncharacter || '(无)'}`,
            `- 投资目标 (原文): ${fundDetailData.investtarget || '(无)'}`,
            '',
            '请 agent 依据上述原文, 拆解出可量化的目标 (年化收益区间 / 最大回撤上限 / 跟踪误差等), 写入 SPEC.md §1 研究目标.',
          ].join('\n')
        : `### 目标风险收益特征\n${riskReturnText || '(待补充)'}`;

    return [
      '## 自建策略研究',
      '',
      `### 策略名称\n${strategyName || '(待命名)'}`,
      '',
      `### 策略类别\n${catLabel}`,
      '',
      '### 回测参数 (rqalpha)',
      `- 时间区间: ${dateRange[0].format('YYYY-MM-DD')} ~ ${dateRange[1].format('YYYY-MM-DD')}`,
      `- 基准: ${benchLabel}`,
      `- 起始资金: ${initialCash.toLocaleString()} (${cn})`,
      `- 佣金: ${commissionBps} bps · 印花税: ${stampBps} bps · 滑点: ${slippageBps} bps`,
      `- 调仓频率: ${freqLabel}`,
      `- 持股数量 / Top-N: ${holdingCount}`,
      `- 资产范围: ${assetLabel}`,
      '',
      '### 候选因子',
      `- standard 因子代码: ${factorsLine}`,
      '',
      '### 组合优化器',
      `- ${optName}`,
      `- 说明: ${optDesc}`,
      '',
      profileBlock,
      '',
      '### 研究要求',
      '1. 在目标研究目录下生成 SPEC.md (参照 /auto-strategy-replicate:spec 规范), 填齐: 数据合约 / 信号生成 / 仓位构造 / 风控 / 评估口径',
      '2. 调用 /auto-strategy-replicate:construct 生成 strategy.py (含 prepare() hook + RQAlphaPlusRunner 入口)',
      '3. 调用 /auto-strategy-replicate:backtest 跑回测, 落 rounds/r1/strategies/*.{json,parquet}',
      '4. 若有研报参考则跑 /auto-strategy-replicate:align, 没有则跳过',
      '5. 完成后 /auto-strategy-replicate:experience 沉淀经验',
    ].join('\n');
  };

  const handleNext = () => {
    if (step === 0) {
      if (!strategyName.trim()) {
        message.warning('请填写策略名称');
        return;
      }
      if (!dateRange[0] || !dateRange[1]) {
        message.warning('请选择回测时间区间');
        return;
      }
    }
    if (step === 2) {
      setPromptContent(buildPrompt());
    }
    setStep((s) => Math.min(3, s + 1));
  };

  const handleBack = () => setStep((s) => Math.max(0, s - 1));

  const handleDispatch = async (agent: 'claude' | 'codex') => {
    if (agent === 'codex') return;
    if (!promptContent.trim()) {
      message.warning('Prompt 不能为空');
      return;
    }
    setDispatching(true);
    try {
      const resp = await apiFetch<DispatchResponse>('/strategy/research-dispatch', {
        method: 'POST',
        body: JSON.stringify({
          name: strategyName,
          category,
          prompt: promptContent,
          agent,
        }),
      });
      Modal.success({
        title: '自建策略已派发',
        width: 640,
        content: (
          <div style={{ fontSize: 13, lineHeight: 1.7 }}>
            <p style={{ marginBottom: 12 }}>
              Claude Code 已在独立 worktree 中开始执行. 后续在
              <Text strong> Claude Code 桌面 app </Text>
              里 resume 该 session 即可监控/接管.
            </p>
            <div
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: 12,
                background: 'var(--surface-subtle)',
                padding: 12,
                borderRadius: 6,
              }}
            >
              <div><Text type="secondary">task_id:</Text> {resp.task_id}</div>
              <div><Text type="secondary">session_id:</Text> {resp.session_id}</div>
              <div><Text type="secondary">branch:</Text> {resp.branch}</div>
              <div style={{ wordBreak: 'break-all' }}>
                <Text type="secondary">worktree:</Text> {resp.worktree}
              </div>
              <div style={{ wordBreak: 'break-all' }}>
                <Text type="secondary">target_dir:</Text> {resp.target_dir}
              </div>
              <div style={{ wordBreak: 'break-all' }}>
                <Text type="secondary">log:</Text> {resp.log_file}
              </div>
            </div>
            <div style={{ marginTop: 12 }}>
              <Text strong style={{ fontSize: 12 }}>接管命令</Text>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4 }}>
                <code
                  style={{
                    flex: 1,
                    padding: '6px 10px',
                    background: 'var(--surface-subtle)',
                    borderRadius: 4,
                    fontSize: 12,
                  }}
                >
                  cd {resp.worktree} &amp;&amp; {resp.resume_command}
                </code>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() => {
                    navigator.clipboard.writeText(
                      `cd ${resp.worktree} && ${resp.resume_command}`,
                    );
                    message.success('已复制到剪贴板');
                  }}
                >
                  复制
                </Button>
              </div>
            </div>
          </div>
        ),
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      Modal.error({ title: '派发失败', content: msg });
    } finally {
      setDispatching(false);
    }
  };

  return (
    <div style={{ flex: 1, padding: '16px 24px', overflow: 'auto' }}>
      <Steps
        current={step}
        size="small"
        style={{ maxWidth: 720, marginBottom: 24 }}
        items={[
          { title: '回测参数' },
          { title: '组合优化器' },
          { title: '风险收益特征' },
          { title: '确认派发' },
        ]}
      />

      {step === 0 && (
        <div style={{ maxWidth: 760 }}>
          <Form layout="vertical">
            <Row gutter={16}>
              <Col span={12}>
                <Form.Item label="策略名称" required tooltip="kebab-case, 用作目录名">
                  <Input
                    value={strategyName}
                    onChange={(e) => setStrategyName(e.target.value)}
                    placeholder="例: sector_momentum, low_vol_growth"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item label="策略类别">
                  <Select
                    value={category}
                    onChange={setCategory}
                    options={CATEGORY_OPTIONS}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item label="回测时间区间" required>
              <RangePicker
                value={dateRange}
                onChange={(v) => v && setDateRange(v as [Dayjs, Dayjs])}
                style={{ width: '100%' }}
                allowClear={false}
              />
            </Form.Item>

            <Form.Item
              label="候选因子 (standard 库)"
              tooltip="从 factor/standard/catalog.yaml 拉取, 支持多选; 留空则由 agent 在 SPEC 阶段补全"
            >
              <Select
                mode="multiple"
                value={factorCodes}
                onChange={setFactorCodes}
                options={factorOptions}
                placeholder={factorsLoading ? '加载中...' : '选择 standard 因子 (可多选)'}
                showSearch
                optionFilterProp="label"
                loading={factorsLoading}
                style={{ width: '100%' }}
                maxTagCount={6}
              />
            </Form.Item>

            <Row gutter={16}>
              <Col span={12}>
                <Form.Item label="基准指数">
                  <Select
                    value={benchmark}
                    onChange={setBenchmark}
                    options={BENCHMARK_OPTIONS}
                    showSearch
                    optionFilterProp="label"
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item label="资产范围">
                  <Select
                    value={asset}
                    onChange={setAsset}
                    options={ASSET_OPTIONS}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            </Row>

            <Row gutter={16}>
              <Col span={8}>
                <Form.Item label="起始资金 (元)">
                  <InputNumber
                    value={initialCash}
                    onChange={(v) => setInitialCash(v ?? 10_000_000)}
                    min={100_000}
                    step={1_000_000}
                    style={{ width: '100%' }}
                    formatter={(v) => `${v}`.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}
                    parser={(v) => Number((v ?? '').replace(/,/g, ''))}
                  />
                </Form.Item>
              </Col>
              <Col span={8}>
                <Form.Item label="调仓频率">
                  <Select
                    value={rebalanceFreq}
                    onChange={setRebalanceFreq}
                    options={FREQ_OPTIONS}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col span={8}>
                <Form.Item label="持股数量 / Top-N">
                  <InputNumber
                    value={holdingCount}
                    onChange={(v) => setHoldingCount(v ?? 50)}
                    min={1}
                    max={500}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            </Row>

            <Row gutter={16}>
              <Col span={8}>
                <Form.Item label="佣金 (bps, 万分之)">
                  <InputNumber
                    value={commissionBps}
                    onChange={(v) => setCommissionBps(v ?? 3)}
                    min={0}
                    max={100}
                    step={0.5}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col span={8}>
                <Form.Item label="印花税 (bps, 仅卖出)">
                  <InputNumber
                    value={stampBps}
                    onChange={(v) => setStampBps(v ?? 10)}
                    min={0}
                    max={100}
                    step={0.5}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col span={8}>
                <Form.Item label="滑点 (bps)">
                  <InputNumber
                    value={slippageBps}
                    onChange={(v) => setSlippageBps(v ?? 2)}
                    min={0}
                    max={100}
                    step={0.5}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item>
              <Button type="primary" icon={<ArrowRightOutlined />} onClick={handleNext}>
                下一步: 选择优化器
              </Button>
            </Form.Item>
          </Form>
        </div>
      )}

      {step === 1 && (
        <div style={{ maxWidth: 760 }}>
          <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={handleBack}
            style={{ marginBottom: 16 }}
          >
            回到回测参数
          </Button>
          <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
            选择组合权重计算方式. 等权适合纯因子验证; 其它优化器需要 SPEC 中明确预期收益 / 协方差 / 约束.
          </Text>
          <Row gutter={[12, 12]}>
            {OPTIMIZER_OPTIONS.map((o) => (
              <Col key={o.value} xs={24} md={12}>
                <Card
                  hoverable
                  onClick={() => setOptimizer(o.value)}
                  style={{
                    border:
                      optimizer === o.value
                        ? '2px solid var(--accent)'
                        : '1px solid var(--line)',
                    background:
                      optimizer === o.value ? 'var(--accent-soft)' : undefined,
                  }}
                  styles={{ body: { padding: 14 } }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Text strong>{o.label}</Text>
                    {optimizer === o.value && <Tag color="blue">已选</Tag>}
                  </div>
                  <Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
                    {o.desc}
                  </Text>
                </Card>
              </Col>
            ))}
          </Row>
          <div style={{ marginTop: 20 }}>
            <Button type="primary" icon={<ArrowRightOutlined />} onClick={handleNext}>
              下一步: 风险收益特征
            </Button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div style={{ maxWidth: 760 }}>
          <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={handleBack}
            style={{ marginBottom: 16 }}
          >
            回到优化器
          </Button>
          <Tabs
            activeKey={profileMode}
            onChange={(k) => setProfileMode(k as 'text' | 'fund')}
            items={[
              { key: 'text', label: '文本描述' },
              { key: 'fund', label: '参考基金 (gild)' },
            ]}
          />

          {profileMode === 'text' && (
            <Form layout="vertical">
              <Form.Item
                label="风险收益特征 / 目标"
                tooltip="自由文本: 年化目标 / 最大回撤上限 / 跟踪误差 / 换手率约束等"
              >
                <TextArea
                  value={riskReturnText}
                  onChange={(e) => setRiskReturnText(e.target.value)}
                  autoSize={{ minRows: 6, maxRows: 14 }}
                  placeholder="例: 年化收益目标 15-20%, 最大回撤不超 20%, 月度换手率 < 30%, 行业暴露相对中证500 偏离不超 ±5%..."
                />
              </Form.Item>
            </Form>
          )}

          {profileMode === 'fund' && (
            <div>
              <Row gutter={12} style={{ marginBottom: 12 }}>
                <Col span={8}>
                  <Select
                    placeholder="第一级: 选择基金分类"
                    value={fundCategory ?? undefined}
                    onChange={(v) => {
                      setFundCategory(v);
                      setSelectedFund(null);
                      setFundQuery('');
                    }}
                    style={{ width: '100%' }}
                    options={(fundCategoriesData?.categories || []).map((c) => ({
                      value: c.code,
                      label: `${c.label} (${c.count})`,
                    }))}
                  />
                </Col>
                <Col span={16}>
                  <Input
                    prefix={<SearchOutlined />}
                    placeholder={
                      fundCategory === null
                        ? '请先选择基金分类'
                        : '第二级: 输入基金代码 (6 位) 或简称关键词'
                    }
                    value={fundQuery}
                    onChange={(e) => setFundQuery(e.target.value)}
                    disabled={fundCategory === null}
                    allowClear
                  />
                </Col>
              </Row>

              {fundCategory !== null && (
                <Card size="small" style={{ marginBottom: 12 }} styles={{ body: { padding: 0 } }}>
                  {fundSearchLoading ? (
                    <div style={{ padding: 24, textAlign: 'center' }}>
                      <Spin size="small" />
                    </div>
                  ) : !fundSearchData?.items?.length ? (
                    <Empty
                      description="无匹配基金"
                      style={{ padding: 16 }}
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                    />
                  ) : (
                    <div style={{ maxHeight: 260, overflow: 'auto' }}>
                      {fundSearchData.items.map((f) => (
                        <div
                          key={f.secucode}
                          onClick={() => setSelectedFund(f)}
                          style={{
                            padding: '8px 12px',
                            borderBottom: '1px solid var(--line)',
                            cursor: 'pointer',
                            background:
                              selectedFund?.secucode === f.secucode
                                ? 'var(--accent-soft)'
                                : 'transparent',
                            display: 'flex',
                            justifyContent: 'space-between',
                            gap: 8,
                          }}
                        >
                          <div>
                            <Text code style={{ fontSize: 12 }}>{f.secucode}</Text>
                            <Text style={{ marginLeft: 8, fontSize: 13 }}>{f.secuabbr}</Text>
                          </div>
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            {f.establishmentdate}
                          </Text>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              )}

              {selectedFund && (
                <Card
                  size="small"
                  title={
                    <Space>
                      <Text code>{selectedFund.secucode}</Text>
                      <Text>{selectedFund.secuabbr}</Text>
                      <Tag color="blue">{selectedFund.fundtype}</Tag>
                    </Space>
                  }
                >
                  {fundDetailLoading ? (
                    <Spin size="small" />
                  ) : fundDetailData ? (
                    <div style={{ fontSize: 12, lineHeight: 1.7 }}>
                      <div>
                        <Text strong>业绩比较基准: </Text>
                        <Text>{fundDetailData.performancebenchmark || '(无)'}</Text>
                      </div>
                      <Divider style={{ margin: '8px 0' }} />
                      <div>
                        <Text strong>风险收益特征 (原文): </Text>
                        <Text>{fundDetailData.riskreturncharacter || '(无)'}</Text>
                      </div>
                      <Divider style={{ margin: '8px 0' }} />
                      <div>
                        <Text strong>投资目标 (原文): </Text>
                        <Text>{fundDetailData.investtarget || '(无)'}</Text>
                      </div>
                      <Alert
                        type="info"
                        showIcon
                        style={{ marginTop: 8, padding: '4px 8px' }}
                        message={
                          <Text style={{ fontSize: 11 }}>
                            agent 将基于上述原文拆解可量化目标 (年化区间 / 回撤上限 / 跟踪误差),
                            写入 SPEC.md §1 研究目标.
                          </Text>
                        }
                      />
                    </div>
                  ) : (
                    <Empty description="无详情" image={Empty.PRESENTED_IMAGE_SIMPLE} />
                  )}
                </Card>
              )}
            </div>
          )}

          <div style={{ marginTop: 20 }}>
            <Button type="primary" icon={<ArrowRightOutlined />} onClick={handleNext}>
              下一步: 生成 Prompt
            </Button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div style={{ maxWidth: 860 }}>
          <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={handleBack}
            style={{ marginBottom: 16 }}
          >
            回到风险收益特征
          </Button>
          <Form layout="vertical">
            <Form.Item
              label={
                <Space>
                  <Text>研究 Prompt</Text>
                  <Text type="secondary" style={{ fontSize: 11, fontWeight: 'normal' }}>
                    (派发前可自由编辑)
                  </Text>
                  <Button
                    size="small"
                    type="text"
                    icon={<ReloadOutlined />}
                    onClick={() => setPromptContent(buildPrompt())}
                  >
                    重新生成
                  </Button>
                </Space>
              }
            >
              <TextArea
                value={promptContent}
                onChange={(e) => setPromptContent(e.target.value)}
                autoSize={{ minRows: 18, maxRows: 36 }}
                style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}
              />
            </Form.Item>

            <Form.Item>
              <Dropdown.Button
                type="primary"
                icon={<DownOutlined />}
                loading={dispatching}
                onClick={() => handleDispatch('claude')}
                menu={{
                  items: [
                    {
                      key: 'claude',
                      label: '派发到 Claude Code',
                      icon: <SendOutlined />,
                    },
                    {
                      key: 'codex',
                      label: (
                        <Tooltip title="Codex 通道即将上线 (WIP)">
                          <span style={{ color: 'var(--muted)' }}>
                            派发到 Codex (WIP)
                          </span>
                        </Tooltip>
                      ),
                      disabled: true,
                    },
                  ],
                  onClick: ({ key }) => handleDispatch(key as 'claude' | 'codex'),
                }}
              >
                <SendOutlined /> 派发到 Claude Code
              </Dropdown.Button>
            </Form.Item>
          </Form>

          <Alert
            type="info"
            showIcon
            style={{ padding: '6px 10px' }}
            message={
              <Text style={{ fontSize: 11 }}>
                派发后任务在独立 worktree + 新 Claude Code session 中后台执行, 产物落
                <Text code style={{ fontSize: 11 }}>
                  {' '}strategy/research/panyue/{category}/{strategyName || '<name>'}/
                </Text>
                . 在 Claude Code 桌面 app 中 <Text code style={{ fontSize: 11 }}>/resume</Text>{' '}
                接管.
              </Text>
            }
          />
        </div>
      )}
    </div>
  );
};

export default SelfBuiltResearch;
