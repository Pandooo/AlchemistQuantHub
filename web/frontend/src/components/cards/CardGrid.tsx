import React, { useRef } from 'react';
import { useCardGrid } from '../../hooks/useCardGrid';
import ProductCard from './ProductCard';
import type { ProductItem } from '../../types';

interface CardGridProps {
  items: ProductItem[];
  onEdit?: (item: ProductItem) => void;
  onCopy?: (item: ProductItem) => void;
  onClick?: (item: ProductItem) => void;
}

const CardGrid: React.FC<CardGridProps> = ({ items, onEdit, onCopy, onClick }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const { cardWidth } = useCardGrid(containerRef);

  return (
    <div
      ref={containerRef}
      style={{
        display: 'flex',
        flexWrap: 'wrap',
        gap: 16,
        padding: '16px 0',
      }}
    >
      {items.map((item) => (
        <div key={item.id} onClick={() => onClick?.(item)}>
          <ProductCard
            item={item}
            cardWidth={cardWidth}
            onEdit={onEdit}
            onCopy={onCopy}
          />
        </div>
      ))}
    </div>
  );
};

export default CardGrid;
