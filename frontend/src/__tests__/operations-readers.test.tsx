import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import RuntimeExplorer, { runtimeType } from '../components/RuntimeExplorer';
import Inbox from '../pages/Inbox';
import { useCollab } from '../stores/collab';
import type { RuntimeRegistryRow } from '../stores/runtimes';
afterEach(cleanup);
const row = { id: 4, cli: 'codex', machine_name: 'Shared host', machine_id: 'shared', protocol_family: 'exec', models: ['real-model'], status: 'online', mine: false } as RuntimeRegistryRow;
describe('approved operational readers', () => {
  it('does not infer shared availability or process health from online registration and uses reported models', () => {
    render(<RuntimeExplorer rows={[row]} runtimeId={4} onUsage={vi.fn()} onSkills={vi.fn()} />);
    expect(screen.getAllByText('未知').length).toBeGreaterThan(0);
    expect(screen.queryByText('可用')).toBeNull();
    fireEvent.click(screen.getByRole('tab', { name: '模型 1' }));
    expect(screen.getByText('real-model')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Skills' }));
    expect(screen.getByText('共享实例未授权读取本机技能。')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '读取本机技能' })).toBeNull();
  });
  it('opens a summary in a separate reader without marking it read implicitly', () => {
    const readItem = vi.fn().mockResolvedValue({ ok: true });
    useCollab.setState({ actionRequired: [{ id: 9, work_item_id: 42, title: 'Review output', body: 'Complete evidence body', event_type: 'review_requested', read: false, archived: false, action_required: true, merged_count: 1 } as any], muted: [], fetchInbox: vi.fn(), readItem, inboxLoading: false, inboxError: null });
    render(<Inbox />);
    expect(screen.getByText('Complete evidence body')).toBeTruthy();
    expect(readItem).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /Review output/ }));
    expect(screen.getByText('Complete evidence body')).toBeTruthy();
    expect(readItem).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTitle('标为已读'));
    expect(readItem).toHaveBeenCalledWith(9, undefined);
  });
});


it('canonicalizes CLI aliases without changing raw CLI metadata', () => {
  expect(runtimeType('claude_code')).toBe('Claude Code');
  expect(runtimeType('claude')).toBe('Claude Code');
  expect(runtimeType('codex-cli')).toBe('Codex');
  render(<RuntimeExplorer rows={[{ ...row, cli: 'claude' }, { ...row, id: 5, cli: 'claude_code' }]} runtimeId={5} onUsage={vi.fn()} onSkills={vi.fn()} />);
  expect(screen.getByText('1 种运行时')).toBeTruthy();
  expect(screen.getByText('claude_code')).toBeTruthy();
});

