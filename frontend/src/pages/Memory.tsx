import { useTranslation } from '../language';
import { NamedFilter } from '../components/monitor/MonitorFilters';
import MemoryL0Sources from '../components/knowledge/MemoryL0Sources';
import MemoryLineageInspector from '../components/knowledge/MemoryLineageInspector';
import { utcTimestamp } from '../utils/utcTimestamp';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import '../components/knowledge/approved-knowledge.css';
import MemoryAutomaticOverview from '../components/knowledge/MemoryAutomaticOverview';
import { useEffect, useMemo, useState } from 'react';
import { RefreshCw, Shield, ShieldAlert } from 'lucide-react';
import {
  useRsi, LAYERS, MEMORY_STATUSES, MEMORY_DOMAINS, MEMORY_LIFE_STATUSES, DIMENSIONS,
  type Breaker, type Memory, type Proposal, type Switch,
} from '../stores/rsi';
import { useAuth } from '../stores/auth';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import ResourceAclDrawer from '../components/acl/ResourceAclDrawer';
import AclPerspectiveBar, { evalMemoryAcl, type AclSubjectKind } from '../components/acl/AclPerspectiveBar';

const MEMORY_LABELS: Record<string, string> = { promoted: '已验证', confounded: '候选 · 待验证', quarantined: '已检疫', no_entry: '未入库', active: '有效', revoked: '已撤回', 'stale-flagged': '待复验', semantic: '语义知识', procedural: '操作流程', preference: '偏好', instruction: '指令', rule: '规则', agent: 'Agent', project: '项目', user: '用户', workspace: '工作区', group: '群聊' };
function memoryLabel(value?: string) { return value ? MEMORY_LABELS[value] || value : '未提供'; }
const MEM_STATUS_PILL: Record<string, string> = {
  promoted: 'pill-success',
  confounded: 'pill-accent',
  quarantined: 'pill-danger',
  no_entry: 'pill-neutral',
};

const PROP_STATUS_PILL: Record<string, string> = {
  generated: 'pill-accent',
  probed: 'pill-accent',
  shadowing: 'pill-accent',
  awaiting_approval: 'pill-warning',
  published: 'pill-success',
  collapsed: 'pill-danger',
  blocked: 'pill-danger',
  rejected: 'pill-danger',
};

function useWrite() {
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const run = async <T extends { ok: boolean; error?: string }>(
    fn: () => Promise<T>, okText?: string,
  ): Promise<T> => {
    setErr(null); setOk(null);
    const out = await fn();
    if (!out.ok) setErr(out.error || '操作失败');
    else if (okText) setOk(okText);
    return out;
  };
  return { err, ok, setErr, run };
}

/* ───────────────── 治理折叠区（开关 + 熔断）───────────────── */

