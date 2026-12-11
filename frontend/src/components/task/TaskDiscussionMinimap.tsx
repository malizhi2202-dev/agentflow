interface MinimapNode {
  id: number;
  author: string;
  resolved?: boolean;
  kind: 'member' | 'agent' | 'system';
}

interface Props {
  items: MinimapNode[];
  onJump: (commentId: number) => void;
}

export default function TaskDiscussionMinimap({ items, onJump }: Props) {
  if (items.length < 3) return null;

  return (
    <nav
      aria-label="讨论快速定位目录"
      style={{
        display: 'flex',
        gap: 4,
        flexWrap: 'wrap',
        alignItems: 'center',
        padding: '6px 10px',
        marginBottom: 10,
        borderRadius: 8,
        border: '1px solid var(--border)',
        background: 'var(--bg-sidebar, #f9f8f5)',
      }}
    >
      <span style={{ fontSize: 11, color: 'var(--text-muted)', marginRight: 4 }}>快速定位：</span>
      {items.slice(0, 16).map((node, index) => (
        <button
          key={node.id}
          type="button"
          onClick={() => onJump(node.id)}
          title={`#${index + 1} ${node.author}${node.resolved ? '（已解决）' : ''}`}
          style={{
            height: 20,
            padding: '0 7px',
            borderRadius: 10,
            border: '1px solid var(--border)',
            fontSize: 10.5,
            cursor: 'pointer',
            background: node.resolved
              ? 'var(--success-soft, #dcfce7)'
              : node.kind === 'agent'
              ? 'var(--ai-soft, #f3e8ff)'
              : 'var(--bg-surface, #fff)',
            color: node.resolved
              ? 'var(--success, #15803d)'
              : node.kind === 'agent'
              ? 'var(--ai-accent, #5b21b6)'
              : 'var(--text-secondary)',
          }}
        >
          #{index + 1} {node.author.slice(0, 6)}{node.resolved ? ' ✓' : ''}
        </button>
      ))}
    </nav>
  );
}
