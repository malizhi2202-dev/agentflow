import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const api = import.meta.env.VITE_API_URL || '';

function App() {
  const [question, setQuestion] = useState('');
  const [agents, setAgents] = useState([]);
  const [answer, setAnswer] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || loading) return;

    setLoading(true);
    setError('');
    setAnswer('');
    setAgents([]);
    try {
      const response = await fetch(`${api}/api/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: trimmedQuestion }),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(typeof result.detail === 'string' ? result.detail : `请求失败（HTTP ${response.status}）`);
      }
      if (!Array.isArray(result.agents) || typeof result.answer !== 'string') {
        throw new Error('后端返回的数据格式不正确，请检查服务端日志后重试。');
      }
      setAgents(result.agents);
      setAnswer(result.answer);
    } catch (requestError) {
      setError(`${requestError.message || '网络请求失败'}。请确认后端运行在 8101 端口，然后重试。`);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <header><b><i aria-hidden="true">✳</i> AGENT / STUDIO</b><span>● 本地问答</span></header>
      <section className="intro">
        <small>MULTI-AGENT REASONING</small>
        <h1>让不同视角，<em>一起回答。</em></h1>
        <p>提出一个问题，由多个 Agent 分别分析并汇总为清晰答案。</p>
      </section>

      <section className="panel" aria-label="多 Agent 问答">
        <div className="label"><label htmlFor="question">01 / 你的问题</label><span>最多 2,000 字</span></div>
        <form onSubmit={submit}>
          <textarea id="question" maxLength={2000} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="例如：为什么天空是蓝色的？请用简单的方式解释。" />
          <div className="actions"><span aria-live="polite">{question.length} / 2000</span><button type="submit" disabled={loading || !question.trim()}>{loading ? '正在分析…' : <>开始分析 <b aria-hidden="true">↗</b></>}</button></div>
        </form>

        <div className="label roles"><span>02 / 协作流程</span><span>独立分析 · 综合回答</span></div>
        {loading && <p className="progress" role="status">正在等待多个 Agent 完成独立分析与汇总…</p>}
        {agents.length > 0 && <div className="list" aria-label="Agent 分析结果">
          {agents.map((agent, index) => <article key={agent.id}>
            <span className="num">{String(index + 1).padStart(2, '0')}</span>
            <span className="avatar" aria-hidden="true">{agent.name?.slice(0, 1) || 'A'}</span>
            <div className="desc"><strong>{agent.name}</strong><p>{agent.analysis || agent.summary}</p></div>
            <span className={`status ${agent.status === '完成' ? 'done' : ''}`}>{agent.status}</span>
          </article>)}
        </div>}
        {error && <div role="alert" className="error">{error}</div>}
        {answer && <section className="answer" aria-labelledby="answer-title"><h2 id="answer-title">✦　最终回答</h2><p>{answer}</p></section>}
      </section>
      <footer>AGENT STUDIO <span>React · FastAPI</span></footer>
    </main>
  );
}

createRoot(document.getElementById('root')).render(<App />);
