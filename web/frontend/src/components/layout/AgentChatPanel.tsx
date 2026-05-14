import React, { useState, useRef, useEffect } from 'react';
import { Drawer, Input, Button, Typography, Empty } from 'antd';
import { SendOutlined, ClearOutlined, RobotOutlined } from '@ant-design/icons';
import { useLayoutStore } from '../../stores/layoutStore';
import { useChatStore } from '../../stores/chatStore';
import { apiSSE } from '../../api/client';
import type { ChatMessage } from '../../types';

const { Text } = Typography;

const AgentChatPanel: React.FC = () => {
  const chatOpen = useLayoutStore((s) => s.chatOpen);
  const setChat = useLayoutStore((s) => s.setChat);
  const { messages, sending, addMessage, setSending, clearMessages } = useChatStore();
  const [input, setInput] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const handleSend = () => {
    const text = input.trim();
    if (!text || sending) return;

    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: text,
      timestamp: new Date().toISOString(),
    };
    addMessage(userMsg);
    setInput('');
    setSending(true);

    const assistantId = crypto.randomUUID();
    let buffer = '';

    abortRef.current = apiSSE(
      '/chat',
      { message: text },
      (data) => {
        buffer += data;
        const partial: ChatMessage = {
          id: assistantId,
          role: 'assistant',
          content: buffer,
          timestamp: new Date().toISOString(),
        };
        useChatStore.setState((s) => {
          const existing = s.messages.find((m) => m.id === assistantId);
          if (existing) {
            return { messages: s.messages.map((m) => (m.id === assistantId ? partial : m)) };
          }
          return { messages: [...s.messages, partial] };
        });
      },
      () => setSending(false),
    );
  };

  return (
    <Drawer
      title={
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <RobotOutlined />
          <span>Agent 对话</span>
        </div>
      }
      placement="right"
      size="large"
      open={chatOpen}
      onClose={() => setChat(false)}
      extra={
        <Button type="text" size="small" icon={<ClearOutlined />} onClick={clearMessages}>
          清空
        </Button>
      }
      styles={{
        body: { padding: 0, display: 'flex', flexDirection: 'column', height: '100%' },
        header: { borderBottom: '1px solid var(--line)' },
      }}
    >
      {/* 消息区域 */}
      <div
        ref={scrollRef}
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: 16,
        }}
      >
        {messages.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="发送消息开始对话" style={{ marginTop: 80 }} />
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              style={{
                marginBottom: 12,
                display: 'flex',
                flexDirection: 'column',
                alignItems: msg.role === 'user' ? 'flex-end' : 'flex-start',
              }}
            >
              <Text type="secondary" style={{ fontSize: 11, marginBottom: 4 }}>
                {msg.role === 'user' ? '你' : 'Agent'}
              </Text>
              <div
                style={{
                  maxWidth: '85%',
                  padding: '8px 12px',
                  borderRadius: 8,
                  background: msg.role === 'user' ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                  fontSize: 13,
                  lineHeight: 1.6,
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-word',
                }}
              >
                {msg.content}
              </div>
            </div>
          ))
        )}
      </div>

      {/* 输入区域 */}
      <div
        style={{
          padding: '12px 16px',
          borderTop: '1px solid var(--line)',
          display: 'flex',
          gap: 8,
        }}
      >
        <Input.TextArea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onPressEnter={(e) => {
            if (!e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
          placeholder="输入消息..."
          autoSize={{ minRows: 1, maxRows: 4 }}
          style={{ flex: 1 }}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          loading={sending}
          onClick={handleSend}
          style={{ alignSelf: 'flex-end' }}
        />
      </div>
    </Drawer>
  );
};

export default AgentChatPanel;
