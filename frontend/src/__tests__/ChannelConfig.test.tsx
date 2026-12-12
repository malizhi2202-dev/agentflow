import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import ChannelConfigComponent from '../components/ChannelConfig';
import { flushImmediateEffects } from './flush-immediate-effects';

globalThis.fetch = vi.fn();
const mockFetch = globalThis.fetch as any;

async function renderChannelConfig() {
  render(<ChannelConfigComponent agentId={1} />);
  await flushImmediateEffects(mockFetch);
}

describe('ChannelConfig', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockFetch.mockResolvedValue({ json: async () => [] });
  });

  it('renders the WeChat QR locally without a manual credential form', async () => {
    await renderChannelConfig();
    mockFetch.mockResolvedValueOnce({ ok: true, json: async () => ({
      qr_url: 'https://example.invalid/qr', device_code: 'local', expires_in: 300,
    }) });
    fireEvent.click(screen.getByRole('button', { name: /扫码接入微信/ }));
    expect(await screen.findByTitle('扫码接入微信')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith('/api/channels/wechat/oauth/start',
      expect.objectContaining({ body: JSON.stringify({ agent_id: 1 }) }));
    expect(screen.queryByText(/手动填写/)).toBeNull();
  });

  // FT-17: 渲染标题
  it('renders channel config title', async () => {
    await renderChannelConfig();
    expect(screen.getByText('📡 渠道接入')).toBeInTheDocument();
  });

  // FT-18: 添加渠道按钮
  it('has add channel button', async () => {
    await renderChannelConfig();
    expect(screen.getByText('添加渠道')).toBeInTheDocument();
  });

  // FT-19: 展开渠道表单
  it('opens form when clicking add channel', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    expect(screen.getByText('渠道类型')).toBeInTheDocument();
    expect(screen.getByText('保存')).toBeInTheDocument();
    expect(screen.getByText('取消')).toBeInTheDocument();
  });

  // FT-20: 渠道类型选择器包含所有 5 种
  it('shows all 5 channel types in selector', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    const select = screen.getByRole('combobox') as HTMLSelectElement;
    const options = Array.from(select.options).map(o => o.value);
    expect(options).toContain('feishu');
    expect(options).toContain('dingtalk');
    expect(options).toContain('slack');
    expect(options).toContain('telegram');
    expect(options).toContain('smtp_email');
    expect(options.length).toBe(5);
  });

  // FT-21: 飞书表单字段
  it('shows feishu form fields', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    expect(screen.getByText('App ID')).toBeInTheDocument();
    expect(screen.getByText('App Secret')).toBeInTheDocument();
    expect(screen.getByText('Encrypt Key')).toBeInTheDocument();
    expect(screen.getByText('Verification Token')).toBeInTheDocument();
    expect(screen.getByText(/普通事件回调验签/)).toBeInTheDocument();
  });

  it('shows Telegram webhook secret and setup instructions', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'telegram' } });
    expect(screen.getByText('Webhook Secret Token')).toBeInTheDocument();
    expect(screen.getByText(/setWebhook/)).toBeInTheDocument();
    expect(screen.getByText(/update_id 持久去重/)).toBeInTheDocument();
  });

  // FT-22: 切换渠道类型 → 表单字段变化
  it('shows SMTP fields when switching to email', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    const select = screen.getByRole('combobox');
    fireEvent.change(select, { target: { value: 'smtp_email' } });
    expect(screen.getByText('SMTP 服务器')).toBeInTheDocument();
    expect(screen.getByText('端口')).toBeInTheDocument();
    expect(screen.getByText('发件地址')).toBeInTheDocument();
  });

  // FT-23: 取消按钮关闭表单
  it('closes form on cancel', async () => {
    await renderChannelConfig();
    fireEvent.click(screen.getByText('添加渠道'));
    expect(screen.getByText('保存')).toBeInTheDocument();
    fireEvent.click(screen.getByText('取消'));
    expect(screen.queryByText('保存')).toBeNull();
  });

  // FT-24: 显示已有渠道列表
  it('renders existing channels', async () => {
    mockFetch.mockResolvedValueOnce({
      json: async () => [
        { id: 1, channel_type: 'telegram', status: 'active', webhook_uuid: 'abc' },
        { id: 2, channel_type: 'feishu', status: 'draft', webhook_uuid: 'def' },
      ],
    });
    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    await vi.waitFor(() => {
      expect(screen.getByText('Telegram')).toBeInTheDocument();
      expect(screen.getByText('飞书')).toBeInTheDocument();
    });
    expect(screen.getAllByText('复制回调地址')).toHaveLength(2);
    expect(screen.getByText('已连接')).toBeInTheDocument();
    expect(screen.getByText('草稿')).toBeInTheDocument();
  });

  // FT-25: 保存渠道
  it('saves channel and closes form', async () => {
    mockFetch
      .mockResolvedValueOnce({ json: async () => [] })  // load channels
      .mockResolvedValueOnce({ json: async () => ({ ok: true, channel: { id: 1, channel_type: 'telegram', status: 'draft', webhook_uuid: 'abc' } }) })
      .mockResolvedValueOnce({ json: async () => [] });  // reload

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('添加渠道'));
    fireEvent.click(screen.getByText('保存'));
    await flushImmediateEffects(mockFetch);
    await vi.waitFor(() => {
      expect(mockFetch).toHaveBeenCalledTimes(3);  // load + save + reload
    });
    expect(screen.queryByText('保存')).toBeNull();
  });

  it('binds a pending external sender to the current user without a target dropdown', async () => {
    let bindingStatus = 'pending';
    const channel = { id: 8, channel_type: 'slack', status: 'active', webhook_uuid: 'slack-hook' };
    const binding = { id: 31, external_user_id: 'slack-U31', user_id: bindingStatus === 'bound' ? 'alice' : null, status: bindingStatus };
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') return { ok: true, json: async () => [channel] };
      if (url.endsWith('/binding-targets')) {
        return { ok: true, json: async () => ({ users: [{ id: 'alice', name: 'Alice' }] }) };
      }
      if (url.endsWith('/bindings/31') && init?.method === 'PUT') {
        expect(JSON.parse(String(init.body))).toEqual({ user_id: 'alice' });
        bindingStatus = 'bound';
        return { ok: true, json: async () => ({ ok: true }) };
      }
      if (url.endsWith('/bindings')) {
        return { ok: true, json: async () => [{ ...binding, status: bindingStatus, user_id: bindingStatus === 'bound' ? 'alice' : null, target_available: true }] };
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));
    await screen.findByText('待绑定');
    expect(screen.getByText(/只绑定你本人控制的外部账号/)).toBeInTheDocument();
    expect(screen.getByText('绑定到本人：Alice')).toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('绑定到本人'));

    await screen.findByText('已绑定 · Alice');
    expect(screen.getByText('发信人已绑定')).toBeInTheDocument();
  });

  it('revokes a bound external sender and reports an empty binding list', async () => {
    let bindingStatus = 'bound';
    const channel = { id: 9, channel_type: 'feishu', status: 'active', webhook_uuid: 'feishu-hook' };
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') return { ok: true, json: async () => [channel] };
      if (url.endsWith('/binding-targets')) {
        return { ok: true, json: async () => ({ users: [{ id: 'alice', name: 'Alice' }] }) };
      }
      if (url.endsWith('/bindings/41') && init?.method === 'DELETE') {
        bindingStatus = 'revoked';
        return { ok: true, json: async () => ({ ok: true }) };
      }
      if (url.endsWith('/bindings')) {
        return { ok: true, json: async () => bindingStatus === 'bound'
          ? [{ id: 41, external_user_id: 'ou_41', user_id: 'alice', status: 'bound' }]
          : [{ id: 41, external_user_id: 'ou_41', user_id: null, status: 'revoked' }] };
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));
    await screen.findByText('已绑定 · Alice');
    fireEvent.click(screen.getByText('撤销绑定'));

    await screen.findByText('已撤销');
    expect(screen.getByText('绑定已撤销')).toBeInTheDocument();
    expect(screen.getByText('重新绑定到本人')).toBeInTheDocument();
  });

  it('shows friendly guidance when no sender or eligible user is available', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') {
        return { ok: true, json: async () => [{ id: 10, channel_type: 'telegram', status: 'active' }] };
      }
      if (url.endsWith('/binding-targets')) return { ok: true, json: async () => ({ users: [] }) };
      if (url.endsWith('/bindings')) return { ok: true, json: async () => [] };
      return { ok: true, json: async () => ({ ok: true }) };
    });
    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));

    expect(await screen.findByText(/首次消息会出现在这里待绑定/)).toBeInTheDocument();
    expect(screen.getByText(/当前登录账号不可用/)).toBeInTheDocument();
  });

  it('shows unavailable legacy bindings and still allows revoking them', async () => {
    let status = 'bound';
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') {
        return { ok: true, json: async () => [{ id: 13, channel_type: 'slack', status: 'active' }] };
      }
      if (url.endsWith('/binding-targets')) return { ok: true, json: async () => ({ users: [{ id: 'alice', name: 'Alice' }] }) };
      if (url.endsWith('/bindings/53') && init?.method === 'DELETE') {
        status = 'revoked';
        return { ok: true, json: async () => ({ ok: true }) };
      }
      if (url.endsWith('/bindings')) return { ok: true, json: async () => [{
        id: 53, external_user_id: 'legacy-bob', user_id: 'bob', status,
        target_available: false,
      }] };
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));
    await screen.findByText('已绑定 · 当前不可用');
    fireEvent.click(screen.getByText('撤销绑定'));

    await screen.findByText('已撤销');
    expect(screen.getByText('绑定已撤销')).toBeInTheDocument();
  });

  it('keeps overlapping sender bind actions independently busy', async () => {
    let firstResolve: ((value: any) => void) | undefined;
    let secondResolve: ((value: any) => void) | undefined;
    const statuses: Record<number, string> = { 61: 'pending', 62: 'pending' };
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') return { ok: true, json: async () => [{ id: 14, channel_type: 'slack', status: 'active' }] };
      if (url.endsWith('/binding-targets')) return { ok: true, json: async () => ({ users: [{ id: 'alice', name: 'Alice' }] }) };
      if (url.endsWith('/bindings/61') && init?.method === 'PUT') {
        return new Promise(resolve => { firstResolve = resolve; });
      }
      if (url.endsWith('/bindings/62') && init?.method === 'PUT') {
        return new Promise(resolve => { secondResolve = resolve; });
      }
      if (url.endsWith('/bindings')) return { ok: true, json: async () => [61, 62].map(id => ({
        id, external_user_id: `sender-${id}`, user_id: statuses[id] === 'bound' ? 'alice' : null,
        status: statuses[id], target_available: statuses[id] === 'bound',
      })) };
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));
    await screen.findAllByText('待绑定');
    const bindButtons = screen.getAllByText('绑定到本人');
    fireEvent.click(bindButtons[0]);
    fireEvent.click(screen.getByText('绑定到本人'));
    await vi.waitFor(() => expect(screen.getAllByText('处理中…')).toHaveLength(2));

    statuses[61] = 'bound';
    await act(async () => {
      firstResolve?.({ ok: true, json: async () => ({ ok: true }) });
      await Promise.resolve();
    });
    await vi.waitFor(() => expect(screen.getAllByText('处理中…')).toHaveLength(1));
    statuses[62] = 'bound';
    await act(async () => {
      secondResolve?.({ ok: true, json: async () => ({ ok: true }) });
      await Promise.resolve();
    });
    await screen.findAllByText('已绑定 · Alice');
  });

  it('surfaces binding API errors instead of silently hiding them', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') {
        return { ok: true, json: async () => [{ id: 11, channel_type: 'slack', status: 'active' }] };
      }
      return { ok: false, status: 401, json: async () => ({ detail: '登录状态已过期' }) };
    });
    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('发信人绑定'));

    expect(await screen.findByRole('alert')).toHaveTextContent('登录状态已过期');
  });

  it('updates only entered callback credentials without revealing existing secrets', async () => {
    let status = 'active';
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') {
        return { ok: true, json: async () => [{ id: 12, channel_type: 'telegram', status, webhook_uuid: 'tg-hook' }] };
      }
      if (url.endsWith('/channels/12') && init?.method === 'PUT') {
        expect(JSON.parse(String(init.body))).toEqual({
          credential_updates: { webhook_secret: 'replacement-secret' },
        });
        status = 'draft';
        return { ok: true, json: async () => ({ ok: true }) };
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getByText('更新凭证'));

    const secret = screen.getByPlaceholderText(/留空保持原值/);
    expect(secret).toHaveValue('');
    expect(document.body).not.toHaveTextContent('old-webhook-secret');
    fireEvent.change(secret, { target: { value: 'replacement-secret' } });
    fireEvent.click(screen.getByText('保存凭证并重新测试'));

    await screen.findByText('凭证已更新，请重新测试渠道');
    await vi.waitFor(() => expect(screen.getByText('草稿')).toBeInTheDocument());
  });

  it('keeps overlapping callback credential updates busy per channel', async () => {
    let firstResolve: ((value: any) => void) | undefined;
    let secondResolve: ((value: any) => void) | undefined;
    const statuses: Record<number, string> = { 15: 'active', 16: 'active' };
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/agents/1/channels') return { ok: true, json: async () => [15, 16].map(id => ({
        id, channel_type: 'telegram', status: statuses[id], webhook_uuid: `telegram-${id}`,
      })) };
      if (url.endsWith('/channels/15') && init?.method === 'PUT') {
        expect(JSON.parse(String(init.body))).toEqual({ credential_updates: { webhook_secret: 'first-secret' } });
        return new Promise(resolve => { firstResolve = resolve; });
      }
      if (url.endsWith('/channels/16') && init?.method === 'PUT') {
        expect(JSON.parse(String(init.body))).toEqual({ credential_updates: { webhook_secret: 'second-secret' } });
        return new Promise(resolve => { secondResolve = resolve; });
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    render(<ChannelConfigComponent agentId={1} />);
    await flushImmediateEffects(mockFetch);
    fireEvent.click(screen.getAllByText('更新凭证')[0]);
    fireEvent.change(screen.getByPlaceholderText('留空保持原值'), { target: { value: 'first-secret' } });
    fireEvent.click(screen.getByText('保存凭证并重新测试'));
    await vi.waitFor(() => expect(firstResolve).toBeDefined());

    fireEvent.click(screen.getAllByText('更新凭证')[1]);
    fireEvent.change(screen.getByPlaceholderText('留空保持原值'), { target: { value: 'second-secret' } });
    fireEvent.click(screen.getByText('保存凭证并重新测试'));
    await vi.waitFor(() => expect(secondResolve).toBeDefined());
    expect(screen.getByText('保存中…')).toBeDisabled();

    statuses[15] = 'draft';
    await act(async () => {
      firstResolve?.({ ok: true, json: async () => ({ ok: true }) });
      await Promise.resolve();
    });
    await screen.findByText('凭证已更新，请重新测试渠道');
    expect(screen.getByText('保存中…')).toBeDisabled();

    statuses[16] = 'draft';
    await act(async () => {
      secondResolve?.({ ok: true, json: async () => ({ ok: true }) });
      await Promise.resolve();
    });
    await vi.waitFor(() => expect(screen.getAllByText('凭证已更新，请重新测试渠道')).toHaveLength(2));
  });
});
