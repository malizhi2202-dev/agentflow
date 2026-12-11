import { useCallback, useEffect, useState } from 'react';

type AgentAnalysis = { role: string; analysis: string };
type Answer = { id: string; question: string; agents: AgentAnalysis[]; answer: string };
type HistoryResponse = { items: Answer[] };

async function readError(response: Response) {
  try { const body = await response.json(); return body.detail || body.message || `请求失败（${response.status}）`; }
  catch { return `请求失败（${response.status}）`; }
}

function AskForm({ onSubmit, pending }: { onSubmit: (question: string) => void; pending: boolean }) {
  const [question, setQuestion] = useState('');
  return <form className="ask-form" onSubmit={(event) => { event.preventDefault(); onSubmit(question); }}>
    <label htmlFor="question">你想一起想清楚什么？</label>
    <textarea id="question" value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={4000} rows={4} placeholder="写下你的问题，分析师和质疑者会分别给出观点…" disabled={pending} />
    <div className="form-footer"><span>{question.length}/4000</span><button className="primary" disabled={pending || !question.trim()}>{pending ? '正在分析…' : '开始协作分析'} <span aria-hidden="true">↗</span></button></div>
  </form>;
}

function AnswerView({ record }: { record: Answer | null }) {
  if (!record) return <section className="empty-state"><div className="empty-mark">✳</div><h2>答案会在这里展开</h2><p>提交一个问题，查看不同角色的分析与汇总结论。</p></section>;
  return <section className="answer-view" aria-live="polite">
    <div className="question-echo"><span className="eyebrow">本次问题</span><h2>{record.question}</h2></div>
    <div className="section-heading"><span className="eyebrow">角色分析</span><span className="count">{record.agents.length} 个视角</span></div>
    <div className="analysis-grid">{record.agents.map((agent, index) => <article className="analysis-card" key={`${agent.role}-${index}`}><div className="role-line"><span className="role-dot">{String(index + 1).padStart(2, '0')}</span><h3>{agent.role}</h3></div><p>{agent.analysis}</p></article>)}</div>
    <article className="final-card"><span className="eyebrow">协作结论</span><h3>综合回答</h3><p>{record.answer}</p></article>
  </section>;
}

function HistoryList({ items, selectedId, onSelect }: { items: Answer[]; selectedId: string | null; onSelect: (item: Answer) => void }) {
  return <aside className="history-panel"><div className="section-heading"><div><span className="eyebrow">回看思路</span><h2>问答记录</h2></div><span className="count">{items.length}</span></div>
    {items.length === 0 ? <p className="history-empty">完成第一次提问后，记录会显示在这里。</p> : <ul>{items.map((item) => <li key={item.id}><button className={`history-item ${selectedId === item.id ? 'selected' : ''}`} onClick={() => onSelect(item)}><span className="history-question">{item.question}</span><span className="history-meta">{item.agents?.length ?? 0} 个角色分析 <span>→</span></span></button></li>)}</ul>}
  </aside>;
}

export default function App() {
  const [history, setHistory] = useState<Answer[]>([]);
  const [selected, setSelected] = useState<Answer | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [historyError, setHistoryError] = useState('');

  const loadHistory = useCallback(async () => {
    try { const response = await fetch('/api/history'); if (!response.ok) throw new Error(await readError(response)); const data = await response.json() as HistoryResponse; setHistory(Array.isArray(data.items) ? data.items : []); setHistoryError(''); }
    catch (cause) { setHistoryError(cause instanceof Error ? cause.message : '暂时无法读取历史记录'); }
  }, []);
  useEffect(() => { void loadHistory(); }, [loadHistory]);

  const submit = async (question: string) => {
    if (!question.trim() || pending) return;
    setPending(true); setError(''); setSelected(null);
    try {
      const response = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: question.trim() }) });
      if (!response.ok) throw new Error(await readError(response));
      const answer = await response.json() as Answer;
      setSelected(answer); await loadHistory();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '提交失败，请重试。'); }
    finally { setPending(false); }
  };

  return <main className="shell"><header className="topbar"><a className="brand" href="/"><span className="brand-icon">C</span> COMMON GROUND</a><span className="top-note">多角色协作问答 <i /></span></header>
    <section className="intro"><div className="eyebrow">THINK TOGETHER <span>·</span> DECIDE CLEARLY</div><h1>让好问题，得到<br/><em>多个视角。</em></h1><p>两个独立角色先分析，再汇成一份清晰、可行动的回答。</p></section>
    <div className="workspace"><div className="main-column"><section className="composer panel"><div className="panel-kicker"><span>01</span> 提出问题</div><AskForm onSubmit={submit} pending={pending}/>{pending && <div className="pending" role="status"><span className="spinner"/>角色正在独立分析并整理结论，请稍候…</div>}{error && <div className="error-box" role="alert"><span>{error}</span><button onClick={() => void submit((document.getElementById('question') as HTMLTextAreaElement)?.value || '')}>重试</button></div>}</section>
      <section className="result-panel panel"><div className="panel-kicker"><span>02</span> 分析与结论</div><AnswerView record={selected}/></section></div>
      <HistoryList items={history} selectedId={selected?.id ?? null} onSelect={setSelected}/>
    </div>{historyError && <div className="history-warning" role="status">{historyError}</div>}<footer>独立思考 · 交叉检视 · 协作回答</footer></main>;
}
