import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { Eye, Package, RotateCcw, Trash2, Upload } from 'lucide-react';

type ConfigField = {
  type: 'string' | 'number' | 'bool' | 'enum' | 'secret';
  label: string;
  description?: string;
  placeholder?: string;
  required?: boolean;
  options?: string[];
};

type PluginManifest = {
  description?: string;
  scopes?: string[];
  config?: Record<string, ConfigField>;
  contributes?: {
    surfaces?: Array<{ key: string; type: string; name?: string }>;
    hooks?: Array<{ key: string; triggers?: string[]; name?: string }>;
    resources?: Array<{ key: string; type: string }>;
  };
};

type PluginPackageVersion = {
  id: string;
  version: string;
  digest: string;
  size_bytes: number;
  published_at: string | null;
  installed: boolean;
  manifest: PluginManifest;
};

type PluginPackage = {
  id: string;
  plugin_key: string;
  name: string;
  versions: PluginPackageVersion[];
};

type PluginInstallation = {
  id: string;
  workspace_id: number;
  package_id: string;
  plugin_key: string;
  name: string;
  package_version_id: string;
  version: string;
  digest: string;
  manifest: PluginManifest;
  config_values: Record<string, string | number | boolean>;
  granted_scopes: string[];
  configured_secret_keys: string[];
  enabled: boolean;
};

type PluginPreview = {
  package_id: string;
  plugin_key: string;
  name: string;
  version_id: string;
  version: string;
  digest: string;
  manifest: PluginManifest;
  requested_scopes: string[];
};

function detailFrom(body: unknown, fallback: string) {
  if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
    return body.detail;
  }
  return fallback;
}

async function readResponse(response: Response, fallback: string) {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(detailFrom(body, fallback));
  return body;
}

