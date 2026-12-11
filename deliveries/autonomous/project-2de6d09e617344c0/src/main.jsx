import React, { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Activity, ArrowUp, Brain, Check, CircleAlert, Compass, Sparkles } from 'lucide-react'
import './style.css'

function App() {
  const [question, setQuestion] = useState('')
  const [phase, setPhase] = useState('idle')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const prompt = question.trim()
    if (!prompt || phase === 'loading') return
    setPhase('loading'); setError(''); setResult(null)
    try {
      const response = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: prompt }) })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload?.detail?.error || payload?.detail || `请求失败（${response.status}）`)
      if (!payload.answer?.trim() || !Array.isArray(payload.agents)) throw new Error('服务返回的数据不完整，请稍后重试。')
      setResult(payload); setPhase('done')
    } catch (err) {
      setError(err.message || '暂时无法连接问答服务，请检查服务状态后重试。'); setPhase('error')
    }
  }

  return <main className="shell">
    <header className="topbar"><a className="brand" href="#"><span className="brand-mark"><Brain size={19}/></span><span>问答工作台<small>多角色协作</small></span></a><div className="service"><i/>真实推理服务</div></header>
    <section className="hero"><div className="eyebrow"><Sparkles size={14}/> AUTONOMOUS RESEARCH</div><h1>把复杂问题，交给<br/><span>多个视角一起思考。</span></h1><p>提出一个问题。分析师与审阅者分别推理，再由汇总者整理出清晰回答。</p></section>
    <section className="compose-card"><form onSubmit={submit}><label htmlFor="question">你想弄清楚什么？</label><textarea id="question" rows="3" maxLength="10000" placeholder="例如：如何为小型团队制定一套务实的 AI 使用规范？" value={question} onChange={e=>setQuestion(e.target.value)} disabled={phase==='loading'}/><div className="compose-footer"><span>{question.length.toLocaleString()} / 10,000</span><button disabled={!question.trim() || phase==='loading'}>{phase==='loading' ? <><span className="spinner"/> 正在思考</> : <>开始分析 <ArrowUp size={16}/></>}</button></div></form></section>
    {phase==='idle' && <div className="hint"><Compass size={16}/> 每个角色都会独立分析你的问题，完成后展示各自思路与综合答案。</div>}
    {phase==='loading' && <section className="progress"><div className="progress-icon"><Activity size={19}/></div><div><strong>团队正在分析</strong><p>正在收集不同角色的独立观点，并整理最终回答…</p></div><span className="pulse"/></section>}
    {phase==='error' && <section className="error-box"><CircleAlert size={20}/><div><strong>这次没有完成</strong><p>{error}</p><button className="retry" onClick={submit}>重试</button></div></section>}
    {result && <section className="results"><div className="section-title"><div><span className="eyebrow">TEAM ANALYSIS</span><h2>独立分析</h2></div><span className="complete"><Check size={14}/> 已完成</span></div><div className="agent-grid">{result.agents.map((agent,i)=><article className="agent-card" key={`${agent.role}-${i}`}><div className="agent-head"><span className={`avatar avatar-${i%2}`}>{i===0?<Brain size={17}/>:<Activity size={17}/>}</span><div><strong>{agent.role}</strong><small>独立观点 · 角色 {String(i+1).padStart(2,'0')}</small></div></div><p>{agent.analysis}</p></article>)}</div><article className="answer-card"><div className="answer-label"><Sparkles size={15}/> 综合回答</div><div className="answer-text">{result.answer}</div></article></section>}
    <footer>每次提问都会实时请求推理服务 · 回答由多个角色的分析综合生成</footer>
  </main>
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App/></React.StrictMode>)
