import { useState, useEffect, useCallback, type RefObject } from 'react';

interface CardGridConfig {
  minWidth?: number;
  maxWidth?: number;
  gap?: number;
  rows?: number;
}

interface CardGridResult {
  columns: number;
  cardWidth: number;
  pageSize: number;
}

export function useCardGrid(
  containerRef: RefObject<HTMLElement | null>,
  config: CardGridConfig = {},
): CardGridResult {
  const { minWidth = 200, maxWidth = 350, gap = 16, rows = 4 } = config;

  const calc = useCallback(
    (containerWidth: number): CardGridResult => {
      if (containerWidth <= 0) return { columns: 1, cardWidth: maxWidth, pageSize: rows };

      const colsAtMax = Math.floor((containerWidth + gap) / (maxWidth + gap));
      const safeCols = Math.max(colsAtMax, 1);
      const remaining = containerWidth - safeCols * (maxWidth + gap) + gap;

      let columns: number;
      if (remaining >= minWidth) {
        columns = safeCols + 1;
      } else {
        columns = safeCols;
      }

      const cardWidth = Math.min(maxWidth, (containerWidth - (columns - 1) * gap) / columns);
      return { columns, cardWidth: Math.max(cardWidth, minWidth), pageSize: rows * columns };
    },
    [minWidth, maxWidth, gap, rows],
  );

  const [result, setResult] = useState<CardGridResult>({ columns: 4, cardWidth: maxWidth, pageSize: rows * 4 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setResult(calc(entry.contentRect.width));
      }
    });
    observer.observe(el);
    setResult(calc(el.clientWidth));

    return () => observer.disconnect();
  }, [containerRef, calc]);

  return result;
}
