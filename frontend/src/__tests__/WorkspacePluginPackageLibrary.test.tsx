import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import WorkspacePluginPackageLibrary from '../components/workspace/WorkspacePluginPackageLibrary';

const published = {
  id: 'pkg-1', plugin_key: 'com.example.panel', name: 'Example panel', created_at: '2026-11-29T00:00:00Z',
  versions: [{
    id: 'version-1', version: '1.0.0', digest: 'a'.repeat(64), size_bytes: 24,
    published_at: '2026-11-29T00:00:00Z', installed: false,
    manifest: { scopes: ['issues:read'], contributes: { surfaces: [{ key: 'panel', type: 'issue_panel' }] } },
  }],
};

const installation = {
  id: 'install-1', workspace_id: 12, package_id: 'pkg-1', plugin_key: 'com.example.panel',
  name: 'Example panel', package_version_id: 'version-1', version: '1.0.0', digest: 'a'.repeat(64),
  manifest: { scopes: ['issues:read'], config: {}, contributes: { surfaces: [{ key: 'panel', type: 'issue_panel' }] } },
  config_values: {}, granted_scopes: ['issues:read'], configured_secret_keys: [], enabled: true,
};

describe('WorkspacePluginPackageLibrary', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal('confirm', vi.fn(() => true));
  });

  it('lists immutable versions, uploads and locally publishes packages, and blocks no UI action by role', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/plugins/packages') && (init?.method || 'GET') === 'GET') {
        return new Response(JSON.stringify({ packages: [published] }), { status: 200 });
      }
      if (url.endsWith('/plugins/installations')) return new Response(JSON.stringify({ installations: [] }), { status: 200 });
      if (url.endsWith('/plugins/packages') && init?.method === 'POST') {
        return new Response(JSON.stringify(published), { status: 201 });
      }
      if (url.endsWith('/plugins/packages/local')) {
        return new Response(JSON.stringify(published), { status: 201 });
      }
      if (url.endsWith('/plugins/packages/pkg-1')) return new Response(null, { status: 204 });
      return new Response(JSON.stringify({ detail: 'unexpected request' }), { status: 500 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspacePluginPackageLibrary workspaceId={12} canManage />);

    expect(await screen.findByText('com.example.panel')).toBeInTheDocument();
    expect(screen.getByText('1.0.0')).toBeInTheDocument();
    expect(screen.getByText(/issues:read/)).toBeInTheDocument();

    const archive = new File(['zip data'], 'example.zip', { type: 'application/zip' });
    fireEvent.change(screen.getByLabelText('插件包 ZIP'), { target: { files: [archive] } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/packages', expect.objectContaining({ method: 'POST' }),
    ));
    const upload = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith('/plugins/packages') && init?.method === 'POST');
    expect(upload?.[1]?.body).toBeInstanceOf(FormData);

    fireEvent.change(screen.getByLabelText('本地插件目录名'), { target: { value: 'example' } });
    fireEvent.click(screen.getByRole('button', { name: '从本地发布' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/packages/local', expect.objectContaining({ method: 'POST' }),
    ));

    fireEvent.click(screen.getByRole('button', { name: '删除插件包 Example panel' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/packages/pkg-1', expect.objectContaining({ method: 'DELETE' }),
    ));
  });

  it('shows packages to members without rendering publishing controls', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => String(input).endsWith('/plugins/installations')
      ? new Response(JSON.stringify({ installations: [] }), { status: 200 })
      : new Response(JSON.stringify({ packages: [published] }), { status: 200 })));
    render(<WorkspacePluginPackageLibrary workspaceId={12} canManage={false} />);
    expect(await screen.findByText('com.example.panel')).toBeInTheDocument();
    expect(screen.queryByLabelText('插件包 ZIP')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('本地插件目录名')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /删除插件包/ })).not.toBeInTheDocument();
  });

  it('previews the immutable version and requires explicit scope consent before install', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/plugins/packages') && (init?.method || 'GET') === 'GET') {
        return new Response(JSON.stringify({ packages: [published] }), { status: 200 });
      }
      if (url.endsWith('/plugins/installations')) {
        return new Response(JSON.stringify({ installations: [] }), { status: 200 });
      }
      if (url.endsWith('/packages/pkg-1/preview')) {
        return new Response(JSON.stringify({
          package_id: 'pkg-1', plugin_key: 'com.example.panel', name: 'Example panel',
          version_id: 'version-1', version: '1.0.0', digest: 'a'.repeat(64),
          manifest: published.versions[0].manifest, requested_scopes: ['issues:read'], installation: null,
        }), { status: 200 });
      }
      if (url.endsWith('/packages/pkg-1/install')) {
        return new Response(JSON.stringify(installation), { status: 201 });
      }
      return new Response(JSON.stringify({ detail: 'unexpected request' }), { status: 500 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspacePluginPackageLibrary workspaceId={12} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '预览并安装 1.0.0' }));
    const dialog = await screen.findByRole('dialog', { name: '安装插件预览' });
    expect(within(dialog).getByText('SHA-256', { selector: 'span' })).toBeInTheDocument();
    expect(within(dialog).getByText('issues:read')).toBeInTheDocument();
    const installButton = within(dialog).getByRole('button', { name: '确认安装' });
    expect(installButton).toBeDisabled();
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '我已审阅并同意授予以上权限' }));
    fireEvent.click(installButton);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/packages/pkg-1/install', expect.objectContaining({ method: 'POST' }),
    ));
    const request = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith('/packages/pkg-1/install'));
    expect(JSON.parse(String(request?.[1]?.body))).toEqual({
      version_id: 'version-1', approved_scopes: ['issues:read'], config_values: {}, secrets: {},
    });
  });

  it('keeps installed secrets write-only and supports config, disable, and uninstall actions', async () => {
    const configured = {
      ...installation,
      enabled: true,
      manifest: { ...installation.manifest, config: {
        endpoint: { type: 'string', label: 'Endpoint', required: true },
        api_key: { type: 'secret', label: 'API key', required: true },
      } },
      config_values: { endpoint: 'https://example.test' },
      configured_secret_keys: ['api_key'],
    };
    let removed = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/plugins/packages') && (init?.method || 'GET') === 'GET') {
        return new Response(JSON.stringify({ packages: [published] }), { status: 200 });
      }
      if (url.endsWith('/plugins/installations')) {
        return new Response(JSON.stringify({ installations: removed ? [] : [configured] }), { status: 200 });
      }
      if (url.endsWith('/installations/install-1/config')) return new Response(JSON.stringify(configured), { status: 200 });
      if (url.endsWith('/installations/install-1/disable')) return new Response(JSON.stringify({ ...configured, enabled: false }), { status: 200 });
      if (url.endsWith('/installations/install-1')) { removed = true; return new Response(null, { status: 204 }); }
      return new Response(JSON.stringify({ detail: 'unexpected request' }), { status: 500 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspacePluginPackageLibrary workspaceId={12} canManage />);

    expect(await screen.findByText('已配置')).toBeInTheDocument();
    expect(screen.getByLabelText('API key · 必填')).toHaveValue('');
    fireEvent.change(screen.getByLabelText('API key · 必填'), { target: { value: 'new-secret' } });
    fireEvent.click(screen.getByRole('button', { name: '保存插件配置' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/installations/install-1/config', expect.objectContaining({ method: 'PUT' }),
    ));
    const saved = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith('/installations/install-1/config'));
    expect(JSON.parse(String(saved?.[1]?.body))).toMatchObject({ secrets: { api_key: 'new-secret' } });
    expect(JSON.stringify(configured)).not.toContain('new-secret');

    fireEvent.click(screen.getByRole('button', { name: '停用插件' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/installations/install-1/disable', expect.objectContaining({ method: 'POST' }),
    ));
    fireEvent.click(screen.getByRole('button', { name: '卸载插件' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/12/plugins/installations/install-1', expect.objectContaining({ method: 'DELETE' }),
    ));
  });

  it('does not let a stale workspace load overwrite the newly selected workspace', async () => {
    const oldPackage = { ...published, id: 'old-pkg', name: 'Old workspace plugin' };
    const newPackage = { ...published, id: 'new-pkg', name: 'New workspace plugin' };
    const pending = new Map<string, (response: Response) => void>();
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/workspaces/12/')) {
        return new Promise<Response>(resolve => pending.set(url, resolve));
      }
      if (url.endsWith('/plugins/installations')) {
        return Promise.resolve(new Response(JSON.stringify({ installations: [] }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({ packages: [newPackage] }), { status: 200 }));
    });
    vi.stubGlobal('fetch', fetchMock);
    const view = render(<WorkspacePluginPackageLibrary workspaceId={12} canManage={false} />);
    view.rerender(<WorkspacePluginPackageLibrary workspaceId={13} canManage={false} />);
    expect(await screen.findByText('New workspace plugin')).toBeInTheDocument();

    await act(async () => {
      for (const [url, resolve] of pending) {
        resolve(url.endsWith('/plugins/installations')
          ? new Response(JSON.stringify({ installations: [] }), { status: 200 })
          : new Response(JSON.stringify({ packages: [oldPackage] }), { status: 200 }));
      }
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    expect(screen.queryByText('Old workspace plugin')).not.toBeInTheDocument();
    expect(screen.getByText('New workspace plugin')).toBeInTheDocument();
  });

  it('does not reopen an old workspace preview after switching workspaces', async () => {
    const newPackage = { ...published, id: 'new-pkg', name: 'New workspace plugin' };
    let resolvePreview!: (response: Response) => void;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/packages/pkg-1/preview')) {
        return new Promise<Response>(resolve => { resolvePreview = resolve; });
      }
      if (url.endsWith('/plugins/installations')) {
        return Promise.resolve(new Response(JSON.stringify({ installations: [] }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({ packages: [url.includes('/workspaces/12/')
        ? published : newPackage] }), { status: 200 }));
    });
    vi.stubGlobal('fetch', fetchMock);
    const view = render(<WorkspacePluginPackageLibrary workspaceId={12} canManage={false} />);
    fireEvent.click(await screen.findByRole('button', { name: '预览 1.0.0' }));
    await waitFor(() => expect(resolvePreview).toBeTypeOf('function'));
    view.rerender(<WorkspacePluginPackageLibrary workspaceId={13} canManage={false} />);
    expect(await screen.findByText('New workspace plugin')).toBeInTheDocument();

    await act(async () => {
      resolvePreview(new Response(JSON.stringify({
        package_id: 'pkg-1', plugin_key: 'com.example.panel', name: 'Example panel',
        version_id: 'version-1', version: '1.0.0', digest: 'a'.repeat(64),
        manifest: published.versions[0].manifest, requested_scopes: ['issues:read'], installation: null,
      }), { status: 200 }));
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    expect(screen.queryByRole('dialog', { name: '安装插件预览' })).not.toBeInTheDocument();
    expect(screen.getByText('New workspace plugin')).toBeInTheDocument();
  });
});
