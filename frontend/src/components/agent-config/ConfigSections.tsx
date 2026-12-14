import { useTranslation } from '../../language';
/**
 * 6 · 环境变量 / 7 · CLI 自定义参数 / 8 · MCP 服务绑定
 *
 * 三块都属于「运行时配置块」，后端落点是 `custom_env` / `custom_args` / `mcp_config` 三列
 * （v23 迁移已建列，PUT 也收录），本页同时写进 `model_config_json.env_vars|cli_args|mcp_servers`
 * —— 一次 PUT 两个落点，原因见 `.specs/ui-parity/P3-agent-config.md`「双写口径」。
 *
 * 与原型的一处**如实差异**：原型让 env 走专用端点（`PUT /api/agents/{id}/env`，带 rev 乐观锁、
 * 常规全字段请求带 env 直接 400）。本仓后端**没有** `/{id}/env` 与 `/{id}/mcp` 这两个端点
 * （`backend/routes/agents_api.py` 只有 CRUD + run/stop/scheduled-tasks/tools），所以本页三块
 * 只能随同一次 PUT 提交；乐观锁与「带 env 即 400」的防误改口径未实现，已在分区说明与 DoD 里标出。
 */
import { useEffect, useState } from 'react';
import { Plus, X, Eye } from 'lucide-react';
import { Section } from './Section';
import { F } from './fields';
import { MASK } from './model';
import type { EnvRow } from './model';
import WorkspaceMcpMounts from './WorkspaceMcpMounts';
import { getActiveWorkspaceId } from '../../lib/workspaceContext';

export function EnvVarsSection({ rows, setRows }: { rows: EnvRow[]; setRows: (next: EnvRow[]) => void }) {
  const uiText = useTranslation();
  function upd(i: number, next: Partial<EnvRow>) {
    setRows(rows.map(function (r, idx) { return idx === i ? Object.assign({}, r, next) : r; }));
  }
  return (
    <Section
      id="sec6" no={6} title="环境变量"
      note="值恒掩码：已存变量的值在界面上一律显示为 ****（哨兵=未改保留），要看明文得显式点「改值」再输入；保存时 **** 会被当成「不动原值」。"
      extra={<span className="chip mono">{rows.length} {uiText('项', 'items')}</span>}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {rows.map(function (r, i) {
          return (
            <div key={i} style={F.envRow}>
              <input aria-label={'环境变量名 ' + (i + 1)} placeholder="KEY" value={r.key}
                onChange={function (e) { upd(i, { key: e.target.value }); }} style={F.full} />
              {/* 掩码用普通文本框承载（不是 password 框）：password 框在列表/表单里会被浏览器
                  当成凭据管理器目标反复弹提示，而这里要的就是「看得见的 **** 哨兵」 */}
              <input aria-label={'环境变量值 ' + (i + 1)} placeholder="VALUE" value={r.value}
                readOnly={r.masked}
                onChange={function (e) { upd(i, { value: e.target.value, masked: false }); }}
                style={Object.assign({}, F.full, { fontFamily: r.masked ? 'var(--font-mono)' : undefined })} />
              {r.masked ? (
                <button type="button" className="btn btn-ghost btn-sm" title="改值（解锁这一项）"
                  aria-label={'改值 ' + (i + 1)}
                  onClick={function () { upd(i, { masked: false, value: '' }); }}>
                  <Eye size={12} /> 改值
                </button>
              ) : (
                <button type="button" className="btn btn-ghost btn-sm" title="改回掩码（不保存改动）"
                  aria-label={'还原 ' + (i + 1)}
                  onClick={function () { upd(i, { masked: true, value: MASK }); }}>
                  还原
                </button>
              )}
              <button type="button" className="btn btn-ghost btn-sm" aria-label={'删除环境变量 ' + (i + 1)}
                title="删除这一行" onClick={function () { setRows(rows.filter(function (_x, idx) { return idx !== i; })); }}
                style={{ color: 'var(--red)' }}>
                <X size={12} />
              </button>
            </div>
          );
        })}
        <div>
          <button type="button" className="btn btn-ghost btn-sm"
            onClick={function () { setRows(rows.concat([{ key: '', value: '', masked: false }])); }}>
            <Plus size={12} /> 加一项
          </button>
        </div>
      </div>
    </Section>
  );
}

