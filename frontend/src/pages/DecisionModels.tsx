import { useTranslation } from '../language';
/**
 * 决策模型目录（原型 6.23）—— P4 后接**真后端** `/api/decision-models`。
 *
 * 口径：登记 ≠ 在用（未绑定 ⇒ 直通）；绑定是每行独立开关，默认全关；
 * 健康态只由真实 endpoint 探测得出；路由低置信时可升级到显式绑定的云模型。
 */
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Bot, Cpu, Plus, RefreshCw, Save, X } from 'lucide-react';
import { dedupedFetch, invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';
import EnvAdvisor from './EnvAdvisor';
import GroupDecisionBinding from '../components/GroupDecisionBinding';

interface Model {
  id: number; owner_id: string; name: string; track: string; kind: string; base_url: string | null;
  domain_id: number | null; api_key_configured: boolean; health: string;
  latency_p95_ms: number | null; probe_latency_ms: number | null;
  threshold: number; escalated: number; fallback: number;
  bindings: string[]; enabled: boolean;
  purpose?: string; scene_tags?: string[]; auto_selectable?: boolean;
}
interface ModelVersion {
  id: number; source_batch_id: number | null; kind: string; model_name: string;
  base_model: string; fingerprint: string; metrics: Record<string, unknown> | null;
  state: string;
}
interface OrchestratorState {
  agent_id: number | null;
  name: string;
  enabled: boolean;
  default_strategy: string;
  sop: string;
  zero_call_when_disabled: boolean;
}
interface AuditLogRow {
  id: number;
  model_name: string;
  binding: string;
  outcome: string;
  fallback_reason: string;
  selected_id: string | null;
  confidence: number | null;
  latency_ms: number | null;
  escalated: boolean;
  input_sha256: string;
  created_at: string | null;
}
interface PreviewResult {
  selected_model: Model | null;
  zero_call: boolean;
  reason: string;
  candidates: { model_id: number; name: string; track: string; score: number; reason: string }[];
}

const BINDINGS: { key: string; label: string }[] = [
  { key: 'route', label: '路由决策' },
  { key: 'chat_triage', label: '对话分诊' },
  { key: 'simple_task', label: '简单任务' },
];
const HEALTH_LABEL: Record<string, string> = { healthy: 'healthy', degraded: 'degraded', unprobed: '未探测' };

export default function DecisionModels() {
  const uiText = useTranslation();
  const currentUserId = useAuth((state) => state.currentUser?.id);
  const [models, setModels] = useState<Model[]>([]);
  const [versions, setVersions] = useState<Record<number, ModelVersion[]>>({});
  const [versionBusy, setVersionBusy] = useState<string | null>(null);
  const [domains, setDomains] = useState<{ id: number; name: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [thresholdDrafts, setThresholdDrafts] = useState<Record<number, string>>({});
  const [purposeDrafts, setPurposeDrafts] = useState<Record<number, string>>({});
  const [form, setForm] = useState({ name: '', track: 'local', kind: '', base_url: '', domain_id: '', api_key: '' });
  const [orchDrawerOpen, setOrchDrawerOpen] = useState(false);
  const [orchEditOpen, setOrchEditOpen] = useState(false);
  const [advisorDrawerOpen, setAdvisorDrawerOpen] = useState(false);
  const [orchestrator, setOrchestrator] = useState<OrchestratorState>({
    agent_id: null,
    name: '内置 · 决策调度 Agent',
    enabled: false,
    default_strategy: 'local_first',
    sop: '',
    zero_call_when_disabled: true,
  });
  const [auditLogs, setAuditLogs] = useState<AuditLogRow[]>([]);
  const [orchBusy, setOrchBusy] = useState(false);
  const [previewBinding, setPreviewBinding] = useState('route');
  const [previewHint, setPreviewHint] = useState('把 TASK-42 分派给当前最合适的 Agent 执行隔离回归');
  const [previewResult, setPreviewResult] = useState<PreviewResult | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setErr(null);
    try {
      const [res, domainsResponse, orchRes] = await Promise.all([
        dedupedFetch('/api/decision-models'),
        dedupedFetch('/api/domains'),
        dedupedFetch('/api/decision-models/orchestrator').catch(() => null),
      ]);
      const data = await res.json().catch(() => ({}));
      const domainsData = await domainsResponse.json().catch(() => ({}));
      const orchData = orchRes && orchRes.ok ? await orchRes.json().catch(() => ({})) : {};
      if (!res.ok) { setErr(data?.detail || `读取失败 (${res.status})`); return; }
      const nextModels: Model[] = data.models || [];
      setModels(nextModels);
      const versionResults = await Promise.all(nextModels.map(async (model) => {
        const versionResponse = await dedupedFetch(`/api/decision-models/${model.id}/versions`);
        const versionData = await versionResponse.json().catch(() => ({}));
        return [model.id, versionResponse.ok ? (versionData.versions || []) : []] as const;
      }));
      setVersions(Object.fromEntries(versionResults));
      if (domainsResponse.ok) setDomains(domainsData.domains || []);
      if (orchData?.orchestrator) setOrchestrator(orchData.orchestrator);
    } catch (e: any) { setErr(e?.message || '网络错误'); } finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const write = async (url: string, body: any) => {
    setErr(null); setNote(null);
    const res = await dedupedFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    invalidateCache();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setErr(data?.detail || `请求失败 (${res.status})`); return null; }
    await load();
    return data;
  };

  const register = async () => {
    if (!form.name.trim()) { setErr('模型名称不能为空'); return; }
    if (form.track === 'cloud' && !form.base_url.trim()) { setErr('云端模型必须填写调用地址'); return; }
    const data = await write('/api/decision-models', {
      name: form.name.trim(), track: form.track, kind: form.kind,
      base_url: form.base_url.trim() || null, domain_id: form.domain_id ? Number(form.domain_id) : null,
      api_key: form.api_key,
    });
    if (data) { setForm({ name: '', track: 'local', kind: '', base_url: '', domain_id: '', api_key: '' }); setNote('已登记（默认未绑定、未探测）'); }
  };

  const toggleBinding = async (m: Model, binding: string) => {
    const on = m.bindings.includes(binding);
    await write(`/api/decision-models/${m.id}/bindings`, { binding, enabled: !on });
  };

  const reprobe = async (m: Model) => {
    const data = await write(`/api/decision-models/${m.id}/reprobe`, {});
    if (data) setNote(data.detail);
  };

  const saveThreshold = async (m: Model) => {
    const raw = thresholdDrafts[m.id] ?? String(m.threshold);
    const value = Number(raw);
    if (!raw.trim() || !Number.isFinite(value) || value < 0 || value > 1) {
      setErr('置信阈值必须是 0 到 1 之间的数字');
      return;
    }
    const data = await write(`/api/decision-models/${m.id}/threshold`, { threshold: value });
    if (data) {
      setThresholdDrafts((current) => ({ ...current, [m.id]: String(data.model.threshold) }));
      setNote('置信阈值已保存');
    }
  };

  const transitionVersion = async (modelId: number, versionId: number, action: 'promote' | 'rollback') => {
    setErr(null); setNote(null);
    const key = `${action}-${versionId}`;
    setVersionBusy(key);
    try {
      const res = await dedupedFetch(`/api/decision-models/${modelId}/versions/${versionId}/${action}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      invalidateCache();
      if (!res.ok) { setErr(data?.detail || `版本操作失败 (${res.status})`); return; }
      setNote(action === 'promote' ? '模型版本已切为生产' : '已回滚到所选模型版本');
      await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setVersionBusy(null); }
  };

  const openOrchestratorDrawer = async () => {
    setOrchDrawerOpen(true);
    setOrchBusy(true);
    try {
      const [orchRes, logRes] = await Promise.all([
        dedupedFetch('/api/decision-models/orchestrator'),
        dedupedFetch('/api/decision-models/audit-logs?limit=30'),
      ]);
      const orchData = await orchRes.json().catch(() => ({}));
      const logData = await logRes.json().catch(() => ({}));
      if (orchRes.ok && orchData?.orchestrator) setOrchestrator(orchData.orchestrator);
      if (logRes.ok && Array.isArray(logData?.logs)) setAuditLogs(logData.logs);
    } catch { /* ignore background drawer fetch errors */ }
    finally { setOrchBusy(false); }
  };

  const saveOrchestrator = async () => {
    setOrchBusy(true); setErr(null); setNote(null);
    try {
      const res = await dedupedFetch('/api/decision-models/orchestrator', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: orchestrator.name,
          enabled: orchestrator.enabled,
          default_strategy: orchestrator.default_strategy,
          sop: orchestrator.sop,
        }),
      });
      const data = await res.json().catch(() => ({}));
      invalidateCache();
      if (!res.ok) { setErr(data?.detail || `保存调度配置失败 (${res.status})`); return; }
      if (data?.orchestrator) setOrchestrator(data.orchestrator);
      setNote('决策调度 Agent 配置已更新');
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setOrchBusy(false); }
  };

  const runOrchestratorPreview = async () => {
    setOrchBusy(true); setErr(null);
    try {
      const res = await dedupedFetch('/api/decision-models/orchestrator/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ binding: previewBinding, scene_hint: previewHint }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `试算失败 (${res.status})`); return; }
      setPreviewResult(data);
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setOrchBusy(false); }
  };

  const saveModelPurpose = async (m: Model, nextAuto?: boolean) => {
    setErr(null); setNote(null);
    const purpose = purposeDrafts[m.id] ?? (m.purpose || '');
    const auto_selectable = nextAuto !== undefined ? nextAuto : Boolean(m.auto_selectable);
    try {
      const res = await dedupedFetch(`/api/decision-models/${m.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ purpose, auto_selectable }),
      });
      const data = await res.json().catch(() => ({}));
      invalidateCache();
      if (!res.ok) { setErr(data?.detail || `保存用途失败 (${res.status})`); return; }
      setNote(`${m.name} 用途与自动调度配置已保存`);
      await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); }
  };

  const toggleOrchestratorEnabled = async () => {
    const nextEnabled = !orchestrator.enabled;
    setOrchestrator((curr) => ({ ...curr, enabled: nextEnabled }));
    setOrchBusy(true); setErr(null); setNote(null);
    try {
      const res = await dedupedFetch('/api/decision-models/orchestrator', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: orchestrator.name,
          enabled: nextEnabled,
          default_strategy: orchestrator.default_strategy,
          sop: orchestrator.sop,
        }),
      });
      const data = await res.json().catch(() => ({}));
      invalidateCache();
      if (res.ok && data?.orchestrator) setOrchestrator(data.orchestrator);
      setNote(nextEnabled ? '内置决策调度 Agent 已开启' : '已暂停自动选模调度');
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setOrchBusy(false); }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* 原型顶部：内置 · 决策调度 Agent 紧凑卡片（含演练沙盒） */}
      <section
        className="card card-pad"
        aria-label="内置决策调度 Agent"
        style={{
          borderLeft: '3px solid var(--ai-accent, #5b21b6)',
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          background: 'var(--bg-panel)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
            <Bot size={15} style={{ color: 'var(--ai-accent, #5b21b6)' }} />
            <strong style={{ fontSize: 14 }}>{orchestrator.name || '内置 · 决策调度 Agent'}</strong>
            <span className="pill pill-ai">系统内置 · 自动选模</span>
            <span className={`pill ${orchestrator.enabled ? 'pill-success' : 'pill-neutral'}`}>
              {orchestrator.enabled ? uiText('已开启', 'Enabled') : uiText('已暂停', 'Paused')}
            </span>
            <span className="pill pill-neutral mono">群路由独立授权</span>
            <span className="pill pill-neutral mono">{models.length} 个模型</span>
            {note && <span className="pill pill-success" role="status">{note}</span>}
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void toggleOrchestratorEnabled()}
              disabled={orchBusy}
              title="开启/关闭内部自动选模 Agent"
            >
              {orchestrator.enabled ? '暂停调度' : '开启调度'}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setOrchEditOpen((v) => !v)}>
              {orchEditOpen ? '收起规约' : '编辑规约'}
            </button>
            <button type="button" className="btn btn-sm btn-soft" onClick={() => void openOrchestratorDrawer()}>
              配置调度与查看审计
            </button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAdvisorDrawerOpen(true)}>
              <Cpu size={13} /> 环境参谋（硬件与量化建议）
            </button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={load} disabled={loading}>
              <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
            </button>
          </div>
        </div>

        {orchEditOpen && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: '10px 12px', borderRadius: 8, background: '#FFFFFF', border: '1px solid var(--border-subtle)' }}>
            <div className="field">
              <label className="field-label">内部调度 Agent 职责与选模规约</label>
              <textarea
                className="textarea"
                style={{ minHeight: 60, fontSize: 12 }}
                value={orchestrator.sop}
                onChange={(event) => setOrchestrator((curr) => ({ ...curr, sop: event.target.value }))}
              />
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                className="input"
                style={{ height: 30, fontSize: 12, flex: 1, minWidth: 160 }}
                value={orchestrator.default_strategy}
                onChange={(event) => setOrchestrator((curr) => ({ ...curr, default_strategy: event.target.value }))}
              >
                <option value="local_first">策略：本地轨道优先 → 低置信级联云端</option>
                <option value="latency_first">策略：超低延迟优先（≤100ms）</option>
                <option value="accuracy_first">策略：高置信度优先</option>
              </select>
              <button type="button" className="btn btn-sm btn-primary" disabled={orchBusy} onClick={() => void saveOrchestrator()}>
                保存规约
              </button>
            </div>
          </div>
        )}

        {/* 原型内联自动选模演练沙盒 */}
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className="muted" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>⚡ 演练：</span>
          {[
            ['路由派发', '把 TASK-42 分派给当前最合适的 Agent 执行隔离回归', 'route'],
            ['文本润色', '润色一下这句话：接口已经上线可以验收了', 'simple_task'],
            ['高危门禁', '高风险生产库迁移 209 需做复杂风险门禁裁决', 'route'],
          ].map(([label, sample, bindKey]) => (
            <button
              key={label}
              type="button"
              className="btn btn-sm"
              style={{ height: 26, fontSize: 11 }}
              onClick={() => { setPreviewHint(sample); setPreviewBinding(bindKey); }}
            >
              {label}
            </button>
          ))}
          <input
            className="input"
            style={{ flex: 1, minWidth: 180, height: 28, fontSize: 12 }}
            value={previewHint}
            onChange={(event) => setPreviewHint(event.target.value)}
            placeholder="输入测试请求验证自动选模…"
          />
          <button type="button" className="btn btn-sm btn-primary" disabled={orchBusy} onClick={() => void runOrchestratorPreview()}>
            自动选模
          </button>
        </div>
        {previewResult && (
          <div style={{ padding: '7px 10px', borderRadius: 8, background: 'var(--accent-soft)', border: '1px solid var(--accent-border)', fontSize: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span>
              {uiText('命中', 'Hits')} <strong className="mono">{previewResult.selected_model?.name || '直通回退'}</strong>{' '}
              <span className="pill pill-accent mono">{previewBinding}</span>{' '}
              <span className="secondary">· {previewResult.reason}</span>
            </span>
            {previewResult.candidates[0] && (
              <span className="pill pill-success mono">得分 {previewResult.candidates[0].score}</span>
            )}
          </div>
        )}
      </section>

      {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, display: 'flex', gap: 6, alignItems: 'center' }}><AlertCircle size={14} />{err}</div>}

      {/* 原型内联模型登记卡片 */}
      <div className="card card-pad model-registration">
        <div className="field" style={{ flex: 1, minWidth: 130 }}>
          <label className="field-label">{uiText('模型名称', 'Model name')}</label>
          <input aria-label={uiText('模型名称', 'Model name')} className="input" placeholder="如 qwen3-4b-guard"
                 value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </div>
        <div className="field" style={{ width: 92 }}>
          <label className="field-label">{uiText('轨道', 'Track')}</label>
          <select aria-label={uiText('轨道', 'Track')} className="input" value={form.track} onChange={(e) => setForm({ ...form, track: e.target.value })}>
            <option value="local">local</option>
            <option value="cloud">cloud</option>
          </select>
        </div>
        <div className="field" style={{ width: 130 }}>
          <label className="field-label">{uiText('接入协议', 'Protocol')}</label>
          <select aria-label={uiText('接入协议', 'Protocol')} className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="">OpenAI 兼容</option><option value="ollama">Ollama 通用</option><option value="ollama_arch_router">Ollama · Arch 专用路由</option>
          </select>
        </div>
        <div className="field" style={{ flex: 1.2, minWidth: 160 }}>
          <label className="field-label">调用地址 (base_url)</label>
          <input aria-label="调用地址" className="input mono" placeholder={form.track === 'cloud' ? 'https://… (必填)' : 'http://127.0.0.1:8080/v1'}
                 value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
        </div>
        <div className="field" style={{ width: 130 }}>
          <label className="field-label">API 密钥（可选）</label>
          <input aria-label="模型 API 密钥" type="password" className="input" placeholder="加密保存"
                 value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
        </div>
        <div className="field" style={{ width: 140 }}>
          <label className="field-label">作用域</label>
          <select aria-label="模型作用域" className="input" value={form.domain_id}
                  onChange={(e) => setForm({ ...form, domain_id: e.target.value })}>
            <option value="">当前用户的所有域</option>
            {domains.map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}
          </select>
        </div>
        <button type="button" className="btn btn-primary" onClick={register}><Plus size={13} /> 登记模型</button>
      </div>

      {/* 原型 6 列决策模型目录表 */}
      <div className="card table-wrap">
        <table className="clean-table" aria-label="决策模型目录">
          <thead>
            <tr>
              <th>{uiText('模型 / 轨道', 'Model / track')}</th>
              <th>{uiText('职责说明', 'Responsibilities')}</th>
              <th>{uiText('健康态 / 延迟', 'Health / latency')}</th>
              <th>{uiText('用途绑定', 'Usage bindings')}</th>
              <th>{uiText('置信阈值 · 统计', 'Confidence threshold · Statistics')}</th>
              <th>{uiText('操作', 'Actions')}</th>
            </tr>
          </thead>
          <tbody>
            {models.map((m) => (
              <tr key={m.id}>
                <td>
                  <strong className="mono">{m.name}</strong>
                  <div style={{ display: 'flex', gap: 4, alignItems: 'center', flexWrap: 'wrap', marginTop: 3 }}>
                    <span className="pill pill-neutral mono" style={{ fontSize: 10.5 }}>{m.track}</span>
                    <span className="muted" style={{ fontSize: 11 }}>
                      {m.domain_id == null ? '当前用户所有域' : domains.find((domain) => domain.id === m.domain_id)?.name || `域 #${m.domain_id}`}
                    </span>
                    {m.kind && <span className="mono muted" style={{ fontSize: 10.5 }}>{m.kind === 'ollama_arch_router' ? '专用路由 · 1.5B' : m.kind}</span>}
                    {!m.enabled && <span className="pill pill-neutral">{uiText('已停用', 'Inactive')}</span>}
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', gap: 5, alignItems: 'center', flexWrap: 'wrap' }}>
                    <input
                      aria-label={`${m.name} 用途说明`}
                      className="input"
                      style={{ fontSize: 11.5, height: 26, padding: '2px 7px', minWidth: 150, flex: '1 1 150px' }}
                      placeholder="擅长场景/职责说明…"
                      value={purposeDrafts[m.id] ?? (m.purpose || '')}
                      onChange={(event) => setPurposeDrafts((curr) => ({ ...curr, [m.id]: event.target.value }))}
                    />
                    <button
                      type="button"
                      className="btn btn-sm"
                      aria-label={`${m.name} 保存用途`}
                      onClick={() => void saveModelPurpose(m)}
                    >
                      {uiText('保存', 'Save')}
                    </button>
                  </div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 4 }}>
                    <label style={{ fontSize: 11, color: 'var(--text-secondary)', display: 'inline-flex', alignItems: 'center', gap: 3, cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        aria-label={`${m.name} 自动调度`}
                        checked={Boolean(m.auto_selectable)}
                        disabled={!m.enabled || m.kind === 'ollama_arch_router'}
                        onChange={(event) => void saveModelPurpose(m, event.target.checked)}
                      />
                      自动调度
                    </label>
                    <span className="mono muted line-clamp-1" style={{ fontSize: 10.5, maxWidth: 220 }} title={m.base_url || ''}>
                      {m.base_url || '—'}
                    </span>
                  </div>
                </td>
                <td>
                  <span className={`pill ${m.health === 'healthy' ? 'pill-success' : m.health === 'unprobed' ? 'pill-warning' : 'pill-danger'}`}>
                    {HEALTH_LABEL[m.health] || m.health}
                  </span>
                  <div className="mono muted" style={{ fontSize: 11, marginTop: 3 }}>
                    探 {m.probe_latency_ms == null ? '—' : `${m.probe_latency_ms}ms`} · P95 {m.latency_p95_ms == null ? '未测' : `${m.latency_p95_ms}ms`}
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', minWidth: 185 }}>
                    {m.kind === 'ollama_arch_router' ? <span className="muted">通过群路由配置授权使用</span> : BINDINGS.map((b) => (
                      <label key={b.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 3, fontSize: 11.5, cursor: 'pointer', whiteSpace: 'nowrap' }}>
                        <input
                          type="checkbox"
                          aria-label={`${m.name} ${b.label}`}
                          checked={m.bindings.includes(b.key)}
                          disabled={!m.enabled}
                          onChange={() => toggleBinding(m, b.key)}
                        />
                        {b.label}
                      </label>
                    ))}
                  </div>
                </td>
                <td>
                  {m.kind === 'ollama_arch_router' ? <span className="muted">不提供校准置信度</span> : <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <input
                      id={`decision-threshold-${m.id}`}
                      aria-label={`${m.name} 置信阈值`}
                      type="number"
                      className="input mono"
                      min="0"
                      max="1"
                      step="0.05"
                      style={{ width: 66, height: 26, fontSize: 11.5, padding: '2px 6px' }}
                      value={thresholdDrafts[m.id] ?? String(m.threshold)}
                      onChange={(event) => setThresholdDrafts((current) => ({ ...current, [m.id]: event.target.value }))}
                    />
                    <button
                      type="button"
                      className="btn btn-sm"
                      aria-label={`${m.name} 保存阈值`}
                      onClick={() => saveThreshold(m)}
                    >
                      <Save size={11} /> {uiText('保存', 'Save')}
                    </button>
                  </div>}
                  <div className="mono muted" style={{ fontSize: 10.5, marginTop: 3 }}>
                    escalated {m.escalated} · fallback {m.fallback}
                  </div>
                </td>
                <td>
                  <button type="button" className="btn btn-sm btn-soft" onClick={() => reprobe(m)}>重探</button>
                  <button type="button" className="btn btn-sm" onClick={() => void write(`/api/decision-models/${m.id}/toggle`, { enabled: !m.enabled })}>{m.enabled ? uiText('停用', 'Deactivate') : uiText('启用', 'Enable')}</button>
                </td>
              </tr>
            ))}
            {models.length === 0 && !loading && !err && (
              <tr><td colSpan={6} className="muted" style={{ textAlign: 'center', padding: 20 }}>还没有登记模型。登记后默认未绑定，勾选用途绑定后参与路由决策。</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <GroupDecisionBinding models={models}/>
      {/* 原型底部 2 列版本历史卡片 */}
      <section aria-label="模型版本历史" className="grid-2">
        {models.map((model) => {
          const rows = versions[model.id] || [];
          if (!rows.length) return null;
          return (
            <article className="card card-pad" key={model.id}>
              <div className="section-header" style={{ marginBottom: 8 }}>
                <span className="section-title">{model.name} · 版本历史</span>
                <span className="pill pill-neutral">{rows.length} 版</span>
              </div>
              {rows.map((version) => (
                <div key={version.id} className="action-row" style={{ padding: '8px 0' }}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <strong className="mono" style={{ fontSize: 12.5 }}>{version.model_name}</strong>
                      <span className={`pill ${version.state === 'production' ? 'pill-success' : version.state === 'candidate' ? 'pill-accent' : 'pill-neutral'}`}>
                        {version.kind === 'baseline' ? '初始基线' : version.state === 'production' ? uiText('生产中', 'In production')
                          : version.state === 'retired' ? uiText('历史版本', 'Version history') : uiText('候选', 'Candidate')}
                      </span>
                    </div>
                    <div className="muted mono" style={{ fontSize: 11, marginTop: 2 }}>
                      {version.source_batch_id ? `批次 #${version.source_batch_id} · ` : ''}
                      {version.fingerprint ? `指纹 ${version.fingerprint.slice(0, 10)}` : '切换前的生产模型'}
                      {version.metrics?.accuracy != null ? ` · 准确 ${version.metrics.accuracy}%` : ''}
                      {version.metrics?.ece != null ? ` · ECE ${version.metrics.ece}` : ''}
                    </div>
                  </div>
                  {model.owner_id === currentUserId && (
                    <div style={{ display: 'flex', gap: 6 }}>
                      {version.state === 'candidate' && (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={versionBusy === `promote-${version.id}`}
                          onClick={() => transitionVersion(model.id, version.id, 'promote')}
                        >
                          {versionBusy === `promote-${version.id}` ? uiText('探测中…', 'Checking…') : uiText('切为生产', 'Promote to production')}
                        </button>
                      )}
                      {version.state === 'retired' && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={versionBusy === `rollback-${version.id}`}
                          onClick={() => transitionVersion(model.id, version.id, 'rollback')}
                        >
                          {versionBusy === `rollback-${version.id}` ? uiText('恢复中…', 'Restoring…') : uiText('回滚到此版', 'Restore this version')}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </article>
          );
        })}
      </section>

      {orchDrawerOpen && (
        <div
          className="af-drawer-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="决策调度 Agent 配置与审计"
          onClick={() => setOrchDrawerOpen(false)}
        >
          <div
            className="af-drawer"
            style={{ width: 'min(640px, 96vw)' }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="toolbar" style={{ marginBottom: 10 }}>
              <strong>内置决策调度 Agent 配置与审计轨迹</strong>
              <span className="grow" />
              <button className="btn btn-ghost btn-sm" aria-label="关闭决策调度抽屉" onClick={() => setOrchDrawerOpen(false)}>
                <X size={14} /> {uiText('关闭', 'Close')}
              </button>
            </div>

            <div className="panel" style={{ padding: 12, marginBottom: 12 }}>
              <div className="toolbar" style={{ gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
                  <input
                    type="checkbox"
                    aria-label="启用内置决策调度 Agent"
                    checked={orchestrator.enabled}
                    onChange={(event) => setOrchestrator((curr) => ({ ...curr, enabled: event.target.checked }))}
                  />
                  启用内置决策调度 Agent
                </label>
                <span className={`chip ${orchestrator.enabled ? 'ok' : ''}`}>
                  {orchestrator.enabled ? '开启态 · 按用途匹配健康模型' : '关闭态 · 严格零调用'}
                </span>
                <span className="grow" />
                <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  默认策略
                  <select
                    aria-label="默认调度策略"
                    className="input"
                    value={orchestrator.default_strategy}
                    onChange={(event) => setOrchestrator((curr) => ({ ...curr, default_strategy: event.target.value }))}
                  >
                    <option value="local_first">本地轨道优先</option>
                    <option value="latency_first">低延迟优先</option>
                    <option value="accuracy_first">高置信度优先</option>
                  </select>
                </label>
              </div>

              <label style={{ display: 'block', fontSize: 12, fontWeight: 600, marginBottom: 4 }} htmlFor="orch-sop">
                调度 SOP 与匹配准则
              </label>
              <textarea
                id="orch-sop"
                aria-label="调度 SOP 与匹配准则"
                className="input"
                rows={4}
                style={{ width: '100%' }}
                value={orchestrator.sop}
                onChange={(event) => setOrchestrator((curr) => ({ ...curr, sop: event.target.value }))}
              />
              <div className="toolbar" style={{ marginTop: 8 }}>
                <span className="page-note" style={{ margin: 0 }}>关闭时不会产生任何模型网络调用。</span>
                <span className="grow" />
                <button className="btn btn-primary btn-sm" disabled={orchBusy} onClick={() => void saveOrchestrator()}>
                  保存调度配置
                </button>
              </div>
            </div>

            <div className="panel" style={{ padding: 12, marginBottom: 12 }}>
              <strong style={{ display: 'block', marginBottom: 6 }}>调度试算预览（确定性匹配，不触发外部推理）</strong>
              <div className="toolbar" style={{ gap: 8, flexWrap: 'wrap' }}>
                <select
                  aria-label="试算绑定槽位"
                  className="input"
                  value={previewBinding}
                  onChange={(event) => setPreviewBinding(event.target.value)}
                >
                  {BINDINGS.map((b) => <option key={b.key} value={b.key}>{b.label}</option>)}
                </select>
                <input
                  aria-label="试算场景提示"
                  className="input"
                  style={{ flex: '1 1 200px' }}
                  placeholder="输入场景提示词（如：代码审查路由 / 英文翻译）"
                  value={previewHint}
                  onChange={(event) => setPreviewHint(event.target.value)}
                />
                <button className="btn btn-ghost btn-sm" disabled={orchBusy} onClick={() => void runOrchestratorPreview()}>
                  试算匹配模型
                </button>
              </div>
              {previewResult && (
                <div style={{ marginTop: 8, fontSize: 12, padding: 8, borderRadius: 8, background: 'var(--bg-sidebar, #f9f8f5)' }}>
                  <div style={{ fontWeight: 600 }}>{previewResult.reason}</div>
                  {previewResult.candidates.length > 0 && (
                    <div className="page-note" style={{ margin: '4px 0 0' }}>
                      候选排序：{previewResult.candidates.map((c) => `${c.name} (${c.score}分)`).join(' → ')}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="panel" style={{ padding: 12 }}>
              <div className="toolbar" style={{ marginBottom: 6 }}>
                <strong>模型选择与回退审计记录</strong>
                <span className="chip mono">{auditLogs.length} {uiText('条', 'records')}</span>
              </div>
              {auditLogs.length === 0 ? (
                <p className="page-note" style={{ margin: 0 }}>暂无决策记录。模型调用和回退后可在此查看。</p>
              ) : (
                <div style={{ display: 'grid', gap: 6, maxHeight: 260, overflow: 'auto' }}>
                  {auditLogs.map((log) => (
                    <div
                      key={log.id}
                      style={{
                        padding: '7px 9px',
                        borderRadius: 8,
                        border: '1px solid var(--border)',
                        fontSize: 11.5,
                      }}
                    >
                      <div className="toolbar" style={{ gap: 6, flexWrap: 'wrap' }}>
                        <strong>{log.model_name || '直通回退'}</strong>
                        <span className="chip">{log.binding}</span>
                        <span className={`chip ${log.outcome === 'selected' ? 'ok' : 'warn'}`}>{log.outcome}</span>
                        {log.confidence != null && <span className="mono">置信 {Math.round(log.confidence * 100)}%</span>}
                        {log.latency_ms != null && <span className="mono">{log.latency_ms}ms</span>}
                        <span className="grow" />
                        {log.created_at && <span className="page-note" style={{ margin: 0 }}>{new Date(log.created_at).toLocaleString()}</span>}
                      </div>
                      {log.fallback_reason && (
                        <div className="page-note" style={{ margin: '3px 0 0' }}>回退说明：{log.fallback_reason}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {advisorDrawerOpen && (
        <div
          className="af-drawer-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="环境参谋硬件与量化建议"
          onClick={() => setAdvisorDrawerOpen(false)}
        >
          <div
            className="af-drawer"
            style={{ width: 'min(720px, 96vw)' }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="toolbar" style={{ marginBottom: 10 }}>
              <strong>环境参谋 · 本机硬件画像与量化方案建议</strong>
              <span className="grow" />
              <button className="btn btn-ghost btn-sm" aria-label="关闭环境参谋抽屉" onClick={() => setAdvisorDrawerOpen(false)}>
                <X size={14} /> {uiText('关闭', 'Close')}
              </button>
            </div>
            <EnvAdvisor />
          </div>
        </div>
      )}
    </div>
  );
}
