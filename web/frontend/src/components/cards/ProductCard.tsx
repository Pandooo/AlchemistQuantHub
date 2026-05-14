import React, { useState } from 'react';
import { Typography, Button, Tooltip } from 'antd';
import { EditOutlined, CopyOutlined } from '@ant-design/icons';
import type { ProductItem } from '../../types';
import FactorMiniChart from './FactorMiniChart';
import StrategyMiniChart from './StrategyMiniChart';

const { Text } = Typography;

interface ProductCardProps {
  item: ProductItem;
  cardWidth: number;
  onEdit?: (item: ProductItem) => void;
  onCopy?: (item: ProductItem) => void;
}

const CARD_HEIGHT = 260;
const COVER_RATIO = 0.56; // ~4:3 ish

const ProductCard: React.FC<ProductCardProps> = ({ item, cardWidth, onEdit, onCopy }) => {
  const [hovered, setHovered] = useState(false);
  const coverHeight = Math.round(cardWidth * COVER_RATIO);

  const renderCover = () => {
    const coverStyle: React.CSSProperties = {
      width: '100%',
      height: coverHeight,
      overflow: 'hidden',
      position: 'relative',
      borderRadius: '8px 8px 0 0',
      background: 'var(--surface-subtle)',
    };

    if (item.type === 'factor' && item.factorSeries) {
      return (
        <div style={coverStyle}>
          <FactorMiniChart
            icDates={item.factorSeries.icDates}
            icValues={item.factorSeries.icValues}
            navDates={item.factorSeries.navDates}
            navValues={item.factorSeries.navValues}
            width={cardWidth}
            height={coverHeight}
          />
        </div>
      );
    }

    if (item.type === 'strategy' && item.strategySeries) {
      return (
        <div style={coverStyle}>
          <StrategyMiniChart
            navDates={item.strategySeries.navDates}
            navValues={item.strategySeries.navValues}
            ddDates={item.strategySeries.ddDates}
            ddValues={item.strategySeries.ddValues}
            width={cardWidth}
            height={coverHeight}
          />
        </div>
      );
    }

    if (item.coverUrl) {
      return (
        <div style={coverStyle}>
          <img
            src={item.coverUrl}
            alt={item.title}
            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
          />
        </div>
      );
    }

    // 占位渐变
    return (
      <div
        style={{
          ...coverStyle,
          background: 'linear-gradient(135deg, var(--accent-soft), var(--surface-subtle))',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: 32,
          color: 'var(--muted)',
        }}
      >
        {item.title.charAt(0).toUpperCase()}
      </div>
    );
  };

  return (
    <div
      style={{
        width: cardWidth,
        height: CARD_HEIGHT,
        borderRadius: 8,
        border: '1px solid var(--line)',
        background: 'var(--bg-card)',
        overflow: 'hidden',
        cursor: 'pointer',
        position: 'relative',
        transition: 'box-shadow 0.2s, border-color 0.2s',
        boxShadow: hovered ? 'var(--shadow)' : 'none',
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      {renderCover()}

      <div style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 4 }}>
        <div
          style={{
            fontSize: 13,
            fontWeight: 600,
            color: 'var(--text)',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            display: '-webkit-box',
            WebkitLineClamp: 2,
            WebkitBoxOrient: 'vertical',
            lineHeight: 1.4,
          }}
        >
          {item.title}
        </div>

        {item.description && (
          <Text
            type="secondary"
            style={{
              fontSize: 12,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {item.description}
          </Text>
        )}

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 'auto' }}>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {item.author && `${item.author} · `}
            {item.date}
          </Text>

          {hovered && (
            <div style={{ display: 'flex', gap: 4 }}>
              {onEdit && (
                <Tooltip title="编辑">
                  <Button
                    type="text"
                    size="small"
                    icon={<EditOutlined />}
                    onClick={(e) => { e.stopPropagation(); onEdit(item); }}
                  />
                </Tooltip>
              )}
              {onCopy && (
                <Tooltip title="复制新建">
                  <Button
                    type="text"
                    size="small"
                    icon={<CopyOutlined />}
                    onClick={(e) => { e.stopPropagation(); onCopy(item); }}
                  />
                </Tooltip>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default ProductCard;