export function CliArgsSection({ items, setItems }: { items: string[]; setItems: (next: string[]) => void }) {
  const uiText = useTranslation();
  return (
    <Section
      id="sec7" no={7} title="CLI 自定义参数"
      note="一次一行 = 一个 argv 项：值里带空格也仍是单个字面量（不做 shell 展开、不拆行）。顺序即追加顺序，顺序由固定段 → 平台协议段 → 自定义段恒定。"
      extra={<span className="chip mono">{items.length} {uiText('项', 'items')}</span>}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {items.map(function (v, i) {
          const hasSpace = /\s/.test(v);
          return (
            <div key={i} style={F.lineRow1}>
              <input aria-label={'CLI 参数 ' + (i + 1)} placeholder={'#' + (i + 1) + ' 例如 --sandbox'}
                value={v} onChange={function (e) { setItems(items.map(function (x, idx) { return idx === i ? e.target.value : x; })); }}
                style={Object.assign({}, F.full, { fontFamily: 'var(--font-mono)' })} />
              <button type="button" className="btn btn-ghost btn-sm" aria-label={'删除 CLI 参数 ' + (i + 1)}
                onClick={function () { setItems(items.filter(function (_x, idx) { return idx !== i; })); }}
                style={{ color: 'var(--red)' }}>
                <X size={12} />
              </button>
              {hasSpace ? (
                <p style={F.hint}>
                  {'⚠️ 第 ' + (i + 1) + ' 行含空格：它是一个 argv 项，不会被拆成两个。要传两个参数就拆成两行。'}
                </p>
              ) : null}
            </div>
          );
        })}
        <div>
          <button type="button" className="btn btn-ghost btn-sm"
            onClick={function () { setItems(items.concat([''])); }}>
            <Plus size={12} /> 加一项
          </button>
        </div>
      </div>
      <p style={F.hint}>凭据不要放这里：argv 可被同机进程从 `ps` / `/proc/&lt;pid&gt;/cmdline` 读到，凭据走 6 区环境变量。</p>
    </Section>
  );
}

