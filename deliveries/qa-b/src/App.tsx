import { FormEvent, useState } from 'react';

type Agent = {
  id: string;
  name: string;
  status: 'running' | 'completed' | 'failed';
  analysis?: string | null;
  error?: string | null;
};

type AskResult = {
  id: string;
  question: string;
  agents: Agent[];
  answer: string;
  status: string;
};

function errorMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    if (detail && typeof detail === 'object' && 'message' in detail) {
      const message = (detail as { message: unknown }).message;
      if (typeof message === 'string') return message;
    }
  }
  return `请求失败（HTTP ${status}）。请检查服务状态后重试。`;
}

function App() {
  const [question, setQuestion] = useState('');
  const [result, setResult] = useState<AskResult | null>(null);
  const [failedAgents, setFailedAgents] = useState<Agent[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submittedQuestion = question.trim();
    if (!submittedQuestion || loading) return;

    setLoading(true);
    setError('');
    setResult(null);
    setFailedAgents([]);
    try {
      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: submittedQuestion }),
      });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        if (payload && typeof payload === 'object' && 'detail' in payload) {
          const detail = (payload as { detail: unknown }).detail;
          if (detail && typeof detail === 'object' && 'agents' in detail) {
            const agents = (detail as { agents: unknown }).agents;
            if (Array.isArray(agents)) setFailedAgents(agents as Agent[]);
          }
        }
        throw new Error(errorMessage(payload, response.status));
      }
      setResult(payload as AskResult);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '发生未知错误，请重试。');
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="问答系统 B 首页">
          <span className="brand-mark" aria-hidden="true">问</span>
          <span>问答系统 <b>B</b></span>
        </a>
        <span className="connection"><span className="connection-dot" />多 Agent 协作</span>
      </header>

      <section className="workspace" aria-labelledby="page-title">
        <div className="intro">
          <p className="eyebrow">协作问答</p>
          <h1 id="page-title">把问题交给团队</h1>
          <p className="intro-copy">多个分析角色独立思考，再汇总成一份清晰的回答。</p>
        </div>

        <form className="question-form" onSubmit={handleSubmit}>
          <label htmlFor="question">你的问题</label>
          <textarea
            id="question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="输入你想了解的问题…"
            maxLength={12000}
            required
            rows={4}
            disabled={loading}
          />
          <div className="form-footer">
            <span className="field-hint">回答由多个角色独立分析后综合生成</span>
            <button className="submit-button" type="submit" disabled={loading || !question.trim()}>
              {loading ? <><span className="spinner" aria-hidden="true" />正在分析</> : <>开始分析 <span aria-hidden="true">→</span></>}
            </button>
          </div>
        </form>

        {loading && (
          <section className="progress-panel" aria-live="polite" aria-busy="true">
            <span className="spinner spinner-large" aria-hidden="true" />
            <div><strong>团队正在分析</strong><p>角色分析和答案汇总可能需要一些时间，请稍候。</p></div>
          </section>
        )}

        {error && <>
          <section className="error-panel" role="alert">
            <div><strong>这次没有完成</strong><p>{error}</p></div>
            <button type="button" className="retry-button" onClick={(event) => {
              const form = event.currentTarget.closest('.workspace')?.querySelector('form');
              form?.requestSubmit();
            }}>重试</button>
          </section>
          {failedAgents.length > 0 && <section className="failed-roles" aria-label="角色执行状态">
            {failedAgents.map((agent) => <article className="failed-role" key={agent.id}>
              <strong>{agent.name}</strong><span className={`agent-status ${agent.status}`}>{agent.status === 'completed' ? '已完成' : agent.status === 'running' ? '分析中' : '失败'}</span>
              {agent.analysis && <p>{agent.analysis}</p>}{agent.error && <p className="agent-error">{agent.error}</p>}
            </article>)}
          </section>}
        </>}

        {result && (
          <div className="results" aria-live="polite">
            <section className="section-block">
              <div className="section-heading">
                <div><p className="section-kicker">本次问题</p><h2>{result.question}</h2></div>
                <span className="success-label"><span />分析完成</span>
              </div>
            </section>

            <section className="section-block">
              <div className="section-heading compact"><div><p className="section-kicker">独立分析</p><h2>角色观点</h2></div></div>
              <div className="agent-list">
                {result.agents.map((agent, index) => (
                  <article className="agent-card" key={agent.id}>
                    <div className="agent-heading">
                      <div className="agent-avatar" aria-hidden="true">{index === 0 ? '析' : '审'}</div>
                      <div><h3>{agent.name}</h3><span className={`agent-status ${agent.status}`}>{agent.status === 'completed' ? '已完成' : agent.status === 'running' ? '分析中' : '失败'}</span></div>
                    </div>
                    {agent.analysis && <p className="analysis-text">{agent.analysis}</p>}
                    {agent.error && <p className="agent-error">{agent.error}</p>}
                  </article>
                ))}
              </div>
            </section>

            {result.answer && <section className="answer-panel">
              <div className="answer-heading"><span className="answer-icon" aria-hidden="true">✓</span><div><p className="section-kicker">综合结论</p><h2>最终回答</h2></div></div>
              <div className="answer-text">{result.answer}</div>
            </section>}
          </div>
        )}
      </section>
      <footer className="footer">问答系统 B <span>·</span> 基于真实角色分析生成</footer>
    </main>
  );
}

export default App;
