import React, { useState, useEffect, useCallback } from 'react';
import { Badge, Popover, List, Tag, Empty, Button, Tooltip, Typography } from 'antd';
import { BellOutlined, ReloadOutlined } from '@ant-design/icons';
import { apiFetch } from '../../api/client';
import type { Notification } from '../../types';

const { Text } = Typography;
const POLL_INTERVAL = 30_000;

const levelColor: Record<string, string> = { warning: 'orange', info: 'blue' };

function formatTime(ts: string): string {
  try {
    const d = new Date(ts);
    const diff = Date.now() - d.getTime();
    if (diff < 60_000) return '刚刚';
    if (diff < 3600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
    if (diff < 86400_000) return `${Math.floor(diff / 3600_000)} 小时前`;
    return d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  } catch {
    return ts;
  }
}

const NotificationDropdown: React.FC = () => {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [lastReadTs, setLastReadTs] = useState<string>(
    () => localStorage.getItem('aqh_notification_last_read') || '',
  );
  const [selectedItem, setSelectedItem] = useState<Notification | null>(null);

  const fetchNotifications = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiFetch<Notification[]>('/notifications?limit=80');
      setNotifications([...data].reverse());
    } catch {
      /* API not ready yet */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchNotifications();
    const timer = setInterval(fetchNotifications, POLL_INTERVAL);
    return () => clearInterval(timer);
  }, [fetchNotifications]);

  const unreadCount = lastReadTs
    ? notifications.filter((n) => n.timestamp > lastReadTs).length
    : notifications.length;

  const handleOpen = (visible: boolean) => {
    setOpen(visible);
    if (visible && notifications.length > 0) {
      const latest = notifications[0]?.timestamp || '';
      setLastReadTs(latest);
      localStorage.setItem('aqh_notification_last_read', latest);
      setSelectedItem(null);
    }
  };

  const content = (
    <div style={{ width: 400, maxHeight: 480, display: 'flex', flexDirection: 'column' }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '4px 0 8px',
          borderBottom: '1px solid var(--line)',
          marginBottom: 4,
        }}
      >
        <Text strong style={{ fontSize: 14 }}>系统通知</Text>
        <Button type="text" size="small" icon={<ReloadOutlined />} loading={loading} onClick={fetchNotifications} />
      </div>

      {selectedItem ? (
        <div style={{ padding: '8px 0' }}>
          <Button type="link" size="small" style={{ padding: 0, marginBottom: 8 }} onClick={() => setSelectedItem(null)}>
            ← 返回列表
          </Button>
          <div style={{ marginBottom: 8 }}>
            <Tag color={levelColor[selectedItem.level] || 'default'}>
              {selectedItem.level === 'warning' ? '警告' : '信息'}
            </Tag>
            <Text type="secondary" style={{ fontSize: 12 }}>{formatTime(selectedItem.timestamp)}</Text>
          </div>
          <div style={{ fontSize: 13, lineHeight: 1.6, marginBottom: 12 }}>{selectedItem.message}</div>
          {selectedItem.context && Object.keys(selectedItem.context).length > 0 && (
            <div style={{ background: 'var(--surface-subtle)', borderRadius: 6, padding: '8px 12px', fontSize: 12 }}>
              <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>上下文</Text>
              {Object.entries(selectedItem.context).map(([k, v]) => (
                <div key={k}>
                  <Text code style={{ fontSize: 11 }}>{k}</Text>:{' '}
                  <Text style={{ fontSize: 12 }}>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</Text>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : notifications.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无通知" style={{ padding: '24px 0' }} />
      ) : (
        <List
          dataSource={notifications}
          style={{ overflowY: 'auto', maxHeight: 400 }}
          renderItem={(item) => {
            const isUnread = lastReadTs ? item.timestamp > lastReadTs : false;
            return (
              <List.Item
                style={{
                  padding: '8px 4px',
                  cursor: 'pointer',
                  background: isUnread ? 'var(--accent-soft)' : 'transparent',
                  borderRadius: 4,
                }}
                onClick={() => setSelectedItem(item)}
              >
                <div style={{ width: '100%' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 2 }}>
                    <Tag color={levelColor[item.level] || 'default'} style={{ marginRight: 0, fontSize: 11 }}>
                      {item.level === 'warning' ? '警告' : '信息'}
                    </Tag>
                    <Text type="secondary" style={{ fontSize: 11 }}>{formatTime(item.timestamp)}</Text>
                  </div>
                  <div
                    style={{
                      fontSize: 13,
                      lineHeight: 1.5,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {item.message}
                  </div>
                </div>
              </List.Item>
            );
          }}
        />
      )}
    </div>
  );

  return (
    <span style={{ display: 'inline-flex', alignItems: 'center' }}>
      <Popover
        content={content}
        trigger="click"
        open={open}
        onOpenChange={handleOpen}
        placement="bottomRight"
        arrow={false}
      >
        <Tooltip title="系统通知">
          <Badge count={unreadCount} size="small" offset={[-2, 2]}>
            <BellOutlined style={{ fontSize: 18, cursor: 'pointer', color: 'var(--muted)' }} />
          </Badge>
        </Tooltip>
      </Popover>
    </span>
  );
};

export default NotificationDropdown;
