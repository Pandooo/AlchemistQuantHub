import React from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeRaw from 'rehype-raw';

export type DocPreviewKind = 'markdown' | 'code';

interface DocPreviewProps {
  content: string;
  kind?: DocPreviewKind;
  filename?: string;
  empty?: React.ReactNode;
  bordered?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

function inferKind(filename?: string): DocPreviewKind {
  if (!filename) return 'code';
  const lower = filename.toLowerCase();
  if (lower.endsWith('.md') || lower.endsWith('.markdown')) return 'markdown';
  return 'code';
}

const DocPreview: React.FC<DocPreviewProps> = ({
  content, kind, filename, empty, bordered = true, className, style,
}) => {
  const resolved: DocPreviewKind = kind ?? inferKind(filename);

  if (!content) {
    return (
      <div style={{ padding: 16, color: 'var(--muted)', fontSize: 13 }}>
        {empty ?? '(无内容)'}
      </div>
    );
  }

  if (resolved === 'markdown') {
    return (
      <div
        className={['markdown-body', className].filter(Boolean).join(' ')}
        style={{
          fontSize: 13,
          lineHeight: 1.7,
          padding: '8px 16px 24px',
          ...(bordered
            ? {
                background: 'var(--bg-panel)',
                border: '1px solid var(--line)',
                borderRadius: 8,
              }
            : {}),
          ...style,
        }}
      >
        <Markdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeRaw]}>
          {content}
        </Markdown>
      </div>
    );
  }

  return (
    <pre
      className={className}
      style={{
        margin: 0,
        padding: 16,
        fontSize: 12,
        lineHeight: 1.6,
        whiteSpace: 'pre-wrap',
        fontFamily: 'var(--font-mono)',
        ...(bordered
          ? {
              background: 'var(--bg-panel)',
              border: '1px solid var(--line)',
              borderRadius: 8,
            }
          : { background: 'var(--bg-panel)' }),
        ...style,
      }}
    >
      {content}
    </pre>
  );
};

export default DocPreview;
