import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
function App(){
 const [question,setQuestion]=useState(''); const [data,setData]=useState(null); const [error,setError]=useState(''); const [busy,setBusy]=useState(false);
 async function submit(e){e.preventDefault(); if(!question.trim()||busy)return; setBusy(true);setError('');setData(null);try{const res=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:question.trim()})});const body=await res.json();if(!res.ok)throw Error(body.detail||'请求失败，请重试。');setData(body)}catch(err){setError(err.message||'网络连接失败，请检查服务后重试。')}finally{setBusy(false)}}
 return <main><header><div className="brand"><span className="mark">✳</span><span>FIELDNOTES <i>/ AI STUDIO</i></span></div><span className="live"><b/> LIVE SESSION</span></header><section className="intro"><p className="eyebrow">MULTI-AGENT RESEARCH ROOM　/　01</p><h1>把复杂问题，<br/><em>交给不同视角。</em></h1><p className="sub">两位独立顾问先行推演，再由主持人整合成一份清晰答复。</p></section><section className="work"><form onSubmit={submit}><label htmlFor="question">你的问题 <small>QUESTION / PROMPT</small></label><textarea id="question" value={question} onChange={e=>setQuestion(e.target.value)} placeholder="例如：如何为一个小型团队设计可持续的知识管理流程？" rows="4"/><div className="form-foot"><span>{question.length} / 8000</span><button disabled={busy||!question.trim()}>{busy?<><span className="spin"/> 正在研讨</>:<>开始研讨 <b>↗</b></>}</button></div></form>
 {busy&&<div className="progress"><span className="pulse"/> 正在邀请顾问独立分析并整理结论…</div>}{error&&<div className="error" role="alert"><strong>这次没有完成</strong><p>{error}</p><button onClick={submit}>重试 ↗</button></div>}
 {data&&<section className="results"><div className="section-head"><span>FIELD REPORT</span><span>{data.agents.length} CONTRIBUTORS</span></div><h2>独立视角</h2><div className="agents">{data.agents.map((a,i)=><article className="agent" key={a.role}><div className="agent-head"><span className="avatar">0{i+1}</span><h3>{a.role}</h3><span className="tag">独立分析</span></div><p>{a.analysis}</p></article>)}</div><article className="answer"><p className="eyebrow">主持人 · 综合答复</p><h2>结论与建议</h2><p>{data.answer}</p></article></section>}
 </section><footer><span>INDEPENDENT ANALYSIS, ONE CLEAR ANSWER.</span><span>FIELDNOTES © 2026</span></footer></main>
}

createRoot(document.getElementById('root')).render(<App/>);
