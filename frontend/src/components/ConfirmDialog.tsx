import { useTranslation } from '../language';
interface Props { open: boolean; title: string; message: string; onConfirm: () => void; onCancel: () => void; danger?: boolean; }

export default function ConfirmDialog({ open, title, message, onConfirm, onCancel, danger }: Props) {
  const uiText = useTranslation();
  if (!open) return null;
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(0,0,0,0.5)', animation: 'slide-in var(--fast) var(--ease)' }}
      onClick={onCancel} role="dialog" aria-modal="true" aria-label={title}>
      <div style={{ background: 'var(--bg-card)', border: '1px solid var(--border-strong)', borderRadius: 'var(--r-lg)', padding: '20px 24px', maxWidth: 420, width: '90%', boxShadow: 'var(--shadow-md)' }}
        onClick={e => e.stopPropagation()}>
        <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>{title}</h3>
        <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 20, lineHeight: 1.6 }}>{message}</p>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onCancel}>{uiText('取消', 'Cancel')}</button>
          <button className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} onClick={onConfirm} autoFocus>
            {uiText('确定', 'OK')}
          </button>
        </div>
      </div>
    </div>
  );
}
