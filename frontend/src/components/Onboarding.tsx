import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { ArrowRight, Boxes, Mail, Sparkles } from 'lucide-react';
import WorkspaceInvitationsDialog from './workspace/WorkspaceInvitationsDialog';
import type { UserInfo } from '../stores/auth';
import './onboarding.css';

type Workspace = { id: number; name: string };
type Runtime = { id: number; display_name: string; cli: string; status: string; mine: boolean; chat_execution_ready: boolean };

export default function Onboarding({ user, workspaces, workspaceId, creationDisabled, onFinished }:
  { user: UserInfo; workspaces: Workspace[]; workspaceId: number | null;
    creationDisabled: boolean; onFinished: (user: UserInfo, workspaceId?: number, conversationId?: number) => void }) {
  const uiText = useTranslation();
  const [role, setRole] = useState(user.onboarding_questionnaire?.role || '');
  const [useCase, setUseCase] = useState(user.onboarding_questionnaire?.use_case?.[0] || '');
  const [workspaceName, setWorkspaceName] = useState('');
  const [invitesOpen, setInvitesOpen] = useState(false);
  const [runtimes, setRuntimes] = useState<Runtime[]>([]);
  const [selectedRuntimeId, setSelectedRuntimeId] = useState(0);
  const [mikaAvailable, setMikaAvailable] = useState(false);
  const [mikaNeedsConfiguration, setMikaNeedsConfiguration] = useState(false);
  const [mikaCanConfigure, setMikaCanConfigure] = useState(true);
  const [runtimeError, setRuntimeError] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const hasWorkspace = workspaces.length > 0;

  useEffect(() => {
    if (!hasWorkspace) return;
    let live = true;
    fetch('/api/runtimes', { cache: 'no-store' }).then(async (response) => {
      if (!response.ok) throw new Error('运行时列表暂不可用');
      return response.json() as Promise<{ runtimes?: Runtime[] }>;
    }).then((body) => { if (live) {
      const rows = (body.runtimes || []).filter((row) => row.cli === 'dsh');
      setRuntimes(rows);
      setSelectedRuntimeId(rows.find((row) => row.mine && row.chat_execution_ready)?.id || 0);
    } })
      .catch(() => { if (live) setRuntimeError('运行时列表暂不可用，可稍后连接'); });
    if (workspaceId) fetch(`/api/me/onboarding/mika?workspace_id=${workspaceId}`, { cache: 'no-store' })
      .then(async (response) => response.ok ? response.json() : { available: false })
      .then((body) => { if (live) {
        setMikaAvailable(body.available === true);
        setMikaNeedsConfiguration(body.needs_configuration === true);
        setMikaCanConfigure(body.can_configure !== false);
      } })
      .catch(() => {});
    return () => { live = false; };
  }, [hasWorkspace, workspaceId]);

  const saveQuestionnaire = async () => {
    const response = await fetch('/api/me/onboarding', {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ questionnaire: {
        version: 2, role: role.trim(), role_skipped: !role.trim(),
        use_case: useCase.trim() ? [useCase.trim()] : [], use_case_skipped: !useCase.trim(),
        source: [], source_skipped: true,
      } }),
    });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || '保存引导信息失败');
  };

  const saveProgress = async () => {
    if (busy) return;
    setBusy(true); setError('');
    try { await saveQuestionnaire(); setSaved(true); }
    catch (cause) { setError(cause instanceof Error ? cause.message : '保存引导信息失败'); }
    finally { setBusy(false); }
  };

  const createWorkspace = async () => {
    if (!workspaceName.trim() || busy) return;
    setBusy(true); setError('');
    try {
      await saveQuestionnaire();
      const response = await fetch('/api/workspaces', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: workspaceName.trim() }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok || !body.workspace?.id) throw new Error(body.detail || '创建工作区失败');
      onFinished(user, body.workspace.id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : '创建工作区失败'); }
    finally { setBusy(false); }
  };

  const finish = async () => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      await saveQuestionnaire();
      const response = await fetch('/api/me/onboarding/complete', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ workspace_id: workspaceId, completion_path: 'runtime_skipped' }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok || !body.onboarded_at) throw new Error(body.detail || '完成引导失败');
      onFinished(body);
    } catch (cause) { setError(cause instanceof Error ? cause.message : '完成引导失败'); }
    finally { setBusy(false); }
  };

  const startMika = async () => {
    if (busy || !workspaceId || (!mikaAvailable && !selectedRuntimeId)) return;
    setBusy(true); setError('');
    try {
      await saveQuestionnaire();
      const response = await fetch('/api/me/onboarding/mika', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ workspace_id: workspaceId, runtime_id: selectedRuntimeId,
          language: user.language?.startsWith('en') ? 'en' : 'zh' }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok || !body.conversation_id || !body.user?.onboarded_at) {
        throw new Error(body.detail || '打开 Mika 会话失败');
      }
      onFinished(body.user, undefined, body.conversation_id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : '打开 Mika 会话失败'); }
    finally { setBusy(false); }
  };

  return <main className="onboarding-shell">
    <div className="onboarding-card">
      <header className="onboarding-head"><span className="onboarding-mark"><Sparkles size={19} /></span>
        <div><small>AGENTFLOW · 首次使用</small><h1>{uiText('欢迎，', 'Welcome, ')}{user.name}</h1>
          <p>设置你的工作空间，之后随时可以添加 Agent 和运行时。</p></div>
      </header>
      <div className="onboarding-progress" aria-label="引导进度"><span className="is-done">1 认识你</span><span className={hasWorkspace ? 'is-done' : 'is-current'}>2 工作区</span><span className={hasWorkspace ? 'is-current' : ''}>3 开始使用</span></div>
      <section className="onboarding-section"><h2>{uiText('你主要想用它做什么？', 'What do you want to do?')}</h2>
        <p>可留空。点击“保存进度”后，刷新页面也能继续。</p>
        <div className="onboarding-fields"><label>你的角色<input maxLength={200} value={role} onChange={(event) => { setRole(event.target.value); setSaved(false); }} placeholder="例如：开发者、项目负责人" /></label>
          <label>首要用途<input maxLength={100} value={useCase} onChange={(event) => { setUseCase(event.target.value); setSaved(false); }} placeholder="例如：任务编排、协作开发" /></label></div>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void saveProgress()}>保存进度</button>
        {saved && <span className="onboarding-saved" role="status">{uiText('已保存', 'Saved')}</span>}
      </section>
      <section className="onboarding-section"><h2><Boxes size={18} /> {uiText('工作区', 'Workspace')}</h2>
        {hasWorkspace ? <p>已加入 <strong>{workspaces.find((row) => row.id === workspaceId)?.name || workspaces[0].name}</strong>。可以直接开始使用。</p>
          : <><p>创建工作区，或接受已有工作区的邀请。</p>
            {!creationDisabled && <div className="onboarding-create"><input aria-label={uiText('工作区名称', 'Workspace name')} maxLength={100} value={workspaceName}
              onChange={(event) => setWorkspaceName(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void createWorkspace(); }} placeholder={uiText('工作区名称', 'Workspace name')} />
              <button type="button" className="btn btn-primary" disabled={busy || !workspaceName.trim()} onClick={() => void createWorkspace()}>创建工作区</button></div>}
            <button type="button" className="btn btn-ghost" onClick={() => setInvitesOpen(true)}><Mail size={15} /> 查看邀请</button></>}
      </section>
      {hasWorkspace && <section className="onboarding-section"><h2>{uiText('运行时', 'Runtime')}</h2>
        {mikaAvailable ? <p>工作区的 Mika 已连接 DSh。你可以直接开启自己的私有会话。</p>
          : mikaNeedsConfiguration && !mikaCanConfigure
          ? <p>工作区 Mika 需要重新连接 DSh。请 Mika 的拥有者或管理员完成配置。</p>
          : runtimes.some((row) => row.mine && row.chat_execution_ready)
          ? <label className="onboarding-runtime-select">选择用于 Mika 的运行时
            <select value={selectedRuntimeId} onChange={(event) => setSelectedRuntimeId(Number(event.target.value))}>
              {runtimes.filter((row) => row.mine && row.chat_execution_ready).map((row) =>
                <option key={row.id} value={row.id}>{row.display_name}</option>)}</select></label>
          : <p>目前没有你的在线 DSh。可以先进入工作台，稍后在“运行时”页连接 DSh。</p>}
        {runtimeError && <p role="status">{runtimeError}</p>}
      </section>}
      {error && <p className="onboarding-error" role="alert">{error}</p>}
      <footer className="onboarding-footer"><span>引导进度保存在你的账号中</span>
        {hasWorkspace && <div className="onboarding-actions">
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void finish()}>稍后连接，进入工作台</button>
          {(mikaAvailable || (mikaCanConfigure && selectedRuntimeId > 0)) && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void startMika()}>
            {busy ? '正在打开…' : '与 Mika 开始对话'} <ArrowRight size={16} /></button>}</div>}</footer>
    </div>
    {invitesOpen && <WorkspaceInvitationsDialog onClose={() => setInvitesOpen(false)}
      onAccepted={(id) => { setInvitesOpen(false); onFinished(user, id); }} />}
  </main>;
}