export function McpSection({ agentId, isNew, text, setText, error }: {
  agentId?: number; isNew: boolean; text: string; setText: (t: string) => void; error?: string | null;
}) {
  const uiText = useTranslation();
  const [bound, setBound] = useState<any[]>([]);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [pick, setPick] = useState('');
  const [mountError, setMountError] = useState<string | null>(null);

  function loadMounts(id: number) {
    fetch('/api/agents/' + id + '/tools')
      .then(function (response) { if (!response.ok) throw new Error('HTTP ' + response.status); return response.json(); })
      .then(function (data) { setBound((data.tools || []).filter(function (tool: any) { return tool.type === 'mcp'; })); setMountError(null); })
      .catch(function (cause) { setMountError('MCP 工具绑定读取失败：' + ((cause && cause.message) || String(cause))); });
  }

  useEffect(function () {
    fetch('/api/tools/catalog?type=mcp')
      .then(function (response) { if (!response.ok) throw new Error('HTTP ' + response.status); return response.json(); })
      .then(function (data) { setCatalog(data.tools || []); })
      .catch(function (cause) { setMountError('MCP 工具目录读取失败：' + ((cause && cause.message) || String(cause))); });
    if (agentId) loadMounts(agentId);
  }, [agentId]);

  function bind() {
    if (!agentId || !pick) return;
    fetch('/api/agents/' + agentId + '/tools', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool_id: Number(pick) }),
    }).then(function (response) {
      if (!response.ok) throw new Error('HTTP ' + response.status);
      setPick(''); loadMounts(agentId);
    }).catch(function (cause) { setMountError('绑定 MCP 工具失败：' + ((cause && cause.message) || String(cause))); });
  }

  function setEnabled(toolId: number, enabled: boolean) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/tools/' + toolId + '/enabled', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }),
    }).then(function (response) {
      if (!response.ok) throw new Error('HTTP ' + response.status);
      loadMounts(agentId);
    }).catch(function (cause) { setMountError('MCP 工具状态更新失败：' + ((cause && cause.message) || String(cause))); });
  }

  function unbind(toolId: number) {
    if (!agentId) return;
    fetch('/api/agents/' + agentId + '/tools/' + toolId, { method: 'DELETE' })
      .then(function (response) { if (!response.ok) throw new Error('HTTP ' + response.status); loadMounts(agentId); })
      .catch(function (cause) { setMountError('解绑 MCP 工具失败：' + ((cause && cause.message) || String(cause))); });
  }

  const boundIds = bound.map(function (tool: any) { return tool.id; });
  const available = catalog.filter(function (tool: any) { return boundIds.indexOf(tool.id) < 0; });
  return (
    <Section
      id="sec8" no={8} title="MCP 服务绑定"
      note="配置可直接编辑 MCP JSON，也可把工具库里的 MCP 服务挂到 Agent；禁用保留绑定但停止注入。"
      extra={<span className="chip mono">{bound.length ? `工具库 ${bound.length}` : text.trim() ? 'JSON 配置' : '未配置'}</span>}
    >
      <div role="region" aria-label="MCP 工具库绑定" style={{ marginBottom: 14 }}>
        {!isNew && agentId ? <WorkspaceMcpMounts agentId={agentId} workspaceId={getActiveWorkspaceId()} /> : null}
        <p className="section-title" style={{ fontSize: 11.5 }}>工具库 MCP 服务</p>
        {mountError ? <p role="alert" style={F.err}>{mountError}</p> : null}
        {isNew || !agentId ? <p style={F.hint}>先保存 Agent，之后才能绑定 MCP 服务。</p> : (
          <>
            <div className="toolbar" style={{ margin: '8px 0' }}>
              {bound.map(function (tool: any) { return (
                <span key={tool.id} className="chip">
                  {tool.name}
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, marginLeft: 6 }}>
                    <input type="checkbox" aria-label={'启用 MCP ' + tool.name}
                      checked={tool.enabled !== false} disabled={tool.available === false}
                      onChange={function (event) { setEnabled(tool.id, event.target.checked); }} /> {uiText('启用', 'Enable')}
                  </label>
                  <button type="button" aria-label={'解绑 MCP ' + tool.name} title={'解绑 ' + tool.name}
                    onClick={function () { unbind(tool.id); }}
                    style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, display: 'inline-flex' }}>
                    <X size={11} />
                  </button>
                </span>
              ); })}
              {bound.length === 0 ? <span style={F.hint}>尚未绑定工具库 MCP 服务</span> : null}
            </div>
            {available.length > 0 ? <div style={F.lineRow1}>
              <select aria-label="选择要绑定的 MCP 服务" value={pick} onChange={function (event) { setPick(event.target.value); }} style={F.full}>
                <option value="">（选择 MCP 服务）</option>
                {available.map(function (tool: any) { return <option key={tool.id} value={tool.id}>{tool.name}</option>; })}
              </select>
              <button type="button" className="btn btn-primary btn-sm" disabled={!pick} onClick={bind}><Plus size={12} /> {uiText('绑定', 'Link')}</button>
            </div> : <p style={F.hint}>暂无可绑定的 MCP 服务。</p>}
          </>
        )}
      </div>
      <label style={F.label} htmlFor="agent-mcp">MCP 配置 JSON（整体替换）</label>
      <textarea id="agent-mcp" aria-label="MCP 配置 JSON" rows={8} value={text}
        onChange={function (e) { setText(e.target.value); }}
        placeholder={'{\n  "filesystem": {\n    "transport": "stdio",\n    "command": "mcp-server-filesystem",\n    "args": ["--root", "/srv/repo"]\n  }\n}'}
        style={Object.assign({}, F.mono, { minHeight: 140 })} />
      {error ? <p role="alert" style={F.err}>MCP JSON 解析失败：{error}</p> : null}
      <div style={F.row}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={function () { setText(''); }}>
          清空 JSON 配置（不解绑工具库）
        </button>
        <span style={F.hint}>transport：stdio 带 command/args/env；http 带 url/header。两者都按敏感值处理（日志脱敏）。</span>
      </div>
    </Section>
  );
}
