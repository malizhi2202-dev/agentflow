import { useTranslation } from '../language';
import { useEffect, useRef, useState } from 'react';
import { Bot, Loader2, MessageCircle, Send, Settings2 } from 'lucide-react';
import { authHeaders } from '../stores/auth';
import EnterpriseScan from './EnterpriseScan';
import QrScanModal from './QrScanModal';
import './PersonalChannels.css';

const names = { wechat: '微信', feishu: '飞书', dingtalk: '钉钉' };
type Provider = keyof typeof names;
type Channel = { provider: Provider; enabled: boolean; configured: boolean; qr_ready?: boolean; bound: boolean; workspace?: number };
type List = { items: Channel[]; self: boolean; workspace: number };
const fields = { app_id: 'App ID', app_secret: 'App Secret', encrypt_key: 'Encrypt Key', verification_token: 'Verification Token' };

async function api(path: string, data?: object, method = 'POST') {
  const res = await fetch('/api/personal-channels/' + path, {
    method: data ? method : 'GET', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: data && JSON.stringify(data),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : '操作失败，请稍后重试');
  return body;
}

export default function PersonalChannels({ uid, admin }: { uid: string; admin: boolean }) {
  const uiText = useTranslation();
  const [info, setInfo] = useState<List>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [scan, setScan] = useState<{provider:Provider; ticket:string; url:string}>();
  const [origin, setOrigin] = useState(location.protocol === 'https:' ? location.origin : '');
  const [qr, setQr] = useState(false);
  const [pair, setPair] = useState<{ provider: Provider; code: string }>();
  const [config, setConfig] = useState<Provider>();
  const [text, setText] = useState('');
  const [reply, setReply] = useState('');
  const [chat, setChat] = useState(false);
  const path = 'users/' + encodeURIComponent(uid);
  const active = useRef(false);
  async function load() {
    const next = await api(path);
    if (active.current && Array.isArray(next?.items)) setInfo(next);
  }
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError('');
    try { await action(); }
    catch (e) { setError(e instanceof Error ? e.message : '请检查网络'); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    active.current = true;
    void run(load);
    return () => { active.current = false; };
  }, [path]);
  useEffect(() => {
    if (!pair) return;
    if (info?.items.find(x => x.provider === pair.provider)?.bound) { setPair(undefined); return; }
    const timer = setInterval(() => void load().catch(() => setError('无法更新绑定状态')), 4000);
    const expiry = setTimeout(() => { setPair(undefined); setError('配对码已过期，请重新接入'); }, 300000);
    return () => { clearInterval(timer); clearTimeout(expiry); };
  }, [pair, info?.items.find(x => x.provider === pair?.provider)?.bound]);
  function manage(p: Provider, action: string) {
    if (['disable', 'unbind'].includes(action) && !window.confirm('将立即解除' + names[p] + '绑定并清空待办对话，是否继续？')) return;
    if (action === 'scan') {
      setPair(undefined);
      setConfig(undefined);
      if (p === 'wechat') { setQr(true); return; }
      if (!info?.items.find(c => c.provider === p)?.qr_ready) {
        if (admin) setConfig(p);
        setError('请先配置' + names[p] + '机器人和扫码授权域名');
        return;
      }
      void run(async () => {
        const result = await api(p + '/scan', { action:'start' });
        setScan({ provider:p, ticket:result.ticket, url:result.url });
      });
      return;
    }
    setScan(undefined);
    void run(async () => {
      const r = await api(path + '/' + p, { action });
      setPair(r.code ? { provider: p, code: r.code } : undefined);
      await load();
    });
  }
  function ask(value: string) {
    if (!value.trim()) return;
    void run(async () => {
      const r = await api('chat', { text: value });
      setText('');
      setReply(r.reply);
    });
  }
  return <section className="personal-channels" aria-label={uiText('个人渠道接入', 'Personal integrations')}>
    <header><Bot size={17} /><strong>{uiText('个人渠道接入', 'Personal integrations')}</strong>
      {busy && <Loader2 className="pc-loader" size={15} />}
      {info?.self && <button type="button" className="btn btn-sm" onClick={() => setChat(!chat)}>{chat ? '收起助手' : '打开助手'}</button>}
    </header>
    <small>{info?.self ? '绑定当前工作区，以本人权限操作。接入设置即时生效。' : '由用户本人在个人中心完成配对。渠道设置即时生效。'}</small>
    {info?.items.map(c => <div className="pc-row" key={c.provider}>
      <MessageCircle size={15} /><b>{names[c.provider]}</b>
      <small className={c.bound ? 'pc-live' : ''}>{!c.enabled ? uiText('已停用', 'Inactive') : c.bound ? '已接入 · 工作区 ' + c.workspace : !c.configured ? '待配置机器人' : '未绑定'}</small>
      <div className="pc-actions">
        {admin && c.provider !== 'wechat' && <button type="button" className="btn btn-sm" aria-label={'配置' + names[c.provider] + '机器人'}
          onClick={() => setConfig(config === c.provider ? undefined : c.provider)}><Settings2 size={14} /> 配置</button>}
        {c.enabled && c.bound && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => manage(c.provider, 'unbind')}>解绑</button>}
        {info.self && c.enabled && !c.bound && <button type="button" className="btn btn-sm btn-primary" disabled={busy || !!scan}
          aria-label={names[c.provider]+'扫码接入'} onClick={() => manage(c.provider, 'scan')}>{uiText('扫码接入', 'Scan to connect')}</button>}
        {info.self && c.enabled && !c.bound && c.configured && c.provider !== 'wechat' &&
          <button type="button" className="btn btn-sm" disabled={busy || !!scan} onClick={() => manage(c.provider,'pair')}>获取配对码</button>}
        {admin && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => manage(c.provider, c.enabled ? 'disable' : 'enable')}>{c.enabled ? uiText('停用', 'Deactivate') : uiText('启用', 'Enable')}</button>}
      </div>
    </div>)}
    {scan && <EnterpriseScan key={scan.ticket} name={names[scan.provider]} url={scan.url}
      action={action => api(scan.provider + '/scan', {action, ticket:scan.ticket})}
      close={() => setScan(undefined)} bound={() => { setScan(undefined); void run(load); }} />}
    {config && <form key={config} className="pc-box" onSubmit={e => {
      e.preventDefault();
      const payload = Object.fromEntries(new FormData(e.currentTarget));
      if (!window.confirm('保存平台级机器人配置会解除所有用户在该渠道的绑定，需要重新配对。确认保存？')) return;
      void run(async () => { await api('bots/' + config, payload, 'PUT'); setConfig(undefined); setPair(undefined); await load(); });
    }}>
      <b>{names[config]} · 平台共享机器人</b>
      <small>在开放平台设置公网 HTTPS 回调地址{config === 'feishu' ? '，订阅 im.message.receive_v1 并开启加密' : '，启用机器人单聊'}。</small>
      <input className="input" type="url" placeholder="公网 HTTPS 域名（扫码接入必填）" name="public_origin"
        aria-label="扫码授权域名" value={origin} onChange={e => setOrigin(e.target.value.trim().replace(/\/+$/, ''))} />
      <small>机器人消息回调地址</small>
      <code>{origin || 'https://你的域名'}/api/channels/personal-{config}/callback/inbox</code>
      <small>网页授权重定向地址 · 在同一个应用中登记</small>
      <code>{origin || 'https://你的域名'}/personal-oauth.html</code>
      {config === 'dingtalk' && <>
        <small>扫码需开通个人信息及通过 UnionId 查询企业成员 ID 的权限。</small>
        <input className="input" required={!!origin} name="app_id" aria-label="AppKey" placeholder="AppKey / Client ID" />
        <input className="input" required={!!origin} name="corp_id" aria-label="CorpId" placeholder="企业 CorpId" />
      </>}
      {Object.entries(fields).filter(([k]) => config === 'feishu' || k === 'app_secret').map(([key, label]) =>
        <input className="input" required key={key} name={key} maxLength={512} aria-label={label} placeholder={label} autoComplete="off" type={key === 'app_id' ? 'text' : 'password'} />)}
      <button className="btn btn-sm btn-primary" disabled={busy}>保存机器人配置</button>
    </form>}
    {pair && <div className="pc-box"><small>5 分钟内私聊{names[pair.provider]}机器人发送下方文字。请勿转发。</small><code>{uiText('绑定', 'Link')} {pair.code}</code></div>}
    {chat && <div className="pc-box">
      <strong>个人助手 · 独立会话</strong>
      <small>查询真实数据。输入确认码后会实际执行，未完成的操作保留 30 分钟。</small>
      <div className="pc-actions">{['菜单', '我的群', '发群消息', '我的任务', '继续', '取消'].map(v =>
        <button key={v} type="button" className="btn btn-sm" disabled={busy} onClick={() => ask(v)}>{v}</button>)}</div>
      {reply && <div role="status" className="pc-answer">{reply}</div>}
      <form onSubmit={e => { e.preventDefault(); ask(text); }}>
        <input className="input" placeholder="输入需求、序号或名称" maxLength={1200} value={text} onChange={e => setText(e.target.value)} />
        <button className="btn btn-sm btn-primary" disabled={busy || !text.trim()} aria-label="发送给个人助手"><Send size={15} /></button>
      </form>
    </div>}
    {error && <div role="alert">{error} <button type="button" className="btn btn-sm" onClick={() => void run(load)}>{uiText('刷新', 'Refresh')}</button></div>}
    {qr && <QrScanModal personal channelType="wechat" onClose={() => setQr(false)} onManualEntry={() => setQr(false)}
      onSuccess={() => { setQr(false); void run(load); }} />}
  </section>;
}
