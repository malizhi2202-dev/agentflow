import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WorkspaceMcpLibrary from '../components/workspace/WorkspaceMcpLibrary';

describe('WorkspaceMcpLibrary', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('creates and deletes a workspace MCP server without ever reading credentials back', async () => {
    let rows: any[] = [];
    const calls: Array<{ url: string; method: string; body?: any }> = [];
    vi.stubGlobal('confirm', vi.fn(() => true));
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      if (method === 'POST') rows = [{ id: 9, name: body.name, transport: 'http' }];
      if (method === 'DELETE') rows = [];
      return new Response(method === 'DELETE' ? null : JSON.stringify(rows), { status: method === 'POST' ? 201 : 200 });
    }));
    render(<WorkspaceMcpLibrary workspaceId={12} canManage />);
    await screen.findByText('工作区还没有 MCP 服务');
    fireEvent.change(screen.getByLabelText('工作区 MCP 服务名称'), { target: { value: 'docs_search' } });
    fireEvent.change(screen.getByLabelText('工作区 MCP 连接 JSON'), {
      target: { value: '{"type":"http","url":"https://mcp.example","headers":{"Authorization":"Bearer secret"}}' },
    });
    fireEvent.click(screen.getByRole('button', { name: '添加 MCP 服务' }));
    await screen.findByText('docs_search');
    expect(calls.find(call => call.method === 'POST')?.body).toMatchObject({
      name: 'docs_search', config: { type: 'http', url: 'https://mcp.example' },
    });
    expect(screen.queryByText(/https:\/\/mcp\.example|Bearer secret/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '删除 MCP 服务 docs_search' }));
    await waitFor(() => expect(screen.getByText('工作区还没有 MCP 服务')).toBeInTheDocument());
  });
});
