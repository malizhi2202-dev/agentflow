import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { useAuth } from '../../stores/auth';
import { useProjects } from '../../stores/projects';
import { useAgents } from '../../stores/agents';

export type AclSubjectKind = 'user' | 'project' | 'team' | 'agent';

export interface AclEvalResult {
  allow: boolean;
  text: string;
  cls: string;
}

export function evalKnowledgeSourceAcl(
  kind: AclSubjectKind,
  entityId: string,
  src: { visibility?: string; agent_id?: number },
): AclEvalResult {
  if (kind === 'user') {
    if (entityId === 'admin' || !entityId) return { allow: true, text: '管理员 · 可读写', cls: 'pill-success' };
    if (src.visibility === 'public') return { allow: true, text: '公开源 · 只读可挂载', cls: 'pill-accent' };
    return { allow: false, text: '404 私有隔离', cls: 'pill-danger' };
  }
  if (kind === 'project') {
    if (src.visibility === 'public') return { allow: true, text: '公开源 · 可挂载引用', cls: 'pill-success' };
    return { allow: false, text: '未挂载且私有 · 不可用', cls: 'pill-danger' };
  }
  if (kind === 'team') {
    if (src.visibility === 'public') return { allow: true, text: '公开源 · 团队只读引用', cls: 'pill-accent' };
    return { allow: false, text: '非团队资产 · 404 隔离', cls: 'pill-danger' };
  }
  if (String(src.agent_id) === entityId) return { allow: true, text: 'Agent 自有源 · 可检索', cls: 'pill-success' };
  if (src.visibility === 'public') return { allow: true, text: '公开源 · 显式挂载可读', cls: 'pill-accent' };
  return { allow: false, text: '跨 Agent 私有 · 拒绝', cls: 'pill-danger' };
}

export function evalMemoryAcl(
  kind: AclSubjectKind,
  entityId: string,
  mem: { visibility?: string; owner_id?: string },
): AclEvalResult {
  if (kind === 'user') {
    if (entityId === 'admin' || entityId === mem.owner_id || !entityId) {
      return { allow: true, text: '拥有者 / 管理员 · 可读写', cls: 'pill-success' };
    }
    if (mem.visibility === 'public') return { allow: true, text: '公开只读 · 不泄源对话', cls: 'pill-accent' };
    return { allow: false, text: '404 私有记忆隔离', cls: 'pill-danger' };
  }
  if (mem.visibility === 'public') return { allow: true, text: '已授权公开规则 · 只读', cls: 'pill-accent' };
  return { allow: false, text: '私有记忆 · 需显式授权', cls: 'pill-warning' };
}