export default function WorkspacePluginPackageLibrary({ workspaceId, canManage }: {
  workspaceId: number;
  canManage: boolean;
}) {
  const uiText = useTranslation();
  const [packages, setPackages] = useState<PluginPackage[]>([]);
  const [installations, setInstallations] = useState<PluginInstallation[]>([]);
  const [localName, setLocalName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<PluginPreview | null>(null);
  const [scopeConsent, setScopeConsent] = useState(false);
  const [valueDrafts, setValueDrafts] = useState<Record<string, Record<string, string | number | boolean>>>({});
  const [secretDrafts, setSecretDrafts] = useState<Record<string, Record<string, string>>>({});
  const [clearSecretDrafts, setClearSecretDrafts] = useState<Record<string, string[]>>({});
  const workspaceRef = useRef(workspaceId);
  const workspaceGeneration = useRef(0);
  const loadSequence = useRef(0);
  if (workspaceRef.current !== workspaceId) {
    workspaceRef.current = workspaceId;
    workspaceGeneration.current += 1;
    loadSequence.current += 1;
  }
  const path = `/api/workspaces/${workspaceId}/plugins/packages`;
  const installationPath = `/api/workspaces/${workspaceId}/plugins/installations`;

  async function load() {
    if (workspaceRef.current !== workspaceId) return;
    const sequence = ++loadSequence.current;
    setLoading(true);
    try {
      const [packageResponse, installationResponse] = await Promise.all([
        fetch(path), fetch(installationPath),
      ]);
      const [packageBody, installationBody] = await Promise.all([
        readResponse(packageResponse, '插件包列表读取失败'),
        readResponse(installationResponse, '已安装插件读取失败'),
      ]);
      const nextPackages = Array.isArray(packageBody.packages) ? packageBody.packages : [];
      const nextInstallations = Array.isArray(installationBody.installations)
        ? installationBody.installations : [];
      if (workspaceRef.current !== workspaceId || sequence !== loadSequence.current) return;
      setPackages(nextPackages);
      setInstallations(nextInstallations);
      setValueDrafts(Object.fromEntries(nextInstallations.map((item: PluginInstallation) => [
        item.id, { ...(item.config_values || {}) },
      ])));
      setSecretDrafts({});
      setClearSecretDrafts({});
      setError('');
    } catch (cause) {
      if (workspaceRef.current !== workspaceId || sequence !== loadSequence.current) return;
      setError(cause instanceof Error ? cause.message : '插件配置读取失败');
    } finally {
      if (workspaceRef.current === workspaceId && sequence === loadSequence.current) setLoading(false);
    }
  }

  useEffect(() => {
    setPackages([]);
    setInstallations([]);
    setValueDrafts({});
    setSecretDrafts({});
    setClearSecretDrafts({});
    setPreview(null);
    setScopeConsent(false);
    setError('');
    setBusy(false);
    void load();
    return () => { loadSequence.current += 1; };
  }, [workspaceId]);

  async function uploadBundle(file: File) {
    const form = new FormData();
    form.append('bundle', file);
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(path, { method: 'POST', body: form }), '插件包发布失败');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件包发布失败');
    } finally { setBusy(false); }
  }

  async function publishLocal() {
    if (!localName.trim()) { setError('请输入 AGENTFLOW_PLUGIN_DIR 下的插件目录名'); return; }
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(`${path}/local`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: localName.trim() }),
      }), '本地插件发布失败');
      setLocalName('');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '本地插件发布失败');
    } finally { setBusy(false); }
  }

  async function removePackage(plugin: PluginPackage) {
    if (!window.confirm(`删除插件包“${plugin.name}”及其全部已发布版本？已安装插件须先卸载。`)) return;
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(`${path}/${plugin.id}`, { method: 'DELETE' }), '插件包删除失败');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件包删除失败');
    } finally { setBusy(false); }
  }

  async function openPreview(plugin: PluginPackage, version: PluginPackageVersion) {
    if (workspaceRef.current !== workspaceId) return;
    const generation = workspaceGeneration.current;
    setBusy(true); setError('');
    try {
      const body = await readResponse(await fetch(`${path}/${plugin.id}/preview`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version_id: version.id }),
      }), '插件版本预览失败');
      if (workspaceRef.current !== workspaceId || workspaceGeneration.current !== generation) return;
      setPreview(body as PluginPreview);
      setScopeConsent((body.requested_scopes || []).length === 0);
    } catch (cause) {
      if (workspaceRef.current !== workspaceId || workspaceGeneration.current !== generation) return;
      setError(cause instanceof Error ? cause.message : '插件版本预览失败');
    } finally {
      if (workspaceRef.current === workspaceId && workspaceGeneration.current === generation) setBusy(false);
    }
  }

  async function confirmInstall() {
    if (!preview || !canManage) return;
    const current = installations.find(item => item.package_id === preview.package_id);
    if (current?.package_version_id === preview.version_id) return;
    if (preview.requested_scopes.length > 0 && !scopeConsent) return;
    const target = current
      ? `${installationPath}/${current.id}/upgrade`
      : `${path}/${preview.package_id}/install`;
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(target, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: preview.version_id,
          approved_scopes: preview.requested_scopes,
          ...(current ? {} : { config_values: {}, secrets: {} }),
        }),
      }), current ? '插件升级失败' : '插件安装失败');
      setPreview(null);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件安装失败');
    } finally { setBusy(false); }
  }

  async function saveConfig(installation: PluginInstallation) {
    setBusy(true); setError('');
    try {
      const response = await fetch(`${installationPath}/${installation.id}/config`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          values: valueDrafts[installation.id] || installation.config_values || {},
          secrets: secretDrafts[installation.id] || {},
          clear_secrets: clearSecretDrafts[installation.id] || [],
        }),
      });
      await readResponse(response, '插件配置保存失败');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件配置保存失败');
    } finally { setBusy(false); }
  }

  async function setEnabled(installation: PluginInstallation, enabled: boolean) {
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(`${installationPath}/${installation.id}/${enabled ? 'enable' : 'disable'}`, {
        method: 'POST',
      }), enabled ? '启用插件失败' : '停用插件失败');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件状态更新失败');
    } finally { setBusy(false); }
  }

  async function uninstall(installation: PluginInstallation) {
    if (!window.confirm(`卸载“${installation.name}”？插件密钥和配置将被删除，发布包会保留。`)) return;
    setBusy(true); setError('');
    try {
      await readResponse(await fetch(`${installationPath}/${installation.id}`, { method: 'DELETE' }), '插件卸载失败');
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '插件卸载失败');
    } finally { setBusy(false); }
  }

  function changeValue(installation: PluginInstallation, key: string, value: string | number | boolean) {
    setValueDrafts(current => ({
      ...current,
      [installation.id]: { ...(current[installation.id] || installation.config_values || {}), [key]: value },
    }));
  }

  function toggleSecretClear(installation: PluginInstallation, key: string) {
    setClearSecretDrafts(current => {
      const values = new Set(current[installation.id] || []);
      if (values.has(key)) values.delete(key); else values.add(key);
      return { ...current, [installation.id]: [...values] };
    });
    setSecretDrafts(current => ({
      ...current,
      [installation.id]: { ...(current[installation.id] || {}), [key]: '' },
    }));
  }

  function renderConfigField(installation: PluginInstallation, key: string, field: ConfigField) {
    const current = valueDrafts[installation.id] || installation.config_values || {};
    const configuredSecret = installation.configured_secret_keys.includes(key);
    const clearing = (clearSecretDrafts[installation.id] || []).includes(key);
    const inputId = `plugin-${installation.id}-${key}`;
    const input = field.type === 'bool'
      ? <input id={inputId} type="checkbox" checked={Boolean(current[key])} disabled={busy}
        onChange={event => changeValue(installation, key, event.currentTarget.checked)} />
      : field.type === 'enum'
        ? <select id={inputId} className="input" value={String(current[key] ?? '')} disabled={busy}
          onChange={event => changeValue(installation, key, event.currentTarget.value)}>
          <option value="">选择…</option>
          {(field.options || []).map(option => <option value={option} key={option}>{option}</option>)}
        </select>
        : field.type === 'secret'
          ? <input id={inputId} className="input" type="password" autoComplete="new-password"
            value={secretDrafts[installation.id]?.[key] || ''}
            placeholder={configuredSecret && !clearing ? '留空以保持当前密钥' : (field.placeholder || '')}
            disabled={busy || clearing}
            onChange={event => {
              const secretValue = event.currentTarget.value;
              setSecretDrafts(currentSecrets => ({
                ...currentSecrets,
                [installation.id]: { ...(currentSecrets[installation.id] || {}), [key]: secretValue },
              }));
            }} />
          : <input id={inputId} className="input" type={field.type === 'number' ? 'number' : 'text'}
            value={String(current[key] ?? '')} placeholder={field.placeholder || ''} disabled={busy}
            onChange={event => changeValue(installation, key, field.type === 'number'
              ? (event.currentTarget.value === '' ? '' : Number(event.currentTarget.value))
              : event.currentTarget.value)} />;
    return <div className="workspace-plugin-config-field" key={key}>
      <label htmlFor={inputId}>
        <span>{field.label}{field.required ? ' · 必填' : ''}</span>
      </label>
      {input}
      {field.type === 'secret' && configuredSecret && <span className="workspace-plugin-config-field__secret-state">
        {clearing ? '保存后清除' : '已配置'}
        <button type="button" className="btn btn-ghost btn-sm"
          aria-label={`${clearing ? '取消清除' : '清除'} ${field.label}`} disabled={busy}
          onClick={() => toggleSecretClear(installation, key)}>{clearing ? uiText('取消', 'Cancel') : '清除'}</button>
      </span>}
      {field.description && <small>{field.description}</small>}
    </div>;
  }

  return <section className="workspace-settings-block workspace-plugin-library" aria-label="插件包管理">
    <div className="workspace-settings-section-heading">
      <strong><Package size={14} /> 插件包与安装</strong>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()}
        aria-label="刷新插件包" disabled={loading || busy}>
        <RotateCcw size={13} />{uiText('刷新', 'Refresh')}
      </button>
    </div>
    <p className="workspace-plugin-library__intro">
      预览会展示固定版本、摘要和权限范围；安装或升级前需要明确同意。密钥只写入，不会再次显示。
    </p>
    {error && <p role="alert" className="workspace-member-dialog__error">{error}</p>}
    {loading ? <p className="workspace-member-dialog__empty">正在读取插件包…</p>
      : packages.length === 0
        ? <p className="workspace-member-dialog__empty">当前工作区还没有已发布的插件包</p>
        : <div className="workspace-plugin-package-list">{packages.map(plugin => {
          const installed = installations.find(item => item.package_id === plugin.id);
          return <article className="workspace-plugin-package" key={plugin.id}>
            <div className="workspace-plugin-package__heading">
              <div><strong>{plugin.name}</strong><code>{plugin.plugin_key}</code></div>
              {canManage && !installed && <button type="button" className="btn btn-ghost btn-sm"
                aria-label={`删除插件包 ${plugin.name}`} disabled={busy}
                onClick={() => void removePackage(plugin)}><Trash2 size={14} /></button>}
            </div>
            <div className="workspace-plugin-versions">
              {plugin.versions.map(version => {
                const contributions = version.manifest?.contributes || {};
                const contributionCount = (contributions.surfaces?.length || 0)
                  + (contributions.hooks?.length || 0) + (contributions.resources?.length || 0);
                const currentVersion = installed?.package_version_id === version.id;
                const previewAction = !canManage ? '预览'
                  : !installed ? '预览并安装'
                    : currentVersion ? '预览' : '预览并升级';
                return <div className="workspace-plugin-version" key={version.id}>
                  <div className="workspace-plugin-version__top">
                    <strong>{version.version}</strong>
                    {currentVersion && <span className="workspace-plugin-installed">当前安装</span>}
                    <small>{(version.size_bytes / 1024).toFixed(1)} KB · {contributionCount} 项贡献</small>
                    <button type="button" className="btn btn-ghost btn-sm"
                      aria-label={`${previewAction} ${version.version}`}
                      disabled={busy} onClick={() => void openPreview(plugin, version)}>
                      <Eye size={13} />{previewAction}
                    </button>
                  </div>
                  <small>授权范围：{version.manifest?.scopes?.join('、') || '无'}</small>
                  <code title={version.digest}>SHA-256 · {version.digest.slice(0, 16)}…</code>
                </div>;
              })}
            </div>
            {installed && <section className="workspace-plugin-installation" aria-label={`${plugin.name} 安装配置`}>
              <div className="workspace-plugin-installation__heading">
                <div><strong>已安装 · {installed.version}</strong>
                  <span className={installed.enabled ? 'workspace-plugin-status is-enabled' : 'workspace-plugin-status'}>
                    {installed.enabled ? uiText('已启用', 'Enabled') : uiText('已停用', 'Inactive')}
                  </span>
                </div>
                {canManage && <div className="workspace-plugin-installation__actions">
                  <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
                    onClick={() => void setEnabled(installed, !installed.enabled)}>
                    {installed.enabled ? '停用插件' : '启用插件'}
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
                    onClick={() => void uninstall(installed)}>卸载插件</button>
                </div>}
              </div>
              {Object.keys(installed.manifest.config || {}).length > 0 && <div className="workspace-plugin-config">
                <strong>插件配置</strong>
                {canManage ? <>
                  <div className="workspace-plugin-config__fields">
                    {Object.entries(installed.manifest.config || {}).map(([key, field]) =>
                      renderConfigField(installed, key, field))}
                  </div>
                  <button type="button" className="btn btn-primary btn-sm" disabled={busy}
                    onClick={() => void saveConfig(installed)}>保存插件配置</button>
                </> : <p className="workspace-plugin-config__readonly">此工作区安装需要由拥有者或管理员维护配置。</p>}
              </div>}
            </section>}
          </article>;
        })}</div>}
    {canManage && <div className="workspace-plugin-publish-tools">
      <label className="workspace-settings-field">上传 ZIP 发布
        <input aria-label="插件包 ZIP" type="file" accept=".zip,application/zip"
          disabled={busy} onChange={event => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = '';
            if (file) void uploadBundle(file);
          }} />
      </label>
      <div className="workspace-plugin-local-publish">
        <label className="workspace-settings-field">本地插件目录名
          <input className="input" aria-label="本地插件目录名" value={localName}
            placeholder="AGENTFLOW_PLUGIN_DIR 下的目录" disabled={busy}
            onChange={event => setLocalName(event.target.value)} />
        </label>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => void publishLocal()}><Upload size={13} />从本地发布</button>
      </div>
      <small className="workspace-plugin-library__limit">ZIP 最大 2 MiB；本地来源由服务端 AGENTFLOW_PLUGIN_DIR 配置。</small>
    </div>}
    {preview && <div className="workspace-plugin-preview-backdrop">
      <section className="workspace-plugin-preview" role="dialog" aria-modal="true" aria-labelledby="plugin-preview-title">
        <div className="workspace-plugin-preview__heading">
          <div><small>版本预览 · {preview.plugin_key}</small>
            <h3 id="plugin-preview-title">{uiText('安装插件预览', 'Plugin installation preview')}</h3></div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭插件预览"
            onClick={() => setPreview(null)}>{uiText('关闭', 'Close')}</button>
        </div>
        <p><strong>{preview.name} · {preview.version}</strong></p>
        {preview.manifest.description && <p>{preview.manifest.description}</p>}
        <div className="workspace-plugin-preview__digest">
          <span>SHA-256</span><code title={preview.digest}>{preview.digest}</code>
        </div>
        <div className="workspace-plugin-preview__scopes">
          <strong>请求的权限范围</strong>
          {preview.requested_scopes.length > 0
            ? <ul>{preview.requested_scopes.map(scope => <li key={scope}><code>{scope}</code></li>)}</ul>
            : <p>此版本未请求额外权限</p>}
        </div>
        {canManage && preview.requested_scopes.length > 0 && <label className="workspace-plugin-preview__consent">
          <input type="checkbox" checked={scopeConsent} onChange={event => setScopeConsent(event.currentTarget.checked)} />
          我已审阅并同意授予以上权限
        </label>}
        {!canManage && <p className="workspace-plugin-preview__readonly">你可以查看版本内容；安装和授权由工作区拥有者或管理员执行。</p>}
        <div className="workspace-plugin-preview__actions">
          {canManage && <button type="button" className="btn btn-primary" disabled={busy
            || (preview.requested_scopes.length > 0 && !scopeConsent)
            || installations.some(item => item.package_id === preview.package_id
              && item.package_version_id === preview.version_id)} onClick={() => void confirmInstall()}>
            {installations.some(item => item.package_id === preview.package_id) ? '确认升级' : '确认安装'}
          </button>}
          <button type="button" className="btn btn-ghost" onClick={() => setPreview(null)}>{uiText('返回', 'Back')}</button>
        </div>
      </section>
    </div>}
  </section>;
}
