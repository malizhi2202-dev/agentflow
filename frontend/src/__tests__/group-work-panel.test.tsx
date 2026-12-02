import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import GroupWorkPanel from '../components/chat/GroupWorkPanel';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { invalidateCache } from '../utils/requestDedup';

const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'alice',
  agent_id: null, channel_type: 'web', title: '协作群', created_at: '', updated_at: '' };
const onLocate = vi.fn();
const fetchMock = vi.fn();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' },
});
beforeEach(() => {
  invalidateCache(); onLocate.mockReset(); fetchMock.mockReset();
  setActiveWorkspaceId(7);
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'user' } as never });
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); useAuth.setState({ currentUser: null }); });

describe('群工作面板', () => {
  it('显示每个 Agent 的实际阻塞原因并能定位来源消息', async () => {
    fetchMock.mockImplementation(async (url: string) => url.includes('routing-jobs') ? json({ items: [] }) : json({ items: [{ id: 8, source_message_id: 27,
      requester_user_id: 'alice', revision: 1, status: 'awaiting_runtime',
      nodes: [{ id: 3, agent_id: 9, status: 'blocked', reason_code: 'model_connection_required' }] }] }));
    render(<GroupWorkPanel group={group} agents={[{ id: 9, name: '研究 Agent' }]} onLocate={onLocate} />);
    expect(await screen.findByText('工作 #8')).toBeInTheDocument();
    expect(screen.getByText('研究 Agent')).toBeInTheDocument();
    expect(screen.getByText('Agent 拥有者还需配置模型连接与群授权')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '查看原消息' }));
    expect(onLocate).toHaveBeenCalledWith(27);
  });

  it('撤权或请求失败时清空旧工作数据，错误可见', async () => {
    fetchMock.mockImplementation(async (url: string) => url.includes('routing-jobs') ? json({ items: [] }) : json({ items: [{ id: 8, source_message_id: 27,
      requester_user_id: 'alice', revision: 1, status: 'queued', nodes: [] }] }));
    render(<GroupWorkPanel group={group} agents={[]} onLocate={onLocate} />);
    expect(await screen.findByText('工作 #8')).toBeInTheDocument();
    fetchMock.mockImplementation(async () => json({ detail: '群成员资格已撤销' }, 404));
    fireEvent.click(screen.getByRole('button', { name: '刷新' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('工作记录加载失败');
    expect(screen.queryByText('工作 #8')).not.toBeInTheDocument();
  });
});
