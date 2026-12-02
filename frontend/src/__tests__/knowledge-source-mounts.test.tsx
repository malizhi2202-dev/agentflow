import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import KnowledgeSourceMounts from '../components/knowledge/KnowledgeSourceMounts';

describe('KnowledgeSourceMounts', () => {
  it('loads safe catalog data, mounts a source, then unmounts it', async () => {
    const calls: Array<{ url: string; method: string; body?: string }> = [];
    let mounted = false;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input); const method = (init?.method || 'GET').toUpperCase();
      calls.push({ url, method, body: init?.body as string | undefined });
      if (url === '/api/agents/44/knowledge-source-mounts' && method === 'GET') return Response.json({ mounts: mounted ? [{ id: 1, knowledge_source_id: 8, available: true, source: { id: 8, name: '团队规范', visibility: 'public' } }] : [], total: mounted ? 1 : 0 });
      if (url === '/api/knowledge-source-catalog?limit=100') return Response.json({ sources: [{ id: 8, name: '团队规范', visibility: 'public' }], total: 1 });
      if (url === '/api/agents/44/knowledge-source-mounts' && method === 'POST') { mounted = true; return Response.json({ id: 1 }, { status: 201 }); }
      if (url === '/api/agents/44/knowledge-source-mounts/8' && method === 'DELETE') { mounted = false; return Response.json({ ok: true }); }
      return Response.json({ detail: 'unexpected request' }, { status: 404 });
    }));
    render(<KnowledgeSourceMounts target="agent" targetId={44} canManage />);
    await screen.findByRole('option', { name: '团队规范 · 公开' });
    fireEvent.click(screen.getByRole('button', { name: '挂载知识资料' }));
    await screen.findByText('实时引用 · 公开');
    fireEvent.click(screen.getByRole('button', { name: '卸载 团队规范' }));
    await waitFor(() => expect(screen.getByText('尚未挂载资料。挂载只引用已索引内容，不共享连接凭据；来源撤回公开后会立即停止读取。')).toBeInTheDocument());
    expect(calls.some((call) => call.method === 'POST' && call.url.endsWith('/knowledge-source-mounts'))).toBe(true);
    expect(calls.some((call) => call.method === 'DELETE' && call.url.endsWith('/knowledge-source-mounts/8'))).toBe(true);
  });

  it('shows revoked mounts without exposing source data and keeps the owner able to unmount', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) === '/api/agents/12/knowledge-source-mounts') return Response.json({ mounts: [{ id: 3, knowledge_source_id: 90, available: false, source: null }], total: 1 });
      if (String(input).startsWith('/api/knowledge-source-catalog')) return Response.json({ sources: [], total: 0 });
      return Response.json({ ok: true });
    }));
    render(<KnowledgeSourceMounts target="agent" targetId={12} canManage />);
    expect(await screen.findByText('来源已撤权或不可用')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '卸载 90' })).toBeInTheDocument();
  });

  it('paginates a large mount catalog instead of silently limiting it to the first hundred', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/agents/19/knowledge-source-mounts') return Response.json({ mounts: [], total: 0 });
      if (url.startsWith('/api/knowledge-source-catalog')) {
        const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset') || 0);
        const sources = offset === 0
          ? Array.from({ length: 100 }, (_, index) => ({ id: index + 1, name: `资料 ${index + 1}`, visibility: 'public' }))
          : [{ id: 101, name: '资料 101', visibility: 'public' }];
        return Response.json({ sources, total: 101 });
      }
      return Response.json({ detail: 'unexpected request' }, { status: 404 });
    }));
    render(<KnowledgeSourceMounts target="agent" targetId={19} canManage />);
    await screen.findByRole('option', { name: '资料 100 · 公开' });
    expect(screen.queryByRole('option', { name: '资料 101 · 公开' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '加载更多资料（100/101）' }));
    expect(await screen.findByRole('option', { name: '资料 101 · 公开' })).toBeInTheDocument();
  });
});