function GovernanceFold({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  const uiText = useTranslation();
  const { switches, breakers, noiseFloor, govError, fetchGovernance, setSwitch, resetBreaker,
    tripBreaker } = useRsi();
  const { err, run } = useWrite();
  const [confirmReset, setConfirmReset] = useState<string | null>(null);
  const [tripName, setTripName] = useState('budget');
  const [tripReason, setTripReason] = useState('');

  useEffect(() => { fetchGovernance(); }, [fetchGovernance]);

  const paused = switches.filter((s) => !s.enabled).length;
  const tripped = breakers.filter((b) => b.status === 'open').length;

  return (
    <section className="card card-pad" style={{ padding: '10px 14px' }}>
      <button
        type="button"
        className="td-insp-head"
        onClick={onToggle}
        aria-expanded={open}
        style={{ width: '100%' }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <ShieldAlert size={14} /> 自动化治理（已暂停 {paused} · 熔断 {tripped} · 噪声地板 {noiseFloor}）
        </span>
        <span>{open ? '▾ 收起' : '▸ 展开'}</span>
      </button>
      {open && (
        <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 10, borderTop: '1px solid var(--border-subtle)', paddingTop: 10 }}>
          {govError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{govError}</div>}
          <div>
            <div className="muted" style={{ fontSize: 11.5, marginBottom: 5 }}>四类自动化开关（关闭 = 自动体已暂停，停用操作入审计）</div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {switches.map((sw: Switch) => (
                <button
                  key={sw.category}
                  className={`btn btn-sm ${sw.enabled ? 'btn-soft' : 'btn-danger-soft'}`}
                  title={sw.enabled ? '点击暂停该类自动体' : '点击恢复'}
                  onClick={() => {
                    if (sw.enabled) {
                      const reason = window.prompt(`暂停「${sw.label || sw.category}」自动体：请填写原因（入审计）`, '');
                      if (!reason || !reason.trim()) return;
                      run(() => setSwitch(sw.category, false, reason.trim()));
                    } else {
                      run(() => setSwitch(sw.category, true));
                    }
                  }}
                  aria-pressed={sw.enabled}
                >
                  {sw.label || sw.category}：{sw.enabled ? uiText('运行中', 'Running') : uiText('已暂停', 'Paused')}
                </button>
              ))}
            </div>
          </div>
          <div>
            <div className="muted" style={{ fontSize: 11.5, marginBottom: 5 }}>
              熔断器状态（噪声地板 {noiseFloor}）
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
              {breakers.map((b: Breaker) => (
                <span key={b.name} className={`pill ${b.status === 'open' ? 'pill-danger' : 'pill-neutral'} mono`}>
                  {b.name} · {b.status}
                  {b.status !== 'closed' && (
                    <button
                      className="btn btn-sm"
                      style={{ height: 18, fontSize: 10.5, marginLeft: 4, padding: '0 5px' }}
                      onClick={() => {
                        if (confirmReset !== b.name) { setConfirmReset(b.name); return; }
                        run(() => resetBreaker(b.name));
                        setConfirmReset(null);
                      }}
                    >
                      {confirmReset === b.name ? '确认复位' : '复位'}
                    </button>
                  )}
                </span>
              ))}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <select
              id="trip-name"
              aria-label="熔断器"
              className="input"
              style={{ height: 28, fontSize: 12, width: 130 }}
              value={tripName}
              onChange={(e) => setTripName(e.target.value)}
            >
              {breakers.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
            </select>
            <input
              id="trip-reason"
              aria-label="熔断原因"
              className="input"
              style={{ flex: 1, minWidth: 160, height: 28, fontSize: 12 }}
              value={tripReason}
              placeholder="手动熔断原因（必填，入审计）…"
              onChange={(e) => setTripReason(e.target.value)}
            />
            <button
              className="btn btn-sm btn-danger-soft"
              disabled={!tripReason.trim()}
              onClick={() => run(() => tripBreaker(tripName, tripReason.trim()), '已手动熔断')}
            >
              手动熔断
            </button>
          </div>
          {err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{err}</div>}
        </div>
      )}
    </section>
  );
}

/* ───────────────── 记忆写入表单 ───────────────── */

function WriteForm({ onDone }: { onDone: () => void }) {
  const uiText = useTranslation();
  const proposeMemory = useRsi((s) => s.proposeMemory);
  const { err, setErr, run } = useWrite();
  const [layer, setLayer] = useState<string>('L1');
  const [kind, setKind] = useState('positive');
  const [domain, setDomain] = useState<string>('semantic');
  const [content, setContent] = useState('');
  const [confidence, setConfidence] = useState('');
  const [cue, setCue] = useState('');
  const [lesson, setLesson] = useState('');
  const [evidenceText, setEvidenceText] = useState('');
  const [confounded, setConfounded] = useState(false);
  const [sourceSeq, setSourceSeq] = useState('');
  const [citesSeq, setCitesSeq] = useState('');
  const [result, setResult] = useState<string | null>(null);

  const parseEvidence = (): { ref: string }[] | null => {
    const rows = evidenceText.split('\n').map((s) => s.trim()).filter(Boolean);
    return rows.map((ref) => ({ ref }));
  };

  const submit = async () => {
    const ev = parseEvidence();
    if (ev === null) { setErr('evidence 解析失败'); return; }
    const conf = confidence === '' ? undefined : Number(confidence);
    if (conf !== undefined && (Number.isNaN(conf) || conf < 0 || conf > 1)) {
      setErr('置信度必须是 0–1 的数字（留空 = 不声明）');
      return;
    }
    const out = await run(() => proposeMemory({
      layer, kind, cue, lesson, evidence: ev,
      confounded,
      source_seq: Number(sourceSeq) || 0,
      cites_seq: Number(citesSeq) || 0,
      evidence_is_strong: ev.length > 0 && !confounded,
      domain,
      ...(content.trim() ? { content: content.trim() } : {}),
      ...(conf !== undefined ? { confidence: conf } : {}),
    }));
    if (!out.ok) return;
    const data: any = out.data;
    setResult(data?.stored
      ? `已入库：${data.status}`
      : `未入库：no_entry（缺 ${data.missing?.join(' / ') || '字段'}）——这是合法结论，不是失败`);
    setCue(''); setLesson(''); setEvidenceText(''); setContent('');
  };

  return (
    <section aria-label={uiText('写入记忆', 'Add memory')} className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8, borderColor: 'var(--accent-border)' }}>
      <div className="grid-4">
        <div className="field">
          <label htmlFor="m-layer" className="field-label">{uiText('层级', 'Level')}</label>
          <select id="m-layer" aria-label={uiText('记忆层级', 'Memory level')} className="input" value={layer} onChange={(e) => setLayer(e.target.value)}>
            {LAYERS.map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="m-kind" className="field-label">kind</label>
          <select id="m-kind" aria-label={uiText('记忆类型', 'Memory type')} className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="positive">positive（正知识）</option>
            <option value="negative">negative（负知识）</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="m-domain" className="field-label">内容域（与层正交）</label>
          <select id="m-domain" aria-label="内容域" className="input" value={domain} onChange={(e) => setDomain(e.target.value)}>
            {MEMORY_DOMAINS.map((d) => <option key={d} value={d}>{memoryLabel(d)}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="m-confidence" className="field-label">confidence (0–1 可空)</label>
          <input id="m-confidence" aria-label="置信度" type="number" step="0.01" min={0} max={1}
                 className="input mono" placeholder="如 0.88" value={confidence} onChange={(e) => setConfidence(e.target.value)} />
        </div>
      </div>
      <div className="grid-2">
        <div className="field">
          <label htmlFor="m-cue" className="field-label">cue（什么场景下想起来）</label>
          <input id="m-cue" aria-label="cue" className="input" placeholder="例如：当审批迁移号超过 200 时" value={cue} onChange={(e) => setCue(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="m-lesson" className="field-label">lesson（学到什么）</label>
          <input id="m-lesson" aria-label="lesson" className="input" placeholder="例如：必须核对隔离 MySQL 29 条核心回归" value={lesson} onChange={(e) => setLesson(e.target.value)} />
        </div>
      </div>
      <div className="grid-3">
        <div className="field">
          <label htmlFor="m-content" className="field-label">内容摘要 content（可选）</label>
          <input id="m-content" aria-label="内容摘要" className="input" placeholder="列表页展示用摘要…" value={content} onChange={(e) => setContent(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="m-source-seq" className="field-label">source_seq（本条任务序号）</label>
          <input id="m-source-seq" aria-label="source_seq" type="number" className="input mono" value={sourceSeq} onChange={(e) => setSourceSeq(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="m-cites-seq" className="field-label">cites_seq（引用的最大序号）</label>
          <input id="m-cites-seq" aria-label="cites_seq" type="number" className="input mono" value={citesSeq} onChange={(e) => setCitesSeq(e.target.value)} />
        </div>
      </div>
      <div className="field">
        <label htmlFor="m-evidence" className="field-label">evidence（一行一条证据 ref）</label>
        <textarea id="m-evidence" aria-label="evidence" rows={2} className="textarea mono" style={{ minHeight: 54 }}
                  placeholder={'run:8839\nconv:dm-codex#209'}
                  value={evidenceText} onChange={(e) => setEvidenceText(e.target.value)} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <label style={{ display: 'flex', gap: 5, alignItems: 'center', fontSize: 12 }}>
          <input type="checkbox" checked={confounded} onChange={(e) => setConfounded(e.target.checked)} />
          拿不准（confounded：宁可标不确定也不假装成立）
        </label>
        <div style={{ display: 'flex', gap: 6 }}>
          <button className="btn btn-sm" onClick={onDone}>{uiText('取消', 'Cancel')}</button>
          <button className="btn btn-sm btn-primary" onClick={submit}>{uiText('写入记忆', 'Add memory')}</button>
        </div>
      </div>
      {err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{err}</div>}
      {result && <div role="status" className="muted" style={{ fontSize: 12 }}>{result}</div>}
    </section>
  );
}

/* ───────────────── 记忆 Tab ───────────────── */

function MemoryTab({ refresh, aclKind, aclEntityId, layer, setLayer }: { refresh: number; aclKind: AclSubjectKind; aclEntityId: string; layer: string; setLayer: (layer: string) => void }) {
  const uiText = useTranslation();
  const { memories, memoriesTotal, memoriesLoading, memoriesError, fetchMemories,
    reviews, reviewsMemoryId, reviewsError, fetchReviews,
    quarantine, candidates, fetchDecay, setMemoryVisibility } = useRsi();
  const currentUser = useAuth((state) => state.currentUser);
  const { projects, fetchProjects } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const [projectId, setProjectId] = useState<number>();
  const [agentId, setAgentId] = useState<number>();
  useEffect(() => { void fetchProjects(); void fetchAgents(); }, [fetchProjects, fetchAgents]);
  const [memoryPage, setMemoryPage] = useState(1);

  const [status, setStatus] = useState('');
  const [domainF, setDomainF] = useState('');
  const [lifeF, setLifeF] = useState('');
  const [showWrite, setShowWrite] = useState(false);
  const [sourceRef, setSourceRef] = useState('');
  const [govOpen, setGovOpen] = useState(false);
  const [days, setDays] = useState(90);
  const [visibilityDraft, setVisibilityDraft] = useState<Record<number, 'private' | 'public'>>({});
  const [visibilityBusy, setVisibilityBusy] = useState<Record<number, boolean>>({});
  const [visibilityErrors, setVisibilityErrors] = useState<Record<number, string>>({});
  const q = useWrite();

  const changeMemoryVisibility = async (memory: Memory, visibility: 'private' | 'public') => {
    setVisibilityDraft((previous) => ({ ...previous, [memory.id]: visibility }));
    setVisibilityErrors((previous) => ({ ...previous, [memory.id]: '' }));
    setVisibilityBusy((previous) => ({ ...previous, [memory.id]: true }));
    const result = await setMemoryVisibility(memory.id, visibility);
    setVisibilityDraft((previous) => {
      const next = { ...previous };
      delete next[memory.id];
      return next;
    });
    setVisibilityBusy((previous) => ({ ...previous, [memory.id]: false }));
    if (!result.ok) setVisibilityErrors((previous) => ({
      ...previous, [memory.id]: result.error || '记忆公开范围更新失败',
    }));
  };

  useEffect(() => {
    if (layer === 'L0') return;
    void fetchMemories({
      layer: layer || undefined, status: status || undefined,
      domain: domainF || undefined, life_status: lifeF || undefined,
      limit: 20, offset: (memoryPage - 1) * 20, project_id: projectId, agent_id: agentId,
    });
  }, [layer, status, domainF, lifeF, memoryPage, projectId, agentId, fetchMemories, refresh]);
  useEffect(() => { fetchDecay(days); }, [days, fetchDecay]);

  useEffect(() => {
    if (memories.length > 0 && (reviewsMemoryId === null || !memories.some((m) => m.id === reviewsMemoryId))) {
      fetchReviews(memories[0].id);
    }
  }, [memories, reviewsMemoryId, fetchReviews]);

  const selected = useMemo(() => memories.find((m) => m.id === reviewsMemoryId) || memories[0] || null, [memories, reviewsMemoryId]);
  useEffect(() => setMemoryPage(1), [layer, status, domainF, lifeF, projectId, agentId]);
  const [aclMemory, setAclMemory] = useState<{ id: number; name: string } | null>(null);

  return (
    <div className="approved-memory-content" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>


      {/* 4 正交筛选器 + 写入记忆按钮（对齐原型紧凑单行） */}
      <div className="approved-memory-filters">
        <NamedFilter label="项目" options={projects} value={projectId} onChange={setProjectId} />
        <NamedFilter label="Agent" options={agents} value={agentId} onChange={setAgentId} />
        <select id="f-status" aria-label="状态筛选" className="input" style={{ height: 28, fontSize: 12 }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{uiText('全部状态', 'All statuses')}</option>
          {MEMORY_STATUSES.map((s) => <option key={s} value={s}>{memoryLabel(s)}</option>)}
        </select>
        <div className="approved-memory-visible-filters"><select id="f-layer" aria-label="层级筛选" className="input" style={{ height: 28, fontSize: 12 }} value={layer} onChange={(e) => setLayer(e.target.value)}>
          <option value="">全部层级</option>
          {LAYERS.map((l) => <option key={l} value={l}>{l}</option>)}
        </select>

        <select id="f-domain" aria-label="内容域筛选" className="input" style={{ height: 28, fontSize: 12 }} value={domainF} onChange={(e) => setDomainF(e.target.value)}>
          <option value="">全部内容域</option>
          {MEMORY_DOMAINS.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
        <select id="f-life" aria-label="生命周期筛选" className="input" style={{ height: 28, fontSize: 12 }} value={lifeF} onChange={(e) => setLifeF(e.target.value)}>
          <option value="">全部生命周期</option>
          {MEMORY_LIFE_STATUSES.map((ls) => <option key={ls} value={ls}>{memoryLabel(ls)}</option>)}
        </select>
        <button className="btn btn-sm btn-soft" style={{ marginLeft: 'auto' }} onClick={() => setShowWrite((v) => !v)} aria-expanded={showWrite}>
          {showWrite ? '收起表单' : '+ 写入记忆'}
        </button></div>
      </div>

      {showWrite && <WriteForm onDone={() => setShowWrite(false)} />}
      {memoriesError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{memoriesError}</div>}

      {/* Master-Detail Split: 左记忆列表 | 右评审账 + 检疫 + 衰减候选 */}
      {layer !== 'L0' && memoriesLoading && <div role="status"><span className="af-busy-label">{memories.length ? uiText('刷新中…', 'Refreshing…') : '记忆加载中…'}</span></div>}
      {layer === 'L0' ? <MemoryL0Sources refresh={refresh} projectId={projectId} agentId={agentId} /> : <div className="approved-memory-list-detail">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {!memoriesLoading && memories.length === 0 && !memoriesError && (
            <div className="card card-pad muted" style={{ fontSize: 12.5 }}>
              当前筛选下暂无记忆条目。L2 / L3 仅在上游证据满足要求后自动派生，候选验证通过后生效；自动处理暂停原因与预算状态见页面处理状态。
            </div>
          )}
          <div className="approved-memory-table-scroll"><table className="approved-memory-table"><caption className="sr-only">记忆列表</caption><thead><tr><th>{uiText('场景与经验', 'Scenarios and experience')}</th><th>{uiText('层级', 'Level')}</th><th>{uiText('归属与来源', 'Ownership and source')}</th><th>{uiText('状态', 'Status')}</th><th>{uiText('更新时间', 'Updated')}</th><th>{uiText('操作', 'Actions')}</th></tr></thead><tbody>
          {memories.map((m: Memory) => <tr key={m.id} aria-selected={selected?.id === m.id}>
            <td><button type="button" className="approved-memory-cue" onClick={() => fetchReviews(m.id)}>{m.cue || '（无 cue）'}</button><p className="secondary line-clamp-2">{m.lesson}{m.content ? ' · ' + m.content : ''}</p></td>
            <td><span className="pill pill-accent">{m.layer}</span><small title="内容域（与层正交）">{memoryLabel(m.domain)}</small>{m.confidence != null && <small>置信 {m.confidence}</small>}</td>
            <td><div>{m.project_id ? '项目 #' + m.project_id : memoryLabel(m.scope)}{m.agent_id ? ' · Agent #' + m.agent_id : ''}</div><small>{m.source_ref || '来源未提供'}</small></td>
            <td><span className={'pill ' + (MEM_STATUS_PILL[m.status] || 'pill-neutral')}>{memoryLabel(m.status)}</span><small title="生命周期：失效=标记非删除">{memoryLabel(m.life_status)}</small></td><td><small>{m.created_at ? utcTimestamp(m.created_at).toLocaleString() : '时间未提供'}</small></td>
            <td><div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>                  {m.owner_id === currentUser?.id ? (
                    <select
                      aria-label={`记忆 ${m.id} 公开范围`}
                      className="input"
                      style={{ height: 22, fontSize: 11, padding: '0 5px' }}
                      value={visibilityDraft[m.id] || m.visibility || 'private'}
                      disabled={!!visibilityBusy[m.id]}
                      onChange={(event) => void changeMemoryVisibility(m, event.target.value as 'private' | 'public')}
                    >
                      <option value="private">{uiText('私有', 'Private')}</option>
                      <option value="public">{uiText('公开', 'Public')}</option>
                    </select>
                  ) : (
                    <span className="pill pill-neutral" aria-label={`记忆 ${m.id} 当前公开范围`}>
                      {(visibilityDraft[m.id] || m.visibility) === 'public' ? uiText('公开', 'Public') : uiText('私有', 'Private')}
                    </span>
                  )}
                  {visibilityErrors[m.id] && <span role="alert" style={{ color: 'var(--danger)', fontSize: 11 }}>{visibilityErrors[m.id]}</span>}
                  <div style={{ marginLeft: 'auto', display: 'flex', gap: 4 }}>
                    <button className="btn btn-sm btn-soft" style={{ height: 23, fontSize: 11.5 }} onClick={() => fetchReviews(m.id)}>
                      看评审
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ height: 23, fontSize: 11.5 }}
                      aria-label={`记忆 ${m.id} 四主体权限`}
                      onClick={() => setAclMemory({ id: m.id, name: m.cue || `记忆 #${m.id}` })}
                    >
                      <Shield size={11} /> {uiText('权限', 'Permissions')}
                    </button>
                  </div>
</div></td>
          </tr>)}
          </tbody></table></div>
          <div className="section-header"><button className="btn btn-sm" disabled={memoryPage <= 1 || memoriesLoading} onClick={() => setMemoryPage(page => page - 1)}>{uiText('上一页', 'Previous')}</button><span>{uiText('共', 'Total')} {memoriesTotal ?? 0} 条 · 第 {memoryPage} / {Math.max(1, Math.ceil((memoriesTotal ?? 0) / 20))} {uiText('页', 'pages')}</span><button className="btn btn-sm" disabled={memoryPage * 20 >= (memoriesTotal ?? 0) || memoriesLoading} onClick={() => setMemoryPage(page => page + 1)}>{uiText('下一页', 'Next')}</button></div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {selected && <section className="card card-pad" aria-label="记忆详情" style={{ display: 'grid', gap: 12 }}>
            <strong>记忆详情 · #{selected.id}</strong>
            <div><span className="muted">经验提示（Cue）</span><p>{selected.cue || '未提供'}</p></div>
            <div><span className="muted">经验内容（Lesson）</span><p style={{ whiteSpace: 'pre-wrap' }}>{selected.lesson || selected.content || '未提供'}</p></div>
            <div>归属：{memoryLabel(selected.scope)} · {selected.owner_id || '受限'}</div>
            <div>来源：{selected.source_ref || '未提供'}</div><div>项目：{selected.project_id ?? '未提供'} · Agent：{selected.agent_id ?? '未提供'}</div>{selected.source_context && <div><strong>来源与消息区间</strong>{selected.source_context.kind === 'run' ? <p>{uiText('任务 #', 'Task #')}{String(selected.source_context.task_id ?? '未提供')} · 运行 #{String(selected.source_context.run_id ?? selected.source_run_id ?? '未提供')}</p> : <p>{uiText('会话 #', 'Session #')}{String(selected.source_context.conversation_id ?? '未提供')} · 消息 #{String(selected.source_context.first_message_id ?? '—')} → #{String(selected.source_context.last_message_id ?? '—')}</p>}<p>消息位置：{String(selected.source_context.offset_start ?? '—')} → {String(selected.source_context.offset_end ?? '—')}</p><details><summary>技术来源详情</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(selected.source_context, null, 2)}</pre></details></div>}
            <div>{uiText('状态：', 'Status:')}{selected.status === 'promoted' && selected.life_status === 'active' ? '已生效' : memoryLabel(selected.status)} · {memoryLabel(selected.life_status)}</div>
            <MemoryLineageInspector memoryId={selected.id} /><div><span className="muted">证据引用（Evidence）</span>{selected.evidence?.length ? selected.evidence.map((item, index) => <pre key={index} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{typeof item === 'string' ? item : JSON.stringify(item, null, 2)}</pre>) : <p>没有可见证据</p>}</div>
          </section>}
          <details className="approved-memory-advanced"><summary>评审、检疫与衰减治理</summary>
          {/* 晋升评审账 */}
          <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }} aria-label="晋升评审">
            <div className="section-title" style={{ fontSize: 13 }}>
              晋升评审账{selected ? `（记忆 #${selected.id}）` : ''}
            </div>
            {!selected && <div className="muted" style={{ fontSize: 12 }}>选一条记忆看它的评审记录。</div>}
            {reviewsError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{reviewsError}</div>}
            {selected && reviews.length === 0 && <div className="muted" style={{ fontSize: 12 }}>该记忆暂无晋升评审记录。</div>}
            {selected && reviews.map((r) => (
              <div key={r.id} style={{ padding: 8, border: '1px solid var(--border-subtle)', borderRadius: 8, background: 'var(--bg-subtle)', fontSize: 12 }}>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
                  <span className={`pill ${r.verdict === 'helped' ? 'pill-success' : 'pill-danger'} mono`}>{r.verdict}</span>
                  <span className="pill pill-neutral">字段完整 {r.fields_complete ? '✓' : '✗'}</span>
                  <span className="pill pill-neutral">因果 {r.causal_check ? '✓' : '✗'}</span>
                  <span className={`pill ${r.pollution_scan ? 'pill-danger' : 'pill-neutral'}`}>污染 {r.pollution_scan ? '有' : uiText('无', 'None')}</span>
                </div>
                <div className="muted">{r.reviewer || '—'} · {r.note || '—'}</div>
              </div>
            ))}
          </section>

          {/* 按来源检疫（撤回） */}
          <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }} aria-label="检疫">
            <div className="section-title" style={{ fontSize: 13 }}>按来源检疫（撤回）</div>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                id="q-ref"
                aria-label="source_ref"
                className="input mono"
                style={{ flex: 1, height: 28, fontSize: 11.5 }}
                placeholder="输入 source_ref 如 run:8824"
                value={sourceRef}
                onChange={(e) => setSourceRef(e.target.value)}
              />
              <button
                className="btn btn-sm btn-danger-soft"
                disabled={!sourceRef.trim()}
                onClick={() => q.run(() => quarantine(sourceRef.trim()), '已检疫')}
              >
                检疫
              </button>
            </div>
            {q.ok && <div role="status" className="muted" style={{ fontSize: 11.5 }}>{q.ok}</div>}
            {q.err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 11.5 }}>{q.err}</div>}
          </section>

          {/* 衰减候选（只列不删） */}
          <section className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }} aria-label="衰减队列">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
              <span className="section-title" style={{ fontSize: 13 }}>衰减候选（只列不删）</span>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11.5, color: 'var(--text-muted)' }}>
                近
                <input
                  aria-label="衰减天数"
                  className="input mono"
                  type="number"
                  min={1}
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value) || 1)}
                  style={{ width: 52, height: 22, fontSize: 11, padding: '0 4px', textAlign: 'center' }}
                />
                天
              </label>
            </div>
            {candidates.length === 0 && <div className="muted" style={{ fontSize: 12 }}>暂无候选。</div>}
            {candidates.map((c) => (
              <div
                key={c.id}
                style={{
                  fontSize: 12,
                  padding: '5px 0',
                  borderTop: '1px solid var(--border-subtle)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 6,
                }}
              >
                <span className="truncate">#{c.id} {c.cue || '（无 cue）'}</span>
                <span className="mono muted" style={{ flexShrink: 0 }}>衰减分 {c.decay_score}</span>
              </div>
            ))}
          </section>
          </details>
        </div>
      </div>}

      <GovernanceFold open={govOpen} onToggle={() => setGovOpen((v) => !v)} />
      <ResourceAclDrawer
        open={aclMemory !== null}
        resourceType="memory"
        resourceId={aclMemory?.id ?? null}
        resourceName={aclMemory?.name ?? ''}
        onClose={() => setAclMemory(null)}
      />
    </div>
  );
}

