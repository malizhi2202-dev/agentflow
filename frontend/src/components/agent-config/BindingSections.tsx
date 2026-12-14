import { useTranslation } from '../../language';
/**
 * 9 · 对外集成（含 9A IM 通道） / 10 · 技能 / 11 · 知识源 / 12 · 编排引用
 *
 * 这四区都是「关系」而不是「字段」，写路径各不相同，所以每一区都必须把**自己的写路径**说清楚：
 * - 9A IM 通道：既有 `ChannelConfig` 组件（真端点 `/api/agents/{id}/channels`），本页只挂载，不重写；
 * - 10 技能：真端点 `/api/agents/{id}/tools`（绑定/解绑即时落库），**不进**页底「保存全部」；
 * - 11 知识源：真端点 `/api/agents/{id}/knowledge-sources`（CRUD + 测试 + 上传）；
 * - 12 编排引用：只读（引用关系由编排持有，原型同此口径）。
 */
import { useEffect, useState } from 'react';
import { Plus, X, Wifi, WifiOff, Loader2, Upload, Database } from 'lucide-react';
import { Section } from './Section';
import { F } from './fields';
import ChannelConfigComponent from '../ChannelConfig';

/* ───────────────────────── 9 · 消息通道 ───────────────────────── */

export function IntegrationsSection({ agentId, isNew }: { agentId?: number; isNew: boolean }) {
  return (
    <Section
      id="sec9" no={9} title="消息通道"
      note="配置这个 Agent 负责的入站 IM 机器人。外部服务连接与凭据在平台“对外集成”中管理。"
      extra={<span className="chip info">IM · 入站</span>}
    >
      <div>
        <p className="section-title" style={{ fontSize: 11.5 }}>IM 通道 · 入站</p>
        <p className="page-note" style={{ marginBottom: 8 }}>
          通道 × Agent = 唯一 bot：一个 bot 只服务一个 Agent，杜绝路由歧义；密钥写-only，界面永不回显。
          连接 / 断开 / 改密都是即时请求，**不受本页「保存全部」与「放弃」影响**。
        </p>
        {isNew || !agentId ? (
          <p className="page-note">Agent 保存后才能配置 IM 通道。</p>
        ) : (
          <ChannelConfigComponent agentId={agentId} />
        )}
      </div>
    </Section>
  );
}

/* ───────────────────────────── 10 · 技能 ───────────────────────────── */

/**
 * 技能绑定（v23 · `agent_skill` 迁移落点）。
 * 口径：**绑定 ≠ 授权** —— 绑定只表示「这个 Agent 可以用这个技能」，调用权仍按执行与安全闸门判定。
 * 数据全部来自真端点，没有一条是页面造的示例。
 */
