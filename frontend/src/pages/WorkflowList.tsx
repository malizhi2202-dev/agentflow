import { useTranslation } from '../language';
import { useEffect, useMemo, useState } from 'react';
import { Plus, Search, Trash2, GitBranch } from 'lucide-react';
import { useWorkflows } from '../stores/workflows';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Props { onSelect?: (id: number) => void; onCreate?: () => void; }

export default function WorkflowList({ onSelect, onCreate }: Props) {
  const uiText = useTranslation();
  const { workflows, fetchWorkflows, createWorkflow, deleteWorkflow, publishWorkflow, loading } = useWorkflows();
  const [showCreate, setShowCreate] = useState(false);
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [form, setForm] = useState({ name: '', description: '' });
  const [search, setSearch] = useState('');

  useEffect(() => { fetchWorkflows(); }, [fetchWorkflows]);

  const handleCreate = async () => {
    await createWorkflow({ name: form.name, description: form.description, definition_mode: 'visual', spec_json: { nodes: [], edges: [] }, token_soft_limit: 800000, token_hard_limit: 1000000 });
    setShowCreate(false);
    setForm({ name: '', description: '' });
  };

  const statusLabel = (s: string) => ({ draft: '草稿', published: '已发布', running: '运行中', completed: '已完成', failed: '失败', stopped: '已停止' } as Record<string, string>)[s] || s;
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return workflows.filter((workflow) => !term || [workflow.name, workflow.description].some((value) => String(value || '').toLocaleLowerCase().includes(term)));
  }, [workflows, search]);
  const pagination = useClientPagination(filtered, 20, search);

  return (
    <div className="page">
      <div className="list-toolbar">
        <label className="list-search"><Search size={15} aria-hidden="true" /><input aria-label="搜索工作流" placeholder="搜索工作流或描述" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <span className="list-result-count">{filtered.length} 个工作流</span>
        <span className="grow" />
        <button type="button" className="btn btn-primary" onClick={() => onCreate ? onCreate() : setShowCreate(true)}><Plus size={15} /> {uiText('创建工作流', 'Create workflow')}</button>
      </div>
      {loading && workflows.length === 0 ? <p className="page-note" role="status">正在读取工作流…</p> : filtered.length === 0 ? (
        <div className="list-empty" role="status">{search ? <>没有匹配的工作流。<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch('')}>{uiText('清除搜索', 'Clear search')}</button></> : <>还没有工作流。<button type="button" className="btn btn-sm btn-primary" onClick={() => onCreate ? onCreate() : setShowCreate(true)}>创建第一个工作流</button></>}</div>
      ) : (
        <>
          <div className="resource-list">
            {pagination.items.map((workflow) => {
              const tone = workflow.status === 'published' || workflow.status === 'completed' ? 'ok' : workflow.status === 'running' ? 'info' : workflow.status === 'failed' ? 'bad' : '';
              return (
                <div className="resource-row workflow-resource-row" key={workflow.id}>
                  <div className="resource-row-main">
                    <button type="button" className="resource-row-title-button" onClick={() => onSelect?.(workflow.id)}><GitBranch size={15} /> {workflow.name}</button>
                    <div className="resource-row-detail summary-clamp">{workflow.description || '暂无描述'}</div>
                  </div>
                  <div className="workflow-resource-meta"><span className={`chip ${tone}`}>{statusLabel(workflow.status)}</span><span>{(workflow.spec_json?.nodes || []).length} {uiText('个节点', 'nodes')}</span><span>{workflow.definition_mode === 'visual' ? '画布' : uiText('文本', 'Text')}</span></div>
                  <div className="resource-row-actions">
                    {workflow.status === 'draft' && <button type="button" className="btn btn-sm" onClick={() => publishWorkflow(workflow.id)}>发布</button>}
                    {workflow.status !== 'running' && <button type="button" className="btn btn-ghost btn-sm danger-action" aria-label={`删除 ${workflow.name}`} title={uiText('删除', 'Delete')} onClick={() => setDeleteId(workflow.id)}><Trash2 size={14} /></button>}
                  </div>
                </div>
              );
            })}
          </div>
          <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
        </>
      )}
      {showCreate && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div style={{ background: 'var(--color-elevated)', borderRadius: 8, padding: 24, width: 420 }}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 18, marginTop: 0 }}>{uiText('新建工作流', 'New workflow')}</h2>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div><label style={lbl}>{uiText('名称', 'Name')}</label><input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} style={inp} placeholder="我的工作流" /></div>
              <div><label style={lbl}>{uiText('描述', 'Description')}</label><textarea value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} rows={2} style={{ ...inp, resize: 'vertical' }} placeholder="工作流用途描述" /></div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20 }}>
              <button onClick={() => setShowCreate(false)} style={b2}>{uiText('取消', 'Cancel')}</button>
              <button onClick={handleCreate} disabled={!form.name} style={{ ...b1, opacity: form.name ? 1 : 0.5 }}>{uiText('创建', 'Create')}</button>
            </div>
          </div>
        </div>
      )}
      {deleteId && <ConfirmDialog open={true} title={uiText('确认删除', 'Confirm deletion')} message="确定删除此工作流？运行中的工作流不可删除。" onConfirm={async () => { await deleteWorkflow(deleteId); setDeleteId(null); }} onCancel={() => setDeleteId(null)} />}
    </div>
  );
}

const lbl: React.CSSProperties = { fontSize: 11, fontWeight: 500, color: 'var(--color-text-secondary)', display: 'block', marginBottom: 4 };
const inp: React.CSSProperties = { width: '100%', padding: '8px', background: 'var(--color-surface)', color: 'var(--color-text)', border: '1px solid var(--color-border)', borderRadius: 4, fontSize: 13, boxSizing: 'border-box' };
const b1: React.CSSProperties = { padding: '8px 16px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 13 };
const b2: React.CSSProperties = { padding: '8px 16px', background: 'var(--color-surface)', color: 'var(--color-text)', border: '1px solid var(--color-border)', borderRadius: 4, cursor: 'pointer', fontSize: 13 };
