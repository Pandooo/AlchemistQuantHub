import React, { useState } from 'react';
import { Input, Typography, Button, Form, Select, Card, Row, Col, Steps } from 'antd';
import {
  ExperimentOutlined,
  ThunderboltOutlined,
  LineChartOutlined,
  AimOutlined,
  BulbOutlined,
  ArrowLeftOutlined,
  SendOutlined,
  RocketOutlined,
} from '@ant-design/icons';

const { Text, Title, Paragraph } = Typography;
const { TextArea } = Input;

interface ResearchTemplate {
  key: string;
  icon: React.ReactNode;
  title: string;
  description: string;
  prompt: string;
  defaultStyle: string;
}

const TEMPLATES: ResearchTemplate[] = [
  {
    key: 'factor_idea',
    icon: <BulbOutlined style={{ fontSize: 28 }} />,
    title: '因子灵感',
    description: '从一个投资直觉或市场观察出发，构建因子并验证',
    defaultStyle: 'other',
    prompt: `## 自建因子研究

### 因子名称
{{name}}

### 研究动机
{{motivation}}

### 研究要求
1. 将因子灵感转化为 SPEC.md 规约
2. 按照 AQH 因子研究规范，执行 /auto-factor-replicate:factor 流程
3. 生成 SPEC.md → 构建 factor.py → 回测
`,
  },
  {
    key: 'cross_section',
    icon: <ExperimentOutlined style={{ fontSize: 28 }} />,
    title: '截面因子',
    description: '横截面排序类因子: 价值、质量、成长、动量等',
    defaultStyle: 'value',
    prompt: `## 截面因子研究

### 因子名称
{{name}}

### 因子类型
截面排序因子

### 研究动机
{{motivation}}

### 研究要求
1. 定义因子公式、参数、股票池
2. 执行 /auto-factor-replicate:spec → construct → backtest
3. 检查 IC/IR/分组收益
`,
  },
  {
    key: 'timing',
    icon: <LineChartOutlined style={{ fontSize: 28 }} />,
    title: '择时信号',
    description: '时间序列择时信号: 宏观、技术面、情绪面等',
    defaultStyle: 'momentum',
    prompt: `## 择时信号研究

### 信号名称
{{name}}

### 信号类型
时间序列择时

### 研究动机
{{motivation}}

### 研究要求
1. 定义信号公式与阈值
2. 构建因子并执行回测
3. 评估择时准确率和风险收益
`,
  },
  {
    key: 'high_freq',
    icon: <ThunderboltOutlined style={{ fontSize: 28 }} />,
    title: '高频因子',
    description: '基于分钟/tick级数据构建的高频因子',
    defaultStyle: 'momentum',
    prompt: `## 高频因子研究

### 因子名称
{{name}}

### 数据频率
分钟级 / Tick级

### 研究动机
{{motivation}}

### 研究要求
1. 明确数据频率和采样规则
2. 定义聚合方式 (日内 → 日频)
3. 执行 /auto-factor-replicate:spec → construct → backtest
`,
  },
  {
    key: 'alternative',
    icon: <AimOutlined style={{ fontSize: 28 }} />,
    title: '另类因子',
    description: '基于另类数据源: 舆情、资金流、期权等',
    defaultStyle: 'sentiment',
    prompt: `## 另类因子研究

### 因子名称
{{name}}

### 数据来源
{{motivation}}

### 研究要求
1. 明确另类数据源和获取方式
2. 定义因子构建逻辑
3. 执行 /auto-factor-replicate:spec → construct → backtest
4. 评估数据覆盖率和稳定性
`,
  },
  {
    key: 'composite',
    icon: <RocketOutlined style={{ fontSize: 28 }} />,
    title: '复合因子',
    description: '多个子因子加权合成的复合因子',
    defaultStyle: 'other',
    prompt: `## 复合因子研究

### 因子名称
{{name}}

### 组合方式
{{motivation}}

### 研究要求
1. 明确子因子列表和权重方案
2. 定义合成方法 (等权/IC加权/PCA等)
3. 执行 /auto-factor-replicate:spec → construct → backtest
4. 与子因子对比评估增量信息
`,
  },
];

const STYLE_OPTIONS = [
  { value: 'value', label: '价值' },
  { value: 'momentum', label: '动量' },
  { value: 'volatility', label: '波动' },
  { value: 'quality', label: '质量' },
  { value: 'growth', label: '成长' },
  { value: 'liquidity', label: '流动性' },
  { value: 'profit', label: '盈利' },
  { value: 'sentiment', label: '情绪' },
  { value: 'size', label: '规模' },
  { value: 'reversal', label: '反转' },
  { value: 'other', label: '其他' },
];

const SelfBuiltResearch: React.FC = () => {
  const [step, setStep] = useState(0);
  const [selectedTemplate, setSelectedTemplate] = useState<ResearchTemplate | null>(null);
  const [factorName, setFactorName] = useState('');
  const [style, setStyle] = useState('other');
  const [motivation, setMotivation] = useState('');
  const [promptContent, setPromptContent] = useState('');

  const handleSelectTemplate = (tmpl: ResearchTemplate) => {
    setSelectedTemplate(tmpl);
    setStyle(tmpl.defaultStyle);
    setStep(1);
  };

  const handleGeneratePrompt = () => {
    if (!selectedTemplate) return;
    const prompt = selectedTemplate.prompt
      .replace('{{name}}', factorName || '(待命名)')
      .replace('{{motivation}}', motivation || '(待补充)');
    setPromptContent(prompt);
    setStep(2);
  };

  const handleSubmit = () => {
    console.log('Submit self-built:', {
      template: selectedTemplate?.key,
      factorName,
      style,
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

      {/* Step 0: Template cards */}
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

      {/* Step 1: Form */}
      {step === 1 && selectedTemplate && (
        <div style={{ maxWidth: 560 }}>
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={handleBack} style={{ marginBottom: 16 }}>
            {selectedTemplate.title}
          </Button>
          <Form layout="vertical">
            <Form.Item label="因子名称" required>
              <Input
                value={factorName}
                onChange={(e) => setFactorName(e.target.value)}
                placeholder="例: pb_roe_residual, hf_order_imbalance"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </Form.Item>
            <Form.Item label="因子风格">
              <Select
                value={style}
                onChange={setStyle}
                options={STYLE_OPTIONS}
                style={{ width: '100%' }}
              />
            </Form.Item>
            <Form.Item label="研究动机 / 因子描述">
              <TextArea
                value={motivation}
                onChange={(e) => setMotivation(e.target.value)}
                placeholder="描述你的因子想法、投资逻辑、或数据来源..."
                autoSize={{ minRows: 4, maxRows: 10 }}
              />
            </Form.Item>
            <Form.Item>
              <Button type="primary" onClick={handleGeneratePrompt} disabled={!factorName}>
                生成研究 Prompt
              </Button>
            </Form.Item>
          </Form>
        </div>
      )}

      {/* Step 2: Confirm + Submit */}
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
