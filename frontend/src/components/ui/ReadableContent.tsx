import { useTranslation } from '../../language';
import type { ReactNode } from 'react';

const labels: Record<string, string> = {
  title: '标题', name: '名称', status: '状态', summary: '摘要', message: '消息',
  result: '结果', output: '输出', error: '错误', detail: '详情', description: '说明',
  created_at: '创建时间', updated_at: '更新时间', content: '内容', count: '数量',
  task_id: '任务编号', agent_id: 'Agent 编号', text: '文本', data: '数据',
};

function field(value: unknown) {
  if (Array.isArray(value)) return value.length + ' 项';
  if (value && typeof value === 'object') return Object.keys(value).length + ' 个字段';
  const text = String(value ?? '—').trim();
  if (text.startsWith('{') || text.startsWith('[')) {
    try { return field(JSON.parse(text)); } catch { /* Plain text starting with a bracket. */ }
  }
  return text.length > 96 ? text.slice(0, 96) + '…' : text;
}

/** Only interpret complete JSON values. Plain text, code and patches keep their original renderer. */
export default function ReadableContent({ content, children }: { content: string; children?: ReactNode }) {
  const uiText = useTranslation();
  const plain = children ?? content;
  const trimmed = content.trim();
  const source = trimmed.slice(0, 7).toLowerCase() === '```json' && trimmed.endsWith('```')
    ? trimmed.slice(7, -3).trim() : trimmed;
  if (!(source.startsWith('{') && source.endsWith('}')) && !(source.startsWith('[') && source.endsWith(']'))) return <>{plain}</>;
  let value: unknown;
  try { value = JSON.parse(source); } catch { return <>{plain}</>; }
  if (!value || typeof value !== 'object') return <>{plain}</>;
  const array = Array.isArray(value);
  const entries = Object.entries(value);
  const visible = entries.slice(0, 4);
  return <div className="af-fields">
    <dl>{visible.map(([key, val]) => <div key={key}>
      <dt>{array ? '#' + (Number(key) + 1) : Object.prototype.hasOwnProperty.call(labels, key) ? labels[key] : key}</dt>
      <dd>{field(val)}</dd>
    </div>)}</dl>
    <details>
      <summary>查看原始数据 · {entries.length} {array ? uiText('项', 'items') : '个字段'}</summary>
      <pre>{content}</pre>
    </details>
  </div>;
}
