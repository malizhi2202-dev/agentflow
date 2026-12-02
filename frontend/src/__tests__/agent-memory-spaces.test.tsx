import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import MemoryPane from '../components/agent-detail/MemoryPane';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';

describe('Agent 项目记忆空间挂载', () => {
  beforeEach(() => {
    useAuth.setState({ currentUser: { id: 'alice' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, owner_id: 'alice' } as any] });
    let mounted = false;
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const path = url.split('?')[0];
      let body: any = {};
      if (method === 'GET' && path === '/api/agents/7/memory') body = [];
      else if (method === 'GET' && path === '/api/agents/7/memory/channels') body = { channels: {} };
      else if (method === 'GET' && path === '/api/agents/7/memory-spaces') body = mounted ? [{
        id: 9, agent_id: 7, memory_space_id: 4, available: true,
        memory_space: { id: 4, name: 'Alpha 项目空间', visibility: 'private' },
      }] : [];
      else if (method === 'GET' && path === '/api/projects') body = {
        projects: [{ memory_space: mounted ? null : { id: 4, name: 'Alpha 项目空间', visibility: 'private' } }],
      };
      else if (method === 'POST' && path === '/api/agents/7/memory-spaces') {
        mounted = true;
        body = { ok: true };
      } else if (method === 'DELETE' && path === '/api/agents/7/memory-spaces/4') {
        mounted = false;
        body = { ok: true };
      }
      return { ok: true, status: 200, json: async () => body } as Response;
    }));
  });

  it('选择项目空间并挂载，之后可从 Agent 移除', async () => {
    render(<MemoryPane agentId={7} />);
    expect(await screen.findByRole('option', { name: 'Alpha 项目空间 · 私有' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '挂载' }));
    await waitFor(() => expect(screen.getByText('Alpha 项目空间')).toBeTruthy());
    expect(screen.getByText('本人空间 · 实时读取')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: '移除' }));
    await waitFor(() => expect(screen.getByText('尚未挂载项目空间')).toBeTruthy());
  });
});
