import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { groupRequest } from '../../stores/chat';
import type { GroupConversation } from './types';

interface Connection {
  id: number; provider: string; status: string; version: number;
  has_credential: boolean; verified_at: string | null; executable: boolean;
}
interface ModelGrant {
  id: number; agent_id: number; connection_id: number; model_slug: string;
  budget_tokens: number; target_available: boolean; executable: boolean;
}
interface Props {
  group: GroupConversation;
  ownedAgents: { id: number; name: string }[];
  grantableAgentIds: number[];
  canManage: boolean;
  chatGrantKey: string;
}

/** Credentials belong to the Agent owner; group chat grants are a separate permission. */
export default function GroupModelConnection({ group, ownedAgents, grantableAgentIds, canManage, chatGrantKey }: Props) {
  const uiText = useTranslation();
  const [connections, setConnections] = useState<Connection[]>([]);
  const [grants, setGrants] = useState<ModelGrant[]>([]);
  const [apiKey, setApiKey] = useState('');
  const [rotateId, setRotateId] = useState<number | null>(null);
  const [agentId, setAgentId] = useState('');
  const [connectionId, setConnectionId] = useState('');
  const [modelSlug, setModelSlug] = useState('');
  const [catalog, setCatalog] = useState<string[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [budget, setBudget] = useState('4096');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const generation = useRef(0);
  const catalogGeneration = useRef(0);
  const base = `/api/chat/groups/${group.id}`;

  const refresh = useCallback(async () => {
    const current = ++generation.current;
    try {
      const [connectionPage, grantPage] = await Promise.all([
        groupRequest<{ items: Connection[] }>('/api/group-model-connections'),
        groupRequest<{ items: ModelGrant[] }>(`${base}/agent-model-grants`),
      ]);
      if (!Array.isArray(connectionPage.items) || !Array.isArray(grantPage.items)) throw new Error();
      if (generation.current !== current) return;
      setConnections(connectionPage.items);
      setGrants(grantPage.items);
      setError('');
    } catch {
      if (generation.current !== current) return;
      setConnections([]); setGrants([]);
      setError('模型连接加载失败，请刷新重试');
    } finally {
      if (generation.current === current) setLoading(false);
    }
  }, [base]);

  useEffect(() => {
    void refresh();
    return () => { ++generation.current; };
  }, [refresh, chatGrantKey]);
  useEffect(() => () => { ++catalogGeneration.current; }, []);
  useEffect(() => {
    setAgentId(current => current && !grantableAgentIds.includes(Number(current)) ? '' : current);
  }, [chatGrantKey, grantableAgentIds]);

  const saveCredential = async () => {
    if (busy || !apiKey) return;
    setBusy(true); setError(''); setNotice('');
    const credential = apiKey;
    setApiKey('');
    try {
      await groupRequest(rotateId === null ? '/api/group-model-connections'
        : `/api/group-model-connections/${rotateId}/credential`, {
        method: rotateId === null ? 'POST' : 'PUT',
        body: JSON.stringify(rotateId === null ? { provider: 'openai', api_key: credential } : { api_key: credential }),
      });
      if (rotateId !== null && String(rotateId) === connectionId) {
        ++catalogGeneration.current; setCatalog([]); setCatalogLoading(false); setModelSlug('');
      }
      setRotateId(null);
      await refresh();
      setNotice('连接凭据已加密保存；还需为群 Agent 授权固定模型');
    } catch {
      setError('连接凭据保存失败，请检查配置后重新输入');
    } finally { setBusy(false); }
  };

  const saveGrant = async () => {
    if (busy || !agentId || !grantableAgentIds.includes(Number(agentId)) || !connectionId || !modelSlug.trim()) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await groupRequest(`${base}/agent-model-grants/${Number(agentId)}`, {
        method: 'PUT', body: JSON.stringify({ connection_id: Number(connectionId),
          model_slug: modelSlug.trim(), budget_tokens: Number(budget) }),
      });
      await refresh();
      setNotice('群模型授权已保存；实际执行状态仍以运行服务为准');
    } catch {
      setError('群模型授权失败；请检查 Agent 群调用授权、模型目录和预算');
    } finally { setBusy(false); }
  };

  const loadModels = async () => {
    if (!connectionId || catalogLoading) return;
    const current = ++catalogGeneration.current;
    setCatalogLoading(true); setError('');
    try {
      const result = await groupRequest<{ connection_id: number; models: string[] }>(
        `/api/group-model-connections/${Number(connectionId)}/models`);
      if (current !== catalogGeneration.current) return;
      if (result.connection_id !== Number(connectionId) || !Array.isArray(result.models)) throw new Error();
      setCatalog(result.models);
      setNotice(result.models.length ? '已读取该连接的账号模型目录' : '此连接的账号目录为空');
    } catch {
      if (current === catalogGeneration.current) {
        setCatalog([]); setError('模型目录获取失败，请检查连接或稍后重试');
      }
    } finally { if (current === catalogGeneration.current) setCatalogLoading(false); }
  };

  const revoke = async (path: string) => {
    if (busy || !window.confirm('确定撤销此授权？正在运行的群任务将失去该模型资格。')) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await groupRequest(path, { method: 'DELETE' });
      if (path === `/api/group-model-connections/${connectionId}`) {
        ++catalogGeneration.current; setConnectionId(''); setCatalog([]);
        setCatalogLoading(false); setModelSlug('');
      }
      await refresh();
      setNotice('已撤销');
    } catch {
      setError('撤销失败，请刷新后重试');
    } finally { setBusy(false); }
  };

  const ownedIds = new Set(ownedAgents.map(agent => agent.id));
  const grantableIds = new Set(grantableAgentIds);
  return <section className="group-model-panel" aria-label={uiText('模型连接与群 Agent 授权', 'Model connections and group agent access')} aria-busy={busy || loading}>
    <div className="group-section-heading"><div><h3>{uiText('模型连接与群 Agent 授权', 'Model connections and group agent access')}</h3>
      <p className="group-muted">连接由 Agent 拥有者保管；群调用授权、模型和预算分别确认。</p></div>
      <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void refresh()}>刷新连接</button></div>
    {loading && <p role="status">正在加载模型连接…</p>}
    {error && <p className="group-error" role="alert">{error}</p>}
    {notice && <p role="status" className="group-muted">{notice}</p>}
    <div className="group-model-grid">
      <div className="group-model-card"><h4>{uiText('1 · 保存自己的 API 连接', '1 · Save your API connection')}</h4>
        <p className="group-muted">目前支持 OpenAI API Key。凭据只提交一次，页面和接口均不回显。</p>
        <label>API Key<input className="input" type="password" autoComplete="new-password"
          value={apiKey} disabled={busy} onChange={event => setApiKey(event.target.value)} /></label>
        {rotateId !== null && <p className="group-muted">正在轮换连接 #{rotateId} 的凭据。
          <button className="btn btn-ghost btn-sm" onClick={() => setRotateId(null)}>取消轮换</button></p>}
        <button className="btn btn-primary btn-sm" disabled={busy || !apiKey}
          onClick={() => void saveCredential()}>{rotateId === null ? '加密保存连接' : '保存新凭据'}</button>
        <ul className="group-model-list">{connections.map(connection => <li key={connection.id}>
          <div><strong>OpenAI 连接 #{connection.id}</strong><span className="chip">
            {connection.status === 'catalog_verified' ? '模型目录已验证' : '待验证模型目录'}</span></div>
          <p className="group-muted">{uiText('版本', 'Version')} {connection.version} · {connection.has_credential ? '凭据已保存' : '无凭据'}
            {connection.executable ? ' · 可执行' : ' · 执行通道待验'}</p>
          <div className="group-member-actions"><button className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => { setRotateId(connection.id); setApiKey(''); }}>轮换凭据</button>
            <button className="btn btn-ghost btn-sm" disabled={busy}
              onClick={() => void revoke(`/api/group-model-connections/${connection.id}`)}>撤销连接</button></div>
        </li>)}</ul>
      </div>
      <div className="group-model-card"><h4>2 · 授权群内 Agent 的固定模型</h4>
        <p className="group-muted">仅能授权你拥有、已入群且已获群调用授权的 Agent；保存时服务端验证模型目录。</p>
        <label>我的群 Agent<select className="input" value={agentId} disabled={busy}
          onChange={event => setAgentId(event.target.value)}><option value="">请选择 Agent</option>
          {ownedAgents.filter(agent => grantableIds.has(agent.id)).map(agent =>
            <option key={agent.id} value={agent.id}>{agent.name}</option>)}</select></label>
        <label>我的连接<select className="input" value={connectionId} disabled={busy}
          onChange={event => { ++catalogGeneration.current; setCatalog([]); setCatalogLoading(false); setModelSlug('');
            setConnectionId(event.target.value); }}><option value="">请选择连接</option>
          {connections.map(connection => <option key={connection.id} value={connection.id}>OpenAI #{connection.id}</option>)}</select></label>
        <button className="btn btn-ghost btn-sm" disabled={busy || !connectionId || catalogLoading}
          onClick={() => void loadModels()}>{catalogLoading ? '读取目录中…' : '获取此连接的模型目录'}</button>
        <label>固定模型<input className="input" value={modelSlug} disabled={busy} maxLength={128}
          list={`group-model-options-${group.id}`}
          placeholder="例如你的账号可使用的模型名称" onChange={event => setModelSlug(event.target.value)} /></label>
        <datalist id={`group-model-options-${group.id}`}>{catalog.map(model => <option key={model} value={model} />)}</datalist>
        {catalog.length > 0 && <p className="group-muted">目录中有 {catalog.length} 个模型，可在“固定模型”输入框选择。</p>}
        <label>单次输出 Token 上限<input className="input" type="number" min="1" max="1000000"
          value={budget} disabled={busy} onChange={event => setBudget(event.target.value)} /></label>
        <button className="btn btn-primary btn-sm" disabled={busy || !agentId || !connectionId || !modelSlug.trim()}
          onClick={() => void saveGrant()}>验证模型并授权</button>
        <ul className="group-model-list">{grants.map(grant => <li key={grant.id}>
          <div><strong>{ownedAgents.find(agent => agent.id === grant.agent_id)?.name || `Agent #${grant.agent_id}`}</strong>
            <span className={`chip ${grant.target_available ? 'ok' : 'warn'}`}>
              {grant.target_available ? '授权有效' : '授权失效'}</span></div>
          <p className="group-muted">{grant.model_slug} · 连接 #{grant.connection_id} · {grant.budget_tokens} Token
            {grant.executable ? ' · 可执行' : ' · 执行通道待验'}</p>
          {(canManage || ownedIds.has(grant.agent_id)) && <button className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => void revoke(`${base}/agent-model-grants/${grant.agent_id}`)}>撤销模型授权</button>}
        </li>)}</ul>
      </div>
    </div>
  </section>;
}
