import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Bot, ChevronLeft, LoaderCircle, MessageCircle, Pencil, Send, Star, UserRound, Users } from 'lucide-react';
import './contacts.css';
import VoiceCall from './VoiceCall';

export type Contact = { key:string; kind:'user'|'agent'|'group'; ref:string; name:string; category:string;
  remark:string; alias:string; favorite:boolean };

async function request(path:string, method = 'GET', body?:object) {
  const r = await fetch('/api/chat/'+path, {method, cache:'no-store',
    headers: {'Content-Type':'application/json'},body:body ? JSON.stringify(body) : undefined});
  const result = await r.json();
  if (!r.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '请求失败，请重试');
  return result;
}

export async function readContacts(): Promise<Contact[]> {
  return (await request('contacts')).items;
}

export function Contacts({query, open}: {query:string; open:(item:Contact)=>void}) {
  const uiText = useTranslation();
  const [items,setItems] = useState<Contact[]>([]);
  const [edit,setEdit] = useState<Contact>();
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(true);
  const [revision,reload] = useState(0);
  useEffect(()=>{
    let active = true;
    setBusy(true);
    setError('');
    readContacts().then(rows=>{ if(active) setItems(rows); })
      .catch(e=>{ if(active) setError(e.message); }).finally(()=>{ if(active) setBusy(false); });
    return ()=>{ active=false; };
  },[revision]);

  async function save(item:Contact) {
    setError(''); setBusy(true);
    try {
      const { key, favorite, remark, alias } = item;
      await request('contacts','PUT',{key,favorite,remark:remark.trim(),alias:alias.trim()});
      setItems(rows=>rows.map(row=>row.key===key ? {...item,remark:remark.trim(),alias:alias.trim()} : row));
      setEdit(undefined);
    } catch(e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const hits = items.filter(c=>[c.name,c.ref,c.alias,c.remark,c.category].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  const sections = ['常用联系人','工作区成员','我的 Agent','共享 Agent','管理范围内的 Agent','我的群聊'];
  return <div className="af-contacts" aria-label="工作区通讯录">
    {busy && <div role="status"><LoaderCircle size={15} className="contacts-spin"/> {items.length?uiText('保存中', 'Saving'):'加载通讯录…'}</div>}
    {error && <div role="alert">{error} {!edit && <button className="btn btn-sm" onClick={()=>reload(revision+1)}>{uiText('重试', 'Retry')}</button>}</div>}
    {edit ? <form onSubmit={e=>{e.preventDefault();void save(edit);}}>
      <button type="button" className="btn btn-sm" onClick={()=>{setEdit(undefined);setError('');}}><ChevronLeft size={14}/>返回通讯录</button>
      <strong>{edit.name}</strong>
      <small>{edit.category} · #{edit.ref}</small>
      <label>个人备注<input className="input" maxLength={48} value={edit.remark}
        onChange={e=>setEdit({...edit,remark:e.target.value})}/></label>
      <label>语音别名<input className="input" placeholder="例如 小黑" maxLength={24} value={edit.alias}
        onChange={e=>setEdit({...edit,alias:e.target.value})}/></label>
      <small>仅自己可见。个人助手中可直接输入别名点名。</small>
      <button className="btn btn-primary" disabled={busy}>{uiText('保存', 'Save')}</button>
    </form> : <>
      {!busy && !error && !hits.length && <p>没有匹配的联系人</p>}
      {sections.map((section,index)=>{
        const rows = hits.filter(c=>index===0 ? c.favorite : !c.favorite && c.category===section);
        if(!rows.length) return null;
        return <section key={section}><h4>{section}<small>{rows.length}</small></h4>
          {rows.map(c=>{
            const Icon = c.kind==='group' ? Users : c.kind==='agent' ? Bot : UserRound;
            return <div key={c.key} className="af-contact-row">
              <button className="af-contact-main" onClick={()=>open(c)} title={c.name+' · #'+c.ref}
                aria-label={'打开'+c.name}>
                <i><Icon size={16}/></i>
                <span><b>{c.remark||c.name}</b><small>{c.remark ? c.name : c.category} · {c.alias||'#'+c.ref}</small></span>
              </button>
              <button disabled={busy} title="编辑备注和别名" aria-label={'编辑'+c.name+'的备注和别名'} onClick={()=>{setEdit(c);setError('');}}><Pencil size={14}/></button>
              <button disabled={busy} title="常用联系人" aria-label={'收藏'+c.name} aria-pressed={c.favorite}
                onClick={()=>void save({...c,favorite:!c.favorite})}><Star size={15} fill={c.favorite?'currentColor':'none'}/></button>
            </div>;
          })}
        </section>;
      })}
    </>}
  </div>;
}

export function PeerRecent({query,open}:{query:string;open:(item:Contact)=>void}) {
  const uiText = useTranslation();
  const [items,setItems]=useState<Contact[]>([]);
  useEffect(()=>{
    let active=true, timer:number;
    async function refresh(){
      try {
        if(document.hidden) return;
        const data=await request('peer-recent');
        if(active) setItems(data.items||[]);
      } catch { if(active) setItems([]); }
      finally { if(active) timer=window.setTimeout(refresh,15000); }
    }
    void refresh();
    return ()=>{ active=false;clearTimeout(timer); };
  },[]);
  const hits=items.filter(c=>[c.name,c.ref,c.alias,c.remark].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  if(!hits.length) return null;
  return <section className="af-contacts"><h4>{uiText('最近私聊', 'Recent chats')}</h4>
    {hits.map(item=><div className="af-contact-row" key={item.key}>
      <button className="af-contact-main" onClick={()=>open(item)}>
        <i><UserRound size={16}/></i><span><b>{item.remark||item.name}</b><small>{item.ref}</small></span>
      </button>
    </div>)}
  </section>;
}

type PeerRow = {id:number; mine:boolean; content:string; created_at:string};
export function PeerChat({peer,back,autoOpen,onOpened}:{peer:Contact;back:()=>void;autoOpen?:boolean;onOpened?:()=>void}) {
  const uiText = useTranslation();
  const [rows,setRows] = useState<PeerRow[]>([]);
  const [text,setText] = useState('');
  const [more,setMore] = useState(false);
  const [sending,setSending] = useState(false);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const [sendError,setSendError] = useState('');
  const pending = useRef<{client_id:string;content:string} | undefined>(undefined);
  const log = useRef<HTMLDivElement>(null);
  const path = 'peer-messages?peer='+encodeURIComponent(peer.ref);
  const merge = (next:PeerRow[])=>setRows(old=>Array.from(new Map([...old,...next].map(m=>[m.id,m])).values()).sort((a,b)=>a.id-b.id));
  useEffect(()=>{
    let active=true, last=0, timer:number;
    async function poll() {
      if(!active) return;
      try {
        if(document.hidden) return;
        const data = await request(path+'&after='+last);
        if(!active) return;
        const el=log.current;
        const bottom=!last || !el || el.scrollHeight-el.scrollTop-el.clientHeight<70;
        if(!last) setMore(data.more);
        if(data.items.length) {
          merge(data.items);
          last=data.items[data.items.length-1].id;
          if(bottom) requestAnimationFrame(()=>{if(log.current) log.current.scrollTop=log.current.scrollHeight;});
        }
        setError('');
      } catch(e) {
        if(active) { setError((e as Error).message); setRows([]);last=0; }
      } finally {
        if(active) {setLoading(false);timer=window.setTimeout(poll,3500);}
      }
    }
    void poll();
    return ()=>{active=false;clearTimeout(timer);};
  },[path]);
  async function older() {
    if(!rows.length) return;
    setLoading(true);
    try {
      const data=await request(path+'&before='+rows[0].id);
      const height=log.current?.scrollHeight||0;
      merge(data.items); setMore(data.more);
      requestAnimationFrame(()=>{if(log.current)log.current.scrollTop+=log.current.scrollHeight-height;});
    } catch(e) {setError((e as Error).message);}
    finally {setLoading(false);}
  }
  async function send() {
    if(sending || !text.trim() || error) return;
    if(pending.current?.content!==text) pending.current={content:text,client_id:crypto.randomUUID()};
    setSending(true);setSendError('');
    try {
      const sent=await request('peer-messages','POST',{peer:peer.ref,...pending.current});
      merge([sent]);setText('');pending.current=undefined;
      requestAnimationFrame(()=>{if(log.current)log.current.scrollTop=log.current.scrollHeight;});
    } catch(e) {setSendError((e as Error).message);}
    finally {setSending(false);}
  }
  return <section className="af-peer" aria-label="成员私聊">
    <header><button className="btn btn-sm" aria-label="返回通讯录" onClick={back}><ArrowLeft size={16}/></button>
      <strong>{peer.remark||peer.name}</strong><small>私聊 · {peer.ref}</small>
      <VoiceCall name={peer.remark||peer.name} scope={{peer:peer.ref}} autoOpen={autoOpen} onOpened={onOpened}/></header>
    <div ref={log} role="log">
      {more && rows.length>0 && <button className="btn btn-sm" disabled={loading} onClick={()=>void older()}>加载更早消息</button>}
      {loading && <LoaderCircle className="contacts-spin" size={18}/>}
      {!rows.length && !loading && !error && <p><MessageCircle size={16}/> 发送第一条私信</p>}
      {rows.map(row=><article key={row.id} className={row.mine?'is-mine':''}>{row.content}
        <small>{new Date(row.created_at).toLocaleString()}</small></article>)}
    </div>
    {(error || sendError) && <div role="alert">{error || sendError}</div>}
    <footer><textarea className="input" aria-label="输入私信" placeholder="输入私信，Shift + Enter 换行" value={text}
      disabled={sending} maxLength={4000} onChange={e=>setText(e.target.value)} onKeyDown={e=>{
        if(e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode!==229){e.preventDefault();void send();}
      }}/>
      <button className="btn btn-primary" disabled={sending||!text.trim()||!!error} onClick={()=>void send()}><Send size={14}/>{uiText('发送', 'Send')}</button></footer>
  </section>;
}
