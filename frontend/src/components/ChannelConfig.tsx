import { useTranslation } from '../language';
import { useState, useEffect } from 'react';
import { Plus, Wifi, WifiOff, RefreshCw, Trash2, QrCode } from 'lucide-react';
import QrScanModal from './QrScanModal';

interface ChannelBinding {
  id: number;
  external_user_id: string;
  user_id?: string | null;
  target_available?: boolean;
  status: 'pending' | 'bound' | 'revoked' | string;
}

interface BindingTarget {
  id: string;
  name: string;
}

async function readChannelApi(response: Response): Promise<any> {
  let body: any;
  try {
    body = await response.json();
  } catch {
    body = {};
  }
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : `请求失败 (${response.status})`);
  }
  return body;
}

const CHANNEL_META: Record<string, { label: string; icon: string; fields: { key: string; label: string; type: string; placeholder: string }[] }> = {
  wechat: { label: '微信', icon: '💬', fields: [] },
  feishu: {
    label: '飞书', icon: '🐦',
    fields: [
      { key: 'app_id', label: 'App ID', type: 'text', placeholder: 'cli_xxx...' },
      { key: 'app_secret', label: 'App Secret', type: 'password', placeholder: '飞书应用凭证（用于发送消息）' },
      { key: 'encrypt_key', label: 'Encrypt Key', type: 'password', placeholder: '飞书事件订阅加密密钥（用于回调验签）' },
      { key: 'verification_token', label: 'Verification Token', type: 'password', placeholder: '飞书事件订阅验证 Token（用于 URL challenge）' },
    ],
  },
  dingtalk: {
    label: '钉钉', icon: '📌',
    fields: [
      { key: 'webhook_url', label: 'Webhook URL', type: 'text', placeholder: 'https://oapi.dingtalk.com/robot/send?access_token=xxx' },
    ],
  },
  slack: {
    label: 'Slack', icon: '💬',
    fields: [
      { key: 'bot_token', label: 'Bot Token', type: 'password', placeholder: 'xoxb-...' },
      { key: 'signing_secret', label: 'Signing Secret', type: 'password', placeholder: 'slack signing secret' },
    ],
  },
  telegram: {
    label: 'Telegram', icon: '📱',
    fields: [
      { key: 'bot_token', label: 'Bot Token', type: 'password', placeholder: '123456:ABC-DEF...' },
      { key: 'webhook_secret', label: 'Webhook Secret Token', type: 'password', placeholder: '与 setWebhook 的 secret_token 完全一致' },
    ],
  },
  smtp_email: {
    label: 'SMTP 邮件', icon: '📧',
    fields: [
      { key: 'smtp_host', label: 'SMTP 服务器', type: 'text', placeholder: 'smtp.example.com' },
      { key: 'smtp_port', label: '端口', type: 'number', placeholder: '587' },
      { key: 'smtp_user', label: '用户名', type: 'text', placeholder: 'user@example.com' },
      { key: 'smtp_password', label: '密码', type: 'password', placeholder: '邮箱密码/SMTP授权码' },
      { key: 'from_addr', label: '发件地址', type: 'text', placeholder: 'user@example.com' },
      { key: 'to_addr', label: '收件地址', type: 'text', placeholder: 'recipient@example.com' },
    ],
  },
};

const CHANNEL_TYPES = Object.keys(CHANNEL_META).filter(key => key !== 'wechat');
const STATUS_COLORS: Record<string, string> = {
  draft: 'var(--text-dim)',
  active: '#5cb878',
  error: 'var(--red)',
  disabled: 'var(--text-dim)',
};
const STATUS_ICONS: Record<string, any> = {
  active: Wifi,
  error: WifiOff,
  draft: RefreshCw,
  disabled: WifiOff,
};

interface ChannelConfigProps {
  agentId: number;
}

