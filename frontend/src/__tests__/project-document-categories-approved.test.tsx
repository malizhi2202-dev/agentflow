import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ProjectMemorySpace from '../components/project/ProjectMemorySpace';
afterEach(() => vi.unstubAllGlobals());
describe('project document categories', () => {
 it('opens documents by default in knowledge view and asks server to filter before pagination', async () => {
  const fetchMock = vi.fn(async (..._args: any[]) => ({ ok: true, json: async () => ({ documents: [], entries: [], total: 0, sources: [] }) }));
  vi.stubGlobal('fetch', fetchMock);
  render(<ProjectMemorySpace projectId={8} canManage={false} initialTab="documents" />);
  fireEvent.click(screen.getByRole('button', { name: '项目总结' }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents?limit=20&offset=0&category=summary'));
  expect(screen.getByRole('button', { name: '项目总结' })).toHaveAttribute('aria-pressed', 'true');
 });
 it('ignores stale category and preview responses', async () => {
  const pending = new Map<string, (value: any) => void>();
  vi.stubGlobal('fetch', vi.fn((url: string) => url.includes('knowledge') ? Promise.resolve({ ok: true, json: async () => ({ sources: [] }) }) : new Promise(resolve => pending.set(url, resolve))));
  render(<ProjectMemorySpace projectId={8} canManage={false} initialTab="documents" />);
  const list = '/api/projects/8/memory-space/documents?limit=20&offset=0';
  const doc = (id: number, name: string) => ({ id, name, filename: name, size_bytes: 1, chunk_count: 1, status: 'indexed' });
  const resolve = async (url: string, data: any) => { await act(async () => { pending.get(url)!({ ok: true, json: async () => data }); }); };
  fireEvent.click(screen.getByRole('button', { name: '项目总结' }));
  await resolve(list + '&category=summary', { documents: [doc(1, 'summary'), doc(2, 'second')], total: 2 });
  await resolve(list, { documents: [doc(3, 'stale')], total: 1 });
  expect(screen.queryByText('stale')).toBeNull();
  fireEvent.click(screen.getAllByRole('button', { name: '查看内容' })[0]);
  fireEvent.click(screen.getAllByRole('button', { name: '查看内容' })[1]);
  await resolve('/api/projects/8/memory-space/documents/2/chunks?limit=5&offset=0', { chunks: [{ id: 2, content: 'new preview' }], total: 1 });
  await resolve('/api/projects/8/memory-space/documents/1/chunks?limit=5&offset=0', { chunks: [{ id: 1, content: 'old preview' }], total: 1 });
  expect(screen.getByText('new preview')).toBeTruthy();
  expect(screen.queryByText('old preview')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '外部资料' }));
  expect(screen.queryByRole('region', { name: '文件内容预览' })).toBeNull();
 });

 it('debounces filename search and sends source/status filters to the server', async () => {
  const fetchMock = vi.fn(async (..._args: any[]) => ({ ok: true, json: async () => ({ documents: [], entries: [], total: 0, sources: [] }) }));
  vi.stubGlobal('fetch', fetchMock);
  render(<ProjectMemorySpace projectId={8} canManage={false} initialTab="documents" />);
  fireEvent.change(screen.getByRole('textbox', { name: '搜索项目文件' }), { target: { value: 'file & name' } });
  expect(fetchMock.mock.calls.some(call => String(call[0]).includes('&q='))).toBe(false);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents?limit=20&offset=0&q=file%20%26%20name'));
  fireEvent.change(screen.getByRole('combobox', { name: '项目文件状态' }), { target: { value: 'indexed' } });
  fireEvent.change(screen.getByRole('combobox', { name: '项目文件来源' }), { target: { value: 'run' } });
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents?limit=20&offset=0&q=file%20%26%20name&status=indexed&source=run'));
 });

});
