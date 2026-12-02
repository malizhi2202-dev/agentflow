import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ChatWindow, { type Message } from '../components/ChatWindow';
import { groupRequest } from '../stores/chat';
vi.mock('../stores/chat', () => ({ groupRequest: vi.fn().mockResolvedValue({ candidates: [] }) }));

const defaultProps = {
  agentId: 1,
  agentName: '测试Agent',
  messages: [],
  loading: false,
  error: null,
  onSend: vi.fn(),
};

describe('ChatWindow', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(groupRequest).mockResolvedValue({ candidates: [] });
    HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  });

  it('restores a durable stopped prompt into an empty editor and consumes it', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => ({
      ok: true,
      json: async () => ({ restores: [{ id: 88, content: '恢复这条输入' }] }),
      status: init?.method === 'DELETE' ? 204 : 200,
    } as Response));
    render(<ChatWindow {...defaultProps} conversationId={9} />);
    const editor = screen.getByPlaceholderText('给 测试Agent 发送消息...') as HTMLTextAreaElement;
    await waitFor(() => expect(editor.value).toBe('恢复这条输入'));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/chat/conversations/9/draft-restores/88', expect.objectContaining({ method: 'DELETE' }),
    ));
    fetchMock.mockRestore();
  });

  it('never overwrites text typed while durable draft recovery is loading', async () => {
    let resolveDraft!: (response: Response) => void;
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockReturnValue(new Promise((resolve) => {
      resolveDraft = resolve;
    }));
    render(<ChatWindow {...defaultProps} conversationId={9} />);
    const editor = screen.getByPlaceholderText('给 测试Agent 发送消息...') as HTMLTextAreaElement;
    fireEvent.change(editor, { target: { value: '我刚编辑的新内容' } });
    resolveDraft({ ok: true, json: async () => ({ restores: [{ id: 89, content: '停止时的旧输入' }] }) } as Response);
    await waitFor(() => expect(editor.value).toBe('我刚编辑的新内容'));
    expect(screen.getByRole('note')).toHaveTextContent('编辑器已有新内容');
    expect(screen.getByLabelText('可复制的未处理输入')).toHaveValue('停止时的旧输入');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fetchMock.mockRestore();
  });

  // FT-01: 基本渲染
  it('renders agent name and input area', () => {
    render(<ChatWindow {...defaultProps} />);
    expect(screen.getByText('🤖 测试Agent')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('给 测试Agent 发送消息...')).toBeInTheDocument();
  });

  // FT-02: 空状态引导
  it('shows empty state when no messages', () => {
    render(<ChatWindow {...defaultProps} />);
    expect(screen.getByText(/发送消息开始与 测试Agent 对话/)).toBeInTheDocument();
    expect(screen.getByText('Enter 发送 · Shift+Enter 换行')).toBeInTheDocument();
  });

  it('shows how to discover chat commands from the composer', () => {
    render(<ChatWindow {...defaultProps} />);
    expect(screen.getByText((_, element) => element?.tagName === 'P'
      && element.textContent === '输入 /help 查看对话命令'))
      .toBeInTheDocument();
  });

  // FT-03: 消息列表渲染（user + agent 消息）
  it('renders user and agent messages', () => {
    const messages: Message[] = [
      { id: 1, role: 'user', content: '你好', status: 'done', created_at: new Date().toISOString() },
      { id: 2, role: 'agent', content: '你好！有什么可以帮你的？', status: 'done', created_at: new Date().toISOString() },
    ];
    render(<ChatWindow {...defaultProps} messages={messages} />);
    expect(screen.getByText('你好')).toBeInTheDocument();
    expect(screen.getByText('你好！有什么可以帮你的？')).toBeInTheDocument();
  });

  it('shows requested and actual runtime on a reply with a fallback reason', () => {
    const messages = [{
      id: 101, role: 'agent', content: 'Codex 接手完成', status: 'done',
      created_at: new Date().toISOString(), agent_id: 1,
      runtime_trace: {
        requested: 'hermes', actual: 'codex', fallback_from: 'hermes',
        fallback_reason: 'runtime_execution_error',
      },
    }, {
      id: 102, role: 'agent', content: 'Hermes 正常回复', status: 'done',
      created_at: new Date().toISOString(), agent_id: 1,
      runtime_trace: { requested: 'hermes', actual: 'hermes', fallback_from: null, fallback_reason: null },
    }] as unknown as Message[];
    render(<ChatWindow {...defaultProps} messages={messages} />);
    expect(screen.getByText('Hermes → Codex · 已回退')).toBeInTheDocument();
    expect(screen.getByText('Hermes → Codex · 已回退').getAttribute('title'))
      .toContain('请求 Hermes；实际 Codex；回退原因：运行时执行错误');
    expect(screen.getByText('运行时 · Hermes')).toBeInTheDocument();
  });

  it('regenerates suggestions for the latest reply and sends the selected prompt', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({ message_id: 2, suggestions: [
        { label: '比较成本', prompt: '请比较两个方案的成本。', primary: true },
      ] }),
    } as Response);
    const onSend = vi.fn();
    render(<ChatWindow {...defaultProps} conversationId={9} onSend={onSend} messages={[{
      id: 2, role: 'agent', content: '可以比较成本。', status: 'done', created_at: new Date().toISOString(),
    }]} />);
    fireEvent.click(screen.getByRole('button', { name: '为最新回复生成后续建议' }));
    expect(await screen.findByRole('button', { name: '比较成本' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/conversations/9/suggestions/regenerate',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ message_id: 2 }) }));
    fireEvent.click(screen.getByRole('button', { name: '比较成本' }));
    expect(onSend).toHaveBeenCalledWith('请比较两个方案的成本。');
    fetchMock.mockRestore();
  });

  it('renders persisted suggestions from the loaded assistant message and sends the selected prompt', () => {
    const onSend = vi.fn();
    const messages = [{
      id: 2, role: 'agent', content: '可以比较成本。', status: 'done',
      created_at: new Date().toISOString(),
      quick_actions: [{ label: '比较成本', prompt: '请比较两个方案的成本。', primary: true }],
    }] as unknown as Message[];
    render(<ChatWindow {...defaultProps} conversationId={9} onSend={onSend} messages={messages} />);
    expect(screen.getByRole('button', { name: '比较成本' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '为最新回复重新生成建议' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '比较成本' }));
    expect(onSend).toHaveBeenCalledWith('请比较两个方案的成本。');
  });

  it('shows the server error when suggestion generation fails', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: false, json: async () => ({ detail: '快捷建议生成失败，请稍后重试' }),
    } as Response);
    render(<ChatWindow {...defaultProps} conversationId={9} messages={[{
      id: 2, role: 'agent', content: '答复', status: 'done', created_at: new Date().toISOString(),
    }]} />);
    fireEvent.click(screen.getByRole('button', { name: '为最新回复生成后续建议' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('快捷建议生成失败，请稍后重试');
    fetchMock.mockRestore();
  });

  it('shows the saved chat-triage intent and confidence on the response', () => {
    const messages: Message[] = [{
      id: 2, role: 'agent', content: '项目已创建', status: 'done',
      created_at: new Date().toISOString(),
      decision: { intent: 'workspace_action', probabilities: {
        direct_answer: 0.05, workspace_action: 0.9, scene_invocation: 0.05,
      }, confidence: 0.9, model_id: 3, latency_ms: 18 },
    }];
    render(<ChatWindow {...defaultProps} messages={messages} />);
    expect(screen.getByText('分诊：工作区操作 90%')).toBeInTheDocument();
    expect(screen.getByText('分诊：工作区操作 90%').getAttribute('title'))
      .toContain('直接问答 5% · 工作区操作 90% · 场景调用 5%');
  });

  it('shows why an opted-in decision model fell back to the selected Agent', () => {
    render(<ChatWindow {...defaultProps} messages={[{
      id: 12, role: 'agent', content: '继续按普通 Agent 处理', status: 'done',
      created_at: new Date().toISOString(),
      decision: { kind: 'chat_triage', status: 'fallback', fallback_reason: 'timeout',
        model_id: 7, latency_ms: 301, source: 'primary' },
    }]} />);
    expect(screen.getByText('决策模型回退 · 请求超时 · 301ms')).toBeInTheDocument();
  });

  it('shows when a simple task used the small model or fell back to the Agent runtime', () => {
    const messages: Message[] = [
      { id: 2, role: 'agent', content: '润色结果', status: 'done',
        created_at: new Date().toISOString(),
        decision: { kind: 'simple_task', task_type: 'polish', status: 'completed',
          model_id: 3, latency_ms: 18 } },
      { id: 4, role: 'agent', content: 'Codex 结果', status: 'done',
        created_at: new Date().toISOString(),
        decision: { kind: 'simple_task', task_type: 'rewrite',
          status: 'fallback_to_agent_runtime', model_id: 3, latency_ms: 21 } },
    ];
    render(<ChatWindow {...defaultProps} messages={messages} />);
    expect(screen.getByText('小模型 · 单句润色 · 18ms')).toBeInTheDocument();
    expect(screen.getByText('已转 Agent 运行时 · 单句改写 · 21ms')).toBeInTheDocument();
  });

  it('offers the generated file artifact for download', () => {
    const createObjectURL = vi.fn(() => 'blob:test-file');
    const revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURL });
    render(<ChatWindow {...defaultProps} messages={[{
      id: 2, role: 'agent', content: '文件已生成：说明.md', status: 'done',
      created_at: new Date().toISOString(),
      decision: { kind: 'simple_task', task_type: 'create_file', status: 'completed',
        model_id: 3, latency_ms: 18,
        artifact: { filename: '说明.md', content: '# 项目说明' } },
    }]} />);
    fireEvent.click(screen.getByRole('button', { name: '下载说明.md' }));
    expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
    expect(click).toHaveBeenCalledOnce();
    click.mockRestore();
  });

  it('shows project file operations separately from the downloadable fallback', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));
    render(<ChatWindow {...defaultProps} messages={[{
      id: 42, role: 'agent', content: '已提交项目文件写入', status: 'done',
      created_at: new Date().toISOString(),
      decision: { kind: 'simple_task', task_type: 'create_file', status: 'queued',
        model_id: 3, latency_ms: 18,
        simple_task: { task_type: 'create_file', model_id: 3, latency_ms: 18,
          status: 'queued', project_file_operation_id: 'operation-1',
          artifact: { filename: 'docs/说明.md', content: '# 内容' } } },
    }]} />);
    expect(screen.getByText('项目文件等待执行器')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '下载docs/说明.md' })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  // FT-04: 点击发送按钮 → onSend 调用
  it('calls onSend when clicking send button', () => {
    const onSend = vi.fn();
    render(<ChatWindow {...defaultProps} onSend={onSend} />);
    const input = screen.getByPlaceholderText('给 测试Agent 发送消息...');
    fireEvent.change(input, { target: { value: '测试消息' } });
    const sendBtn = screen.getByRole('button');
    fireEvent.click(sendBtn);
    expect(onSend).toHaveBeenCalledWith('测试消息');
  });

  it('supports a per-turn decision-model override and session default control', async () => {
    const onSendWithDecisionModel = vi.fn();
    const onDecisionModelDefaultChange = vi.fn();
    render(<ChatWindow {...defaultProps} decisionModelDefault={false}
      onSendWithDecisionModel={onSendWithDecisionModel}
      onDecisionModelDefaultChange={onDecisionModelDefaultChange} />);
    fireEvent.click(screen.getByLabelText('默认在此会话使用决策模型'));
    expect(onDecisionModelDefaultChange).toHaveBeenCalledWith(true);
    fireEvent.click(screen.getByLabelText('本轮使用决策模型'));
    fireEvent.change(screen.getByPlaceholderText('给 测试Agent 发送消息...'),
      { target: { value: '测试一轮' } });
    fireEvent.click(screen.getByLabelText('发送'));
    await waitFor(() => expect(onSendWithDecisionModel).toHaveBeenCalledWith('测试一轮', true));
  });

  it('asks about recommended experts without a manual participant list', async () => {
    vi.mocked(groupRequest).mockResolvedValue({ candidates: [{ id: 2, name: '架构Agent', reason: '职责匹配：技术与架构' }] });
    const onSendWithDecisionModel = vi.fn();
    render(<ChatWindow {...defaultProps} onSendWithDecisionModel={onSendWithDecisionModel}
      agents={[{ id: 1, name: '测试Agent' }, { id: 2, name: '架构Agent' }]} />);
    expect(screen.queryByText(/多 Agent 讨论 ·/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText('蜂群成员 架构Agent')).not.toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText('给 测试Agent 发送消息...'),
      { target: { value: '请比较方案' } });
    fireEvent.click(screen.getByLabelText('发送'));
    await screen.findByRole('dialog');
    expect(onSendWithDecisionModel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '同意，开始讨论' }));
    expect(onSendWithDecisionModel).toHaveBeenCalledWith('请比较方案', undefined, [1, 2]);
  });

  // FT-05: Enter 键发送
  it('sends on Enter key', () => {
    const onSend = vi.fn();
    render(<ChatWindow {...defaultProps} onSend={onSend} />);
    const input = screen.getByPlaceholderText('给 测试Agent 发送消息...');
    fireEvent.change(input, { target: { value: 'Enter发送' } });
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: false });
    expect(onSend).toHaveBeenCalledWith('Enter发送');
  });

  // FT-06: Shift+Enter 不发送（换行）
  it('does not send on Shift+Enter', () => {
    const onSend = vi.fn();
    render(<ChatWindow {...defaultProps} onSend={onSend} />);
    const input = screen.getByPlaceholderText('给 测试Agent 发送消息...');
    fireEvent.change(input, { target: { value: '不发送' } });
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();
  });

  // FT-07: 空消息不能发送
  it('disables send when input is empty', () => {
    render(<ChatWindow {...defaultProps} />);
    const sendBtn = screen.getByRole('button');
    expect(sendBtn).toBeDisabled();
  });

  // FT-08: loading 状态
  it('shows loading indicator when loading', () => {
    render(<ChatWindow {...defaultProps} loading={true} />);
    expect(screen.getByText(/思考中/)).toBeInTheDocument();
  });

  // FT-09: 错误提示 + 重试按钮
  it('shows error with retry button', () => {
    const onRetry = vi.fn();
    render(<ChatWindow {...defaultProps} error="Agent 暂时无法回复" onRetry={onRetry} />);
    expect(screen.getByText('Agent 暂时无法回复')).toBeInTheDocument();
    const retryBtn = screen.getByText('重试');
    fireEvent.click(retryBtn);
    expect(onRetry).toHaveBeenCalled();
  });

  // FT-10: error 消息状态
  it('shows error badge on failed messages', () => {
    const messages: Message[] = [
      { id: 1, role: 'agent', content: '回复失败', status: 'error', created_at: new Date().toISOString() },
    ];
    render(<ChatWindow {...defaultProps} messages={messages} />);
    expect(screen.getByText('发送失败')).toBeInTheDocument();
  });

  // FT-11: extraHeader 渲染
  it('renders extraHeader when provided', () => {
    render(<ChatWindow {...defaultProps} extraHeader={<button>发布到渠道</button>} />);
    expect(screen.getByText('发布到渠道')).toBeInTheDocument();
  });
});
