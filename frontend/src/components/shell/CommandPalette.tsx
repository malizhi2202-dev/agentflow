import { useTranslation } from '../../language';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';

export interface CommandItem {
  id: string;
  label: string;
  group: string;
  keywords?: string;
}

interface Props {
  open: boolean;
  items: CommandItem[];
  onClose: () => void;
  onSelect: (id: string) => void;
}

export default function CommandPalette({ open, items, onClose, onSelect }: Props) {
  const t = useTranslation();
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIndex(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((item) =>
      `${item.label} ${item.group} ${item.id} ${item.keywords || ''}`.toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  return (
    <div className="af-overlay" role="dialog" aria-modal="true" aria-label={t('全局命令面板', 'Command palette')} onClick={onClose}>
      <div className="af-modal" style={{ maxWidth: 480, padding: 0, overflow: 'hidden' }} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 14px', borderBottom: '1px solid var(--border-subtle)' }}>
          <Search size={15} color="var(--text-muted)" />
          <input
            ref={inputRef}
            aria-label={t('搜索页面或命令', 'Search pages or commands')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
              else if (e.key === 'ArrowDown') {
                e.preventDefault();
                setActiveIndex((idx) => (filtered.length ? (idx + 1) % filtered.length : 0));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActiveIndex((idx) => (filtered.length ? (idx - 1 + filtered.length) % filtered.length : 0));
              } else if (e.key === 'Enter' && filtered[activeIndex]) {
                e.preventDefault();
                onSelect(filtered[activeIndex].id);
                onClose();
              }
            }}
            placeholder={t('跳转页面（工作台、任务、群聊、运行时、微调工厂…）', 'Go to a page…')}
            style={{ flex: 1, border: 'none', outline: 'none', background: 'transparent', fontSize: 13.5, color: 'var(--text-primary)' }}
          />
          <button type="button" className="btn btn-ghost btn-sm" aria-label={t('关闭命令面板', 'Close command palette')} onClick={onClose}>
            <X size={14} />
          </button>
        </div>

        <div style={{ maxHeight: 360, overflowY: 'auto', padding: 8 }}>
          {filtered.length === 0 ? (
            <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)', fontSize: 12.5 }}>
              {t('没有匹配的入口', 'No results')}
            </div>
          ) : (
            filtered.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                onClick={() => { onSelect(item.id); onClose(); }}
                onMouseEnter={() => setActiveIndex(idx)}
                style={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: 'none',
                  background: idx === activeIndex ? 'var(--accent-soft)' : 'transparent',
                  color: idx === activeIndex ? 'var(--accent)' : 'var(--text-primary)',
                  fontSize: 13,
                  fontWeight: idx === activeIndex ? 600 : 400,
                  cursor: 'pointer',
                  textAlign: 'left',
                }}
              >
                <span>{item.label}</span>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{item.group}</span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
