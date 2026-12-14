import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Check, Mail, X } from 'lucide-react';

interface Invitation {
  id: string;
  workspace_id: number;
  workspace_name?: string;
  inviter_name?: string;
  invitee_email: string;
  role: 'admin' | 'member';
  expires_at: string;
}

export default function WorkspaceInvitationsDialog({
  onClose, onAccepted,
}: { onClose: () => void; onAccepted: (workspaceId: number) => void }) {
  const uiText = useTranslation();
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch('/api/invitations');
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '邀请列表加载失败');
      setInvitations(Array.isArray(body.invitations) ? body.invitations : []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '邀请列表加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { void refresh(); }, []);

  const settle = async (invitation: Invitation, action: 'accept' | 'decline') => {
    setBusy(invitation.id);
    setError(null);
    try {
      const response = await fetch(`/api/invitations/${invitation.id}/${action}`, { method: 'POST' });
      const body = response.status === 204 ? {} : await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '邀请操作失败');
      if (action === 'accept') onAccepted(invitation.workspace_id);
      else await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '邀请操作失败');
    } finally {
      setBusy(null);
    }
  };

  return <div className="modal-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <section className="modal-surface workspace-member-dialog" role="dialog" aria-modal="true"
      aria-labelledby="workspace-invitations-title">
      <header className="workspace-member-dialog__header">
        <div className="workspace-member-dialog__title-icon"><Mail size={18} /></div>
        <div className="workspace-member-dialog__heading">
          <h2 id="workspace-invitations-title">{uiText('工作区邀请', 'Workspace invitations')}</h2>
          <p>确认后即可加入对应工作区</p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭邀请列表" onClick={onClose}>
          <X size={17} />
        </button>
      </header>
      {error && <p className="workspace-member-dialog__error" role="alert">{error}</p>}
      <section className="workspace-member-dialog__roster" aria-label="收到的工作区邀请">
        {loading ? <p className="workspace-member-dialog__empty">正在读取邀请…</p>
          : invitations.length === 0 ? <p className="workspace-member-dialog__empty">当前没有待处理邀请</p>
            : invitations.map((invitation) => <div className="workspace-member-dialog__member" key={invitation.id}>
              <div className="workspace-member-dialog__avatar"><Mail size={14} /></div>
              <div className="workspace-member-dialog__identity">
                <strong>{invitation.workspace_name || '工作区'}</strong>
                <span>{invitation.inviter_name || '工作区管理员'} 邀请你成为{invitation.role === 'admin' ? uiText('管理员', 'Admin') : uiText('成员', 'Members')} · {invitation.invitee_email}</span>
              </div>
              <button type="button" className="btn btn-primary btn-sm" disabled={busy !== null}
                onClick={() => void settle(invitation, 'accept')} aria-label={`接受 ${invitation.workspace_name || '工作区'} 邀请`}>
                <Check size={14} /> 接受
              </button>
              <button type="button" className="btn btn-ghost btn-sm" disabled={busy !== null}
                onClick={() => void settle(invitation, 'decline')} aria-label={`拒绝 ${invitation.workspace_name || '工作区'} 邀请`}>
                {uiText('拒绝', 'Reject')}
              </button>
            </div>)}
      </section>
    </section>
  </div>;
}
