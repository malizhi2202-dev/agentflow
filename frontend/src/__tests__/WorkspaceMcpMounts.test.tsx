import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WorkspaceMcpMounts from '../components/agent-config/WorkspaceMcpMounts';

describe('WorkspaceMcpMounts', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('grants a workspace MCP server to one Agent and toggles the grant', async () => {
    const catalog = [{ id: 4, name: 'docs_search', transport: 'http' }];
    let bound: any[] = [];
    const calls: Array<{ url: string; method: string; body?: any }> = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      if (method === 'POST') bound = [{ ...catalog[0], enabled: true }];
      if (method === 'PUT') bound = [{ ...catalog[0], enabled: body.enabled }];
      if (method === 'DELETE') bound = [];
      const responseBody = url.includes('/workspaces/') ? catalog : bound;
      return new Response(JSON.stringify(responseBody), { status: 200 });
    }));
    render(<WorkspaceMcpMounts agentId={21} workspaceId={12} />);
    await screen.findByRole('option', { name: 'docs_search · http' });
    fireEvent.change(screen.getByLabelText('选择工作区 MCP 服务'), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: '授权' }));
    await screen.findByLabelText('启用工作区 MCP docs_search');
    expect(calls.find(call => call.method === 'POST')).toMatchObject({
      url: '/api/agents/21/mcp-servers', body: { server_id: 4 },
    });
    fireEvent.click(screen.getByLabelText('启用工作区 MCP docs_search'));
    await waitFor(() => expect(calls.some(call => call.method === 'PUT'
      && call.url === '/api/agents/21/mcp-servers/4/enabled'
      && call.body.enabled === false)).toBe(true));
  });
});
