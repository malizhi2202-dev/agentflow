import { useTranslation } from '../../language';
/**
 * 4 · 运行时与模型 / 5 · 执行设置 / 14 · 闸门
 *
 * 4 区使用 Agent 可选运行时列表：daemon 注册项 + 平台本机可直接调用的 CLI。
 * 纯派生，**不新造注册表**（RULINGS 2026-10-15：Provider / API Key 旧宇宙已裁撤，模型目录由运行时暴露）。
 *
 * 5 / 14 区按「后端有没有这一列 + PUT 收不收」两问决定形态：
 * - token 软/硬上限：Agent 表有两列、PUT 收录 → 可编辑；
 * - token 预算：Agent 表有对应字段并支持写入；执行规则在闸门区只读查看。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Section, ReadRow } from './Section';
import { F } from './fields';
import { showValue } from './model';
import { useRuntimes } from '../../stores/runtimes';
import { uniqueRuntimesByCli, modelsForRuntime, modelsErrorForRuntime } from '../../utils/runtimeOptions';
import { getActiveWorkspaceId } from '../../lib/workspaceContext';

type WorkspaceRuntimeProfile = {
  id: string; display_name: string; runtime_type: string; enabled: boolean;
  command_name: string; fixed_args: string[]; description?: string;
};

type DiscoveredModel = {
  id: string; label: string; default?: boolean;
  thinking?: { supported?: string[]; default?: string } | null;
  service_tiers?: string[];
  supports_explicit_standard_service_tier?: boolean;
};
type ModelDiscovery = {
  id: string; runtime_id: number; status: 'pending' | 'running' | 'completed' | 'failed' | 'timeout';
  models: DiscoveredModel[]; unavailable_models: Array<{ id: string; label: string; reason?: string }>;
  supported: boolean; error?: string; cached?: boolean;
};

export function RuntimeSection({ data, patch, isNew }: { data: any; patch: (p: any) => void; isNew: boolean }) {
  const uiText = useTranslation();
  const registry = useRuntimes();
  const [fetched, setFetched] = useState(false);
  const workspaceId = Number(data.workspace_id || getActiveWorkspaceId() || 0) || null;
  const [profiles, setProfiles] = useState<WorkspaceRuntimeProfile[]>([]);
  const [profilesLoading, setProfilesLoading] = useState(false);
  const [profilesError, setProfilesError] = useState('');
  const [discovery, setDiscovery] = useState<ModelDiscovery | null>(null);
  const [discoveryError, setDiscoveryError] = useState('');
  const [discoveryLoading, setDiscoveryLoading] = useState(false);
  const discoveryGeneration = useRef(0);

  // 运行时发现：一次拉全（同一 store 与「运行时」页共享，不另开缓存）
  useEffect(function () {
    Promise.all([registry.fetchRegistry(), registry.fetchAgentOptions()]).then(function () { setFetched(true); });
  }, []);

  useEffect(function () {
    let current = true;
    if (!workspaceId) { setProfiles([]); setProfilesLoading(false); setProfilesError(''); return () => { current = false; }; }
    setProfilesLoading(true);
    fetch('/api/workspaces/' + workspaceId + '/runtime-profiles')
      .then(async function (response) {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || '工作区运行时配置读取失败');
        if (current) { setProfiles(Array.isArray(body) ? body : []); setProfilesError(''); }
      })
      .catch(function (error) { if (current) setProfilesError(error instanceof Error ? error.message : '工作区运行时配置读取失败'); })
      .finally(function () { if (current) setProfilesLoading(false); });
    return function () { current = false; };
  }, [workspaceId]);

  const discoveredRuntimes = registry.agentOptions.length ? registry.agentOptions : registry.registry;
  // Agent 运行时支持 DSh / Hermes / Codex / Claude Code（含服务端共享运行时与已注册任务执行器）。
  const availableRuntimes = discoveredRuntimes.filter(function (runtime) {
    return runtime.cli === 'hermes' || runtime.cli === 'dsh'
      || runtime.cli === 'codex' || runtime.cli === 'claude_code'
      || runtime.host_kind === 'server_shared'
      || (runtime.task_execution_ready && !!runtime.executor_id);
  });
  const options = uniqueRuntimesByCli(availableRuntimes);
  // 工作区运行时配置是管理员/用户在工作区内显式登记的执行端，本身带 enabled 开关；
  // 不再按「Agent 聊天运行时只认 DSh/Hermes」二次收窄，否则 Codex 等执行端无法绑定。
  const selectableProfiles = profiles.filter(function (profile) {
    return profile.runtime_type === 'hermes' || profile.runtime_type === 'dsh'
      || (profile.enabled === true || profile.runtime_type === 'codex' || profile.runtime_type === 'claude_code');
  });
  const known = options.some(function (rt) { return rt.cli === data.runtime; });
  const remoteCandidates = availableRuntimes.filter(function (rt) {
    return rt.cli === data.runtime && rt.id > 0 && !!rt.executor_id && rt.status === 'online';
  });
  const modelSource = data.runtime_registry_id != null
    ? remoteCandidates.find(function (rt) { return rt.id === Number(data.runtime_registry_id); })
    : data.runtime_profile_id
      ? remoteCandidates.find(function (rt) { return rt.profile_id === data.runtime_profile_id; })
      : remoteCandidates.length === 1 && options.find(function (rt) { return rt.cli === data.runtime; })?.source !== 'local_provider'
        ? remoteCandidates[0] : undefined;
  const modelSourceId = modelSource?.id ?? null;
  const ambiguousRemoteSource = modelSourceId === null && remoteCandidates.length > 1;
  const models = modelSourceId !== null
    ? discovery?.runtime_id === modelSourceId && discovery.status === 'completed' && discovery.supported
      ? (discovery.models || []).map(function (model) { return model.id; }) : []
    : data.runtime && !ambiguousRemoteSource ? modelsForRuntime(availableRuntimes, data.runtime) : [];
  const modelsErr = data.runtime ? modelsErrorForRuntime(availableRuntimes, data.runtime) : '';
  const selectedModel = modelSourceId !== null && discovery?.runtime_id === modelSourceId
    ? discovery?.models.find(function (item) { return item.id === data.model_name; }) : undefined;
  const thinkingOptions = selectedModel?.thinking?.supported || [];
  const serviceOptions = selectedModel?.service_tiers || [];
  const selectableTiers = selectedModel?.supports_explicit_standard_service_tier
    && !serviceOptions.includes('standard') ? ['standard', ...serviceOptions] : serviceOptions;
  const current = options.find(function (rt) { return rt.cli === data.runtime; });
  // 任务执行器候选取自全量发现结果：codex 等 CLI 也能注册 daemon 承接任务，
  // 同时允许绑定远端服务端共享运行时（host_kind === 'server_shared'，三端可用）。
  const taskTargets = (discoveredRuntimes || []).filter(function (rt) {
    return rt.cli === data.runtime && rt.status === 'online' && rt.task_execution_ready &&
      rt.source !== 'local_provider' && (rt.mine || rt.host_kind === 'server_shared') && !!rt.executor_id;
  });
  const sharedTaskTargets = taskTargets.filter(function (rt) { return rt.host_kind === 'server_shared'; });
  const localTaskTargets = taskTargets.filter(function (rt) { return rt.host_kind !== 'server_shared'; });
  const hasSharedCli = function (cli: string) {
    return availableRuntimes.some(function (rt) {
      return rt.cli === cli && rt.host_kind === 'server_shared' && rt.status === 'online';
    });
  };
  const sharedCliOptions = options.filter(function (rt) { return hasSharedCli(rt.cli); });
  const localCliOptions = options.filter(function (rt) { return !hasSharedCli(rt.cli); });

  const loadModels = useCallback(async function (force: boolean) {
    if (modelSourceId === null) return;
    const generation = ++discoveryGeneration.current;
    setDiscoveryLoading(true);
    setDiscoveryError('');
    try {
      const base = '/api/runtimes/' + modelSourceId + '/models';
      let response = await fetch(base + (force ? '?force=true' : ''), { method: 'POST' });
      let body = await response.json();
      if (!response.ok) throw new Error(body.detail || '模型目录发现失败');
      while (body.status === 'pending' || body.status === 'running') {
        await new Promise(function (resolve) { window.setTimeout(resolve, 1000); });
        if (generation !== discoveryGeneration.current) return;
        response = await fetch(base + '/' + encodeURIComponent(body.id));
        body = await response.json();
        if (!response.ok) throw new Error(body.detail || '模型目录读取失败');
      }
      if (generation !== discoveryGeneration.current) return;
      setDiscovery(body as ModelDiscovery);
      if (body.status !== 'completed') setDiscoveryError(body.error || '模型目录发现失败');
    } catch (error) {
      if (generation === discoveryGeneration.current) {
        setDiscoveryError(error instanceof Error ? error.message : '模型目录发现失败');
      }
    } finally {
      if (generation === discoveryGeneration.current) setDiscoveryLoading(false);
    }
  }, [modelSourceId]);

  useEffect(function () {
    setDiscovery(null);
    setDiscoveryError('');
    if (modelSourceId !== null) void loadModels(false);
    return function () { discoveryGeneration.current += 1; };
  }, [modelSourceId, loadModels]);

  /**
   * 切换运行时 = 模型 / thinking 档 / 服务档一并重选（原型 4 区口径）：
   * 模型 id 与档位语义都属该运行时的目录，跨运行时不通用，不做「尽力映射」。
   */
  function chooseRuntime(cli: string) {
    const next = modelsForRuntime(availableRuntimes, cli);
    const keepModel = next.indexOf(data.model_name) >= 0 ? data.model_name : '';
    patch({ runtime: cli, runtime_registry_id: null, runtime_profile_id: null, workspace_id: null, model_name: keepModel,
      model_provider: undefined, thinking_level: '', service_tier: '' });
  }

  function chooseProfile(profileId: string) {
    const profile = profiles.find(function (item) { return item.id === profileId && item.enabled; });
    if (!profile) {
      patch({ runtime_profile_id: null, workspace_id: null });
      return;
    }
    const next = modelsForRuntime(availableRuntimes, profile.runtime_type);
    patch({ runtime: profile.runtime_type, runtime_profile_id: profile.id, workspace_id: workspaceId,
      runtime_registry_id: null, model_name: next.indexOf(data.model_name) >= 0 ? data.model_name : '' });
  }

  // 新建 Agent 按用户约定优先选择 DSh，其次 Hermes。
  // 允许列表 = 运行时选择器可选项 + 已注册任务执行器的 CLI（如 codex）：
  // 后者绑到 Agent 是为了把「任务」派给该机器执行，同属合法运行时。
  const taskExecutorClis = discoveredRuntimes
    .filter(function (rt) { return rt.task_execution_ready && !!rt.executor_id; })
    .map(function (rt) { return rt.cli; });
  useEffect(function () {
    if (!isNew || options.length === 0) return;
    const allowed = ['hermes', 'dsh', 'codex', 'claude_code'].concat(taskExecutorClis);
    if (data.runtime && allowed.indexOf(data.runtime) < 0) {
      patch({ runtime: '', runtime_registry_id: null, runtime_profile_id: null,
        model_name: '', thinking_level: '', service_tier: '' });
      return;
    }
    if (data.runtime) return;
    const online = options.filter(function (r) { return r.status === 'online'; });
    const localCliPriority = ['dsh', 'hermes', 'codex', 'claude_code'];
    const preferredCli = localCliPriority.find(function (cli) {
      return online.some(function (r) { return r.cli === cli; });
    });
    if (preferredCli) patch({ runtime: preferredCli });
    else if (online.length > 0) patch({ runtime: online[0].cli });
  }, [availableRuntimes, isNew, data.runtime]);

  return (
    <Section
      id="sec4" no={4} title="运行时与模型"
      note="所有 Agent 使用 DSh 或 Hermes；新建时优先选择 DSh。模型目录由所选运行时暴露。"
      extra={<span className="chip info">Ollama 可选</span>}
    >
      <div role="region" aria-label="运行时 + 模型">
        <div style={F.grid2}>
          <div>
            <label style={F.label} htmlFor="agent-runtime">{uiText('运行时', 'Runtime')}</label>
            <select id="agent-runtime" aria-label={uiText('运行时', 'Runtime')} value={data.runtime || ''}
              onChange={function (e) { chooseRuntime(e.target.value); }} style={F.full}>
              {!data.runtime && <option value="">（未选择 · 先到「运行时」页确认在线）</option>}
              {data.runtime && !known && <option value={data.runtime} disabled>{data.runtime + '（已停用 · 请改用 DSh 或 Hermes）'}</option>}
              {sharedCliOptions.length > 0 ? (
                <>
                  <optgroup label="远端服务端共享运行时（三端可用）">
                    {sharedCliOptions.map(function (rt) {
                      const offline = rt.status !== 'online';
                      return (
                        <option key={rt.cli} value={rt.cli} disabled={offline} title="远端服务端共享运行时 · 三端可用">
                          {(rt.display_name || (rt.cli === 'claude_code' ? 'Claude Code' : rt.cli)) + ' · 远端共享' + (rt.version ? ' · ' + rt.version : '') + (offline ? ' · 离线 · 不可选' : ' · ✓在线')}
                        </option>
                      );
                    })}
                  </optgroup>
                  {localCliOptions.length > 0 && (
                    <optgroup label="本机 / 桌面桥接运行时">
                      {localCliOptions.map(function (rt) {
                        const offline = rt.status !== 'online';
                        const local = rt.source === 'local_provider';
                        return (
                          <option key={rt.cli} value={rt.cli} disabled={offline}
                            title={offline ? '离线运行时不可选：先确认 daemon 在线与已登录' : local ? '仅探测到平台主机已安装 CLI；使用服务账号登录态，未执行登录探测' : '在线'}>
                            {(rt.display_name || (rt.cli === 'claude_code' ? 'Claude Code' : rt.cli)) + (local ? ' · 本机 CLI' : '') + (rt.version ? ' · ' + rt.version : '') + (offline ? ' · 离线 · 不可选' : local ? ' · 登录态未检测' : ' · ✓在线')}
                          </option>
                        );
                      })}
                    </optgroup>
                  )}
                </>
              ) : options.map(function (rt) {
                const offline = rt.status !== 'online';
                const local = rt.source === 'local_provider';
                return (
                  <option key={rt.cli} value={rt.cli} disabled={offline}
                    title={offline ? '离线运行时不可选：先确认 daemon 在线与已登录' : local ? '仅探测到平台主机已安装 CLI；使用服务账号登录态，未执行登录探测' : '在线'}>
                    {(rt.display_name || (rt.cli === 'claude_code' ? 'Claude Code' : rt.cli)) + (local ? ' · 本机 CLI' : '') + (rt.version ? ' · ' + rt.version : '') + (offline ? ' · 离线 · 不可选' : local ? ' · 登录态未检测' : ' · ✓在线')}
                  </option>
                );
              })}
            </select>
            {registry.registryLoading ? <p style={F.hint}>正在读取已发现的运行时…</p> : null}
            {registry.registryError ? (
              <p role="alert" style={F.err}>运行时列表读取失败：{registry.registryError}</p>
            ) : null}
            {fetched && !registry.registryLoading && options.length === 0 ? (
              <p role="alert" style={F.err}>
                没有发现可用的 DSh 或 Hermes。请先配置其中一个运行时。
              </p>
            ) : null}
            {options.length > 0 ? (
              <p style={F.hint}>本机 CLI 由平台主机上的服务进程调用，沿用该服务账号的登录态；Ollama 是可选项。离线 daemon 项置灰不可选。</p>
            ) : null}
          </div>

          <div>
            {/* 「刷新模型列表」放在 label 外面：label 内嵌可标注元素（button）会让按钮也继承
                label 文本，`getByLabelText('模型')` 因此命中两个元素（既有用例就断在这） */}
            <div className="toolbar" style={{ marginBottom: 4 }}>
              <label style={Object.assign({}, F.label, { marginBottom: 0 })} htmlFor="agent-model">{uiText('模型', 'Model')}</label>
              <button type="button" onClick={function () {
                if (modelSourceId !== null) void loadModels(true);
                else void Promise.all([registry.fetchRegistry(), registry.fetchAgentOptions()]);
              }}
                disabled={registry.registryLoading || discoveryLoading} title="重新向运行时读取模型目录"
                className="btn btn-ghost btn-xs">
                <RefreshCw size={11} /> 刷新模型列表
              </button>
            </div>
            <select id="agent-model" aria-label={uiText('模型', 'Model')} value={data.model_name || ''}
              onChange={function (e) { patch({ model_name: e.target.value, thinking_level: '', service_tier: '' }); }}
              disabled={models.length === 0 || (modelSourceId !== null && discovery?.supported === false)}
              style={Object.assign({}, F.full, { opacity: models.length === 0 ? 0.65 : 1 })}
              title={models.length === 0 ? '该运行时未上报模型目录：留空即用运行时自身默认模型' : ''}>
              <option value="">{models.length > 0 ? '（留空 · 用运行时自身默认）' : '（该运行时未上报模型目录）'}</option>
              {models.map(function (m) {
                const found = discovery?.models.find(function (item) { return item.id === m; });
                return <option key={m} value={m}>{found?.label && found.label !== m ? found.label + ' · ' + m : m}</option>;
              })}
              {data.model_name && models.indexOf(data.model_name) < 0 && (
                <option value={data.model_name} disabled>{data.model_name + '（当前值 · 未在目录中）'}</option>
              )}
            </select>
            {modelSourceId !== null && discoveryLoading ? <p style={F.hint}>正在目标运行时发现模型…</p> : null}
            {discoveryError ? <p role="alert" style={F.err}>模型目录发现失败：{discoveryError}</p> : null}
            {discovery?.supported === false ? <p style={F.hint}>该运行时不支持逐 Agent 选择模型。</p> : null}
            {ambiguousRemoteSource ? <p style={F.hint}>同一 CLI 有多台机器；选择具体任务执行器或工作区运行时配置后再发现模型。</p> : null}
            {(discovery?.unavailable_models || []).map(function (item) {
              return <p key={item.id} style={F.hint}>{item.label} 暂不可选{item.reason ? '：' + item.reason : ''}</p>;
            })}
            {modelSourceId === null && modelsErr ? (
              <p role="alert" style={F.err}>模型目录不可读：{modelsErr}（留空即用运行时自身默认）</p>
            ) : data.runtime && models.length === 0 ? (
              <p style={F.hint}>该运行时暂未暴露模型目录（不是 0 个模型，是没读到）；留空即用运行时自身默认。</p>
            ) : models.length > 0 ? (
              <p style={F.hint}>{'目录来自运行时（共 ' + models.length + ' 个）；切换运行时后需重新选。'}</p>
            ) : (
              <p style={F.hint}>先选运行时，模型可选项才会出现。</p>
            )}
          </div>
        </div>

        <div style={Object.assign({}, F.grid2, { marginTop: 10 })}>
          <div>
            <label style={F.label} htmlFor="agent-thinking">thinking 档（thinking_level）</label>
            <select id="agent-thinking" aria-label="thinking 档" value={data.thinking_level || ''}
              onChange={function (e) { patch({ thinking_level: e.target.value }); }}
              disabled={!selectedModel || thinkingOptions.length === 0} style={F.full}>
              <option value="">默认（随模型）</option>
              {thinkingOptions.map(function (level) { return <option key={level} value={level}>{level}</option>; })}
              {data.thinking_level && !thinkingOptions.includes(data.thinking_level) &&
                <option value={data.thinking_level} disabled>{data.thinking_level + '（当前值 · 目录未支持）'}</option>}
            </select>
            <p style={F.hint}>{selectedModel?.thinking?.default
              ? '模型默认档：' + selectedModel.thinking.default + '；只显示此模型支持的档位。'
              : '选择带思考档位元数据的模型后可设置。'}</p>
          </div>
          <div>
            <label style={F.label} htmlFor="agent-tier">服务档（service_tier）</label>
            <select id="agent-tier" aria-label="服务档" value={data.service_tier || ''}
              onChange={function (e) { patch({ service_tier: e.target.value }); }}
              disabled={!selectedModel || selectableTiers.length === 0} style={F.full}>
              <option value="">默认（随运行时）</option>
              {selectableTiers.map(function (tier) { return <option key={tier} value={tier}>{tier}</option>; })}
              {data.service_tier && !selectableTiers.includes(data.service_tier) &&
                <option value={data.service_tier} disabled>{data.service_tier + '（当前值 · 目录未支持）'}</option>}
            </select>
            <p style={F.hint}>{selectedModel ? '只显示此模型目录宣告的服务档。' : '选择带服务档元数据的模型后可设置。'}</p>
          </div>
        </div>

        <div style={{ marginTop: 12 }}>
          <label style={F.label} htmlFor="agent-workspace-runtime-profile">{uiText('工作区运行时配置', 'Workspace runtime settings')}</label>
          <select id="agent-workspace-runtime-profile" aria-label={uiText('工作区运行时配置', 'Workspace runtime settings')}
            value={data.runtime_profile_id == null ? '' : String(data.runtime_profile_id)}
            onChange={function (event) { chooseProfile(event.target.value); }} style={F.full}
            disabled={!workspaceId || profilesLoading}>
            <option value="">平台默认运行时（不使用工作区配置）</option>
            {selectableProfiles.filter(function (profile) { return profile.enabled || String(profile.id) === String(data.runtime_profile_id); })
              .map(function (profile) { return <option key={profile.id} value={profile.id} disabled={!profile.enabled}>
                {profile.display_name + ' · ' + profile.runtime_type.toUpperCase() + (profile.enabled ? '' : ' · 已停用')}
              </option>; })}
          </select>
          {!workspaceId ? <p style={F.hint}>当前未选择工作区。先在顶部切换到工作区，或从工作区设置中创建运行时配置。</p>
            : profilesLoading ? <p style={F.hint}>正在读取工作区运行时配置…</p>
              : profilesError ? <p role="alert" style={F.err}>工作区运行时配置读取失败：{profilesError}</p>
                : profiles.length === 0 ? <p style={F.hint}>此工作区还没有运行时配置，可在工作区设置中添加。</p>
                  : <p style={F.hint}>配置由工作区 daemon 解析并执行；选择后，任务会等待对应 profile 的 daemon 上线。</p>}
        </div>

        <div style={{ marginTop: 12 }}>
          <label style={F.label} htmlFor="agent-task-executor">任务执行器</label>
          <select id="agent-task-executor" aria-label="任务执行器"
            value={data.runtime_registry_id == null ? '' : String(data.runtime_registry_id)}
            onChange={function (e) { patch({ runtime_registry_id: e.target.value ? Number(e.target.value) : null }); }}
            style={F.full} disabled={!!data.runtime_profile_id}>
            <option value="">平台本机运行时（默认）</option>
            {sharedTaskTargets.length > 0 && (
              <optgroup label="远端服务端共享运行时（三端可用）">
                {sharedTaskTargets.map(function (target) {
                  const paused = target.accepting === false;
                  return (
                    <option key={target.id} value={String(target.id)} disabled={paused}>
                      {(target.machine_name || target.display_name || target.cli) + ' · 远端共享 · ' + target.cli + (target.version ? ' · ' + target.version : '') + (paused ? ' · 暂停接单' : '')}
                    </option>
                  );
                })}
              </optgroup>
            )}
            {localTaskTargets.length > 0 && (
              <optgroup label="本机 / 桌面桥接运行时">
                {localTaskTargets.map(function (target) {
                  const paused = target.accepting === false;
                  return (
                    <option key={target.id} value={String(target.id)} disabled={paused}>
                      {(target.machine_name || target.display_name || target.cli) + ' · ' + target.cli + (target.version ? ' · ' + target.version : '') + (paused ? ' · 暂停接单' : '')}
                    </option>
                  );
                })}
              </optgroup>
            )}
            {data.runtime_registry_id != null && !taskTargets.some(function (target) { return target.id === Number(data.runtime_registry_id); }) &&
              <option value={String(data.runtime_registry_id)} disabled>当前执行器离线或未就绪</option>}
          </select>
          <p style={F.hint}>{data.runtime_profile_id
            ? '已由工作区运行时配置决定执行端；对应 daemon 离线时任务会排队等待，不会回退到其他执行器。'
            : '仅“任务”运行绑定到所选机器；普通聊天仍使用 Agent 当前 CLI 配置。可选项必须是同一拥有者的在线 DSh/Codex 执行器。'}</p>
          {!taskTargets.length && !data.runtime_profile_id ? <p style={F.hint}>暂无远程任务执行器。到“运行时”页注册本机执行器，并运行 daemon。</p> : null}
        </div>
      </div>

      <div style={{ marginTop: 10, borderTop: '1px solid var(--border)', paddingTop: 8 }}>
        <p className="section-title" style={{ fontSize: 11.5 }}>
          {'所选运行时能力 · ' + (current ? current.cli : '未选择')}
        </p>
        {current ? (
          <div style={F.grid2}>
            <ReadRow label="版本" value={showValue(current.version)} mono />
            <ReadRow label="协议族" value={showValue(current.protocol_family)} mono />
            <ReadRow label="模型目录" value={models.length + ' 个'} />
            <ReadRow label="上报能力" value={(current.capabilities && current.capabilities.length) ? current.capabilities.join(' · ') : '未上报'} />
          </div>
        ) : (
          <p style={F.hint}>未选择运行时（或所选运行时未被发现），因此没有可展示的能力。</p>
        )}
        <p style={F.hint}>能力项按运行时自报原样呈现 —— 平台不推断「会话续跑 / 平台托管 MCP」等未上报的能力。</p>
      </div>
    </Section>
  );
}

