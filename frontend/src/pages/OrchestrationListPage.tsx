/** 编排列表页 — 展示所有已部署的编排实例. */
import { useEffect, useState } from 'react';
import { Plus, Pencil, Trash2, Network } from 'lucide-react';
import { useOrchestration } from '../stores/orchestration';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

export default function OrchestrationListPage() {
  const { orchestrations, fetchOrchestrations } = useOrchestration();
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const pagination = useClientPagination(orchestrations, 20, 'orchestrations');

  useEffect(() => { fetchOrchestrations(); }, []);

  const handleDelete = async (id: number) => {
    await fetch(`/api/orchestration/${id}`, { method: 'DELETE' });
    setDeleteId(null);
    fetchOrchestrations();
  };

  const bg = 'var(--bg-card)';
  const bd = '1px solid var(--border)';

  return (
    <div style={{ padding: 24, height: '100%', overflow: 'auto' }}>
      <div className="toolbar" style={{ justifyContent: 'flex-end', marginBottom: 20 }}>
        <a href="/orchestration/new" style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 16px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 'var(--r-md)', cursor: 'pointer', fontSize: 13, textDecoration: 'none', fontWeight: 500 }}>
          <Plus size={14} /> 添加场景
        </a>
      </div>

      {orchestrations.length === 0 && (
        <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-muted)' }}>
          <p style={{ fontSize: 15, marginBottom: 12 }}>还没有场景</p>
          <a href="/orchestration/new" style={{ color: 'var(--blue)', fontSize: 13 }}>创建第一个场景 →</a>
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {pagination.items.map((orch) => (
          <div key={orch.id} role="link" tabIndex={0} onClick={() => { window.location.href = `/orchestration/${orch.id}/edit`; }} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') window.location.href = `/orchestration/${orch.id}/edit`; }} style={{ padding: '16px', background: bg, border: bd, borderRadius: 'var(--r-md)', display: 'flex', alignItems: 'center', gap: 14, transition: 'background var(--fast)', color: 'inherit', cursor: 'pointer' }}>
            <Network size={20} color="var(--blue)" />
            <div style={{ width: 8, height: 8, borderRadius: '50%', backgroundColor: orch.status_color || '#5d6068', flexShrink: 0 }} title={orch.status} />
            <div style={{ flex: 1 }}>
              <div style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 14, fontWeight: 600, marginBottom: 2 }}>{orch.name}</div>
              <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                {orch.agent_count} 个 Agent · 最近保存 {orch.updated_at ? new Date(orch.updated_at).toLocaleString() : '-'}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 4 }}>
              <span style={{ padding: '4px 10px', background: 'none', border: '1px solid var(--blue)', borderRadius: 'var(--r-sm)', color: 'var(--blue)', fontSize: 11, display: 'flex', alignItems: 'center', gap: 3 }}><Pencil size={12} /> 打开画布</span>
              <button onClick={(event) => { event.preventDefault(); event.stopPropagation(); setDeleteId(orch.id); }} style={{ padding: '4px 6px', background: 'none', border: '1px solid transparent', borderRadius: 'var(--r-sm)', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 11 }}><Trash2 size={14} /></button>
            </div>
          </div>
        ))}
      </div>
      <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />

      {deleteId && <ConfirmDialog open={true} title="删除场景" message="删除后不可恢复，确定继续？" onConfirm={() => handleDelete(deleteId)} onCancel={() => setDeleteId(null)} />}
    </div>
  );
}