export function SkillsSection({ agentId, isNew }: { agentId?: number; isNew: boolean }) {
  const uiText = useTranslation();
  const [bound, setBound] = useState<any[]>([]);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [pick, setPick] = useState<string>('');
  const [error, setError] = useState<string | null>(null);

  function loadBound(id: number) {
    fetch('/api/agents/' + id + '/tools')
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) { setBound(d.tools || []); setError(null); })
      .catch(function (e) { setError('技能绑定读取失败：' + ((e && e.message) || String(e))); });
  }

  useEffect(function () {
    // 目录一次拉全；绑定关系按 Agent 拉（拉不到不影响其它分区，本区就地显错）
    fetch('/api/tools/catalog?type=skill')
      .then(function (r) { return r.json(); })
      .then(function (d) { setCatalog(d.tools || []); })
      .catch(function () { setCatalog([]); });
    if (agentId) loadBound(agentId);
  }, [agentId]);

  function bind(toolId: number) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/tools', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tool_id: toolId }),
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      setPick('');
      loadBound(agentId);
    }).catch(function (e) { setError('绑定失败：' + ((e && e.message) || String(e))); });
  }

  function unbind(toolId: number) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/tools/' + toolId, { method: 'DELETE' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); loadBound(agentId); })
      .catch(function (e) { setError('解绑失败：' + ((e && e.message) || String(e))); });
  }

  function setEnabled(toolId: number, enabled: boolean) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/tools/' + toolId + '/enabled', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      loadBound(agentId);
    }).catch(function (e) { setError('技能状态更新失败：' + ((e && e.message) || String(e))); });
  }

  const boundIds = bound.map(function (t: any) { return t.id; });
  const options = catalog.filter(function (s: any) { return boundIds.indexOf(s.id) < 0; });

  return (
    <Section
      id="sec10" no={10} title="技能"
      note="绑定只是「这个 Agent 可以用这个技能」，调用权仍按执行与安全闸门判定。"
      extra={<span className="chip">{'能力 · 技能（' + bound.length + '）'}</span>}
    >
      <div role="region" aria-label="能力技能">
        {error ? <p role="alert" style={F.err}>{error}</p> : null}
        {isNew ? <p style={F.hint}>先保存 Agent，之后才能绑定技能。</p> : null}
        {!isNew ? (
          <div className="toolbar" style={{ margin: '8px 0' }}>
            {bound.map(function (t: any) {
              return (
                <span key={t.id} className="chip" style={{ background: 'var(--purple-bg)', color: 'var(--purple)', borderColor: 'var(--purple)' }}>
                  {t.name}
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, marginLeft: 6 }}>
                    <input type="checkbox" aria-label={'启用 ' + t.name}
                      checked={t.enabled !== false}
                      disabled={t.available === false}
                      onChange={function (event) { setEnabled(t.id, event.target.checked); }} />
                    {uiText('启用', 'Enable')}
                  </label>
                  <button type="button" onClick={function () { unbind(t.id); }} title={'解绑 ' + t.name}
                    aria-label={'解绑 ' + t.name}
                    style={{ background: 'none', border: 'none', color: 'var(--purple)', cursor: 'pointer', padding: 0, display: 'flex', alignItems: 'center' }}>
                    <X size={11} />
                  </button>
                </span>
              );
            })}
            {bound.length === 0 ? <span style={F.hint}>尚未绑定任何技能</span> : null}
          </div>
        ) : null}
        {!isNew && agentId ? (
          options.length === 0 ? (
            <p style={F.hint}>暂无可绑定的技能（工具库里还没有未绑定的技能）。</p>
          ) : (
            <div style={F.lineRow1}>
              <select aria-label="选择要绑定的技能" value={pick}
                onChange={function (e) { setPick(e.target.value); }} style={F.full}>
                <option value="">（选择技能）</option>
                {options.map(function (s: any) { return <option key={s.id} value={s.id}>{s.name}</option>; })}
              </select>
              <button type="button" className="btn btn-primary btn-sm" disabled={!pick}
                onClick={function () { if (pick) bind(parseInt(pick, 10)); }}>
                <Plus size={12} /> {uiText('绑定', 'Link')}
              </button>
            </div>
          )
        ) : null}
      </div>
      <p style={F.hint}>
        技能绑定即点即生效，不属于「保存全部」；没有单独的「保存技能」步骤。
      </p>
    </Section>
  );
}

/* ───────────────────────────── 11 · 知识源 ───────────────────────────── */

/**
 * 知识源挂载（RAG / DB / API / 本地文件）。与技能同属「关系」，全部走 `/api/agents/{id}/knowledge-sources`。
 * 断开只把源移出**本 Agent 的检索范围**，源本身不删（可能被其它 Agent 挂载）。
 */
