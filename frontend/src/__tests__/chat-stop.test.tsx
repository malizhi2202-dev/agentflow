import { expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ChatWindow from '../components/ChatWindow';
import { runStateOf } from '../components/chat/chatSemantics';

const messages = [
  { id: 1, role: 'user' as const, content: '未处理输入', status: 'done', created_at: '' },
  { id: 2, role: 'agent' as const, content: '', status: 'pending', created_at: '' },
];

it('运行中停止与执行失败区分显示', () => {
  expect(runStateOf('stopped')).toBe('stopped');
  expect(runStateOf('error')).toBe('failed');
});

it('停止排队运行时，空编辑器恢复未处理输入', async () => {
  const stop = vi.fn(async () => ({ restore_to_input: true, content: '未处理输入' }));
  render(<ChatWindow agentId={5} agentName="助手" messages={messages} loading={false}
    error={null} onSend={vi.fn()} onStop={stop} />);
  fireEvent.click(screen.getByRole('button', { name: '停止运行 2' }));
  await waitFor(() => expect(screen.getByRole('textbox', { name: '消息输入' })).toHaveValue('未处理输入'));
  expect(stop).toHaveBeenCalledWith(2);
});

it('在线消息处于 processing 时也提供停止入口，不回填已提交输入', async () => {
  const stop = vi.fn(async () => ({ restore_to_input: false, content: '' }));
  render(<ChatWindow agentId={5} agentName="助手" messages={[
    { ...messages[0], content: '在线输入' }, { ...messages[1], status: 'processing' },
  ]} loading={true} error={null} onSend={vi.fn()} onStop={stop} />);
  fireEvent.click(screen.getByRole('button', { name: '停止运行 2' }));
  await waitFor(() => expect(stop).toHaveBeenCalledWith(2));
  expect(screen.getByRole('textbox', { name: '消息输入' })).toHaveValue('');
});

it('停止请求期间用户已写新草稿时不覆盖，提供可复制提示', async () => {
  let release!: (result: { restore_to_input: boolean; content: string }) => void;
  const stop = vi.fn(() => new Promise<{ restore_to_input: boolean; content: string }>(resolve => { release = resolve; }));
  render(<ChatWindow agentId={5} agentName="助手" messages={messages} loading={false}
    error={null} onSend={vi.fn()} onStop={stop} />);
  fireEvent.click(screen.getByRole('button', { name: '停止运行 2' }));
  fireEvent.change(screen.getByRole('textbox', { name: '消息输入' }), { target: { value: '新的草稿' } });
  release({ restore_to_input: true, content: '未处理输入' });
  await waitFor(() => expect(screen.getByRole('textbox', { name: '可复制的未处理输入' })).toHaveValue('未处理输入'));
  expect(screen.getByRole('textbox', { name: '消息输入' })).toHaveValue('新的草稿');
});
