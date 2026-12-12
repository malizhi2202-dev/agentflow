import { useEffect, useState } from 'react';
import { safeFetch } from '../../utils/requestDedup';
type Link = { id: number; layer: string; cue: string };
export default function MemoryLineageInspector({ memoryId }: { memoryId: number }) {
  const [data, setData] = useState<{ upstream: Link[]; downstream: Link[] } | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => { let active = true; setData(null); setError(false);
    safeFetch(`/api/rsi/memories/${memoryId}/lineage`).then(result => { if (active) { if (result.ok) setData(result.data); else setError(true); } }).catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [memoryId]);
  return <section aria-label="记忆派生关系"><strong>派生关系</strong><p className="muted">L0 来源是 L1 的上游；L2 / L3 是派生去向。仅显示当前可见的真实记录。</p>{error ? <p role="status">派生关系读取失败</p> : !data ? <p role="status"><span className="af-busy-label">派生关系加载中…</span></p> : <>{(['upstream', 'downstream'] as const).map(direction => <div key={direction}><b>{direction === 'upstream' ? '上游记忆' : '派生去向（L2 / L3）'}</b>{data[direction].length ? data[direction].map(row => <p key={row.id}>{row.layer} · #{row.id} · {row.cue}</p>) : <p className="muted">暂无可见记录</p>}</div>)}</>}</section>;
}