export function ExecutionSection({ data, patch }: { data: any; patch: (p: any) => void; isNew: boolean }) {
  return (
    <Section
      id="sec5" no={5} title="执行设置"
      note="每日额度按北京时间零点恢复，历史消耗保留。"
    >
      <div style={F.grid2}>
        <div>
          <label style={F.label} htmlFor="agent-token-soft">Token 软上限（每日提醒）</label>
          <input id="agent-token-soft" type="number" aria-label="Token 软上限" value={data.token_soft_limit ?? ''}
            onChange={function (e) { patch({ token_soft_limit: parseInt(e.target.value, 10) || 0 }); }} style={F.full} />
        </div>
        <div>
          <label style={F.label} htmlFor="agent-token-hard">Token 硬上限（每日可分配额度）</label>
          <input id="agent-token-hard" type="number" aria-label="Token 硬上限" value={data.token_hard_limit ?? ''}
            onChange={function (e) { patch({ token_hard_limit: parseInt(e.target.value, 10) || 0 }); }} style={F.full} />
        </div>
      </div>

    </Section>
  );
}

export function GateSection({ data }: { data: any; patch: (p: any) => void; isNew: boolean }) {
  return (
    <Section
      id="sec14" no={14} title="闸门"
      note="闸门加在状态转换层（动作者类型 × 目标状态），提示词契约不等于门禁；本区只如实呈现 Agent 行上的当前规则。"
      extra={<span className="chip info">当前执行规则</span>}
    >
      <div>
        <label style={F.label} htmlFor="agent-gate-pre">前置校验（gate_pre_check · 入队前）</label>
        <textarea id="agent-gate-pre" aria-label="前置校验" rows={2} readOnly
          value={data.gate_pre_check || ''} placeholder="（未配置 · 使用全局默认）"
          style={Object.assign({}, F.mono, { minHeight: 52, opacity: 0.85 })} />
      </div>
      <div style={{ marginTop: 8 }}>
        <label style={F.label} htmlFor="agent-gate-post">后置校验（gate_post_check · 交付前）</label>
        <textarea id="agent-gate-post" aria-label="后置校验" rows={2} readOnly
          value={data.gate_post_check || ''} placeholder="（未配置 · 使用全局默认）"
          style={Object.assign({}, F.mono, { minHeight: 52, opacity: 0.85 })} />
      </div>
      <div style={{ marginTop: 8 }}>
        <ReadRow label="IO 过滤" value={showValue(data.io_filter || 'none')} mono />
        <p style={F.hint}>IO 过滤与「执行参数」区是同一项设置，这里只读显示。</p>
      </div>
    </Section>
  );
}
