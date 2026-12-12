import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import type { KeyboardEvent, RefObject } from 'react';
import { createPortal } from 'react-dom';
import { AtSign, Bot, UserRound, Sparkles, Wrench } from 'lucide-react';
import './at-menu.css';

const icons = { 成员: UserRound, Agent: Bot, 技能: Sparkles, 工具: Wrench, 所有人: AtSign };
export type AtItem = {
  kind: keyof typeof icons;
  id: string | number;
  name: string;
  hint: string;
  token?: string;
  payload?: string;
};
type Mark = { start: number; end: number; item: AtItem };
type Trigger = { start: number; end: number; query: string };
type Input = RefObject<HTMLTextAreaElement | null>;

function Placements({ input, children }: { input: Input; children: React.ReactNode }) {
  const panel = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const place = () => {
      const root = panel.current;
      const rect = input.current?.getBoundingClientRect();
      if (!root || !rect) return;
      const view = window.visualViewport;
      const top = view?.offsetTop ?? 0;
      const height = view?.height ?? window.innerHeight;
      const width = Math.min(380, window.innerWidth - 24);
      const above = rect.top - top - 16;
      const below = top + height - rect.bottom - 16;
      const up = above >= 146 || above >= below;
      root.style.width = width + 'px';
      root.style.left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)) + 'px';
      root.style.maxHeight = Math.max(90, Math.min(320, up ? above : below)) + 'px';
      root.style.top = (up ? rect.top - 8 : rect.bottom + 8) + 'px';
      root.style.transform = up ? 'translateY(-100%)' : '';
    };
    place();
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    window.visualViewport?.addEventListener('resize', place);
    return () => {
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
      window.visualViewport?.removeEventListener('resize', place);
    };
  }, [input]);
  return createPortal(<div className="af-at-menu" ref={panel}
    onMouseDown={event => event.preventDefault()}>{children}</div>, document.body);
}

