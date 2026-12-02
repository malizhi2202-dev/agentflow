import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatWindow from '../components/ChatWindow';
const request = vi.hoisted(() => vi.fn());
vi.mock('../stores/chat', () => ({ groupRequest: request }));
const props = { agentId: 1, agentName: '总调度', messages: [], loading: false, error: null,
  onSend: vi.fn(), onSendWithDecisionModel: vi.fn(), agents: [{ id: 2, name: '评测员' }] };
describe('discussion consent', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
    request.mockResolvedValue({ candidates: [{ id: 2, name: '评测员', reason: '职责匹配：需求与目标' }] });
  });
  const send = () => {
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '任务目标制定得如何' } });
    fireEvent.click(screen.getByRole('button', { name: '发送' }));
  };
  it('only recommends before consent; declining continues without a swarm', async () => {
    render(<ChatWindow {...props} />); send();
    await screen.findByRole('dialog');
    expect(props.onSendWithDecisionModel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '否，直接回答' }));
    expect(props.onSendWithDecisionModel).toHaveBeenCalledWith('任务目标制定得如何', undefined);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
  it('accepting sends selected members and a new turn asks again', async () => {
    render(<ChatWindow {...props} />); send();
    await screen.findByRole('dialog');
    fireEvent.click(screen.getByRole('button', { name: '同意，开始讨论' }));
    expect(props.onSendWithDecisionModel).toHaveBeenCalledWith('任务目标制定得如何', undefined, [1, 2]);
    expect(screen.queryByLabelText('蜂群成员 评测员')).not.toBeInTheDocument();
    send(); await screen.findByRole('dialog');
    expect(props.onSendWithDecisionModel).toHaveBeenCalledTimes(1);
  });
  it('ignores recommendations after switching agent', async () => {
    let resolve!: (value: unknown) => void;
    request.mockReturnValue(new Promise(r => { resolve = r; }));
    const view = render(<ChatWindow {...props} />); send();
    view.rerender(<ChatWindow {...props} agentId={3} />);
    resolve({ candidates: [{ id: 2, name: '评测员', reason: '相关' }] });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(props.onSendWithDecisionModel).not.toHaveBeenCalled();
  });
});