/* ───────────────── 提案操作 ───────────────── */

function ProposalActions({ p }: { p: Proposal }) {
  const { recordProbe, recordShadow, signoff, publish, fetchSurfaces,
          goldenSets, fetchGoldenSets } = useRsi();
  const isAdmin = useAuth((s) => s.isAdmin);
  const { err, ok, run } = useWrite();
  const [steps, setSteps] = useState('4');
  const [tokens, setTokens] = useState('6400');
  const [judge, setJudge] = useState('claude-4-sonnet');
  const [golden, setGolden] = useState(false);
  const [goldenSetId, setGoldenSetId] = useState('');
  const [crossVendor, setCrossVendor] = useState(false);
  const [passRate, setPassRate] = useState('0.94');
  const [baseline, setBaseline] = useState('0.88');
  const [confirmPublish, setConfirmPublish] = useState(false);

  useEffect(() => { fetchSurfaces(); }, [fetchSurfaces]);
  useEffect(() => { fetchGoldenSets(); }, [fetchGoldenSets]);

  const terminalHint = useMemo(() => {
    if (p.status === 'collapsed') return '已塌缩：提升低于噪声地板，不算改进（终态）。';
    if (p.status === 'blocked') return '已阻塞：探针超出预算帽（终态，需人工处理）。';
    if (p.status === 'published') return '✓ 已发布（实际应用仍走既有 Apply 门禁）。';
    if (p.status === 'rejected') return '已驳回（终态）。';
    return null;
  }, [p.status]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {terminalHint && <div className="muted" style={{ fontSize: 11.5 }}>{terminalHint}</div>}

      {p.status === 'generated' && (
        <div aria-label="探针录入" style={{ paddingTop: 6, borderTop: '1px solid var(--border-subtle)', display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="muted" style={{ fontSize: 12 }}>探针录入：</span>
          <input id={`probe-steps-${p.id}`} aria-label="探针步数" type="number" className="input mono" style={{ width: 76, height: 26, fontSize: 11.5 }} value={steps} onChange={(e) => setSteps(e.target.value)} title="steps" />
          <input id={`probe-tokens-${p.id}`} aria-label="探针 token 数" type="number" className="input mono" style={{ width: 96, height: 26, fontSize: 11.5 }} value={tokens} onChange={(e) => setTokens(e.target.value)} title="tokens" />
          <button
            className="btn btn-sm btn-soft"
            onClick={() => run(() => recordProbe(p.id, Number(steps) || 0, Number(tokens) || 0), '探针已记录（弱证据，不作发布依据）')}
          >
            记录探针（弱证据）
          </button>
        </div>
      )}

      {(p.status === 'probed' || p.status === 'generated') && (
        <div aria-label="影子重放录入" style={{ paddingTop: 6, borderTop: '1px solid var(--border-subtle)', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="muted" style={{ fontSize: 12 }}>影子重放：</span>
            <input id={`judge-${p.id}`} aria-label="judge 模型" className="input" style={{ width: 135, height: 26, fontSize: 11.5 }} placeholder="异厂系 judge" value={judge} onChange={(e) => setJudge(e.target.value)} />
            <select id={`golden-set-${p.id}`} aria-label="金标集" className="input" style={{ height: 26, fontSize: 11.5 }} value={goldenSetId} onChange={(e) => setGoldenSetId(e.target.value)}>
              <option value="">不引用（自报 self_declared）</option>
              {goldenSets.filter((g) => g.frozen).map((g) => (
                <option key={g.id} value={String(g.id)}>金标集：{g.name}（{g.cases_count} 例 · 平台校验）</option>
              ))}
            </select>
            <input id={`pass-${p.id}`} aria-label="pass_rate" type="number" step="0.01" className="input mono" style={{ width: 68, height: 26, fontSize: 11.5 }} value={passRate} onChange={(e) => setPassRate(e.target.value)} title="pass_rate" />
            <input id={`base-${p.id}`} aria-label="baseline" type="number" step="0.01" className="input mono" style={{ width: 68, height: 26, fontSize: 11.5 }} value={baseline} onChange={(e) => setBaseline(e.target.value)} title="baseline" />
            <button
              className="btn btn-sm btn-primary"
              onClick={() => run(() => recordShadow(p.id, {
                judge_model: judge,
                ...(goldenSetId
                  ? { golden_set_id: Number(goldenSetId) }
                  : { golden_set_frozen: golden, cross_vendor: crossVendor }),
                pass_rate: Number(passRate) || 0, baseline: Number(baseline) || 0,
              }), goldenSetId ? '影子重放已记录（金标集平台校验 · platform_validated）'
                              : '影子重放已记录（自报口径 · 后端如实标 self_declared）')}
            >
              记录影子重放
            </button>
          </div>
          {!goldenSetId && (
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', fontSize: 11.5 }}>
              <label style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                <input type="checkbox" checked={golden} onChange={(e) => setGolden(e.target.checked)} /> 金标已冻结（自报）
              </label>
              <label style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                <input type="checkbox" checked={crossVendor} onChange={(e) => setCrossVendor(e.target.checked)} /> judge 来自异厂系（自报）
              </label>
            </div>
          )}
        </div>
      )}

      {p.status === 'awaiting_approval' && (
        <div style={{ paddingTop: 6, borderTop: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ fontSize: 12 }}>
            {p.dimension === 'domain' ? (
              <>
                <span style={{ color: 'var(--warning)' }}>
                  领域类提案需域成员会签（当前 {(p.domain_signoffs || []).length} 人：{(p.domain_signoffs || []).join('、') || '无'}）
                </span>
                <button className="btn btn-sm" style={{ marginLeft: 6 }} onClick={() => run(() => signoff(p.id), '已会签')}>我会签</button>
              </>
            ) : (
              <span className="muted">已过影子门禁，等待管理员人批发布。</span>
            )}
          </div>
          <button
            className="btn btn-sm btn-primary"
            disabled={!isAdmin}
            title={!isAdmin ? '只有平台管理员可以发布提案' : undefined}
            onClick={async () => {
              if (!confirmPublish) { setConfirmPublish(true); return; }
              await run(() => publish(p.id), '已发布');
              setConfirmPublish(false);
            }}
          >
            {confirmPublish ? '确认发布（人批）' : '人批发布'}
          </button>
        </div>
      )}

      {err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 11.5 }}>{err}</div>}
      {ok && <div role="status" className="muted" style={{ fontSize: 11.5 }}>{ok}</div>}
    </div>
  );
}

/* ───────────────── 提案 Tab ───────────────── */

function ProposalTab() {
  const uiText = useTranslation();
  const { proposals, proposalsLoading, proposalsError, fetchProposals, surfaces, createProposal,
    fetchSurfaces, createSurface, updateSurface, deleteSurface } = useRsi();
  const isAdmin = useAuth((s) => s.isAdmin);
  const [showSurface, setShowSurface] = useState(false);
  const [surfaceNameNew, setSurfaceNameNew] = useState('');
  const [surfacePaths, setSurfacePaths] = useState('prompts/');
  const [editingSurface, setEditingSurface] = useState<number | null>(null);
  const [editSurfacePaths, setEditSurfacePaths] = useState('');
  const { err, run } = useWrite();
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState('');
  const [dimension, setDimension] = useState<string>('invariant');
  const [surfaceName, setSurfaceName] = useState('');
  const [target, setTarget] = useState('');
  const [budgetSteps, setBudgetSteps] = useState('10');
  const [budgetTokens, setBudgetTokens] = useState('20000');
  const proposalPagination = useClientPagination(proposals, 20, 'proposals');

  useEffect(() => { fetchProposals(); fetchSurfaces(); }, [fetchProposals, fetchSurfaces]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <span className="pill pill-neutral mono">{uiText('共', 'Total')} {proposals.length} 条自我演化提案</span>
        <div style={{ display: 'flex', gap: 6 }}>
          {isAdmin && (
            <button className="btn btn-sm" onClick={() => setShowSurface((v) => !v)} aria-expanded={showSurface}>
              {showSurface ? '收起可改面' : '新建可改面'}
            </button>
          )}
          <button className="btn btn-sm btn-primary" onClick={() => setShowCreate((v) => !v)} aria-expanded={showCreate}>
            {showCreate ? '收起提案表单' : '+ 新建提案'}
          </button>
        </div>
      </div>

      {showSurface && isAdmin && (
        <section aria-label="新建可改面" className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8, borderColor: 'var(--accent-border)' }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div className="field" style={{ width: 170 }}>
              <label htmlFor="sf-name" className="field-label">surface 名称</label>
              <input id="sf-name" aria-label="surface 名称" className="input mono" placeholder="如 eval-prompts" value={surfaceNameNew} onChange={(e) => setSurfaceNameNew(e.target.value)} />
            </div>
            <div className="field" style={{ flex: 1, minWidth: 180 }}>
              <label htmlFor="sf-paths" className="field-label">允许修改的路径前缀（逗号分隔）</label>
              <input id="sf-paths" aria-label="允许修改的路径" className="input mono" value={surfacePaths} onChange={(e) => setSurfacePaths(e.target.value)} />
            </div>
            <button
              className="btn btn-sm btn-primary"
              disabled={!surfaceNameNew.trim()}
              onClick={() => run(
                () => createSurface(surfaceNameNew.trim(), surfacePaths.split(',').map((x) => x.trim()).filter(Boolean)),
                '可改面已创建',
              )}
            >
              创建可改面
            </button>
          </div>
          <div className="muted" style={{ fontSize: 11 }}>
            scripts/、plugins/、hooks/ 永久禁改；代码层（backend/、frontend/src/）提案一律拒绝。
          </div>
          {err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{err}</div>}
        </section>
      )}

      {isAdmin && surfaces.length > 0 && (
        <section aria-label="已有可改面" className="card card-pad">
          <div className="section-title" style={{ fontSize: 13, marginBottom: 6 }}>已有可改面（Editable Surfaces）</div>
          <div className="table-wrap">
            <table className="clean-table">
              <thead>
                <tr>
                  <th>Surface</th>
                  <th>{uiText('允许修改的路径前缀', 'Allowed path prefixes')}</th>
                  <th>{uiText('操作', 'Actions')}</th>
                </tr>
              </thead>
              <tbody>
                {surfaces.map((sf) => (
                  <tr key={sf.id}>
                    <td className="mono" style={{ fontWeight: 600 }}>{sf.name}</td>
                    <td className="mono muted">
                      {editingSurface === sf.id ? (
                        <input
                          aria-label="允许修改的路径（编辑）"
                          className="input mono"
                          value={editSurfacePaths}
                          onChange={(e) => setEditSurfacePaths(e.target.value)}
                        />
                      ) : (
                        sf.allow_edit.join(', ') || '（空）'
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 4 }}>
                        {editingSurface === sf.id ? (
                          <>
                            <button
                              className="btn btn-sm btn-primary"
                              onClick={() => run(async () => {
                                const out = await updateSurface(sf.id, editSurfacePaths.split(',').map((x) => x.trim()).filter(Boolean));
                                if (out.ok) setEditingSurface(null);
                                return out;
                              }, '可改面已更新')}
                            >
                              {uiText('保存', 'Save')}
                            </button>
                            <button className="btn btn-sm" onClick={() => setEditingSurface(null)}>{uiText('取消', 'Cancel')}</button>
                          </>
                        ) : (
                          <>
                            <button
                              className="btn btn-sm"
                              aria-label={`编辑可改面 ${sf.name}`}
                              onClick={() => { setEditingSurface(sf.id); setEditSurfacePaths(sf.allow_edit.join(', ')); }}
                            >
                              {uiText('编辑', 'Edit')}
                            </button>
                            <button
                              className="btn btn-sm btn-danger-soft"
                              aria-label={`删除可改面 ${sf.name}`}
                              onClick={() => run(() => deleteSurface(sf.id), '可改面已删除')}
                            >
                              {uiText('删除', 'Delete')}
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {showCreate && (
        <section aria-label="新建提案" className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8, borderColor: 'var(--accent-border)' }}>
          <div className="grid-3">
            <div className="field">
              <label htmlFor="p-title" className="field-label">提案标题</label>
              <input id="p-title" aria-label="提案标题" className="input" placeholder="描述要改进的提示或模板…" value={title} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="p-dim" className="field-label">维度（INV⟂DOM）</label>
              <select id="p-dim" aria-label="提案维度" className="input" value={dimension} onChange={(e) => setDimension(e.target.value)}>
                {DIMENSIONS.map((d) => <option key={d} value={d}>{d === 'invariant' ? '不变量类' : '领域类'}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="p-surface" className="field-label">可改面</label>
              <select id="p-surface" aria-label="可改面" className="input" value={surfaceName} onChange={(e) => setSurfaceName(e.target.value)}>
                <option value="">选择 surface</option>
                {surfaces.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="p-target" className="field-label">目标路径（须在允许修改的范围内）</label>
              <input id="p-target" aria-label="目标路径" className="input mono" placeholder="prompts/agents/architect.md" value={target} onChange={(e) => setTarget(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="p-steps" className="field-label">budget_steps (≤50)</label>
              <input id="p-steps" aria-label="budget_steps" type="number" className="input mono" value={budgetSteps} onChange={(e) => setBudgetSteps(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="p-tokens" className="field-label">budget_tokens (≤200000)</label>
              <input id="p-tokens" aria-label="budget_tokens" type="number" className="input mono" value={budgetTokens} onChange={(e) => setBudgetTokens(e.target.value)} />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6 }}>
            <button className="btn btn-sm" onClick={() => setShowCreate(false)}>{uiText('取消', 'Cancel')}</button>
            <button
              className="btn btn-sm btn-primary"
              disabled={!title.trim() || !surfaceName || !target.trim()}
              onClick={() => run(() => createProposal({
                title, dimension, surface_name: surfaceName, target,
                budget_steps: Number(budgetSteps) || 10, budget_tokens: Number(budgetTokens) || 20000,
              }), '提案已创建')}
            >
              创建提案
            </button>
          </div>
          {err && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{err}</div>}
        </section>
      )}

      {proposalsError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{proposalsError}</div>}
      {!proposalsLoading && proposals.length === 0 && !proposalsError && (
        <div className="card card-pad muted" style={{ fontSize: 12.5 }}>
          还没有提案。新建的提案需审核后才能发布。
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {proposalPagination.items.map((p) => (
          <article key={p.id} className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }} aria-label={`提案 ${p.title}`}>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
              <strong style={{ fontSize: 13.5 }}>{p.title}</strong>
              <span className={`pill ${PROP_STATUS_PILL[p.status] || 'pill-neutral'} mono`}>{p.status}</span>
              <span className="pill pill-ai">{p.dimension === 'domain' ? '领域类' : '不变量类'}</span>
              <span className="pill pill-neutral mono">{p.surface_name} · {p.target}</span>
              <span className="pill pill-neutral mono">预算 {p.used.steps}/{p.budget.steps} 步 · {p.used.tokens}/{p.budget.tokens} tok</span>
            </div>
            <ProposalActions p={p} />
          </article>
        ))}
      </div>
      <Pagination {...proposalPagination} pageSize={20} onPageChange={proposalPagination.setPage} />
    </div>
  );
}

/* ───────────────── 页面 ───────────────── */

export default function Memory() {
  const uiText = useTranslation();
  const [tab, setTab] = useState<'memories' | 'proposals'>('memories');
  const [selectedLayer, setSelectedLayer] = useState('');
  const [aclKind, setAclKind] = useState<AclSubjectKind>('user');
  const [aclEntityId, setAclEntityId] = useState<string>('admin');
  const memoriesCount = useRsi((s) => s.memoriesTotal ?? s.memories.length);
  const proposalsCount = useRsi((s) => s.proposals.length);
  const [refresh, setRefresh] = useState(0);
  const reading = useRsi(s => s.memoriesLoading);
  const fetchProposals = useRsi((s) => s.fetchProposals);

  useEffect(() => {
    fetchProposals();
  }, [fetchProposals]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <MemoryAutomaticOverview selectedLayer={selectedLayer} onLayerChange={layer => { setSelectedLayer(layer); setTab('memories'); }} />
      <details className="approved-memory-permissions"><summary>权限视角与文档矩阵</summary><AclPerspectiveBar
        scopeTitle="记忆中心"
        kind={aclKind}
        entityId={aclEntityId}
        onKindChange={setAclKind}
        onEntityChange={setAclEntityId}
      /></details>
      <div className="approved-memory-navigation" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div className="tabs" role="tablist" aria-label="记忆或提案">
          {(['memories', 'proposals'] as const).map((k) => (
            <button
              key={k}
              role="tab"
              aria-selected={tab === k}
              tabIndex={tab === k ? 0 : -1}
              className={`tab-btn ${tab === k ? 'active' : ''}`}
              onKeyDown={(e) => {
                if (e.key === 'ArrowRight') { e.preventDefault(); setTab('proposals'); }
                if (e.key === 'ArrowLeft') { e.preventDefault(); setTab('memories'); }
              }}
              onClick={() => setTab(k)}
            >
              {k === 'memories' ? `记忆（${memoriesCount}）` : `提案（${proposalsCount}）`}
            </button>
          ))}
        </div>
        <button className="btn btn-sm" disabled={reading && tab === 'memories'} onClick={() => { if (tab === 'memories') setRefresh(n => n + 1); else void fetchProposals(); }}>
          {reading && tab === 'memories' ? uiText('刷新中…', 'Refreshing…') : <><RefreshCw size={13} /> {uiText('刷新', 'Refresh')}</>}
        </button>
      </div>
      {tab === 'memories' ? <MemoryTab refresh={refresh} aclKind={aclKind} aclEntityId={aclEntityId} layer={selectedLayer} setLayer={setSelectedLayer} /> : <ProposalTab />}
    </div>
  );
}



