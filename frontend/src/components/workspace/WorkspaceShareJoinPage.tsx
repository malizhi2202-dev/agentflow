import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { ArrowRight, Link2, LoaderCircle, Users } from 'lucide-react';
import '../../styles/workspace-share-join.css';

interface SharePreview {
  workspace_name: string;
  workspace_slug: string;
  creator_name: string;
  role: 'admin' | 'member';
}

interface JoinUser { id: string; name: string; }

export default function WorkspaceShareJoinPage({
  currentUser, onJoined,
}: { currentUser: JoinUser | null; onJoined?: () => void }) {
  const uiText = useTranslation();
  const code = new URLSearchParams(window.location.search).get('code') || '';
  const [preview, setPreview] = useState<SharePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    if (!/^[0-9a-f]{24}$/.test(code)) {
      setError('链接无效或已过期');
      setLoading(false);
      return () => { cancelled = true; };
    }
    fetch(`/api/share-links/${encodeURIComponent(code)}`)
      .then(async (response) => {
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || '链接无效或已过期');
        if (!cancelled) setPreview(body as SharePreview);
      })
      .catch(() => { if (!cancelled) setError('链接无效或已过期'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [code]);

  const continueToLogin = () => {
    sessionStorage.setItem('agentflow:auth-return-to', `${window.location.pathname}${window.location.search}`);
    window.location.assign('/');
  };

  const join = async () => {
    if (!currentUser || !code) return;
    setJoining(true);
    setError('');
    try {
      const response = await fetch('/api/share-links/join', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '加入工作区失败');
      if (!Number.isInteger(body.workspace_id) || body.workspace_id <= 0) {
        throw new Error('服务端未返回有效工作区');
      }
      localStorage.setItem(`agentflow:workspace:${currentUser.id}`, String(body.workspace_id));
      if (onJoined) onJoined();
      else window.location.replace('/');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '加入工作区失败');
    } finally {
      setJoining(false);
    }
  };

  return <main className="workspace-share-join">
    <section className="workspace-share-join__card">
      <div className="workspace-share-join__mark"><Link2 size={22} /></div>
      {loading ? <div className="workspace-share-join__state"><LoaderCircle className="workspace-share-join__spin" size={24} />正在读取邀请…</div>
        : error && !preview ? <div className="workspace-share-join__state" role="alert">{error}</div>
          : preview ? <>
            <p className="workspace-share-join__eyebrow">{uiText('工作区邀请', 'Workspace invitations')}</p>
            <h1>{uiText('加入', 'Join')}{preview.workspace_name}</h1>
            <p className="workspace-share-join__description">
              {preview.creator_name || '工作区成员'}邀请你加入此工作区
            </p>
            <div className="workspace-share-join__role"><Users size={16} />
              将以{preview.role === 'admin' ? uiText('管理员', 'Admin') : uiText('成员', 'Members')}身份加入
            </div>
            {error && <p className="workspace-share-join__error" role="alert">{error}</p>}
            {currentUser ? <button type="button" className="workspace-share-join__action"
              disabled={joining} onClick={() => void join()}>
              {joining ? '正在加入…' : '加入工作区'} <ArrowRight size={17} />
            </button> : <button type="button" className="workspace-share-join__action"
              onClick={continueToLogin}>登录后加入 <ArrowRight size={17} />
            </button>}
          </> : null}
    </section>
  </main>;
}