export function KnowledgeSection({ agentId, isNew }: { agentId?: number; isNew: boolean }) {
  const uiText = useTranslation();
  const [sources, setSources] = useState<any[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<any>({ source_type: 'http_api', url: '', name: '', description: '', config_json: {} });
  const [uploading, setUploading] = useState(false);
  const [refreshingId, setRefreshingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(function () {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/knowledge-sources')
      .then(function (r) { return r.json(); })
      .then(function (d) { if (Array.isArray(d)) setSources(d); })
      .catch(function (e) { setError('知识源读取失败：' + ((e && e.message) || String(e))); });
  }, [agentId]);

  function saveSource() {
    if (!agentId) return; // 需要先保存 Agent
    const url = '/api/agents/' + agentId + '/knowledge-sources';
    const method = form.id ? 'PUT' : 'POST';
    const apiUrl = form.id ? url + '/' + form.id : url;
    fetch(apiUrl, { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.ok || d.source) {
          var ks = d.source || form;
          if (form.id) {
            setSources(sources.map(function (s: any) { return s.id === ks.id ? ks : s; }));
          } else {
            setSources([ks].concat(sources));
          }
          setShowForm(false);
          setForm({ source_type: 'http_api', url: '', name: '', description: '', config_json: {} });
        } else {
          setError(d.detail || '知识源保存失败');
        }
      })
      .catch(function (e) { setError('知识源保存失败：' + ((e && e.message) || String(e))); });
  }

  function deleteSource(sourceId: number) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/knowledge-sources/' + sourceId, { method: 'DELETE' })
      .then(function () { setSources(sources.filter(function (s: any) { return s.id !== sourceId; })); });
  }

  function testSource(sourceId: number) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/knowledge-sources/' + sourceId + '/test', { method: 'POST' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        setSources(sources.map(function (s: any) {
          if (s.id === sourceId) return Object.assign({}, s, { last_test_ok: d.ok, last_test_at: new Date().toISOString() });
          return s;
        }));
      });
  }

  function upload(file: File, replaceSourceId?: number) {
    if (!agentId) return;
    setUploading(true);
    const fd = new FormData();
    fd.append('file', file);
    fd.append('name', file.name);
    if (replaceSourceId !== undefined) fd.append('replace_source_id', String(replaceSourceId));
    fetch('/api/agents/' + agentId + '/knowledge-sources/upload', { method: 'POST', body: fd })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.ok && d.source) {
          setSources(function (current) {
            return replaceSourceId === undefined
              ? [d.source].concat(current)
              : current.map(function (source: any) { return source.id === replaceSourceId ? Object.assign({}, source, d.source) : source; });
          });
        } else {
          setError(d.detail || '文件上传失败');
        }
      })
      .catch(function (e) { setError('文件上传失败：' + ((e && e.message) || String(e))); })
      .finally(function () { setUploading(false); });
  }

  function refreshSource(sourceId: number) {
    if (!agentId) return;
    setRefreshingId(sourceId);
    fetch('/api/agents/' + agentId + '/knowledge-sources/' + sourceId + '/refresh', { method: 'POST' })
      .then(async function (r) {
        const d = await r.json();
        if (!r.ok || !d.source) throw new Error(d.detail || '刷新索引失败');
        setSources(function (current) {
          return current.map(function (source: any) { return source.id === sourceId ? Object.assign({}, source, d.source) : source; });
        });
      })
      .catch(function (e) { setError((e && e.message) || '刷新索引失败'); })
      .finally(function () { setRefreshingId(null); });
  }

  return (
    <Section
      id="sec11" no={11} title="知识源"
      note="断开只把它移出**本 Agent** 的检索范围，源本身不删（可能被其它 Agent 挂载）；凭据属知识库连接，不随 Agent 复制。"
      extra={<span className="chip mono">{sources.length + ' 源'}</span>}
    >
      {error ? <p role="alert" style={F.err}>{error}</p> : null}
      {isNew ? <p style={F.hint}>Agent 保存后才能挂载知识源。</p> : null}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {sources.map(function (ks: any) {
          const isProcessing = ks.status && ['uploading', 'processing', 'indexing'].indexOf(ks.status) >= 0;
          return (
            <div key={ks.id} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px', background: 'var(--bg-input)', borderRadius: 6, border: '1px solid var(--border)' }}>
              <span className="chip mono">{ks.source_type}</span>
              <span style={{ flex: 1, fontSize: 12, fontWeight: 500 }}>{ks.name || ks.url}</span>
              <span style={{ fontSize: 10, color: 'var(--text-muted)' }}>{ks.url}</span>
              {isProcessing ? (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 10, color: 'var(--orange)' }}>
                  <Loader2 size={10} style={{ animation: 'spin 1s linear infinite' }} />{ks.status}
                </span>
              ) : null}
              {ks.status === 'indexed' ? <span className="chip ok">{uiText('已索引', 'Indexed')}</span> : null}
              {ks.status === 'stale' ? <span className="chip warn">索引已过期</span> : null}
              {ks.status === 'failed' ? <span className="chip bad">{uiText('失败', 'Failed')}</span> : null}
              {ks.last_test_ok === true ? <span title="连接正常"><Wifi size={12} color="var(--green)" /></span> : null}
              {ks.last_test_ok === false ? <span title={uiText('连接失败', 'Connection failed')}><WifiOff size={12} color="var(--red)" /></span> : null}
              <button type="button" className="btn btn-ghost btn-sm" onClick={function () { testSource(ks.id); }}>{uiText('测试', 'Test')}</button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={'编辑知识源 ' + (ks.name || ks.id)}
                onClick={function () { setForm(ks); setShowForm(true); }}>✏️</button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={'断开知识源 ' + (ks.name || ks.id)}
                title="断开（只移出本 Agent 检索范围）" onClick={function () { deleteSource(ks.id); }}
                style={{ color: 'var(--red)' }}><X size={12} /></button>
            </div>
            {ks.status === 'stale' ? (
              <div className="page-note" style={{ margin: '-2px 0 2px 10px', color: 'var(--orange)' }}>
                旧索引已停用 · {ks.refreshable ? '可从保留文件刷新索引' : '请上传替换文件'}
                {ks.refreshable ? (
                  <button type="button" className="btn btn-ghost btn-sm" disabled={refreshingId === ks.id}
                    onClick={function () { refreshSource(ks.id); }} aria-label={'刷新索引 ' + (ks.name || ks.id)}>
                    {refreshingId === ks.id ? uiText('刷新中…', 'Refreshing…') : '刷新索引'}
                  </button>
                ) : (
                  <label className="btn btn-ghost btn-sm" style={{ cursor: uploading ? 'wait' : 'pointer' }}>
                    上传替换文件
                    <input type="file" accept=".pdf,.docx,.txt,.md,.py,.js,.json"
                      aria-label={'上传替换文件 ' + (ks.name || ks.id)} disabled={uploading}
                      onChange={function (e) {
                        const file = e.target.files && e.target.files[0];
                        if (file) upload(file, ks.id);
                        e.currentTarget.value = '';
                      }} style={{ display: 'none' }} />
                  </label>
                )}
              </div>
            ) : null}
            </div>
          );
        })}
        {!showForm && !isNew ? (
          <div className="toolbar">
            <button type="button" className="btn btn-ghost btn-sm" onClick={function () { setShowForm(true); }}>
              <Plus size={12} /> 添加资料源
            </button>
            <label className="btn btn-ghost btn-sm" style={{ cursor: uploading ? 'wait' : 'pointer', opacity: uploading ? 0.5 : 1 }}>
              {uploading ? <Loader2 size={12} style={{ animation: 'spin 1s linear infinite' }} /> : <Upload size={12} />}
              {uploading ? '上传中...' : uiText('上传文件', 'Upload file')}
              <input type="file" accept=".pdf,.docx,.txt,.md,.py,.js,.json"
                onChange={function (e) { const f = e.target.files && e.target.files[0]; if (f) upload(f); }}
                style={{ display: 'none' }} />
            </label>
          </div>
        ) : null}
      </div>

      {showForm ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: 12, marginTop: 8, background: 'var(--bg-input)', borderRadius: 6, border: '1px solid var(--border)' }}>
          <div style={F.grid2}>
            <div>
              <label style={F.label} htmlFor="ks-type">{uiText('类型', 'Type')}</label>
              <select id="ks-type" value={form.source_type}
                onChange={function (e) { setForm(Object.assign({}, form, { source_type: e.target.value })); }} style={F.full}>
                <option value="rag_api">RAG API</option>
                <option value="mysql">MySQL</option>
                <option value="postgres">PostgreSQL</option>
                <option value="redis">Redis</option>
                <option value="http_api">HTTP API</option>
                <option value="url_crawl">URL 爬取</option>
                <option value="local_file">📂 本地文件</option>
              </select>
            </div>
            <div>
              <label style={F.label} htmlFor="ks-name">{uiText('名称', 'Name')}</label>
              <input id="ks-name" value={form.name} placeholder="知识库/内部文档/用户数据"
                onChange={function (e) { setForm(Object.assign({}, form, { name: e.target.value })); }} style={F.full} />
            </div>
          </div>
          <div>
            <label style={F.label} htmlFor="ks-url">连接地址 (URL)</label>
            <input id="ks-url" value={form.url}
              placeholder={form.source_type === 'mysql' ? 'mysql://user:pass@host:3306/db'
                : form.source_type === 'postgres' ? 'postgresql://user:pass@host:5432/db'
                  : form.source_type === 'redis' ? 'redis://host:6379/0' : 'https://my-rag-api.example.com/query'}
              onChange={function (e) { setForm(Object.assign({}, form, { url: e.target.value })); }} style={F.full} />
          </div>
          <div>
            <label style={F.label} htmlFor="ks-desc">{uiText('描述', 'Description')}</label>
            <input id="ks-desc" value={form.description} placeholder="这个资料源包含什么内容"
              onChange={function (e) { setForm(Object.assign({}, form, { description: e.target.value })); }} style={F.full} />
          </div>
          {(form.source_type === 'mysql' || form.source_type === 'postgres' || form.source_type === 'redis') ? (
            <div style={F.grid2}>
              <div>
                <label style={F.label} htmlFor="ks-user">用户名（可选）</label>
                <input id="ks-user" value={(form.config_json || {}).user || ''}
                  onChange={function (e) { setForm(Object.assign({}, form, { config_json: Object.assign({}, form.config_json || {}, { user: e.target.value }) })); }} style={F.full} />
              </div>
              <div>
                <label style={F.label} htmlFor="ks-pass">密码/Token（可选 · 只写）</label>
                <input id="ks-pass" type="password" value={(form.config_json || {}).password || ''}
                  onChange={function (e) { setForm(Object.assign({}, form, { config_json: Object.assign({}, form.config_json || {}, { password: e.target.value }) })); }} style={F.full} />
              </div>
            </div>
          ) : null}
          {(form.source_type === 'rag_api' || form.source_type === 'http_api') ? (
            <div>
              <label style={F.label} htmlFor="ks-apikey">API Key（可选 · 只写）</label>
              <input id="ks-apikey" type="password" value={(form.config_json || {}).api_key || ''}
                onChange={function (e) { setForm(Object.assign({}, form, { config_json: Object.assign({}, form.config_json || {}, { api_key: e.target.value }) })); }} style={F.full} />
            </div>
          ) : null}
          <div className="toolbar">
            <button type="button" className="btn btn-primary btn-sm" onClick={saveSource}>{uiText('保存', 'Save')}</button>
            <button type="button" className="btn btn-ghost btn-sm"
              onClick={function () { setShowForm(false); setForm({ source_type: 'http_api', url: '', name: '', description: '', config_json: {} }); }}>{uiText('取消', 'Cancel')}</button>
          </div>
        </div>
      ) : null}

      <p style={F.hint}><Database size={11} style={{ verticalAlign: -1 }} /> 知识源是关系表，不进配置草稿；每次增删测试都是即时请求。</p>
    </Section>
  );
}