export default function ChannelConfigComponent({ agentId }: ChannelConfigProps) {
  const uiText = useTranslation();
  const [channels, setChannels] = useState<any[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<any>({ channel_type: 'feishu', credentials: {} });
  const [testing, setTesting] = useState<number | null>(null);
  const [showQrScan, setShowQrScan] = useState(false);
  const [qrScanChannelType, setQrScanChannelType] = useState('feishu');
  const [expandedBindingsId, setExpandedBindingsId] = useState<number | null>(null);
  const [bindingsByChannel, setBindingsByChannel] = useState<Record<number, ChannelBinding[]>>({});
  const [bindingTargetsByChannel, setBindingTargetsByChannel] = useState<Record<number, BindingTarget[]>>({});
  const [bindingLoadingId, setBindingLoadingId] = useState<number | null>(null);
  const [bindingActionIds, setBindingActionIds] = useState<Record<number, boolean>>({});
  const [bindingErrors, setBindingErrors] = useState<Record<number, string>>({});
  const [bindingNotices, setBindingNotices] = useState<Record<number, string>>({});
  const [expandedCredentialId, setExpandedCredentialId] = useState<number | null>(null);
  const [credentialValues, setCredentialValues] = useState<Record<number, Record<string, string>>>({});
  const [credentialSavingIds, setCredentialSavingIds] = useState<Record<number, boolean>>({});
  const [credentialErrors, setCredentialErrors] = useState<Record<number, string>>({});
  const [credentialNotices, setCredentialNotices] = useState<Record<number, string>>({});

  const loadChannels = () => {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/channels')
      .then(r => r.json())
      .then(d => { if (Array.isArray(d)) setChannels(d); })
      .catch(() => {});
  };

  useEffect(() => { loadChannels(); }, [agentId]);

  const saveChannel = () => {
    const url = '/api/agents/' + agentId + '/channels';
    const method = 'POST';
    fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channel_type: form.channel_type, credentials: form.credentials }),
    })
      .then(r => r.json())
      .then(d => {
        if (d.ok) {
          loadChannels();
          setShowForm(false);
          setForm({ channel_type: 'feishu', credentials: {} });
        }
      });
  };

  const deleteChannel = (chId: number) => {
    fetch('/api/agents/' + agentId + '/channels/' + chId, { method: 'DELETE' })
      .then(() => loadChannels());
  };

  const testChannel = (chId: number) => {
    setTesting(chId);
    fetch('/api/agents/' + agentId + '/channels/' + chId + '/test', { method: 'POST' })
      .then(r => r.json())
      .then(() => { loadChannels(); setTesting(null); })
      .catch(() => { setTesting(null); });
  };

  const toggleChannel = (ch: any) => {
    const newStatus = ch.status === 'disabled' ? (ch.channel_type === 'wechat' ? 'active' : 'draft') : 'disabled';
    fetch('/api/agents/' + agentId + '/channels/' + ch.id, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: newStatus }),
    })
      .then(r => r.json())
      .then(() => loadChannels());
  };

  const updateCredential = (key: string, value: string) => {
    setForm((f: any) => ({
      ...f,
      credentials: { ...f.credentials, [key]: value },
    }));
  };

  const callbackCredentialFields = (channelType: string) => {
    if (channelType === 'feishu' || channelType === 'lark') {
      return CHANNEL_META[channelType].fields.filter(field => ['encrypt_key', 'verification_token'].includes(field.key));
    }
    if (channelType === 'telegram') {
      return CHANNEL_META.telegram.fields.filter(field => field.key === 'webhook_secret');
    }
    return [];
  };

  const saveCallbackCredentials = async (channel: any) => {
    const values = credentialValues[channel.id] || {};
    const credential_updates = Object.fromEntries(
      callbackCredentialFields(channel.channel_type)
        .map(field => [field.key, values[field.key]?.trim() || ''] as const)
        .filter(([, value]) => value.length > 0),
    );
    if (!Object.keys(credential_updates).length) {
      setCredentialErrors(current => ({ ...current, [channel.id]: '至少填写一个要更新的回调凭证；留空字段保持原值' }));
      return;
    }

    setCredentialSavingIds(current => ({ ...current, [channel.id]: true }));
    setCredentialErrors(current => ({ ...current, [channel.id]: '' }));
    setCredentialNotices(current => ({ ...current, [channel.id]: '' }));
    try {
      await readChannelApi(await fetch(`/api/agents/${agentId}/channels/${channel.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential_updates }),
      }));
      setCredentialNotices(current => ({ ...current, [channel.id]: '凭证已更新，请重新测试渠道' }));
      setCredentialValues(current => ({ ...current, [channel.id]: {} }));
      setExpandedCredentialId(current => current === channel.id ? null : current);
      loadChannels();
    } catch (error) {
      setCredentialErrors(current => ({
        ...current,
        [channel.id]: error instanceof Error ? error.message : '更新凭证失败，请重试',
      }));
    } finally {
      setCredentialSavingIds(current => ({ ...current, [channel.id]: false }));
    }
  };

  const loadChannelBindings = async (channelId: number) => {
    setBindingLoadingId(channelId);
    setBindingErrors(current => ({ ...current, [channelId]: '' }));
    try {
      const base = `/api/agents/${agentId}/channels/${channelId}`;
      const [bindingResponse, targetResponse] = await Promise.all([
        fetch(`${base}/bindings`),
        fetch(`${base}/binding-targets`),
      ]);
      const [bindingData, targetData] = await Promise.all([
        readChannelApi(bindingResponse), readChannelApi(targetResponse),
      ]);
      const rows = Array.isArray(bindingData) ? bindingData as ChannelBinding[] : [];
      const targets = Array.isArray(targetData.users) ? targetData.users as BindingTarget[] : [];
      setBindingsByChannel(current => ({ ...current, [channelId]: rows }));
      setBindingTargetsByChannel(current => ({ ...current, [channelId]: targets }));
    } catch (error) {
      setBindingErrors(current => ({
        ...current,
        [channelId]: error instanceof Error ? error.message : '加载发信人绑定失败',
      }));
    } finally {
      setBindingLoadingId(current => current === channelId ? null : current);
    }
  };

  const toggleBindings = (channelId: number) => {
    if (expandedBindingsId === channelId) {
      setExpandedBindingsId(null);
      return;
    }
    setExpandedBindingsId(channelId);
    void loadChannelBindings(channelId);
  };

  const bindExternalUser = async (channelId: number, binding: ChannelBinding) => {
    const userId = bindingTargetsByChannel[channelId]?.[0]?.id;
    if (!userId) {
      setBindingErrors(current => ({ ...current, [channelId]: '当前账号不可用，无法完成本人绑定' }));
      return;
    }
    setBindingActionIds(current => ({ ...current, [binding.id]: true }));
    setBindingErrors(current => ({ ...current, [channelId]: '' }));
    setBindingNotices(current => ({ ...current, [channelId]: '' }));
    try {
      const base = `/api/agents/${agentId}/channels/${channelId}/bindings/${binding.id}`;
      await readChannelApi(await fetch(base, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId }),
      }));
      setBindingNotices(current => ({ ...current, [channelId]: '发信人已绑定' }));
      await loadChannelBindings(channelId);
    } catch (error) {
      setBindingErrors(current => ({
        ...current,
        [channelId]: error instanceof Error ? error.message : '绑定失败，请重试',
      }));
    } finally {
      setBindingActionIds(current => ({ ...current, [binding.id]: false }));
    }
  };

  const revokeExternalUser = async (channelId: number, binding: ChannelBinding) => {
    setBindingActionIds(current => ({ ...current, [binding.id]: true }));
    setBindingErrors(current => ({ ...current, [channelId]: '' }));
    setBindingNotices(current => ({ ...current, [channelId]: '' }));
    try {
      const base = `/api/agents/${agentId}/channels/${channelId}/bindings/${binding.id}`;
      await readChannelApi(await fetch(base, { method: 'DELETE' }));
      setBindingNotices(current => ({ ...current, [channelId]: '绑定已撤销' }));
      await loadChannelBindings(channelId);
    } catch (error) {
      setBindingErrors(current => ({
        ...current,
        [channelId]: error instanceof Error ? error.message : '撤销失败，请重试',
      }));
    } finally {
      setBindingActionIds(current => ({ ...current, [binding.id]: false }));
    }
  };

  const currentMeta = CHANNEL_META[form.channel_type] || CHANNEL_META['feishu'];
  const inp: React.CSSProperties = { width: '100%', padding: '6px', background: 'var(--bg-input)', color: 'var(--color-text)', border: '1px solid var(--border)', borderRadius: 4, fontSize: 11, boxSizing: 'border-box' };
  const lbl: React.CSSProperties = { fontSize: 10, fontWeight: 500, color: 'var(--text-dim)', display: 'block', marginBottom: 2 };

  return (
    <div>
      <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text)', marginBottom: 10 }}>📡 渠道接入</div>

      {channels.map(ch => {
        const meta = CHANNEL_META[ch.channel_type];
        const StatusIcon = STATUS_ICONS[ch.status] || RefreshCw;
        return (
          <div key={ch.id} style={{ marginBottom: 7 }}>
            <div style={{
              display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, padding: '8px 12px',
              background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 6,
            }}>
              <span style={{ fontSize: 18 }}>{meta?.icon || '🔌'}</span>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 12, color: 'var(--color-text)', fontWeight: 500 }}>
                  {meta?.label || ch.channel_type}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <StatusIcon size={10} style={{ color: STATUS_COLORS[ch.status] }} />
                  <span style={{ fontSize: 9, color: STATUS_COLORS[ch.status] }}>
                    {ch.status === 'active' ? '已连接' : ch.status === 'error' ? uiText('连接失败', 'Connection failed') : ch.status === 'disabled' ? uiText('已禁用', 'Disabled') : uiText('草稿', 'Draft')}
                  </span>
                  {ch.webhook_uuid && ['feishu', 'lark', 'slack', 'telegram'].includes(ch.channel_type) && (
                    <button onClick={() => {
                      const url = `${window.location.origin}/api/channels/${ch.channel_type}/callback/${ch.webhook_uuid}`;
                      void navigator.clipboard?.writeText(url);
                    }}
                      style={{ padding: '2px 6px', fontSize: 9, background: 'none', border: '1px solid var(--border)', borderRadius: 3, cursor: 'pointer', color: 'var(--text-secondary)' }}>
                      复制回调地址
                    </button>
                  )}
                </div>
              </div>
              {['wechat', 'feishu', 'lark', 'slack', 'telegram'].includes(ch.channel_type) && (
                <button onClick={() => toggleBindings(ch.id)}
                  aria-expanded={expandedBindingsId === ch.id}
                  style={{ padding: '4px 8px', fontSize: 10, background: expandedBindingsId === ch.id ? 'var(--color-primary)' : 'none', color: expandedBindingsId === ch.id ? '#fff' : 'var(--text-secondary)', border: '1px solid var(--border)', borderRadius: 4, cursor: 'pointer' }}>
                  发信人绑定
                </button>
              )}
              {callbackCredentialFields(ch.channel_type).length > 0 && (
                <button onClick={() => {
                  setCredentialErrors(current => ({ ...current, [ch.id]: '' }));
                  setExpandedCredentialId(current => current === ch.id ? null : ch.id);
                }}
                  aria-expanded={expandedCredentialId === ch.id}
                  style={{ padding: '4px 8px', fontSize: 10, background: expandedCredentialId === ch.id ? 'var(--color-primary)' : 'none', color: expandedCredentialId === ch.id ? '#fff' : 'var(--text-secondary)', border: '1px solid var(--border)', borderRadius: 4, cursor: 'pointer' }}>
                  更新凭证
                </button>
              )}
              <button onClick={() => testChannel(ch.id)} disabled={testing === ch.id}
                style={{ padding: '2px 8px', fontSize: 10, background: 'none', border: '1px solid var(--border)', borderRadius: 3, cursor: 'pointer', color: 'var(--text-secondary)' }}>
                {testing === ch.id ? '...' : uiText('测试', 'Test')}
              </button>
              <button onClick={() => toggleChannel(ch)}
                style={{ padding: '2px 8px', fontSize: 10, background: 'none', border: '1px solid var(--border)', borderRadius: 3, cursor: 'pointer', color: ch.status === 'disabled' ? '#5cb878' : 'var(--text-dim)' }}>
                {ch.status === 'disabled' ? uiText('启用', 'Enable') : uiText('禁用', 'Disable')}
              </button>
              <button onClick={() => deleteChannel(ch.id)}
                style={{ padding: '2px 4px', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--red)', fontSize: 10 }}>
                <Trash2 size={12} />
              </button>
            </div>
            {ch.channel_type === 'wechat' && ch.status === 'active' && (
              <div style={{ fontSize: 12, lineHeight: 1.6, padding: '6px 10px', color: 'var(--text-secondary)' }}>
                仅支持微信私聊文字。先发一条消息，再在「发信人绑定」确认本人，之后重新发送。
              </div>
            )}
            {expandedBindingsId === ch.id && (
              <section aria-label={`${meta?.label || ch.channel_type} 发信人绑定`}
                style={{ padding: '10px 12px', marginTop: 5, background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 6 }}>
                <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--color-text)', marginBottom: 5 }}>外部发信人</div>
                <div style={{ fontSize: 10, lineHeight: 1.5, color: 'var(--text-dim)', marginBottom: 8 }}>
                  首条已验签消息只登记待绑定身份，不会触发 Agent。绑定后，该外部账号将以当前登录用户的权限调用此 Agent；只绑定你本人控制的外部账号。多用户映射需由对应用户本人完成一次性配对，当前尚未开放。
                </div>
                {bindingLoadingId === ch.id ? (
                  <div role="status" style={{ fontSize: 10, color: 'var(--text-dim)' }}>正在加载绑定…</div>
                ) : bindingErrors[ch.id] ? null : (
                  (bindingsByChannel[ch.id] || []).length === 0 ? (
                    <div style={{ fontSize: 10, color: 'var(--text-dim)' }}>
                      暂无发信人。让用户通过已配置的渠道回调发一条签名消息，首次消息会出现在这里待绑定。
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gap: 6 }}>
                      {(bindingsByChannel[ch.id] || []).map(binding => {
                        const targets = bindingTargetsByChannel[ch.id] || [];
                        const target = targets.find(row => row.id === binding.user_id);
                        const canBind = binding.status === 'pending' || binding.status === 'revoked';
                        const bindingBusy = Boolean(bindingActionIds[binding.id]);
                        return (
                          <div key={binding.id} data-testid={`channel-binding-${binding.id}`}
                            style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 7, padding: '7px 8px', border: '1px solid var(--border)', borderRadius: 5 }}>
                            <span style={{ fontSize: 10, color: 'var(--color-text)', minWidth: 120 }}>
                              发信人 <code>{binding.external_user_id}</code>
                            </span>
                            <span style={{ fontSize: 9, color: binding.status === 'bound'
                              ? binding.target_available === false ? 'var(--red)' : '#5cb878'
                              : binding.status === 'pending' ? '#d99a2b' : 'var(--text-dim)' }}>
                              {binding.status === 'bound'
                                ? binding.target_available === false
                                  ? '已绑定 · 当前不可用'
                                  : `已绑定 · ${target?.name || '当前账号'}`
                                : binding.status === 'pending' ? '待绑定' : uiText('已撤销', 'Revoked')}
                            </span>
                            {canBind && (
                              <>
                                {targets.length > 0 ? (
                                  <span style={{ fontSize: 9, color: 'var(--text-dim)' }}>
                                    绑定到本人：{targets[0].name}
                                  </span>
                                ) : (
                                  <span style={{ fontSize: 9, color: 'var(--text-dim)' }}>当前登录账号未启用，暂时无法完成本人绑定</span>
                                )}
                                <button onClick={() => void bindExternalUser(ch.id, binding)}
                                  disabled={!targets.length || bindingBusy}
                                  style={{ padding: '4px 8px', fontSize: 9, border: '1px solid var(--border)', borderRadius: 4, cursor: !targets.length || bindingBusy ? 'not-allowed' : 'pointer', color: 'var(--text-secondary)' }}>
                                  {bindingBusy ? uiText('处理中…', 'Processing…') : binding.status === 'revoked' ? '重新绑定到本人' : '绑定到本人'}
                                </button>
                              </>
                            )}
                            {binding.status === 'bound' && (
                              <button onClick={() => void revokeExternalUser(ch.id, binding)}
                                disabled={bindingBusy}
                                style={{ padding: '4px 8px', fontSize: 9, border: '1px solid var(--border)', borderRadius: 4, cursor: bindingBusy ? 'not-allowed' : 'pointer', color: 'var(--red)' }}>
                                {bindingBusy ? uiText('处理中…', 'Processing…') : '撤销绑定'}
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )
                )}
                {!bindingLoadingId && bindingTargetsByChannel[ch.id]?.length === 0 && (
                  <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 7 }}>
                    当前登录账号不可用；请确认账号处于启用状态。只可绑定本人控制的外部账号。
                  </div>
                )}
                {bindingNotices[ch.id] && <div role="status" style={{ fontSize: 10, color: '#5cb878', marginTop: 7 }}>{bindingNotices[ch.id]}</div>}
                {bindingErrors[ch.id] && bindingLoadingId !== ch.id && <div role="alert" style={{ fontSize: 10, color: 'var(--red)', marginTop: 7 }}>{bindingErrors[ch.id]}</div>}
              </section>
            )}
            {expandedCredentialId === ch.id && (
              <section aria-label={`${meta?.label || ch.channel_type} 回调凭证更新`}
                style={{ padding: '10px 12px', marginTop: 5, background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 6 }}>
                <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--color-text)', marginBottom: 5 }}>更新回调凭证</div>
                <div style={{ fontSize: 10, lineHeight: 1.5, color: 'var(--text-dim)', marginBottom: 8 }}>
                  已保存的密钥不会回显。只填写需要替换的字段，留空表示保持原值；保存后渠道会回到草稿状态，需要重新测试。
                </div>
                {callbackCredentialFields(ch.channel_type).map(field => (
                  <div key={field.key} style={{ marginBottom: 7 }}>
                    <label style={lbl}>{field.label}</label>
                    <input
                      type={field.type}
                      value={credentialValues[ch.id]?.[field.key] || ''}
                      onChange={event => setCredentialValues(current => ({
                        ...current,
                        [ch.id]: { ...current[ch.id], [field.key]: event.target.value },
                      }))}
                      placeholder="留空保持原值"
                      autoComplete="new-password"
                      style={inp}
                    />
                  </div>
                ))}
                {credentialErrors[ch.id] && <div role="alert" style={{ fontSize: 10, color: 'var(--red)', marginBottom: 7 }}>{credentialErrors[ch.id]}</div>}
                {credentialNotices[ch.id] && <div role="status" style={{ fontSize: 10, color: '#5cb878', marginBottom: 7 }}>{credentialNotices[ch.id]}</div>}
                <div style={{ display: 'flex', gap: 8 }}>
                  <button onClick={() => void saveCallbackCredentials(ch)} disabled={Boolean(credentialSavingIds[ch.id])}
                    style={{ padding: '6px 10px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 4, cursor: credentialSavingIds[ch.id] ? 'wait' : 'pointer', fontSize: 10 }}>
                    {credentialSavingIds[ch.id] ? uiText('保存中…', 'Saving…') : '保存凭证并重新测试'}
                  </button>
                  <button onClick={() => {
                    setExpandedCredentialId(null);
                    setCredentialValues(current => ({ ...current, [ch.id]: {} }));
                    setCredentialErrors(current => ({ ...current, [ch.id]: '' }));
                  }}
                    style={{ padding: '6px 10px', background: 'none', border: '1px solid var(--border)', borderRadius: 4, cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 10 }}>
                    {uiText('取消', 'Cancel')}
                  </button>
                </div>
              </section>
            )}
            {credentialNotices[ch.id] && expandedCredentialId !== ch.id && (
              <div role="status" style={{ fontSize: 10, color: '#5cb878', marginTop: 5 }}>{credentialNotices[ch.id]}</div>
            )}
          </div>
        );
      })}

      {!showForm && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <button onClick={() => setShowForm(true)} style={{
            display: 'flex', alignItems: 'center', gap: 4, padding: '8px 12px',
            background: 'none', border: '1px dashed var(--border)', borderRadius: 6,
            cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 11, flex: 1,
          }}>
            <Plus size={14} /> 添加渠道
          </button>
          <button onClick={() => { setQrScanChannelType('feishu'); setShowQrScan(true); }} style={{
            display: 'flex', alignItems: 'center', gap: 4, padding: '8px 12px',
            background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 6,
            cursor: 'pointer', fontSize: 11,
          }}>
            <QrCode size={14} /> 扫码接入飞书
          </button>
          <button onClick={() => { setQrScanChannelType('dingtalk'); setShowQrScan(true); }} style={{
            display: 'flex', alignItems: 'center', gap: 4, padding: '8px 12px',
            background: 'var(--bg-card)', color: 'var(--blue)', border: '1px solid var(--blue)', borderRadius: 6,
            cursor: 'pointer', fontSize: 11,
          }}>
            <QrCode size={14} /> 扫码接入钉钉
          </button>
          <button onClick={() => { setQrScanChannelType('wechat'); setShowQrScan(true); }} style={{
            display: 'flex', alignItems: 'center', gap: 4, padding: '8px 12px',
            background: '#087e50', color: '#fff', border: 'none', borderRadius: 6,
            cursor: 'pointer', fontSize: 11,
          }}>
            <QrCode size={14} /> {uiText('扫码接入微信', 'Scan to connect WeChat')}
          </button>
        </div>
      )}

      {showForm && (
        <div style={{ padding: 12, background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 6 }}>
          <div style={{ marginBottom: 8 }}>
            <label style={lbl}>渠道类型</label>
            <select value={form.channel_type} onChange={e => setForm({ channel_type: e.target.value, credentials: {} })} style={inp}>
              {CHANNEL_TYPES.map(t => (
                <option key={t} value={t}>{CHANNEL_META[t].icon} {CHANNEL_META[t].label}</option>
              ))}
            </select>
          </div>

          {currentMeta.fields.map(f => (
            <div key={f.key} style={{ marginBottom: 6 }}>
              <label style={lbl}>{f.label}</label>
              <input
                type={f.type}
                value={form.credentials[f.key] || ''}
                onChange={e => updateCredential(f.key, e.target.value)}
                placeholder={f.placeholder}
                style={inp}
              />
            </div>
          ))}

          {form.channel_type === 'feishu' && (
            <div style={{ fontSize: 10, lineHeight: 1.5, color: 'var(--text-dim)', marginTop: 4 }}>
              Encrypt Key 用于普通事件回调验签；Verification Token 用于飞书 URL 校验。未配置对应值时，服务端会拒绝相关回调。
            </div>
          )}
          {form.channel_type === 'telegram' && (
            <div style={{ fontSize: 10, lineHeight: 1.5, color: 'var(--text-dim)', marginTop: 4 }}>
              保存后复制渠道卡片上的回调地址，再在 Telegram Bot API 的 setWebhook 中设置该 URL 和相同的 secret_token。服务端校验 X-Telegram-Bot-Api-Secret-Token，按 update_id 持久去重；请勿把 Webhook Secret Token 分享给其他人。
            </div>
          )}

          <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
            <button onClick={saveChannel} style={{
              padding: '6px 16px', background: 'var(--color-primary)', color: '#fff',
              border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 11,
            }}>{uiText('保存', 'Save')}</button>
            <button onClick={() => { setShowForm(false); setForm({ channel_type: 'feishu', credentials: {} }); }} style={{
              padding: '6px 12px', background: 'none', border: '1px solid var(--border)',
              borderRadius: 4, cursor: 'pointer', fontSize: 11, color: 'var(--text-secondary)',
            }}>{uiText('取消', 'Cancel')}</button>
          </div>
        </div>
      )}

      {showQrScan && (
        <QrScanModal
          channelType={qrScanChannelType}
          agentId={agentId}
          onSuccess={() => {
            loadChannels();
            setShowQrScan(false);
          }}
          onClose={() => setShowQrScan(false)}
          onManualEntry={() => {
            setShowQrScan(false);
            setShowForm(true);
            setForm({ channel_type: qrScanChannelType, credentials: {} });
          }}
        />
      )}
    </div>
  );
}
