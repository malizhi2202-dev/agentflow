import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatWindow from '../components/ChatWindow';
import { setActiveWorkspaceId } from '../lib/workspaceContext';

const send = vi.fn();
const input = () => screen.getByLabelText('消息输入') as HTMLTextAreaElement;
const type = (value: string) => fireEvent.change(input(), { target: { value } });
const key = (key: string) => fireEvent.keyDown(input(), { key });

beforeEach(() => {
  send.mockReset();
  setActiveWorkspaceId(2);
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => Response.json(
    url.endsWith('/tools') ? { tools: [
      { id: 11, name: '复核', type: 'skill', available: true, enabled: true },
      { id: 12, name: '禁用', type: 'skill', available: true, enabled: false },
      { id: 13, name: '无权', type: 'plugin', available: false, enabled: true },
    ] } : url.endsWith('/members') ? { members: [{ user_id: 'bo', name: '小博' }] }
      : { capabilities: [{ name: 'list_tasks', description: '列出任务', mode: 'read' }] }
  )));
});
afterEach(() => { vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

it('offers enabled skills and tools and includes explicit instructions only on send', async () => {
  render(<ChatWindow agentId={1} agentName="助手" messages={[]} loading={false} error={null} onSend={send} />);
  type('@');
  await screen.findByRole('option', { name: /复核/ });
  expect(screen.queryByText(/禁用|无权/)).toBeNull();
  type('@复');
  key('Enter');
  expect(input().value).toBe('@技能「复核」 ');
  type(input().value + '@列出');
  fireEvent.click(await screen.findByRole('option', { name: /list_tasks/ }));
  expect(send).not.toHaveBeenCalled();
  key('Enter');
  expect(send).toHaveBeenCalledWith('请使用已挂载的技能「复核」(ID 11) 请调用工作区工具「list_tasks」');
});

it('respects IME, Escape, email addresses, and middle insertion', async () => {
  render(<ChatWindow agentId={1} agentName="助手" messages={[]} loading={false} error={null} onSend={send} />);
  type('a@example.com');
  expect(screen.queryByRole('listbox')).toBeNull();
  type('请 @');
  fireEvent.compositionStart(input());
  key('Enter');
  expect(send).not.toHaveBeenCalled();
  fireEvent.compositionEnd(input());
  key('Escape');
  expect(screen.queryByRole('listbox')).toBeNull();
  fireEvent.change(input(), { target: { value: '请 @小检查', selectionStart: 4, selectionEnd: 4 } });
  fireEvent.click(await screen.findByRole('option', { name: /小博/ }));
  expect(input().value).toBe('请 @小博 检查');
  await waitFor(() => expect(input().selectionStart).toBe(6));
});

it('requires consent before inviting a mentioned Agent and drops deleted selections', async () => {
  render(<ChatWindow agentId={1} agentName="助手" messages={[]} loading={false} error={null} onSend={vi.fn()}
    onSendWithDecisionModel={send} agents={[{ id: 2, name: '评审', visibility: 'public' },
      { id: 3, name: '设计', visibility: 'public' }]} />);
  type('@评');
  key('Enter');
  type('@');
  type('@设计');
  key('Enter');
  key('Enter');
  await screen.findByRole('dialog');
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '同意，开始讨论' }));
  expect(send).toHaveBeenCalledWith('@设计', undefined, [1, 3]);
});
