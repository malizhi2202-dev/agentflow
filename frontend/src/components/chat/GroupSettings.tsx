import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Settings, RefreshCw } from 'lucide-react';
import { groupRequest, GroupRequestError } from '../../stores/chat';
import type { GroupConversation } from './types';

type Mode = 'mention_only' | 'auto' | 'suggest';
interface Policy { mode: Mode; revision: number }
interface Routing extends Policy { routing_agent_id: number | null; max_route_tokens: number; target_available: boolean }
interface Rule { id: number; intent: string; mime_type: string | null; target_agent_id: number;
  priority: number; version: number; hit_count: number; target_available: boolean }
interface ModelGrant { agent_id: number; target_available: boolean; budget_tokens: number }
const labels = { mention_only: '仅点名', auto: '自动分派', suggest: '先建议，确认后执行' };
const descriptions = {
  mention_only: '仅处理明确点名 Agent 的请求；@人类只通知。',
  auto: '未点名的任务可按规则或路由选择 Agent；执行仍需满足授权、预算和运行条件。',
  suggest: '先给出接单建议，确认后才执行；明确 @ 也需要确认。',
};

export default function GroupSettings({ group, canManage, agents, permissionKey }: {
  group: GroupConversation; canManage: boolean; agents: { id: number; name: string; available: boolean }[];
  permissionKey: string;
}) {
  const uiText = useTranslation();
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [routing, setRouting] = useState<Routing | null>(null);
  const [rules, setRules] = useState<Rule[]>([]);
  const [modelGrants, setModelGrants] = useState<ModelGrant[]>([]);
  const [mode, setMode] = useState<Mode>('mention_only');
  const [routerId, setRouterId] = useState('');
  const [budget, setBudget] = useState('0');
  const [editing, setEditing] = useState<Rule | null>(null);
  const [intent, setIntent] = useState('');
  const [mime, setMime] = useState('');
  const [target, setTarget] = useState('');
  const [priority, setPriority] = useState('50');
  const [confirm, setConfirm] = useState<Rule | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const scope = useRef(0);
  const reads = useRef(0);
  const base = `/api/chat/groups/${group.id}`;
  const resetRule = () => { setEditing(null); setIntent(''); setMime(''); setTarget(''); setPriority('50'); };
  const refresh = useCallback(async (reset = true) => {
    const read = ++reads.current;
    setLoading(true);
    try {
      const [nextPolicy, nextRouting, page, models] = await Promise.all([
        groupRequest<Policy>(`${base}/policy`), groupRequest<Routing>(`${base}/routing-config`),
        groupRequest<{ policy_revision: number; rules: Rule[] }>(`${base}/routing-rules`),
        groupRequest<{ items: ModelGrant[] }>(`${base}/agent-model-grants`),
      ]);
      if (read !== reads.current) return false;
      if (!Array.isArray(page.rules) || !Array.isArray(models.items)) throw new Error();
      if (nextPolicy.revision !== page.policy_revision || nextPolicy.revision !== nextRouting.revision) {
        setPolicy(null); setRouting(null); setRules([]); setModelGrants([]); setStale(true);
        setError('群设置读取期间已发生变化，请刷新后重新确认'); return false;
      }
      setPolicy(nextPolicy); setRouting(nextRouting); setRules(page.rules); setModelGrants(models.items);
      setStale(false); setError('');
      if (reset) {
        setMode(nextPolicy.mode); setRouterId(nextRouting.routing_agent_id === null ? '' : String(nextRouting.routing_agent_id));
        setBudget(String(nextRouting.max_route_tokens));
        setEditing(null); setIntent(''); setMime(''); setTarget(''); setPriority('50'); setConfirm(null);
      }
      return true;
    } catch {
      if (read !== reads.current) return false;
      setPolicy(null); setRouting(null); setRules([]); setModelGrants([]); setConfirm(null); setStale(true);
      setError('群设置加载失败，请刷新重试'); return false;
    } finally { if (read === reads.current) setLoading(false); }
  }, [base]);
  useEffect(() => {
    ++scope.current; setBusy(false); setNotice(''); void refresh();
    return () => { ++scope.current; ++reads.current; };
  }, [refresh, permissionKey, canManage]);

  const locked = !canManage || loading || busy || stale || !policy;
  const mutate = async (path: string, method: string, body: object | undefined, message: string) => {
    if (locked) return false;
    const version = scope.current;
    setBusy(true); setError(''); setNotice('');
    try {
      await groupRequest(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
      if (version !== scope.current) return false;
      const fresh = await refresh(false);
      if (version !== scope.current) return false;
      setNotice(fresh ? message : `${message}；请刷新确认最新状态`);
      return fresh;
    } catch (failure) {
      if (version !== scope.current) return false;
      const status = failure instanceof GroupRequestError ? failure.status : 0;
      if ([401, 403, 404].includes(status)) { setPolicy(null); setRules([]); setRouting(null); setModelGrants([]); setConfirm(null); }
      // A lost response may have committed. Force a fresh revision before another mutation.
      setStale(true);
      setError(status === 409 ? '配置冲突或目标授权已变化，请刷新后重新确认。'
        : '保存未确认，请刷新读取服务端状态后再操作。');
      return false;
    } finally { if (version === scope.current) setBusy(false); }
  };
  const eligible = agents.filter(agent => agent.available);
  const routers = eligible.filter(agent => modelGrants.some(grant => grant.agent_id === agent.id && grant.target_available));
  const routerLimit = Math.min(1024, modelGrants.find(grant => grant.agent_id === Number(routerId))?.budget_tokens || 1024);
  const routerValid = !routerId || routers.some(agent => agent.id === Number(routerId));
  const agentName = (id: number) => agents.find(agent => agent.id === id)?.name || `Agent #${id}`;
  const saveRule = async () => {
    if (mime.trim() && !/^[a-z0-9][a-z0-9.+-]{0,63}\/[a-z0-9][a-z0-9.+-]{0,63}$/.test(mime.trim())) {
      setError('文件类型格式不正确，请使用 application/pdf 等格式，或留空。'); return;
    }
    if (!policy || !/^[a-z][a-z0-9_]{1,63}$/.test(intent.trim())
      || !eligible.some(agent => agent.id === Number(target)) || !Number.isInteger(Number(priority))
      || Number(priority) < 0 || Number(priority) > 100) return;
    const body = { intent: intent.trim(), mime_type: mime.trim() || null, target_agent_id: Number(target),
      priority: Number(priority), policy_revision: policy.revision, ...(editing ? { version: editing.version } : {}) };
    if (await mutate(`${base}/routing-rules${editing ? `/${editing.id}` : ''}`, editing ? 'PATCH' : 'POST', body,
      editing ? '规则已更新' : '规则已创建')) resetRule();
  };

  return <section className="group-settings" aria-label={uiText('群设置', 'Group settings')} aria-busy={loading || busy}>
    <div className="group-section-heading"><div><h3><Settings size={18} /> {uiText('群设置', 'Group settings')}</h3>
      <p className="group-muted">模式、路由和规则分别保存；不会补执行旧消息。</p></div>
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy || loading}
        title="重新读取服务器设置，并放弃本面板未保存的修改" onClick={() => { setNotice(''); void refresh(); }}><RefreshCw size={14} /> 刷新设置</button></div>
    {loading && <p role="status">正在加载群设置…</p>}
    {!canManage && <p className="group-muted">仅群主和管理员可以修改；你可以查看当前设置。</p>}
    {policy && <p className="group-muted">当前策略版本：{policy.revision} · 已保存：{labels[policy.mode]}</p>}
    {error && <p role="alert" className="group-error">{error}</p>}
    {notice && <p role="status" className="group-muted">{notice}</p>}
    <div className="group-model-grid">
      <form className="group-model-card" onSubmit={event => { event.preventDefault(); if (policy) void mutate(`${base}/policy`, 'PUT', { mode, revision: policy.revision }, '触发模式已保存'); }}>
        <h4>{uiText('消息如何触发协作', 'How messages trigger collaboration')}</h4>
        <label>群触发模式<select className="input" value={mode} disabled={locked}
          onChange={event => setMode(event.target.value as Mode)}>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <p className="group-muted">{descriptions[mode]}</p>
        <button type="submit" className="btn btn-primary btn-sm" disabled={locked}>保存触发模式</button>
      </form>
      <form className="group-model-card" onSubmit={event => { event.preventDefault();
        if (!policy || !routerValid || (routerId && (!Number.isInteger(Number(budget)) || Number(budget) < 1 || Number(budget) > routerLimit))) return;
        void mutate(`${base}/routing-config`, 'PUT', { policy_revision: policy.revision,
          routing_agent_id: routerId ? Number(routerId) : null, max_route_tokens: routerId ? Number(budget) : 0 }, '路由配置已保存');
      }}>
        <h4>{uiText('谁来判断未点名的需求', 'Who handles unaddressed requests')}</h4>
        <p className="group-muted">仅列出群调用和模型授权均有效的 Agent；路由预算只限制本次判断，不代表任务执行预算。</p>
        <label>路由 Agent<select className="input" value={routerId} disabled={locked} onChange={event => {
          const id = event.target.value; setRouterId(id);
          const limit = Math.min(1024, modelGrants.find(grant => grant.agent_id === Number(id))?.budget_tokens || 1024);
          setBudget(id ? String(Math.min(Number(budget) || 512, limit)) : '0');
        }}><option value="">关闭模型路由</option>{routers.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
          {routerId && !routerValid && <option value={routerId}>{agentName(Number(routerId))}（当前不可用）</option>}</select></label>
        <label>每消息路由 Token 上限<input className="input" type="number" required min={routerId ? 1 : 0} max={routerLimit}
          value={budget} disabled={locked || !routerId} onChange={event => setBudget(event.target.value)} /></label>
        {routing?.routing_agent_id != null && <p className={`chip ${routing.target_available ? 'ok' : 'warn'}`}>
          当前路由授权{routing.target_available ? '有效' : '失效'}</p>}
        <button type="submit" className="btn btn-primary btn-sm" disabled={locked || !routerValid}>保存路由配置</button>
      </form>
    </div>
    <div className="group-section-heading"><div><h3>{uiText('群分派规则', 'Group assignment rules')}</h3><p className="group-muted">明确保存后生效。优先级越高越先匹配，目标失去授权时规则不可用于分派。</p></div></div>
    <div className="group-work-list">{rules.map(rule => <article className="group-work-card" key={rule.id}>
      <div className="group-work-card-head"><strong>{rule.intent}</strong><span className={`chip ${rule.target_available ? 'ok' : 'warn'}`}>{rule.target_available ? '目标可调用' : '目标授权失效'}</span></div>
      <p className="group-muted">{rule.mime_type || '不限文件类型'} → {agentName(rule.target_agent_id)}</p>
      <p className="group-muted">{uiText('优先级', 'Priority')} {rule.priority} · 命中 {rule.hit_count} 次 · 版本 {rule.version}</p>
      <div className="group-member-actions"><button type="button" className="btn btn-ghost btn-sm" disabled={locked}
        aria-label={`编辑规则 ${rule.intent}`} onClick={() => { setEditing(rule); setIntent(rule.intent); setMime(rule.mime_type || ''); setTarget(String(rule.target_agent_id)); setPriority(String(rule.priority)); }}>{uiText('编辑', 'Edit')}</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={locked} aria-label={`撤销规则 ${rule.intent}`}
          onClick={() => setConfirm(rule)}>{uiText('撤销', 'Undo')}</button></div>
    </article>)}</div>
    {!loading && !error && !rules.length && <p className="group-muted">尚未保存分派规则。</p>}
    <form className="group-invite" onSubmit={event => { event.preventDefault(); void saveRule(); }}>
      <h3>{editing ? `修改规则 ${editing.intent}` : '添加分派规则'}</h3>
      <div className="group-settings-fields">
        <label>意图标识<input className="input" required pattern="[a-z][a-z0-9_]{1,63}" maxLength={64} placeholder="例如 summarize" value={intent} disabled={locked} onChange={event => setIntent(event.target.value)} /></label>
        <label>文件类型（可选）<input className="input" value={mime} maxLength={128} placeholder="例如 application/pdf" disabled={locked} onChange={event => setMime(event.target.value)} /></label>
        <label>处理 Agent<select className="input" value={target} required disabled={locked} onChange={event => setTarget(event.target.value)}><option value="">请选择 Agent</option>
          {eligible.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
          {target && !eligible.some(agent => agent.id === Number(target)) && <option value={target}>{agentName(Number(target))}（当前不可用）</option>}</select></label>
        <label>{uiText('优先级', 'Priority')}<input className="input" type="number" min="0" max="100" required value={priority} disabled={locked} onChange={event => setPriority(event.target.value)} /></label>
      </div>
      <p className="group-muted">意图标识使用小写字母、数字和下划线；文件类型留空表示不限。</p>
      <div className="group-member-actions"><button type="submit" className="btn btn-primary btn-sm" disabled={locked || !intent || !eligible.some(agent => agent.id === Number(target))}>{editing ? '保存规则修改' : '创建规则'}</button>
        {editing && <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={resetRule}>{uiText('取消编辑', 'Cancel edit')}</button>}</div>
    </form>
    {confirm && <div className="group-confirm" role="group" aria-label="确认撤销规则"><p>撤销规则 {confirm.intent}？后续消息不再使用此规则。</p>
      <div className="group-member-actions"><button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setConfirm(null)}>{uiText('取消', 'Cancel')}</button>
        <button type="button" className="btn btn-danger btn-sm" disabled={locked} onClick={async () => {
          if (await mutate(`${base}/routing-rules/${confirm.id}?version=${confirm.version}&policy_revision=${policy?.revision}`, 'DELETE', undefined, '规则已撤销')) setConfirm(null);
        }}>确认撤销规则</button></div></div>}
  </section>;
}
