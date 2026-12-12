import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectMemorySpace from '../components/project/ProjectMemorySpace';

afterEach(() => vi.unstubAllGlobals());

it('browses text and file materials together without separate type tabs', async () => {
  const fetchMock = vi.fn(async () => ({ ok: true, json: async () => ({ documents: [
    { id: -1, entry_id: 1, material_type: 'text', name: '项目规则', content: '真实文本内容', filename: '', status: 'available', category: 'summary', size_bytes: 12, chunk_count: 0 },
    { id: 2, material_type: 'file', name: '接口.md', filename: 'api.md', status: 'indexed', category: 'code', size_bytes: 20, chunk_count: 1 },
  ], total: 2 }) }));
  vi.stubGlobal('fetch', fetchMock);
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  render(<ProjectMemorySpace projectId={8} initialTab="documents" knowledgeView canManage={false} />);
  expect(await screen.findByRole('button', { name: '项目规则' })).toBeVisible();
  expect(screen.getByRole('button', { name: '接口.md' })).toBeVisible();
  expect(screen.queryByRole('button', { name: '文本资料' })).toBeNull();
  expect(screen.queryByRole('button', { name: '文件资料' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '项目规则' }));
  expect(await screen.findByText('真实文本内容')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: '关闭' }));
  fireEvent.change(screen.getByRole('combobox', { name: '资料类型' }), { target: { value: 'text' } });
  await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(1));
  delete (HTMLDialogElement.prototype as any).showModal;
});

describe('ProjectMemorySpace', () => {
  it('loads entries, creates a reference, and uses server pagination', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/entries?')) return { ok: true, json: async () => ({
        entries: [{ id: 1, title: '部署准入', content: '上线前需要完成审批。' }], total: 21,
      }) };
      if (init?.method === 'POST') return { ok: true, json: async () => ({ id: 22, title: '回滚流程', content: '出现故障时回滚。' }) };
      return { ok: true, json: async () => ({}) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectMemorySpace projectId={8} canManage visibility="private" />);

    expect(await screen.findByText('部署准入')).toBeInTheDocument();
    expect(screen.getByText('第 1 / 2 页')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/entries?limit=20&offset=20', { signal: expect.any(AbortSignal) }));

    fireEvent.click(screen.getByRole('button', { name: '添加资料' }));
    fireEvent.change(screen.getByLabelText('资料标题'), { target: { value: '回滚流程' } });
    fireEvent.change(screen.getByLabelText('资料内容'), { target: { value: '出现故障时回滚。' } });
    fireEvent.click(screen.getByRole('button', { name: '保存资料' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/entries', expect.objectContaining({ method: 'POST' })));
  });

  it('does not show write controls to public readers', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ entries: [], total: 0 }) })));
    render(<ProjectMemorySpace projectId={8} canManage={false} visibility="public" />);
    expect(await screen.findByText('公开可读')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '添加资料' })).not.toBeInTheDocument();
  });

  it('notifies the project view after changing visibility so it can refresh cached metadata', async () => {
    const onVisibilityChange = vi.fn();
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'PUT') return { ok: true, json: async () => ({ visibility: 'public' }) };
      return { ok: true, json: async () => ({ entries: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectMemorySpace projectId={8} canManage visibility="private" onVisibilityChange={onVisibilityChange} />);
    await screen.findByRole('combobox', { name: '记忆空间公开范围' });
    fireEvent.change(screen.getByLabelText('记忆空间公开范围'), { target: { value: 'public' } });
    await waitFor(() => expect(onVisibilityChange).toHaveBeenCalledWith('public'));
  });
});

describe('ProjectMemorySpace file documents', () => {
  it('uploads a document, lists it, paginates its preview, and deletes it', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/documents/upload')) return { ok: true, json: async () => ({ ok: true }) };
      if (String(url).includes('/chunks')) return { ok: true, json: async () => ({ chunks: [{ id: 1, chunk_index: 0, content: 'blue-cabin-91' }], total: 6 }) };
      if (init?.method === 'DELETE') return { ok: true, json: async () => ({ ok: true }) };
      if (String(url).includes('/documents?')) return { ok: true, json: async () => ({ documents: [{ id: 7, name: '部署手册', filename: 'deploy.md', extension: '.md', size_bytes: 1024, status: 'indexed', chunk_count: 6 }], total: 1 }) };
      return { ok: true, json: async () => ({ entries: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('confirm', vi.fn(() => true));
    render(<ProjectMemorySpace projectId={8} canManage visibility="private" />);
    fireEvent.click(await screen.findByRole('button', { name: '文件资料' }));
    expect(await screen.findByText('部署手册')).toBeInTheDocument();

    const file = new File(['file contents'], 'deploy.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByLabelText('上传文件'), { target: { files: [file] } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents/upload', expect.objectContaining({ method: 'POST' })));

    fireEvent.click(screen.getByRole('button', { name: '查看内容' }));
    expect(await screen.findByText('blue-cabin-91')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents/7/chunks?limit=5&offset=5'));
    fireEvent.click(screen.getByRole('button', { name: '删除文件 部署手册' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/projects/8/memory-space/documents/7', expect.objectContaining({ method: 'DELETE' })));
  });

  it('keeps public file readers read-only', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => String(url).includes('/documents?')
      ? ({ ok: true, json: async () => ({ documents: [], total: 0 }) })
      : ({ ok: true, json: async () => ({ entries: [], total: 0 }) })));
    render(<ProjectMemorySpace projectId={8} canManage={false} visibility="public" />);
    fireEvent.click(await screen.findByRole('button', { name: '文件资料' }));
    expect(await screen.findByText('当前类别暂无资料')).toBeInTheDocument();
    expect(screen.queryByLabelText('上传文件')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /删除文件/ })).not.toBeInTheDocument();
  });
});

it('shows upload errors returned by the project memory API', async () => {
  const fetchMock = vi.fn(async (url: string) => String(url).includes('/documents/upload')
    ? ({ ok: false, json: async () => ({ detail: '文件索引失败：PDF 解析失败' }) })
    : String(url).includes('/documents?')
      ? ({ ok: true, json: async () => ({ documents: [], total: 0 }) })
      : ({ ok: true, json: async () => ({ entries: [], total: 0 }) }));
  vi.stubGlobal('fetch', fetchMock);
  render(<ProjectMemorySpace projectId={8} canManage visibility="private" />);
  fireEvent.click(await screen.findByRole('button', { name: '文件资料' }));
  const file = new File(['not a pdf'], 'broken.pdf', { type: 'application/pdf' });
  fireEvent.change(screen.getByLabelText('上传文件'), { target: { files: [file] } });
  expect(await screen.findByRole('alert')).toHaveTextContent('PDF 解析失败');
});


it('keeps document search/source/status visible above the document table', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ documents: [{ id: 1, name: '真实文档', filename: 'real.md', status: 'indexed', chunk_count: 1, size_bytes: 10, extension: '.md' }], total: 1 }) })));
  render(<ProjectMemorySpace projectId={8} initialTab="documents" knowledgeView canManage={false} />);
  const search = screen.getByLabelText('搜索项目文件');
  const source = screen.getByLabelText('项目文件来源');
  const status = screen.getByLabelText('项目文件状态');
  expect(search).toBeVisible(); expect(source).toBeVisible(); expect(status).toBeVisible();
  const table = await screen.findByRole('table');
  for (const control of [search, source, status]) expect(control.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

