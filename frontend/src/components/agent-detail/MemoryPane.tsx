import { useTranslation } from '../../language';
/**
 * 记忆栏（v26-agent-ui · 从 AgentDetail 壳层原样搬家）
 *
 * 真端点 /api/agents/{id}/memory*（写是即时请求，不进「能力/设置」的保存条草稿）。
 * 原型把记忆呈现为概览只读卡 + 抽屉；本仓已有完整 CRUD，v26 裁定保留为顶层栏
 * （差异登记 RULINGS §五点六 R26-2，退役条件=并入概览卡的后继批次）。
 */
import { useCallback, useEffect, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { useAuth } from '../../stores/auth';
import { useAgents } from '../../stores/agents';
import KnowledgeSourceMounts from '../knowledge/KnowledgeSourceMounts';

var lbl: React.CSSProperties = { fontSize: 11, fontWeight: 500, color: 'var(--text-dim)', display: 'block', marginBottom: 4 };
var inp: React.CSSProperties = { width: '100%', padding: '8px', background: 'var(--bg-input)', color: 'var(--color-text)', border: '1px solid var(--border)', borderRadius: 4, fontSize: 12, boxSizing: 'border-box' };
var hintS: React.CSSProperties = { fontSize: 10, color: 'var(--text-dim)', margin: '4px 0 0', lineHeight: 1.5 };

const chIcon = function (ch: string) {
  return ch === 'web' ? '🌐' : ch === 'feishu' ? '🐦' : ch === 'dingtalk' ? '📌' : (ch === 'wechat' || ch === 'wechat_work') ? '💬' : ch === 'slack' ? '💎' : ch === 'telegram' ? '✈️' : '🔌';
};

export default function MemoryPane({ agentId }: { agentId: number }) {
  const uiText = useTranslation();
  var currentUserId = useAuth(function (state) { return state.currentUser?.id; });
  var storedAgentOwnerId = useAgents(function (state) {
    return state.agents.find(function (agent) { return agent.id === agentId; })?.owner_id;
  });
  var [resolvedAgentOwnerId, setResolvedAgentOwnerId] = useState<string | null>(null);
  var agentOwnerId = storedAgentOwnerId || resolvedAgentOwnerId;
  var isAgentOwner = !!currentUserId && agentOwnerId === currentUserId;
  var [memories, setMemories] = useState<any[]>([]);
  var [memoryChannels, setMemoryChannels] = useState<any>({});
  var [memorySpaces, setMemorySpaces] = useState<any[]>([]);
  var [mountableSpaces, setMountableSpaces] = useState<any[]>([]);
  var [selectedSpaceId, setSelectedSpaceId] = useState('');
  var [spaceBusy, setSpaceBusy] = useState(false);
  var [spaceError, setSpaceError] = useState('');
  var [rsiMemoryMounts, setRsiMemoryMounts] = useState<any[]>([]);
  var [mountableRsiMemories, setMountableRsiMemories] = useState<any[]>([]);
  var [selectedRsiMemoryId, setSelectedRsiMemoryId] = useState('');
  var [rsiMountBusy, setRsiMountBusy] = useState(false);
  var [rsiMountError, setRsiMountError] = useState('');
  var [showMemForm, setShowMemForm] = useState(false);
  var [memForm, setMemForm] = useState<any>({ channel: 'web', key: '', value: '', memory_type: 'fact', priority: 5 });

  // 记忆 CRUD（真端点 /api/agents/{id}/memory）
  var loadMemories = function () {
    fetch('/api/agents/' + agentId + '/memory?limit=100')
      .then(function (r) { return r.json(); }).then(function (d) { if (Array.isArray(d)) setMemories(d); });
  };
  var loadMemoryStats = function () {
    fetch('/api/agents/' + agentId + '/memory/channels')
      .then(function (r) { return r.json(); }).then(function (d) { setMemoryChannels(d.channels || {}); });
  };
  var loadMemorySpaces = function () {
    if (!isAgentOwner) return;
    Promise.all([
      fetch('/api/agents/' + agentId + '/memory-spaces').then(function (r) { return r.ok ? r.json() : []; }),
      fetch('/api/projects').then(function (r) { return r.ok ? r.json() : { projects: [] }; }),
    ]).then(function (results) {
      var mounted = Array.isArray(results[0]) ? results[0] : [];
      var projects = Array.isArray(results[1]?.projects) ? results[1].projects : [];
      var mountedIds = new Set(mounted.map(function (item: any) { return item.memory_space_id; }));
      var available = projects.map(function (project: any) { return project.memory_space; })
        .filter(function (space: any) { return space && !mountedIds.has(space.id); });
      setMemorySpaces(mounted);
      setMountableSpaces(available);
      setSelectedSpaceId(function (current) {
        return available.some(function (space: any) { return String(space.id) === current; })
          ? current : String(available[0]?.id || '');
      });
    }).catch(function () { setSpaceError('记忆空间读取失败'); });
  };
  useEffect(function () { loadMemories(); loadMemoryStats(); }, [agentId]);
  useEffect(function () {
    if (isAgentOwner) {
      loadMemorySpaces();
      return;
    }
    setMemorySpaces([]);
    setMountableSpaces([]);
    setSelectedSpaceId('');
    setSpaceError('');
  }, [agentId, isAgentOwner]);

  // Ownership is read from the shared Agent list first; deep-linked selections fall back to its existing detail endpoint.
  useEffect(function () {
    var cancelled = false;
    setResolvedAgentOwnerId(storedAgentOwnerId || null);
    if (storedAgentOwnerId) return function () { cancelled = true; };
    fetch('/api/agents/' + agentId)
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (agent) { if (!cancelled && agent?.owner_id) setResolvedAgentOwnerId(agent.owner_id); })
      .catch(function () { /* fail closed: without owner identity these controls stay hidden */ });
    return function () { cancelled = true; };
  }, [agentId, storedAgentOwnerId]);

  var loadRsiMemoryMounts = useCallback(function () {
    return fetch('/api/agents/' + agentId + '/mounted-memories')
      .then(function (r) {
        return r.json().then(function (data) {
          if (!r.ok) throw new Error(data?.detail || '已挂载记忆读取失败');
          return Array.isArray(data) ? data : [];
        });
      });
  }, [agentId]);
  var loadMountableRsiMemories = useCallback(function () {
    return fetch('/api/rsi/memories')
      .then(function (r) {
        return r.json().then(function (data) {
          if (!r.ok) throw new Error(data?.detail || '可挂载记忆读取失败');
          var sources = Array.isArray(data) ? data : Array.isArray(data?.memories) ? data.memories : [];
          return sources.filter(function (memory: any) {
            return memory.mountable === true || (
              memory.owner_id === currentUserId
              && memory.status === 'promoted'
              && memory.life_status === 'active'
            );
          });
        });
      });
  }, [currentUserId]);
  useEffect(function () {
    var cancelled = false;
    if (!isAgentOwner) {
      setRsiMemoryMounts([]);
      setMountableRsiMemories([]);
      setSelectedRsiMemoryId('');
      setRsiMountError('');
      return function () { cancelled = true; };
    }
    setRsiMountError('');
    Promise.all([loadRsiMemoryMounts(), loadMountableRsiMemories()])
      .then(function (results) {
        if (cancelled) return;
        var mounts = results[0];
        var sources = results[1];
        setRsiMemoryMounts(mounts);
        setMountableRsiMemories(sources);
        setSelectedRsiMemoryId(function (current) {
          return sources.some(function (memory: any) { return String(memory.id) === current; })
            ? current : String(sources[0]?.id || '');
        });
      }).catch(function (error) {
        if (!cancelled) setRsiMountError(error?.message || 'RSI 记忆挂载读取失败');
      });
    return function () { cancelled = true; };
  }, [agentId, isAgentOwner, currentUserId, loadRsiMemoryMounts, loadMountableRsiMemories]);

  var mountMemorySpace = function () {
    if (!isAgentOwner || !selectedSpaceId) return;
    setSpaceBusy(true); setSpaceError('');
    fetch('/api/agents/' + agentId + '/memory-spaces', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ memory_space_id: Number(selectedSpaceId) }),
    }).then(function (r) { return r.json().then(function (data) { return { ok: r.ok, data: data }; }); })
      .then(function (result) {
        if (!result.ok) throw new Error(result.data?.detail || '挂载记忆空间失败');
        loadMemorySpaces();
      }).catch(function (error) { setSpaceError(error.message || '挂载记忆空间失败'); })
      .finally(function () { setSpaceBusy(false); });
  };
  var unmountMemorySpace = function (spaceId: number) {
    if (!isAgentOwner) return;
    setSpaceBusy(true); setSpaceError('');
    fetch('/api/agents/' + agentId + '/memory-spaces/' + spaceId, { method: 'DELETE' })
      .then(function (r) { if (!r.ok) throw new Error('移除记忆空间失败'); loadMemorySpaces(); })
      .catch(function (error) { setSpaceError(error.message || '移除记忆空间失败'); })
      .finally(function () { setSpaceBusy(false); });
  };

  var mountRsiMemory = function () {
    if (!isAgentOwner || !selectedRsiMemoryId) return;
    setRsiMountBusy(true); setRsiMountError('');
    fetch('/api/agents/' + agentId + '/mounted-memories', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ memory_id: Number(selectedRsiMemoryId) }),
    }).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok) throw new Error(data?.detail || '挂载 RSI 记忆失败');
        return data;
      });
    }).then(function (mount) {
      setRsiMemoryMounts(function (current) {
        return current.some(function (item) { return item.memory_id === mount.memory_id; })
          ? current.map(function (item) { return item.memory_id === mount.memory_id ? mount : item; })
          : current.concat([mount]);
      });
    }).catch(function (error) { setRsiMountError(error.message || '挂载 RSI 记忆失败'); })
      .finally(function () { setRsiMountBusy(false); });
  };
  var unmountRsiMemory = function (memoryId: number) {
    if (!isAgentOwner) return;
    setRsiMountBusy(true); setRsiMountError('');
    fetch('/api/agents/' + agentId + '/mounted-memories/' + memoryId, { method: 'DELETE' })
      .then(function (r) {
        if (!r.ok) throw new Error('移除 RSI 记忆失败');
        setRsiMemoryMounts(function (current) { return current.filter(function (item) { return item.memory_id !== memoryId; }); });
      }).catch(function (error) { setRsiMountError(error.message || '移除 RSI 记忆失败'); })
      .finally(function () { setRsiMountBusy(false); });
  };

  var saveMemory = function () {
    fetch('/api/agents/' + agentId + '/memory', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({}, memForm, { value: (function () { try { return JSON.parse(memForm.value); } catch { return memForm.value; } })() })),
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d.ok) { setShowMemForm(false); setMemForm({ channel: 'web', key: '', value: '', memory_type: 'fact', priority: 5 }); loadMemories(); loadMemoryStats(); }
    });
  };
  var deleteMemory = function (mid: number) {
    fetch('/api/agents/' + agentId + '/memory/' + mid, { method: 'DELETE' })
      .then(function () { loadMemories(); loadMemoryStats(); });
  };

  return (
    <div style={{ maxWidth: 900 }}>
      <section aria-label="Agent RSI 记忆挂载" style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 12, marginBottom: 16, background: 'var(--bg-card)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
          <div><strong style={{ fontSize: 13 }}>RSI 记忆引用</strong><div style={hintS}>单独挂载已晋升的记忆；来源权限会在每次 Agent 运行时重新检查</div></div>
          {isAgentOwner && <div style={{ display: 'flex', gap: 6, minWidth: 260 }}>
            <select aria-label="选择 RSI 记忆" value={selectedRsiMemoryId} onChange={function (e) { setSelectedRsiMemoryId(e.target.value); }} style={inp}>
              {mountableRsiMemories.length === 0 && <option value="">没有可挂载的记忆</option>}
              {mountableRsiMemories.map(function (memory: any) {
                var mounted = rsiMemoryMounts.some(function (item) { return item.memory_id === memory.id; });
                return <option key={memory.id} value={memory.id} disabled={mounted}>
                  {memory.cue || memory.content || ('RSI 记忆 #' + memory.id)}{memory.mountable === true && memory.visibility === 'public' ? ' · 公开' : ''}{mounted ? ' · 已挂载' : ''}
                </option>;
              })}
            </select>
            <button className="btn btn-primary btn-sm" disabled={!selectedRsiMemoryId || rsiMountBusy || rsiMemoryMounts.some(function (item) { return String(item.memory_id) === selectedRsiMemoryId; })} onClick={mountRsiMemory}>挂载 RSI 记忆</button>
          </div>}
        </div>
        {!isAgentOwner && <div style={hintS}>仅 Agent 拥有者可以查看和管理 RSI 记忆挂载</div>}
        {rsiMountError && <div role="alert" style={{ color: 'var(--color-danger, #e56b6f)', fontSize: 11, marginBottom: 8 }}>{rsiMountError}</div>}
        {isAgentOwner && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8 }}>
          {rsiMemoryMounts.map(function (mount: any) {
            var source = mount.available ? mount.memory : null;
            var title = source?.cue || source?.content || ('RSI 记忆 #' + mount.memory_id);
            return <article key={mount.memory_id} aria-label={mount.available ? ('已挂载的 RSI 记忆 ' + mount.memory_id) : '不可用的 RSI 记忆'} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 10, display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
              <div style={{ minWidth: 0 }}><strong style={{ fontSize: 12 }}>{mount.available ? title : ('记忆 #' + mount.memory_id)}</strong><div style={hintS}>{mount.available ? '实时引用 · 运行时重新校验权限' : '来源已不可用'}</div></div>
              <button className="btn btn-ghost btn-sm" disabled={rsiMountBusy} aria-label={'移除 RSI 记忆 ' + mount.memory_id} onClick={function () { unmountRsiMemory(mount.memory_id); }}>{uiText('移除', 'Remove')}</button>
            </article>;
          })}
          {rsiMemoryMounts.length === 0 && <div style={{ color: 'var(--text-dim)', fontSize: 11, padding: 8 }}>尚未挂载 RSI 记忆</div>}
        </div>}
      </section>
      {isAgentOwner && <KnowledgeSourceMounts target="agent" targetId={agentId} canManage={isAgentOwner} />}
      <section aria-label="项目记忆空间" style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 12, marginBottom: 16, background: 'var(--bg-card)' }}>
        <div style={{ marginBottom: 10 }}>
          <strong style={{ fontSize: 13 }}>项目记忆空间</strong>
          <div style={hintS}>Agent 只读取明确挂载且当前仍有权限的项目空间</div>
        </div>
        {isAgentOwner ? <>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, minWidth: 260, marginBottom: 10 }}>
            <select aria-label="选择记忆空间" value={selectedSpaceId} onChange={function (e) { setSelectedSpaceId(e.target.value); }} style={inp}>
              {mountableSpaces.length === 0 && <option value="">没有可挂载的空间</option>}
              {mountableSpaces.map(function (space: any) { return <option key={space.id} value={space.id}>{space.name} · {space.visibility === 'public' ? uiText('公开', 'Public') : uiText('私有', 'Private')}</option>; })}
            </select>
            <button className="btn btn-primary btn-sm" disabled={!selectedSpaceId || spaceBusy} onClick={mountMemorySpace}>挂载</button>
          </div>
          {spaceError && <div role="alert" style={{ color: 'var(--color-danger, #e56b6f)', fontSize: 11, marginBottom: 8 }}>{spaceError}</div>}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8 }}>
            {memorySpaces.map(function (mount: any) {
              var space = mount.memory_space;
              return <article key={mount.memory_space_id} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 10, display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                <div style={{ minWidth: 0 }}><strong style={{ fontSize: 12 }}>{space?.name || '记忆空间'}</strong><div style={hintS}>{mount.available ? (space.visibility === 'public' ? '公开引用 · 实时读取' : '本人空间 · 实时读取') : '拥有者已收回公开权限，当前不可读取'}</div></div>
                <button className="btn btn-ghost btn-sm" disabled={spaceBusy} onClick={function () { unmountMemorySpace(mount.memory_space_id); }}>{uiText('移除', 'Remove')}</button>
              </article>;
            })}
            {memorySpaces.length === 0 && <div style={{ color: 'var(--text-dim)', fontSize: 11, padding: 8 }}>尚未挂载项目空间</div>}
          </div>
        </> : <div style={hintS}>仅 Agent 拥有者可查看和管理项目记忆空间挂载</div>}
      </section>
      {/* 跨渠道统计卡片 */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8, marginBottom: 16 }}>
        {Object.keys(memoryChannels).map(function (ch: string) {
          var s = memoryChannels[ch];
          return (
            <div key={ch} style={{ background: 'var(--bg-card)', borderRadius: 8, padding: 12, border: '1px solid var(--border)', textAlign: 'center' }}>
              <div style={{ fontSize: 18 }}>{chIcon(ch)}</div>
              <div style={{ fontSize: 20, fontWeight: 700, fontFamily: 'var(--font-mono)', color: 'var(--blue)' }}>{s.total}</div>
              <div style={{ fontSize: 10, color: 'var(--text-dim)' }}>{ch}</div>
              <div style={{ fontSize: 9, color: 'var(--text-dim)' }}>{Object.keys(s.types || {}).join(', ')}</div>
            </div>
          );
        })}
        {Object.keys(memoryChannels).length === 0 && <div style={{ gridColumn: '1/-1', textAlign: 'center', color: 'var(--text-dim)', padding: 20 }}>暂无记忆数据</div>}
      </div>

      {/* 记忆列表 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <span className="section-title" style={{ fontSize: 13 }}>📝 记忆条目（{memories.length}）</span>
        {!showMemForm && <button onClick={function () { setShowMemForm(true); }} className="btn btn-primary btn-sm"><Plus size={13} /> 添加记忆</button>}
      </div>

      {/* 添加记忆表单 */}
      {showMemForm && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: 12, background: 'var(--bg-input)', borderRadius: 6, border: '1px solid var(--border)', marginBottom: 12 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
            <div>
              <label style={lbl}>渠道</label>
              <select aria-label="记忆渠道" value={memForm.channel} onChange={function (e) { setMemForm(Object.assign({}, memForm, { channel: e.target.value })); }} style={inp}>
                <option value="web">🌐 Web</option><option value="feishu">🐦 飞书</option><option value="dingtalk">📌 钉钉</option><option value="wechat">💬 微信</option><option value="wechat_work">💬 企微</option><option value="slack">💎 Slack</option><option value="telegram">✈️ Telegram</option><option value="api">🔌 API</option>
              </select>
            </div>
            <div>
              <label style={lbl}>{uiText('类型', 'Type')}</label>
              <select aria-label={uiText('记忆类型', 'Memory type')} value={memForm.memory_type} onChange={function (e) { setMemForm(Object.assign({}, memForm, { memory_type: e.target.value })); }} style={inp}>
                <option value="fact">📋 事实</option><option value="preference">⭐ 偏好</option><option value="conversation">💬 对话</option><option value="context">📎 上下文</option>
              </select>
            </div>
          </div>
          <div><label style={lbl}>Key</label><input aria-label="记忆 Key" value={memForm.key} onChange={function (e) { setMemForm(Object.assign({}, memForm, { key: e.target.value })); }} style={inp} placeholder="user_preference / project_context" /></div>
          <div><label style={lbl}>Value (JSON)</label><textarea aria-label="记忆 Value" value={memForm.value} onChange={function (e) { setMemForm(Object.assign({}, memForm, { value: e.target.value })); }} rows={3} style={{ ...inp, resize: 'vertical', fontFamily: 'var(--font-mono)', fontSize: 11 }} placeholder='{"language":"zh","tone":"formal"}' /></div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
            <div><label style={lbl}>优先级 (1-10)</label><input type="number" aria-label="记忆优先级" value={memForm.priority} onChange={function (e) { setMemForm(Object.assign({}, memForm, { priority: parseInt(e.target.value) || 5 })); }} style={inp} min={1} max={10} /></div>
            <div><label style={lbl}>TTL (秒, 空=永久)</label><input type="number" aria-label="记忆 TTL" value={memForm.ttl_seconds || ''} onChange={function (e) { setMemForm(Object.assign({}, memForm, { ttl_seconds: e.target.value ? parseInt(e.target.value) : null })); }} style={inp} placeholder="86400 = 1天" /></div>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button onClick={saveMemory} className="btn btn-primary btn-sm">{uiText('保存', 'Save')}</button>
            <button onClick={function () { setShowMemForm(false); }} className="btn btn-ghost btn-sm">{uiText('取消', 'Cancel')}</button>
          </div>
        </div>
      )}

      {/* 记忆条目列表 */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {memories.map(function (m: any) {
          var typeColor = m.memory_type === 'preference' ? '#a78bfa' : m.memory_type === 'fact' ? '#5cb878' : m.memory_type === 'conversation' ? '#548cf0' : '#e8a450';
          return (
            <div key={m.id} style={{ background: 'var(--bg-card)', borderRadius: 6, padding: '10px 12px', border: '1px solid var(--border)', display: 'flex', alignItems: 'flex-start', gap: 10 }}>
              <span style={{ fontSize: 16 }}>{chIcon(m.channel)}</span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 12, fontWeight: 600 }}>{m.key}</span>
                  <span style={{ fontSize: 9, padding: '1px 6px', borderRadius: 3, background: typeColor + '20', color: typeColor }}>{m.memory_type}</span>
                  {m.priority >= 8 && <span className="badge badge-red">高优先级</span>}
                  {m.expires_at && <span style={{ fontSize: 9, color: 'var(--text-dim)' }}>⏰ {new Date(m.expires_at).toLocaleString()}</span>}
                </div>
                <pre style={{ margin: 0, fontSize: 10, fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 80, overflow: 'auto' }}>{JSON.stringify(m.value, null, 2)}</pre>
                <div style={{ fontSize: 9, color: 'var(--text-dim)', marginTop: 4 }}>
                  {m.channel} · {m.session_id || '无会话'} · {m.updated_at ? new Date(m.updated_at).toLocaleString() : ''}
                </div>
              </div>
              <button onClick={function () { deleteMemory(m.id); }} aria-label={'删除记忆 ' + m.key} style={{ padding: 2, background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-dim)' }}><X size={14} /></button>
            </div>
          );
        })}
        {memories.length === 0 && !showMemForm && (
          <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-dim)' }}>
            <p style={{ fontSize: 28, margin: '0 0 8px' }}>🧠</p>
            <p style={{ fontSize: 13, margin: 0 }}>暂无记忆数据</p>
            <p style={{ fontSize: 11, margin: '4px 0' }}>Agent 运行时会自动记录跨渠道记忆</p>
          </div>
        )}
      </div>
      <p style={hintS}>记忆条目按渠道/类型归档；写入是即时请求，不进「能力/设置」栏底部的「保存全部」。</p>
    </div>
  );
}