export function useAtMenu(input: Input, text: string, change: (value: string) => void,
  items: AtItem[], limit: number, busy = false, message = '', onPick?: (item: AtItem) => void) {
  const id = useId();
  const [trigger, setTrigger] = useState<Trigger | null>(null);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [kind, setKind] = useState('');
  const [index, setIndex] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const composing = useRef(false);
  const close = () => setTrigger(null);
  const reset = () => { close(); setMarks([]); };
  const scan = (field: HTMLTextAreaElement) => {
    if (composing.current || field.selectionStart !== field.selectionEnd) return close();
    const end = field.selectionStart;
    const prefix = field.value.slice(0, end);
    const match = /[@＠]([^\s@＠]{0,60})$/u.exec(prefix);
    if (!match || /[a-z0-9_.+-]$/i.test(prefix.slice(0, match.index))) return close();
    if (trigger?.start !== match.index) setKind('');
    if (trigger?.query !== match[1]) setIndex(0);
    setTrigger({ start: match.index, end, query: match[1] });
  };

  // Preserve the IDs of selected tokens only while their text is intact.
  function replace(start: number, end: number, insert: string, item?: AtItem) {
    const delta = insert.length - (end - start);
    setMarks(old => {
      const next = old.filter(mark => mark.end <= start || mark.start >= end)
        .map(mark => mark.start >= end ? { ...mark, start: mark.start + delta, end: mark.end + delta } : mark);
      if (item) next.push({ start, end: start + insert.length - 1, item });
      return next.sort((a, b) => a.start - b.start);
    });
    change(text.slice(0, start) + insert + text.slice(end));
  }
  const onChange = (event: React.ChangeEvent<HTMLTextAreaElement>) => {
    const field = event.currentTarget;
    const value = field.value;
    let start = 0;
    while (start < field.selectionStart && start < text.length && text[start] === value[start]) start++;
    let end = text.length, newEnd = value.length;
    while (end > start && newEnd > field.selectionStart && text[end - 1] === value[newEnd - 1]) { end--; newEnd--; }
    replace(start, end, value.slice(start, newEnd));
    scan(field);
  };
  const selected = marks.filter(m => text.slice(m.start, m.end) === (m.item.token ?? '@' + m.item.name));
  const agents = [...new Set(selected.filter(m => m.item.kind === 'Agent').map(m => Number(m.item.id)))];
  const body = selected.reduceRight((s, m) => m.item.payload
    ? s.slice(0, m.start) + m.item.payload + s.slice(m.end) : s, text);
  const query = trigger?.query.toLowerCase() || '';
  const matches = trigger ? items.filter(item => (!kind || item.kind === kind) &&
    (item.kind === '所有人' ? [item.name, '全体成员', '全成员', '全员', 'all'] :
      [item.name, item.kind, item.id, item.hint]).some(value => String(value).toLowerCase().includes(query))) : [];
  const disabled = (item: AtItem) => item.kind === 'Agent' && agents.length >= limit && !agents.includes(Number(item.id));
  const active = Math.min(index, matches.length - 1);
  useEffect(() => {
    const option = list.current?.children[active] as HTMLElement | undefined;
    if (option && list.current) {
      const parent = list.current;
      if (option.offsetTop < parent.scrollTop) parent.scrollTop = option.offsetTop;
      else if (option.offsetTop + option.offsetHeight > parent.scrollTop + parent.clientHeight)
        parent.scrollTop = option.offsetTop + option.offsetHeight - parent.clientHeight;
    }
  }, [active, query, kind]);
  const choose = (item: AtItem) => {
    if (!trigger || disabled(item)) return;
    const insert = onPick ? '' : (item.token ?? '@' + item.name) + ' ';
    const caret = trigger.start + insert.length;
    replace(trigger.start, trigger.end, insert, onPick ? undefined : item);
    onPick?.(item);
    close();
    requestAnimationFrame(() => {
      input.current?.focus();
      input.current?.setSelectionRange(caret, caret);
    });
  };
  const keyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) return true;
    if (!trigger) return false;
    const key = event.key;
    if (key === 'Escape') close();
    else if (key === 'ArrowDown' || key === 'ArrowUp') {
      if (matches.length) setIndex((active + (key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length);
    } else if ((key === 'Enter' && !event.shiftKey) || (key === 'Tab' && !event.shiftKey && active >= 0)) {
      if (matches[active]) choose(matches[active]);
      else close();
    } else return false;
    event.preventDefault();
    event.stopPropagation();
    return true;
  };
  const categories = [...new Set(items.map(item => item.kind))].filter(k => k !== '所有人');
  const menu = trigger && <Placements input={input}>
    <div className="af-at-tabs">
      {['', ...categories].map(k => <button type="button" key={k} tabIndex={-1}
        aria-pressed={kind === k} onClick={() => { setKind(k); setIndex(0); }}>{k || '全部'}</button>)}
    </div>
    <div id={id} role="listbox" aria-label="提及候选" ref={list} className="af-at-list">
      {matches.map((item, i) => {
        const Icon = icons[item.kind];
        return <button key={item.kind + item.id} type="button" tabIndex={-1} id={id + i}
          role="option" aria-selected={active === i} disabled={disabled(item)}
          onClick={() => choose(item)} onMouseMove={() => setIndex(i)}>
          <Icon size={17} aria-hidden="true" />
          <span><strong>{item.name}</strong><small>{disabled(item) ? '最多选择 ' + limit + ' 个 Agent' : item.hint}</small></span>
          <em>{item.kind === '所有人' ? '全员' : item.kind}</em>
        </button>;
      })}
    </div>
    {busy ? <div role="status"><span className="af-busy-label">加载中…</span></div>
      : !matches.length || message ? <div role="status">{message || '没有匹配项，换个关键词试试'}</div> : null}
  </Placements>;
  return { menu, open: !!trigger, keyDown, reset, agents, body, props: {
    onChange, onBlur: close, onSelect: (e: React.SyntheticEvent<HTMLTextAreaElement>) => scan(e.currentTarget),
    onCompositionStart: () => { composing.current = true; close(); },
    onCompositionEnd: (e: React.CompositionEvent<HTMLTextAreaElement>) => { composing.current = false; scan(e.currentTarget); },
    'aria-haspopup': 'listbox' as const, 'aria-controls': trigger ? id : undefined,
    'aria-activedescendant': active >= 0 ? id + active : undefined,
  }};
}
