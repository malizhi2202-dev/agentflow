import { useEffect, useState } from 'react'
import { ArrowUp, Check, Clock3, Command, CornerDownLeft, FileText, LoaderCircle, MessageSquareText, RotateCcw, Sparkles, Trash2, X } from 'lucide-react'

type Agent = { role: string; analysis: string }
type Entry = { id: string; question: string; createdAt: string; agents?: Agent[]; answer?: string; error?: string }
const KEY = 'question-analysis-history-v1'
const readHistory = (): Entry[] => { try { return JSON.parse(localStorage.getItem(KEY) || '[]') as Entry[] } catch { return [] } }

export default function App() {
  const [question, setQuestion] = useState('')
  const [history, setHistory] = useState<Entry[]>(readHistory)
  const [active, setActive] = useState<Entry | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(history.slice(0, 50))) }, [history])

  async function ask(event: React.FormEvent) {
    event.preventDefault()
    const prompt = question.trim()
    if (!prompt || busy) return
    setBusy(true); setError('')
    const entry: Entry = { id: crypto.randomUUID(), question: prompt, createdAt: new Date().toISOString() }
    setActive(entry); setHistory(items => [entry, ...items].slice(0, 50)); setQuestion('')
    try {
      const response = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: prompt }) })
      const data = await response.json() as { agents?: Agent[]; answer?: string; detail?: string }
      if (!response.ok) throw new Error(data.detail || `请求失败（${response.status}）`)
      const roles = new Set(data.agents?.map(agent => agent.role?.trim()).filter(Boolean))
      if (!data.answer?.trim() || !data.agents || data.agents.length < 2 || roles.size < 2 || data.agents.some(agent => !agent.analysis?.trim())) {
        throw new Error('服务返回的综合答案或两位角色分析不完整，请稍后重试。')
      }
      const done = { ...entry, agents: data.agents, answer: data.answer }
      setActive(done); setHistory(items => items.map(item => item.id === entry.id ? done : item))
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : '网络连接异常，请检查服务后重试。'
      const failed = { ...entry, error: message }; setError(message); setActive(failed)
      setHistory(items => items.map(item => item.id === entry.id ? failed : item))
    } finally { setBusy(false) }
  }

  function revisit(entry: Entry) { setActive(entry); setError(entry.error || ''); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  function clearHistory() { setHistory([]); setActive(null); setError('') }
  const time = (value: string) => new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' }).format(new Date(value))

  return <div className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#top"><span className="brand-mark"><Sparkles size={17} /></span><span>思辨<span className="brand-light"> / studio</span></span></a>
      <div className="side-label">工作区</div><div className="nav-item selected"><MessageSquareText size={16} />问答分析</div>
      <div className="history-heading"><span className="side-label">最近记录</span>{history.length > 0 && <button className="icon-button subtle" aria-label="清空历史" onClick={clearHistory}><Trash2 size={14}/></button>}</div>
      <div className="history-list">{history.length === 0 ? <p className="empty-history">完成的问题会保存在这里</p> : history.map(item => <button key={item.id} className={`history-item ${active?.id === item.id ? 'active' : ''}`} onClick={() => revisit(item)}><span className={`history-dot ${item.error ? 'failed' : item.answer ? 'done' : ''}`}/><span className="history-copy"><span>{item.question}</span><small>{time(item.createdAt)}</small></span></button>)}</div>
      <div className="sidebar-foot"><span className="status-light"/>分析服务已就绪</div>
    </aside>
    <main id="top" className="main-area">
      <header className="topbar"><div className="crumb">工作区 <span>/</span> <b>问答分析</b></div><div className="top-right"><span className="live-pill"><i/>实时分析</span><div className="avatar">研</div></div></header>
      <div className="content">
        <div className="eyebrow"><span/>独立视角 · 综合研判</div>
        <h1>把复杂问题，<em>想清楚。</em></h1>
        <p className="intro">提出一个问题，让不同角色分别分析，再汇总成清晰、可行动的答案。</p>
        <form className="question-box" onSubmit={ask}>
          <textarea value={question} onChange={e => setQuestion(e.target.value)} placeholder="你正在思考什么？尽可能具体地描述你的问题…" maxLength={4000} rows={3} aria-label="输入问题" disabled={busy}/>
          <div className="composer-bottom"><span className="composer-hint"><Command size={13}/> Enter 提交 · Shift + Enter 换行 <span className="count">{question.length}/4000</span></span><button type="submit" className="submit-button" disabled={busy || !question.trim()}>{busy ? <><LoaderCircle className="spin" size={16}/>分析中</> : <>开始分析<ArrowUp size={16}/></>}</button></div>
        </form>
        {error && <div className="error-banner"><span className="error-icon"><X size={15}/></span><span><b>这次没有完成</b><small>{error}</small></span>{!busy && <button onClick={() => {setQuestion(active?.question || '');setError('')}}><RotateCcw size={14}/> 重试</button>}</div>}
        {busy && <div className="progress-card"><div className="progress-icon"><LoaderCircle className="spin" size={18}/></div><div><b>正在整理多方观点</b><p>角色分析完成后，将生成综合答案。</p></div><div className="progress-track"><span/></div></div>}
        {active && !busy && !active.error && active.answer && <section className="results" aria-live="polite">
          <div className="result-heading"><div><span className="section-kicker">分析结果</span><h2>{active.question}</h2></div><span className="complete-tag"><Check size={13}/> 已完成</span></div>
          <div className="section-title"><span className="title-icon"><Command size={15}/></span><div><b>角色分析</b><small>两个独立视角</small></div><span className="title-rule"/></div>
          <div className="analysis-grid">{active.agents?.map((agent, i) => <article className="analysis-card" key={`${agent.role}-${i}`}><div className="card-top"><span className={`role-mark role-${i}`}>{i === 0 ? '01' : '02'}</span><span className="role-name">{agent.role}</span><span className="analysis-label">独立分析</span></div><p>{agent.analysis}</p></article>)}</div>
          <article className="answer-card"><div className="answer-heading"><span className="answer-mark"><Sparkles size={15}/></span><div><span className="section-kicker">综合答案</span><h3>关键结论与建议</h3></div></div><div className="answer-body">{active.answer}</div></article>
          <div className="result-meta"><Clock3 size={13}/> 本次分析 · {time(active.createdAt)}</div>
        </section>}
        {!active && <div className="suggestions"><div className="suggestion-title"><Sparkles size={14}/> 从一个好问题开始</div><div className="suggestion-list"><button onClick={() => setQuestion('如何在有限时间内，判断一个新想法是否值得投入？')}><span>01</span>如何判断一个新想法是否值得投入？<CornerDownLeft size={13}/></button><button onClick={() => setQuestion('面对复杂选择时，有哪些方法能减少决策盲区？')}><span>02</span>复杂选择中，如何减少决策盲区？<CornerDownLeft size={13}/></button></div></div>}
        <footer className="footer"><span><FileText size={13}/> 分析由多个独立角色生成</span><span>你的历史记录仅保存在此浏览器中</span></footer>
      </div>
    </main>
  </div>
}
