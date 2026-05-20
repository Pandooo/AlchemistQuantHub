import React, { useState } from 'react';
import { Input, Typography, Button, Form, Select, Card, Row, Col, Steps } from 'antd';
import {
  FundOutlined,
  SwapOutlined,
  LineChartOutlined,
  RiseOutlined,
  DollarOutlined,
  ArrowLeftOutlined,
  SendOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';

const { Text } = Typography;
const { TextArea } = Input;

interface ResearchTemplate {
  key: string;
  icon: React.ReactNode;
  title: string;
  description: string;
  prompt: string;
  defaultCategory: string;
}

const TEMPLATES: ResearchTemplate[] = [
  {
    key: 'active_selection',
    icon: <FundOutlined style={{ fontSize: 28 }} />,
    title: '主动选股',
    description: '基于因子/信号的多头选股策略',
    defaultCategory: 'active',
    prompt: `## 策略研究

### 策略名称
{{name}}

### 策略类型
主动选股

### 研究动机
{{motivation}}

### 研究要求
1. 将策略想法转化为 SPEC.md 规约
2. 按照 AQH 策略研究规范，执行 /auto-strategy:strategy 流程
3. 生成 SPEC.md → 构建 strategy.py → 回测 → 对齐
`,
  },
  {
    key: 'rotation',
    icon: <SwapOutlined style={{ fontSize: 28 }} />,
    title: '行业轮动',
    description: '基于宏观/景气/动量的行业/板块轮动策略',
    defaultCategory: 'rotation',
    prompt: `## 行业轮动策略研究

### 策略名称
{{name}}

### 策略类型
行业轮动

### 研究动机
{{motivation}}

### 研究要求
1. 明确轮动信号来源 (宏观/景气/动量/估值)
2. 定义行业分类和调仓频率
3. 执行 /auto-strategy:spec → construct → backtest
4. 评估行业暴露和换手率
`,
  },
  {
    key: 'timing',
    icon: <LineChartOutlined style={{ fontSize: 28 }} />,
    title: '择时策略',
    description: '基于技术/宏观/情绪信号的仓位择时',
    defaultCategory: 'timing',
    prompt: `## 择时策略研究

### 策略名称
{{name}}

### 策略类型
仓位择时

### 研究动机
{{motivation}}

### 研究要求
1. 定义择时信号和仓位映射规则
2. 明确信号频率和滞后处理
3. 执行 /auto-strategy:spec → construct → backtest
4. 评估择时准确率、最大回撤控制
`,
  },
  {
    key: 'enhancement',
    icon: <RiseOutlined style={{ fontSize: 28 }} />,
    title: '指数增强',
    description: '以基准指数为锚的增强策略',
    defaultCategory: 'enhancement',
    prompt: `## 指数增强策略研究

### 策略名称
{{name}}

### 基准指数
(待指定)

### 研究动机
{{motivation}}

### 研究要求
1. 明确基准指数和跟踪误差约束
2. 定义超额收益来源 (因子/选股/择时)
3. 执行 /auto-strategy:spec → construct → backtest
4. 评估信息比率、跟踪误差、超额稳定性
`,
  },
  {
    key: 'cta',
    icon: <ThunderboltOutlined style={{ fontSize: 28 }} />,
    title: 'CTA / 趋势',
    description: '趋势跟踪 / 动量 / 期货 CTA 策略',
    defaultCategory: 'cta',
    prompt: `## CTA 策略研究

### 策略名称
{{name}}

### 策略类型
CTA / 趋势跟踪

### 研究动机
{{motivation}}

### 研究要求
1. 定义趋势信号和入场/出场规则
2. 明确品种选择和资金管理
3. 执行 /auto-strategy:spec → construct → backtest
4. 评估夏普比率、最大回撤、危机时段表现
`,
  },
  {
    key: 'arbitrage',
    icon: <DollarOutlined style={{ fontSize: 28 }} />,
    title: '套利 / 对冲',
    description: '统计套利、配对交易、对冲策略',
    defaultCategory: 'arbitrage',
    prompt: `## 套利策略研究

### 策略名称
{{name}}

### 策略类型
套利 / 对冲

### 研究动机
{{motivation}}

### 研究要求
1. 定义套利逻辑和配对方式
2. 明确开平仓阈值和止损规则
3. 执行 /auto-strategy:spec → construct → backtest
4. 评估收益稳定性、最大回撤、对市场中性度
`,
  },
];

const CATEGORY_OPTIONS = [
  { value: 'active', label: '主动选股' },
  { value: 'rotation', label: '行业轮动' },
  { value: 'timing', label: '择时' },
  { value: 'enhancement', label: '指数增强' },
  { value: 'cta', label: 'CTA' },
  { value: 'arbitrage', label: '套利' },
];

const HORIZON_OPTIONS = [
  { value: 'D', label: '日频' },
  { value: 'W', label: '周频' },
  { value: 'M', label: '月频' },
  { value: 'Q', label: '季频' },
];

const ASSET_OPTIONS = [
  { value: 'stock', label: '股票' },
  { value: 'sector', label: '板块' },
  { value: 'bond', label: '债券' },
  { value: 'commodity', label: '商品' },
  { value: 'multi_asset', label: '多资产' },
];

const SelfBuiltResearch: React.FC = () => {
  const [step, setStep] = useState(0);
  const [selectedTemplate, setSelectedTemplate] = useState<ResearchTemplate | null>(null);
  const [strategyName, setStrategyName] = useState('');
  const [category, setCategory] = useState('active');
  const [horizon, setHorizon] = useState('M');
  const [asset, setAsset] = useState('stock');
  const [motivation, setMotivation] = useState('');
  const [promptContent, setPromptContent] = useState('');

  const handleSelectTemplate = (tmpl: ResearchTemplate) => {
    setSelectedTemplate(tmpl);
    setCategory(tmpl.defaultCategory);
    setStep(1);
  };

  const handleGeneratePrompt = () => {
    if (!selectedTemplate) return;
    const prompt = selectedTemplate.prompt
      .replace('{{name}}', strategyName || '(待命名)')
      .replace('{{motivation}}', motivation || '(待补充)');
    setPromptContent(prompt);
    setStep(2);
  };

  const handleSubmit = () => {
    console.log('Submit self-built strategy:', {
      template: selectedTemplate?.key,
      strategyName,
      category,
      horizon,
      asset,
      motivation,
      prompt: promptContent,
    });
  };

  const handleBack = () => {
    if (step === 2) setStep(1);
    else if (step === 1) { setStep(0); setSelectedTemplate(null); }
  };

  return (
    <div style={{ flex: 1, padding: '16px 24px', overflow: 'auto' }}>
      <Steps
        current={step}
        size="small"
        style={{ maxWidth: 500, marginBottom: 24 }}
        items={[
          { title: '选择类型' },
          { title: '填写信息' },
          { title: '确认提交' },
        ]}
      />

      {step === 0 && (
        <Row gutter={[16, 16]}>
          {TEMPLATES.map((tmpl) => (
            <Col key={tmpl.key} xs={24} sm={12} md={8}>
              <Card
                hoverable
                onClick={() => handleSelectTemplate(tmpl)}
                style={{ height: '100%' }}
                styles={{ body: { padding: '20px 16px' } }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center', gap: 8 }}>
                  <div style={{ color: 'var(--accent)' }}>{tmpl.icon}</div>
                  <Text strong style={{ fontSize: 15 }}>{tmpl.title}</Text>
                  <Text type="secondary" style={{ fontSize: 12 }}>{tmpl.description}</Text>
                </div>
              </Card>
            </Col>
          ))}
        </Row>
      )}

      {step === 1 && selectedTemplate && (
        <div style={{ maxWidth: 560 }}>
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={handleBack} style={{ marginBottom: 16 }}>
            {selectedTemplate.title}
          </Button>
          <Form layout="vertical">
            <Form.Item label="策略名称" required>
              <Input
                value={strategyName}
                onChange={(e) => setStrategyName(e.target.value)}
                placeholder="例: sector_momentum, dividend_low_vol"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </Form.Item>
            <Form.Item label="策略类别">
              <Select value={category} onChange={setCategory} options={CATEGORY_OPTIONS} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item label="调仓频率">
              <Select value={horizon} onChange={setHorizon} options={HORIZON_OPTIONS} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item label="资产范围">
              <Select value={asset} onChange={setAsset} options={ASSET_OPTIONS} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item label="研究动机 / 策略描述">
              <TextArea
                value={motivation}
                onChange={(e) => setMotivation(e.target.value)}
                placeholder="描述你的策略想法、投资逻辑、或参考来源..."
                autoSize={{ minRows: 4, maxRows: 10 }}
              />
            </Form.Item>
            <Form.Item>
              <Button type="primary" onClick={handleGeneratePrompt} disabled={!strategyName}>
                生成研究 Prompt
              </Button>
            </Form.Item>
          </Form>
        </div>
      )}

      {step === 2 && (
        <div style={{ maxWidth: 640 }}>
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={handleBack} style={{ marginBottom: 16 }}>
            修改信息
          </Button>
          <Form layout="vertical">
            <Form.Item label="研究 Prompt">
              <TextArea
                value={promptContent}
                onChange={(e) => setPromptContent(e.target.value)}
                autoSize={{ minRows: 14, maxRows: 28 }}
                style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}
              />
            </Form.Item>
            <Form.Item>
              <Button type="primary" icon={<SendOutlined />} onClick={handleSubmit}>
                提交到 Claude Code
              </Button>
            </Form.Item>
          </Form>
        </div>
      )}
    </div>
  );
};

export default SelfBuiltResearch;
