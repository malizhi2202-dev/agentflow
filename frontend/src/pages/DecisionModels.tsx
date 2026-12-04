/**
 * 决策模型目录（原型 6.23）—— P4 后接**真后端** `/api/decision-models`。
 *
 * 口径：登记 ≠ 在用（未绑定 ⇒ 直通）；绑定是每行独立开关，默认全关；
 * 健康态只由真实 endpoint 探测得出；路由低置信时可升级到显式绑定的云模型。
 */
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Plus, RefreshCw, Save } from 'lucide-react';
import { dedupedFetch, invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';

interface Model {
  id: number; owner_id: string; name: string; track: string; kind: string; base_url: string | null;
  domain_id: number | null; api_key_configured: boolean; health: string;
  latency_p95_ms: number | null; probe_latency_ms: number | null;
  threshold: number; escalated: number; fallback: number;
  bindings: string[]; enabled: boolean;
}
interface ModelVersion {
  id: number; source_batch_id: number | null; kind: string; model_name: string;
  base_model: string; fingerprint: string; metrics: Record<string, unknown> | null;
  state: string;
}

const BINDINGS: { key: string; label: string }[] = [
  { key: 'route', label: '路由决策' },
  { key: 'chat_triage', label: '对话分诊' },
  { key: 'simple_task', label: '简单任务' },
];
const HEALTH_LABEL: Record<string, string> = { healthy: 'healthy', degraded: 'degraded', unprobed: '未探测' };

export default function DecisionModels() {
  const currentUserId = useAuth((state) => state.currentUser?.id);
  const [models, setModels] = useState<Model[]>([]);
  const [versions, setVersions] = useState<Record<number, ModelVersion[]>>({});
  const [versionBusy, setVersionBusy] = useState<string | null>(null);
  const [domains, setDomains] = useState<{ id: number; name: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [thresholdDrafts, setThresholdDrafts] = useState<Record<number, string>>({});
  const [form, setForm] = useState({ name: '', track: 'local', kind: '', base_url: '', domain_id: '', api_key: '' });

  const load = useCallback(async () => {
    setLoading(true); setErr(null);
    try {
      const res = await dedupedFetch('/api/decision-models');
      const domainsResponse = await dedupedFetch('/api/domains');
      const data = await res.json().catch(() => ({}));
      const domainsData = await domainsResponse.json().catch(() => ({}));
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

  return (
    <div className="panel">
      <div className="toolbar" style={{ marginBottom: 8 }}>
        <span className="section-title">决策模型目录</span>
        <span className="chip mono">{models.length} 个</span>
        <span className="grow" />
        {note && <span className="chip ok" role="status">{note}</span>}
        <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}><RefreshCw size={13} /> 刷新</button>
      </div>
      <p className="page-note">
        未绑定 ⇒ 直通（标签匹配 + 最低负载）：登记不等于在用。域内优先本地模型；低置信时尝试同域或用户级已绑定的云模型，失败后回退最低负载。概率阈值需经校准才代表真实置信度。
      </p>
      <p className="page-note">
        Agent 执行可直接使用本机 DSh / Codex CLI，不依赖 Ollama。绑定“简单任务”仅处理“润色：”“改写：”“翻译成英文：”“翻译成中文：”后的单句；模型未启用或输出校验失败时转回该 Agent 的运行时。
      </p>
      {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, margin: '6px 0', display: 'flex', gap: 6 }}><AlertCircle size={14} />{err}</div>}

      <div className="toolbar" style={{ margin: '8px 0' }}>
        <input aria-label="模型名称" className="input" placeholder="模型名称"
               value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <select aria-label="轨道" className="input" value={form.track} onChange={(e) => setForm({ ...form, track: e.target.value })}>
          <option value="local">local</option>
          <option value="cloud">cloud</option>
        </select>
        <input aria-label="类型/量化" className="input" placeholder="类型/量化（如 Q4_K_M · 1.3GB）"
               value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} />
        <input aria-label="调用地址" className="input" placeholder={form.track === 'cloud' ? '云端调用地址（必填，https://…）' : '本地 HTTP 地址（如 llama.cpp / LM Studio）'}
               value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
        <input aria-label="模型 API 密钥" type="password" className="input" placeholder="API 密钥（可选，加密保存）"
               value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
        <select aria-label="模型作用域" className="input" value={form.domain_id}
                onChange={(e) => setForm({ ...form, domain_id: e.target.value })}>
          <option value="">当前用户的所有域</option>
          {domains.map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}
        </select>
        <button className="btn btn-primary btn-sm" onClick={register}><Plus size={13} /> 登记模型</button>
      </div>

      <table className="tbl compact" aria-label="决策模型目录">
        <thead>
          <tr><th>模型 / 轨道</th><th>作用域</th><th>类型</th><th>调用地址</th><th>健康态</th><th>最近探测耗时</th><th>基准 P95</th><th>用途绑定（独立开关 · 默认全关）</th><th>阈值 · 统计</th><th>操作</th></tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m.id}>
              <td><div style={{ fontWeight: 600 }}>{m.name}</div><div className="chip mono" style={{ marginTop: 2 }}>{m.track}</div></td>
              <td>{m.domain_id == null ? '当前用户所有域' : domains.find((domain) => domain.id === m.domain_id)?.name || `域 #${m.domain_id}`}</td>
              <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{m.kind || '—'}</td>
              <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{m.base_url || <span className="dim">—</span>}</td>
              <td><span className={`chip ${m.health === 'healthy' ? 'ok' : m.health === 'unprobed' ? 'warn' : 'bad'}`}>{HEALTH_LABEL[m.health] || m.health}</span></td>
              <td style={{ fontFamily: 'var(--font-mono)' }}>{m.probe_latency_ms == null ? '—' : `${m.probe_latency_ms}ms`}</td>
              <td style={{ fontFamily: 'var(--font-mono)' }}>{m.latency_p95_ms == null ? '未测' : `${m.latency_p95_ms}ms`}</td>
              <td>
                {BINDINGS.map((b) => (
                  <label key={b.key} style={{ marginRight: 10, fontSize: 11.5, color: 'var(--text-secondary)' }}>
                    <input type="checkbox" aria-label={`${m.name} ${b.label}`} checked={m.bindings.includes(b.key)}
                           onChange={() => toggleBinding(m, b.key)} />{' '}{m.bindings.includes(b.key) ? '开' : '关'} · {b.label}
                  </label>
                ))}
              </td>
              <td>
                <div className="toolbar" style={{ gap: 4, margin: 0 }}>
                  <label style={{ fontSize: 11 }} htmlFor={`decision-threshold-${m.id}`}>阈值</label>
                  <input id={`decision-threshold-${m.id}`} aria-label={`${m.name} 置信阈值`}
                         type="number" className="input mono" min="0" max="1" step="0.05"
                         style={{ width: 78, padding: '4px 6px' }}
                         value={thresholdDrafts[m.id] ?? String(m.threshold)}
                         onChange={(event) => setThresholdDrafts((current) => ({
                           ...current, [m.id]: event.target.value,
                         }))} />
                  <button className="btn btn-ghost btn-sm" aria-label={`${m.name} 保存阈值`}
                          onClick={() => saveThreshold(m)}><Save size={12} />保存</button>
                </div>
                <div className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
                  范围 0–1 · escalated {m.escalated} · fallback {m.fallback}
                </div>
              </td>
              <td><button className="btn btn-ghost btn-sm" onClick={() => reprobe(m)}>重探</button></td>
            </tr>
          ))}
          {models.length === 0 && !loading && !err && (
            <tr><td colSpan={9} style={{ color: 'var(--text-muted)' }}>还没有登记模型。登记后先保持「未绑定」，绑定开关决定它是否真的参与路由。</td></tr>
          )}
        </tbody>
      </table>
      <section aria-label="模型版本历史" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10, marginTop: 14 }}>
        {models.map((model) => {
          const rows = versions[model.id] || [];
          if (!rows.length) return null;
          return <article className="panel" key={model.id} style={{ padding: 13, margin: 0 }}>
            <div className="toolbar">
              <strong>{model.name} · 版本</strong>
              <span className="grow" />
              <span className="chip">{rows.length} 版</span>
            </div>
            <div style={{ display: 'grid', gap: 7, marginTop: 8 }}>
              {rows.map((version) => <div key={version.id} style={{
                display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto', gap: 8,
                alignItems: 'center', padding: '8px 9px', borderRadius: 8,
                background: 'var(--bg-secondary, rgba(127,127,127,.08))',
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <strong>{version.model_name}</strong>
                    <span className={`chip ${version.state === 'production' ? 'ok' : ''}`}>
                      {version.kind === 'baseline' ? '初始基线' : version.state === 'production' ? '生产中'
                        : version.state === 'retired' ? '历史版本' : '候选'}
                    </span>
                  </div>
                  <div className="page-note" style={{ margin: '3px 0 0' }}>
                    {version.source_batch_id ? `微调批次 #${version.source_batch_id} · 基座 ${version.base_model}` : '切换前的生产模型'}
                    {version.fingerprint ? ` · 数据 ${version.fingerprint.slice(0, 12)}` : ''}
                    {version.metrics?.accuracy != null ? ` · 准确率 ${version.metrics.accuracy}%` : ''}
                    {version.metrics?.ece != null ? ` · ECE ${version.metrics.ece}` : ''}
                  </div>
                </div>
                {model.owner_id === currentUserId && <div className="toolbar" style={{ justifyContent: 'flex-end' }}>
                  {version.state === 'candidate' && <button className="btn btn-primary btn-sm"
                    disabled={versionBusy === `promote-${version.id}`}
                    onClick={() => transitionVersion(model.id, version.id, 'promote')}>
                    {versionBusy === `promote-${version.id}` ? '探测中…' : '切为生产'}
                  </button>}
                  {version.state === 'retired' && <button className="btn btn-ghost btn-sm"
                    disabled={versionBusy === `rollback-${version.id}`}
                    onClick={() => transitionVersion(model.id, version.id, 'rollback')}>
                    {versionBusy === `rollback-${version.id}` ? '恢复中…' : '回滚到此版'}
                  </button>}
                </div>}
              </div>)}
            </div>
          </article>;
        })}
      </section>
    </div>
  );
}