export default function AclPerspectiveBar({
  scopeTitle,
  kind,
  entityId,
  onKindChange,
  onEntityChange,
}: {
  scopeTitle: string;
  kind: AclSubjectKind;
  entityId: string;
  onKindChange: (next: AclSubjectKind) => void;
  onEntityChange: (next: string) => void;
}) {
  const uiText = useTranslation();
  const { userList, fetchUsers } = useAuth();
  const { projects, fetchProjects } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const [teams, setTeams] = useState<{ id: string; name: string }[]>([]);
  const [matrixOpen, setMatrixOpen] = useState(false);

  useEffect(() => {
    if (userList.length === 0) fetchUsers();
    if (projects.length === 0) fetchProjects();
    if (agents.length === 0) fetchAgents();
    fetch('/api/teams')
      .then((r) => r.json())
      .then((d) => {
        const raw = Array.isArray(d) ? d : d.teams || [];
        setTeams(raw.map((t: any) => ({ id: String(t.id), name: t.name || `团队 #${t.id}` })));
      })
      .catch(() => {});
  }, []);

  const options: { id: string; label: string }[] =
    kind === 'user'
      ? (userList.length > 0
          ? userList.map((u) => ({ id: u.id, label: `${u.name} (${u.role === 'admin' ? '管理员' : '普通用户'})` }))
          : [{ id: 'admin', label: '管理员 (测试) (管理员)' }])
      : kind === 'project'
        ? projects.map((p) => ({ id: String(p.id), label: p.name }))
        : kind === 'team'
          ? (teams.length > 0 ? teams.map((t) => ({ id: t.id, label: t.name })) : [{ id: 'team-1', label: '核心研发团队' }])
          : agents.map((a) => ({ id: String(a.id), label: a.name }));

  const effectiveId = options.some((o) => o.id === entityId) ? entityId : (options[0]?.id || '');

  useEffect(() => {
    if (effectiveId && effectiveId !== entityId) {
      onEntityChange(effectiveId);
    }
  }, [effectiveId, entityId, onEntityChange]);

  return (
    <div
      className="card card-pad"
      style={{ background: 'var(--bg-subtle)', display: 'flex', flexDirection: 'column', gap: 8, padding: '11px 14px' }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <strong style={{ fontSize: 12.5 }}>{scopeTitle}权限视角</strong>
          <div className="tabs" role="tablist" aria-label="权限访问主体类型">
            {([
              ['user', '👤 用户'],
              ['project', '📁 项目'],
              ['team', '👥 团队'],
              ['agent', '🤖 Agent'],
            ] as [AclSubjectKind, string][]).map(([k, label]) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={kind === k}
                className={`tab-btn ${kind === k ? 'active' : ''}`}
                style={{ padding: '3px 8px', fontSize: 11.5 }}
                onClick={() => onKindChange(k)}
              >
                {label}
              </button>
            ))}
          </div>
          <select
            aria-label="选择访问主体"
            className="input"
            style={{ height: 26, fontSize: 11.5, minWidth: 160 }}
            value={effectiveId}
            onChange={(e) => onEntityChange(e.target.value)}
          >
            {options.map((o) => (
              <option key={o.id} value={o.id}>{o.label}</option>
            ))}
          </select>
        </div>
        <button
          type="button"
          className="btn btn-sm btn-soft"
          aria-expanded={matrixOpen}
          onClick={() => setMatrixOpen((v) => !v)}
        >
          {matrixOpen ? '▾ 收起权限矩阵' : '📋 文档权限矩阵 (docs §3)'}
        </button>
      </div>

      {matrixOpen && (
        <div className="table-wrap" style={{ background: '#FFFFFF', border: '1px solid var(--border-subtle)', borderRadius: 8 }}>
          <table className="clean-table" style={{ fontSize: 11.5 }}>
            <thead>
              <tr>
                <th>{uiText('访问主体', 'Principal')}</th>
                <th>{uiText('公共知识分类', 'Public knowledge categories')}</th>
                <th>{uiText('外部知识源', 'External knowledge sources')}</th>
                <th>{uiText('项目 1:1 记忆空间', 'Project memory space')}</th>
                <th>{uiText('RSI 记忆中心', 'RSI memory center')}</th>
                <th>{uiText('权限撤回 / 边界', 'Access revocation / scope')}</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>👤 用户</strong></td>
                <td>{uiText('全局只读', 'Read-only for everyone')}</td>
                <td>本人读写 · 公开只读</td>
                <td>拥有者读写 · 成员/公开只读</td>
                <td>本人读写 · 公开只读（不泄源对话）</td>
                <td>越权统一 404 · 公开不授写权</td>
              </tr>
              <tr>
                <td><strong>📁 项目</strong></td>
                <td>{uiText('全局只读', 'Read-only for everyone')}</td>
                <td>显式挂载已索引源（不共享凭据）</td>
                <td>1:1 专属空间（不跨项目复用）</td>
                <td>引用已授权 L2/L3 规则</td>
                <td>来源撤回公开后挂载立即失效</td>
              </tr>
              <tr>
                <td><strong>👥 团队</strong></td>
                <td>{uiText('全局只读', 'Read-only for everyone')}</td>
                <td>团队认领资产 &amp; 公开源</td>
                <td>按项目授予的明确团队角色访问</td>
                <td>按公开范围与域归属只读</td>
                <td>退出团队后对应项目权限立即失效</td>
              </tr>
              <tr>
                <td><strong>🤖 Agent</strong></td>
                <td>{uiText('全局只读', 'Read-only for everyone')}</td>
                <td>自有源 + 显式挂载公开源</td>
                <td>仅读取显式挂载且调用者有权空间</td>
                <td>按当前调用者身份实时鉴权检索</td>
                <td>撤权在工具/写回边界触发取消</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