/* ───────────────────────────── 12 · 场景调用 ───────────────────────────── */
export function SceneBindingSection({ data, patch, isNew }: { data: any; patch: (p: any) => void; isNew: boolean }) {
  const uiText = useTranslation();
  const [scenes, setScenes] = useState<any[]>([]);
  const [error, setError] = useState('');
  useEffect(function () {
    let live = true;
    fetch('/api/orchestration').then(function (r) {
      if (!r.ok) throw new Error('场景列表加载失败');
      return r.json();
    }).then(function (rows) {
      if (live) setScenes(Array.isArray(rows) ? rows : []);
    }).catch(function (e) { if (live) setError(e.message || '场景列表加载失败'); });
    return function () { live = false; };
  }, []);
  return (
    <Section id="sec12" no={12} title="场景调用"
      note="可选绑定场景。调用完成后，结果会返回当前对话。">
      {isNew ? <p className="page-note">先保存 Agent，再回来绑定场景。</p> : (
        <label className="field">
          <span className="field-label">绑定场景</span>
          <select className="input" value={data.scene_id || ''}
            onChange={function (e) { patch({ scene_id: e.target.value ? Number(e.target.value) : null }); }}>
            <option value="">不绑定</option>
            {scenes.map(function (scene: any) { return <option key={scene.id} value={scene.id}>{scene.name} · {scene.agent_count || 0} {uiText('个 Agent', 'agents')}</option>; })}
          </select>
        </label>
      )}
      {error ? <p role="alert" className="page-note">{error}</p> : null}
    </Section>
  );
}
