import { useTranslation } from '../language';
import { useEffect, useState, useCallback, useRef } from 'react';
import {
  Activity, RefreshCw, Clock,
  Pause, RotateCcw, X, Server, Cpu, BarChart3, Link2,
  Layers, Plus, Trash2, ChevronRight,
  GitBranch, CopyPlus, AlertTriangle,
} from 'lucide-react';
import { useControlPlane, AgentStatus, QueueItem, ReconcileEntry, ClusterStatus } from '../stores/controlPlane';
import { useDomains } from '../stores/domains';
import DomainPolicyCard from '../components/DomainPolicyCard';
import RsiSwitchesCard from '../components/control/RsiSwitchesCard';
import GoldenSetsCard from '../components/control/GoldenSetsCard';
import SchedulerBaseCard from '../components/control/SchedulerBaseCard';
import { useAgents, Agent } from '../stores/agents';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { useAuth } from '../stores/auth';

// ── 常量 ──
type TabKey = 'agents' | 'queue' | 'reconcile' | 'domains' | 'scheduler' | 'improvement' | 'golden-sets';

const STATUS_PRIORITY: Record<string, number> = {
  dead: 0,
  blocked: 1,
  running: 2,
  idle: 3,
};

const STATUS_CONFIG: Record<string, { color: string; bg: string; label: string }> = {
  standby:   { color: 'var(--text-muted)', bg: 'var(--bg-input)', label: '待命' },
  running:   { color: 'var(--green)',  bg: 'var(--green-bg)',  label: '运行中' },
  idle:      { color: 'var(--green)',  bg: 'var(--green-bg)',  label: '空闲' },
  blocked:   { color: 'var(--orange)', bg: 'var(--orange-bg)', label: '阻塞' },
  dead:      { color: 'var(--red)',    bg: 'var(--red-bg)',    label: '停止' },
};

function getStatusConfig(status: string) {
  return STATUS_CONFIG[status] || { color: 'var(--text-muted)', bg: 'var(--bg-input)', label: status || '未知' };
}

export function getHealthLabel(status: string) {
  if (status === 'healthy' || status === 'pass') return '健康';
  if (status === 'degraded' || status === 'fail') return '降级';
  if (status === 'unhealthy') return '异常';
  if (status === 'error') return '错误';
  if (status === 'skipped') return '未配置探针';
  return status === 'unknown' || !status ? '未知' : status;
}

export function getHealthColor(status: string) {
  if (status === 'healthy' || status === 'pass') return 'var(--green)';
  if (['unhealthy', 'error', 'fail', 'degraded'].includes(status)) return 'var(--red)';
  return 'var(--text-muted)';
}

// ── 样式片段 ──
const th: React.CSSProperties = {
  padding: '6px 8px', textAlign: 'left', color: 'var(--text-muted)',
  fontWeight: 500, fontSize: 10, whiteSpace: 'nowrap',
};

const td: React.CSSProperties = {
  padding: '6px 8px', fontSize: 12, color: 'var(--text)',
  whiteSpace: 'nowrap', borderBottom: '1px solid var(--border)',
};

// ── 组件 ──

function OverviewCards({ probes, queue }: { probes: AgentStatus[]; queue: QueueItem[] }) {
  const totalAgents = probes.length;
  const healthyCount = probes.filter(function(a) { return a.health === 'healthy'; }).length;
  const deadCount = probes.filter(function(a) { return a.status === 'dead' || a.health === 'unhealthy'; }).length;
  const queueCount = queue.length;

  const cards: { label: string; value: number; color?: string; sub: string }[] = [
    { label: 'Agent 总数', value: totalAgents, sub: '全部注册 Agent' },
    { label: '健康', value: healthyCount, color: 'var(--success, #0B6E47)', sub: 'healthy 状态' },
    { label: '异常', value: deadCount, color: deadCount > 0 ? 'var(--danger, #B91C2E)' : undefined, sub: 'dead / unhealthy' },
    { label: '队列任务', value: queueCount, color: 'var(--warning, #9A4E04)', sub: '待调度 / 执行中' },
  ];

  return (
    <div className="control-overview-cards grid-4" style={{ marginBottom: 12 }}>
      {cards.map(function(c) {
        return (
          <div key={`card-${c.label}`} className="kpi-card control-metric-card">
            <div className="kpi-label control-metric-label">{c.label}</div>
            <div className="kpi-value control-metric-value" style={c.color ? { color: c.color } : undefined}>{c.value}</div>
            <div className="kpi-sub">{c.sub}</div>
          </div>
        );
      })}
    </div>
  );
}

function AgentRow({
  agent,
  isSelected,
  onClick,
}: {
  agent: AgentStatus;
  isSelected: boolean;
  onClick: () => void;
}) {
  const sc = getStatusConfig(agent.status);
  const tokenPct = agent.token_hard_limit > 0
    ? Math.min(100, Math.round(agent.tokens_used / agent.token_hard_limit * 100))
    : 0;

  return (
    <tr
      onClick={onClick}
      style={{
        cursor: 'pointer',
        background: isSelected ? 'var(--bg-selected)' : 'transparent',
        borderBottom: '1px solid var(--border)',
        transition: 'background 0.1s',
      }}
      onMouseEnter={function(e) {
        if (!isSelected) (e.currentTarget as HTMLElement).style.background = 'var(--bg-card-hover)';
      }}
      onMouseLeave={function(e) {
        if (!isSelected) (e.currentTarget as HTMLElement).style.background = 'transparent';
      }}
    >
      <td style={td}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{
            width: 8, height: 8, borderRadius: '50%', display: 'inline-block', flexShrink: 0,
            background: sc.color,
          }} />
          <span style={{ fontWeight: 500 }}>{agent.agent_name}</span>
        </div>
      </td>
      <td style={td}>
        <span style={{
          display: 'inline-flex', alignItems: 'center', gap: 4,
          padding: '2px 8px', borderRadius: 3, fontSize: 10,
          background: sc.bg, color: sc.color, fontWeight: 500,
        }}>
          <span style={{ width: 5, height: 5, borderRadius: '50%', background: sc.color, display: 'inline-block' }} />
          {sc.label}
        </span>
      </td>
      <td style={td}>
        <span style={{
          display: 'inline-flex', alignItems: 'center', gap: 4,
          padding: '2px 8px', borderRadius: 3, fontSize: 10,
          background: 'var(--bg-input)',
          color: getHealthColor(agent.health),
          fontWeight: 500,
        }}>
          {getHealthLabel(agent.health)}
        </span>
      </td>
      <td style={td}>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{agent.model_name}</span>
      </td>
      <td style={td}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <div style={{ width: 60, height: 4, background: 'var(--bg-input)', borderRadius: 2, overflow: 'hidden' }}>
            <div style={{
              height: '100%', width: tokenPct + '%',
              background: tokenPct > 80 ? 'var(--red)' : tokenPct > 50 ? 'var(--orange)' : 'var(--green)',
              borderRadius: 2, transition: 'width 0.3s',
            }} />
          </div>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-secondary)' }}>
            {((agent.tokens_used ?? 0) / 1000).toFixed(0)}k / {((agent.token_hard_limit ?? 0) / 1000).toFixed(0)}k
          </span>
        </div>
      </td>
      <td style={{ ...td, fontSize: 10, color: 'var(--text-muted)' }}>
        {agent.last_heartbeat ? new Date(agent.last_heartbeat).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '-'}
      </td>
    </tr>
  );
}

function AgentListTab({
  probes,
  selectedAgent,
  onSelectAgent,
}: {
  probes: AgentStatus[];
  selectedAgent: number | null;
  onSelectAgent: (id: number) => void;
}) {
  const uiText = useTranslation();
  const sorted = probes.slice().sort(function(a, b) {
    const pa = STATUS_PRIORITY[a.status] ?? 99;
    const pb = STATUS_PRIORITY[b.status] ?? 99;
    return pa - pb;
  });
  const pagination = useClientPagination(sorted, 20, 'agent-status-list');

  if (sorted.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-muted)' }}>
        <Server size={32} style={{ opacity: 0.3, marginBottom: 12 }} />
        <p style={{ fontSize: 13, margin: 0 }}>暂无 Agent 数据</p>
        <p style={{ fontSize: 11, margin: '4px 0' }}>启动探针后将在此处显示 Agent 状态</p>
      </div>
    );
  }

  return (
    <div className="table-wrap">
      <table className="clean-table">
        <thead>
          <tr>
            <th>{uiText('Agent 名称', 'Agent name')}</th>
            <th>{uiText('运行状态', 'Run status')}</th>
            <th>{uiText('健康检查', 'Health check')}</th>
            <th>{uiText('模型', 'Model')}</th>
            <th>{uiText('今日含预留', 'Today incl. reservations')}</th>
            <th>{uiText('最近探测', 'Last probe')}</th>
          </tr>
        </thead>
        <tbody>
          {pagination.items.map(function(agent) {
            return (
              <AgentRow
                key={`agent-${agent.agent_id}`}
                agent={agent}
                isSelected={selectedAgent === agent.agent_id}
                onClick={function() { onSelectAgent(agent.agent_id); }}
              />
            );
          })}
        </tbody>
      </table>
      <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
    </div>
  );
}

function QueueTab({ queue }: { queue: QueueItem[] }) {
  const uiText = useTranslation();
  if (queue.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-muted)' }}>
        <Clock size={32} style={{ opacity: 0.3, marginBottom: 12 }} />
        <p style={{ fontSize: 13, margin: 0 }}>调度队列为空</p>
        <p style={{ fontSize: 11, margin: '4px 0' }}>暂无待调度或执行中的任务</p>
      </div>
    );
  }

  const statusStyle = function(st: string): React.CSSProperties {
    const map: Record<string, { c: string; bg: string; label: string }> = {
      queued:  { c: 'var(--orange)', bg: 'var(--orange-bg)', label: '排队中' },
      leased:  { c: 'var(--blue)',   bg: 'var(--blue-bg)',   label: '执行中（已租约）' },
      done:    { c: 'var(--green)',  bg: 'var(--green-bg)',  label: '完成' },
      failed:  { c: 'var(--red)',    bg: 'var(--red-bg)',    label: '失败' },
    };
    const m = map[st] || { c: 'var(--text-muted)', bg: 'var(--bg-input)', label: st };
    return { padding: '2px 8px', borderRadius: 3, fontSize: 10, background: m.bg, color: m.c, fontWeight: 500 };
  };
  const statusLabel = function(st: string) {
    const map: Record<string, string> = { queued: '排队中', leased: '执行中', done: '完成', failed: '失败' };
    return map[st] || st;
  };

  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--border-strong)', background: 'var(--bg-input)' }}>
            <th style={th}>{uiText('任务', 'Task')}</th>
            <th style={th}>{uiText('能力标签', 'Capabilities')}</th>
            <th style={th}>{uiText('域', 'Domain')}</th>
            <th style={th}>{uiText('状态', 'Status')}</th>
            <th style={th}>{uiText('优先级', 'Priority')}</th>
            <th style={th}>{uiText('租约持有者', 'Lease holder')}</th>
            <th style={th}>{uiText('入队时间', 'Queued at')}</th>
          </tr>
        </thead>
        <tbody>
          {queue.map(function(item) {
            return (
              <tr key={`queue-${item.id}`} style={{ borderBottom: '1px solid var(--border)' }}>
                <td style={{ ...td, fontFamily: 'var(--font-mono)', fontSize: 10 }}>{item.task_id}</td>
                <td style={td}>{item.label || '-'}</td>
                <td style={td}>{item.domain_id != null ? '#' + item.domain_id : uiText('未分类', 'Uncategorized')}</td>
                <td style={td}><span style={statusStyle(item.status)}>{statusLabel(item.status)}</span></td>
                <td style={{ ...td, fontFamily: 'var(--font-mono)' }}>
                  <span style={{
                    padding: '2px 6px', borderRadius: 3, fontSize: 10,
                    background: item.priority >= 80 ? 'var(--red-bg)' : item.priority >= 50 ? 'var(--orange-bg)' : 'var(--bg-input)',
                    color: item.priority >= 80 ? 'var(--red)' : item.priority >= 50 ? 'var(--orange)' : 'var(--text-secondary)',
                  }}>
                    P{item.priority}
                  </span>
                </td>
                <td style={{ ...td, fontSize: 10, color: 'var(--text-muted)' }}>
                  {item.lease_owner || '-'}
                  {item.lease_owner && item.lease_expires_at ? '' : ''}
                </td>
                <td style={{ ...td, fontSize: 10, color: 'var(--text-muted)' }}>
                  {item.enqueued_at ? new Date(item.enqueued_at).toLocaleString('zh-CN') : '-'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ReconcileTab({ entries }: { entries: ReconcileEntry[] }) {
  const uiText = useTranslation();
  if (entries.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-muted)' }}>
        <RotateCcw size={32} style={{ opacity: 0.3, marginBottom: 12 }} />
        <p style={{ fontSize: 13, margin: 0 }}>暂无 Reconcile 日志</p>
        <p style={{ fontSize: 11, margin: '4px 0' }}>系统未检测到漂移或尚未执行 reconcile</p>
      </div>
    );
  }

  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--border-strong)', background: 'var(--bg-input)' }}>
            <th style={th}>ID</th>
            <th style={th}>{uiText('目标', 'Target')}</th>
            <th style={th}>{uiText('结果', 'Result')}</th>
            <th style={th}>{uiText('消息', 'Message')}</th>
            <th style={th}>{uiText('操作者', 'Actor')}</th>
            <th style={th}>{uiText('时间', 'Time')}</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(function(entry) {
            return (
              <tr key={`reconcile-${entry.id}`} style={{ borderBottom: '1px solid var(--border)' }}>
                <td style={{ ...td, fontFamily: 'var(--font-mono)', fontSize: 10 }}>#{entry.id}</td>
                <td style={td}>{entry.orchestration_name}</td>
                <td style={td}>
                  <span style={{
                    padding: '2px 8px', borderRadius: 3, fontSize: 10,
                    background: entry.drift_detected ? 'var(--red-bg)' : 'var(--green-bg)',
                    color: entry.drift_detected ? 'var(--red)' : 'var(--green)',
                  }}>
                    {entry.status}
                  </span>
                </td>
                <td style={{ ...td, maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {entry.message || '-'}
                </td>
                <td style={td}>{entry.actor || '—'}</td>
                <td style={{ ...td, fontSize: 10, color: 'var(--text-muted)' }}>
                  {entry.created_at ? new Date(entry.created_at).toLocaleString('zh-CN') : '-'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ── 域树 Tab ──

function isAgentHealthy(status: string): boolean {
  return status === 'running' || status === 'standby';
}

function CapabilityGroupRow({
  capability,
  agents,
  isExpanded,
  onToggle,
  autoRouteEnabled,
  queueCount,
  onRoute,
  onScale,
  routeLoading,
  scaleLoading,
}: {
  capability: string;
  agents: Agent[];
  isExpanded: boolean;
  onToggle: () => void;
  autoRouteEnabled: boolean;
  queueCount: number;
  onRoute: (capability: string) => void;
  onScale: (capability: string) => void;
  routeLoading: boolean;
  scaleLoading: boolean;
}) {
  const uiText = useTranslation();
  const healthyCount = agents.filter(function(a) { return isAgentHealthy(a.status); }).length;
  const totalCount = agents.length;

  const th: React.CSSProperties = {
    textAlign: 'left', padding: '6px 8px', fontSize: 10, fontWeight: 600,
    color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em',
    borderBottom: '1px solid var(--border)',
  };
  const td: React.CSSProperties = {
    padding: '6px 8px', borderBottom: '1px solid var(--border)',
    fontSize: 11, color: 'var(--text)',
  };

  return (
    <div style={{ marginBottom: 4, border: '1px solid var(--border)', borderRadius: 4, overflow: 'hidden' }}>
      {/* 能力组头部 */}
      <div
        onClick={onToggle}
        style={{
          display: 'flex', alignItems: 'center', gap: 8,
          padding: '8px 12px', cursor: 'pointer',
          background: isExpanded ? 'var(--bg-selected)' : 'var(--bg-input)',
          transition: 'background 0.15s', userSelect: 'none',
          borderBottom: isExpanded ? '1px solid var(--border)' : 'none',
        }}
      >
        <span style={{
          color: 'var(--text-muted)', display: 'flex', alignItems: 'center',
          transition: 'transform 0.2s', transform: isExpanded ? 'rotate(90deg)' : 'rotate(0deg)',
        }}>
          <ChevronRight size={14} />
        </span>
        <span style={{ fontWeight: 600, fontSize: 12, flex: 1, color: 'var(--text)' }}>
          📦 {capability}
        </span>
        <span style={{
          fontSize: 10, color: healthyCount === totalCount ? 'var(--green)' : 'var(--orange)',
          background: 'var(--bg-card)', padding: '1px 6px', borderRadius: 8,
          fontWeight: 500,
        }}>
          {healthyCount} healthy / {totalCount} total
        </span>
        {/* 排队数 Badge */}
        {queueCount > 0 && (
          <span style={{
            fontSize: 10, color: 'var(--orange)',
            background: 'var(--orange-bg)', padding: '1px 6px', borderRadius: 8,
            fontWeight: 600, display: 'flex', alignItems: 'center', gap: 3,
          }}>
            <AlertTriangle size={10} />
            排队: {queueCount}
          </span>
        )}
        {/* 自动路由按钮 */}
        {autoRouteEnabled && (
          <button
            onClick={function(e) { e.stopPropagation(); onRoute(capability); }}
            disabled={routeLoading}
            title="自动路由 - 选择负载最低的 Agent"
            style={{
              padding: '4px 10px', background: 'var(--blue)', color: '#fff',
              border: 'none', borderRadius: 4, cursor: routeLoading ? 'wait' : 'pointer',
              fontSize: 10, fontWeight: 500, display: 'flex', alignItems: 'center', gap: 3,
            }}
          >
            <GitBranch size={11} />
            {routeLoading ? '路由中...' : '路由'}
          </button>
        )}
        {/* 弹性缩放按钮 */}
        {autoRouteEnabled && (
          <button
            onClick={function(e) { e.stopPropagation(); onScale(capability); }}
            disabled={scaleLoading}
            title="弹性缩放 - 创建 Agent 副本"
            style={{
              padding: '4px 10px', background: 'var(--green)', color: '#fff',
              border: 'none', borderRadius: 4, cursor: scaleLoading ? 'wait' : 'pointer',
              fontSize: 10, fontWeight: 500, display: 'flex', alignItems: 'center', gap: 3,
            }}
          >
            <CopyPlus size={11} />
            {scaleLoading ? '扩容中...' : '扩容'}
          </button>
        )}
      </div>

      {/* 展开的 Agent 列表 */}
      {isExpanded && (
        <div style={{ padding: '4px 8px 8px' }}>
          {agents.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 12, color: 'var(--text-muted)', fontSize: 11 }}>
              无 Agent
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                <thead>
                  <tr style={{ background: 'var(--bg-input)' }}>
                    <th style={{ ...th, paddingLeft: 10 }}>{uiText('Agent 名称', 'Agent name')}</th>
                    <th style={th}>{uiText('状态', 'Status')}</th>
                    <th style={th}>{uiText('模型', 'Model')}</th>
                    <th style={th}>{uiText('运行时', 'Runtime')}</th>
                  </tr>
                </thead>
                <tbody>
                  {agents.map(function(agent) {
                    const statusStyle = agent.status === 'running'
                      ? { color: 'var(--green)', bg: 'var(--green-bg)', label: '运行中' }
                      : agent.status === 'standby'
                      ? { color: 'var(--text-muted)', bg: 'var(--bg-input)', label: '待机' }
                      : { color: 'var(--orange)', bg: 'var(--orange-bg)', label: agent.status || '未知' };
                    return (
                      <tr
                        key={`cap-agent-${agent.id}`}
                        style={{ borderBottom: '1px solid var(--border)' }}
                      >
                        <td style={{ ...td, fontWeight: 500, paddingLeft: 10, fontSize: 11 }}>
                          {agent.name}
                        </td>
                        <td style={td}>
                          <span style={{
                            display: 'inline-flex', alignItems: 'center', gap: 4,
                            padding: '2px 6px', borderRadius: 3, fontSize: 9,
                            background: statusStyle.bg, color: statusStyle.color, fontWeight: 500,
                          }}>
                            <span style={{ width: 5, height: 5, borderRadius: '50%', background: statusStyle.color, display: 'inline-block' }} />
                            {statusStyle.label}
                          </span>
                        </td>
                        <td style={{ ...td, fontFamily: 'var(--font-mono)', fontSize: 10 }}>
                          {agent.model_name}
                        </td>
                        <td style={{ ...td, fontSize: 10, color: 'var(--text-secondary)' }}>
                          {agent.runtime}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function DomainAccordionRow({
  domainKey,
  name,
  agentCount,
  isExpanded,
  onToggle,
  isDefault,
  onDelete,
  agents,
  agentsLoading,
  expandedGroups,
  onToggleGroup,
  domainId,
  autoRouteEnabled,
  queueCounts,
  onRoute,
  onScale,
  routeLoading,
  scaleLoading,
}: {
  domainKey: string;
  name: string;
  agentCount: number;
  isExpanded: boolean;
  onToggle: () => void;
  isDefault?: boolean;
  onDelete?: () => void;
  agents: Agent[];
  agentsLoading: boolean;
  expandedGroups: Set<string>;
  onToggleGroup: (groupKey: string) => void;
  domainId: number | null;
  autoRouteEnabled: boolean;
  queueCounts: Record<string, number>;
  onRoute: (capability: string) => void;
  onScale: (capability: string) => void;
  routeLoading: boolean;
  scaleLoading: boolean;
}) {
  const uiText = useTranslation();
  // 按 capability 分组 agents
  const capabilityGroups = (function() {
    const groups: Record<string, Agent[]> = {};
    for (const agent of agents) {
      const cfg = agent.model_config_json || {};
      const caps: string[] = (cfg && typeof cfg === 'object' && Array.isArray(cfg.capabilities))
        ? cfg.capabilities
        : [];
      if (caps.length === 0) {
        // 无 capability → "未分类"
        if (!groups['未分类']) groups['未分类'] = [];
        groups['未分类'].push(agent);
      } else {
        for (const cap of caps) {
          if (!groups[cap]) groups[cap] = [];
          groups[cap].push(agent);
        }
      }
    }
    return groups;
  })();

  return (
    <div
      style={{
        border: '1px solid var(--border)',
        borderRadius: 8,
        marginBottom: 8,
        overflow: 'hidden',
        background: 'var(--bg-card)',
      }}
    >
      {/* 域头部 */}
      <div
        onClick={onToggle}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '12px 16px',
          cursor: 'pointer',
          background: isExpanded ? 'var(--bg-selected)' : 'var(--bg-card)',
          borderBottom: isExpanded ? '1px solid var(--border)' : 'none',
          transition: 'background 0.15s',
          userSelect: 'none',
        }}
      >
        <span style={{ color: 'var(--text-muted)', display: 'flex', alignItems: 'center', transition: 'transform 0.2s', transform: isExpanded ? 'rotate(90deg)' : 'rotate(0deg)' }}>
          <ChevronRight size={16} />
        </span>
        <Layers size={16} style={{ color: isDefault ? 'var(--text-muted)' : 'var(--blue)' }} />
        <span style={{ fontWeight: 600, fontSize: 13, flex: 1, color: isDefault ? 'var(--text-muted)' : 'var(--text)' }}>
          {name}
        </span>
        <span style={{
          fontSize: 11, color: 'var(--text-muted)',
          background: 'var(--bg-input)', padding: '2px 8px', borderRadius: 10,
          fontWeight: 500,
        }}>
          {agentCount} {uiText('个 Agent', 'agents')}
        </span>
        {!isDefault && onDelete && (
          <button
            onClick={function(e) { e.stopPropagation(); onDelete(); }}
            title="删除域"
            style={{
              padding: '4px 8px', background: 'none', border: '1px solid var(--border)',
              borderRadius: 4, cursor: 'pointer', color: 'var(--text-muted)',
              fontSize: 10, display: 'flex', alignItems: 'center', gap: 3,
            }}
          >
            <Trash2 size={12} />
            {uiText('删除', 'Delete')}
          </button>
        )}
      </div>

      {/* 展开的能力组列表 */}
      {isExpanded && (
        <div style={{ padding: '8px 16px 12px' }}>
          {domainId !== null && <DomainPolicyCard domainId={domainId} />}
          {agentsLoading ? (
            <div style={{ textAlign: 'center', padding: 16, color: 'var(--text-muted)', fontSize: 12 }}>
              {uiText('加载中...', 'Loading…')}
            </div>
          ) : Object.keys(capabilityGroups).length === 0 ? (
            <div style={{ textAlign: 'center', padding: 16, color: 'var(--text-muted)', fontSize: 12 }}>
              此域暂无 Agent
            </div>
          ) : (
            Object.keys(capabilityGroups).sort().map(function(cap) {
              var groupAgents = capabilityGroups[cap];
              var groupKey = domainKey + ':' + cap;
              var capQueueCount = queueCounts[groupKey] || 0;
              return (
                <CapabilityGroupRow
                  key={groupKey}
                  capability={cap}
                  agents={groupAgents}
                  isExpanded={expandedGroups.has(groupKey)}
                  onToggle={function() { onToggleGroup(groupKey); }}
                  autoRouteEnabled={autoRouteEnabled}
                  queueCount={capQueueCount}
                  onRoute={onRoute}
                  onScale={onScale}
                  routeLoading={routeLoading}
                  scaleLoading={scaleLoading}
                />
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

function DomainTreeTab() {
  const uiText = useTranslation();
  const { domains, fetchDomains, createDomain, deleteDomain, autoRoute, queueCounts, routeToAgent, scaleAgents, fetchQueueCounts } = useDomains();
  const { fetchAgentsByDomain } = useAgents();

  const [expandedKeys, setExpandedKeys] = useState<Set<string>>(new Set());
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(new Set());
  const [domainAgents, setDomainAgents] = useState<Record<string, Agent[]>>({});
  const [agentsLoading, setAgentsLoading] = useState<Record<string, boolean>>({});
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newDomainName, setNewDomainName] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState<number | null>(null);
  const [defaultAgentCount, setDefaultAgentCount] = useState(0);
  const [routeLoading, setRouteLoading] = useState(false);
  const [scaleLoading, setScaleLoading] = useState(false);
  // Track which domain gets the toggle (null = disabled state)
  const [activeDomainId] = useState<number | null>(null);

  // Route handler
  const handleRoute = async function(capability: string) {
    setRouteLoading(true);
    try {
      const result = await routeToAgent(activeDomainId, capability);
      if (result) {
        // Refresh queue counts
        if (activeDomainId !== null) {
          fetchQueueCounts(activeDomainId);
        }
      }
    } catch {
      // ignore
    } finally {
      setRouteLoading(false);
    }
  };

  // Scale handler
  const handleScale = async function(capability: string) {
    if (activeDomainId === null) return;
    setScaleLoading(true);
    try {
      const result = await scaleAgents(activeDomainId, capability, 5);
      // Refresh agents
      if (result && result.status === 'scaled') {
        const updatedAgents = await fetchAgentsByDomain(activeDomainId);
        setDomainAgents(function(prev) { return { ...prev, [String(activeDomainId)]: updatedAgents }; });
      }
    } catch {
      // ignore
    } finally {
      setScaleLoading(false);
    }
  };

  // 初始加载域列表 + 默认域 agent 数量
  useEffect(function() {
    fetchDomains();
    // 获取默认域 agent 数量
    fetchAgentsByDomain(null).then(function(agents) {
      setDefaultAgentCount(agents.length);
    }).catch(function() {});
  }, []);

  const toggleGroup = function(groupKey: string) {
    setExpandedGroups(function(prev) {
      const next = new Set(prev);
      if (next.has(groupKey)) {
        next.delete(groupKey);
      } else {
        next.add(groupKey);
      }
      return next;
    });
  };

  const toggleDomain = async function(key: string) {
    const newKeys = new Set(expandedKeys);
    if (newKeys.has(key)) {
      newKeys.delete(key);
    } else {
      newKeys.add(key);
      // 缓存未加载则拉取
      if (!domainAgents[key]) {
        setAgentsLoading(function(prev) { return { ...prev, [key]: true }; });
        const domainId = key === 'default' ? null : parseInt(key, 10);
        try {
          const agents = await fetchAgentsByDomain(domainId);
          setDomainAgents(function(prev) { return { ...prev, [key]: agents }; });
          if (key === 'default') setDefaultAgentCount(agents.length);
        } catch {
          // ignore
        } finally {
          setAgentsLoading(function(prev) { return { ...prev, [key]: false }; });
        }
      }
    }
    setExpandedKeys(newKeys);
  };

  const handleCreate = async function() {
    const name = newDomainName.trim();
    if (!name) return;
    try {
      await createDomain(name);
      setNewDomainName('');
      setShowCreateModal(false);
      fetchDomains();
    } catch (e: any) {
      alert(e.message || '创建失败');
    }
  };

  const handleDelete = async function(id: number) {
    await deleteDomain(id);
    setDeleteConfirm(null);
    // 从展开集合中移除
    const newKeys = new Set(expandedKeys);
    newKeys.delete(String(id));
    setExpandedKeys(newKeys);
    // 清除缓存
    setDomainAgents(function(prev) {
      const next = { ...prev };
      delete next[String(id)];
      return next;
    });
    fetchDomains();
  };

  // 按 id 排序域
  const sortedDomains = domains.slice().sort(function(a, b) { return a.id - b.id; });

  return (
    <div>
      {/* 头部 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div style={{ fontSize: 14, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Layers size={16} style={{ color: 'var(--blue)' }} />
          隔离域管理
        </div>
        <button
          onClick={function() { setShowCreateModal(true); }}
          style={{
            display: 'flex', alignItems: 'center', gap: 5,
            padding: '7px 14px', background: 'var(--blue)', color: '#fff',
            border: 'none', borderRadius: 5, cursor: 'pointer',
            fontSize: 12, fontWeight: 500,
          }}
        >
          <Plus size={14} />
          新建域
        </button>
      </div>

      {/* 默认域 */}
      <DomainAccordionRow
        domainKey="default"
        name="默认域"
        agentCount={defaultAgentCount}
        isExpanded={expandedKeys.has('default')}
        onToggle={function() { toggleDomain('default'); }}
        isDefault={true}
        agents={domainAgents['default'] || []}
        agentsLoading={agentsLoading['default'] || false}
        expandedGroups={expandedGroups}
        onToggleGroup={toggleGroup}
        domainId={null}
        autoRouteEnabled={autoRoute['default'] || false}
        queueCounts={queueCounts}
        onRoute={handleRoute}
        onScale={handleScale}
        routeLoading={routeLoading}
        scaleLoading={scaleLoading}
      />

      {/* 其他域 */}
      {sortedDomains.length === 0 ? (
        <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)', fontSize: 13 }}>
          暂无隔离域，点击「新建域」创建
        </div>
      ) : (
        sortedDomains.map(function(domain) {
          const key = String(domain.id);
          return (
            <DomainAccordionRow
              key={`domain-${domain.id}`}
              domainKey={key}
              name={domain.name}
              agentCount={domain.agent_count ?? 0}
              isExpanded={expandedKeys.has(key)}
              onToggle={function() { toggleDomain(key); }}
              onDelete={function() { setDeleteConfirm(domain.id); }}
              agents={domainAgents[key] || []}
              agentsLoading={agentsLoading[key] || false}
              expandedGroups={expandedGroups}
              onToggleGroup={toggleGroup}
              domainId={domain.id}
              autoRouteEnabled={autoRoute[key] || false}
              queueCounts={queueCounts}
              onRoute={handleRoute}
              onScale={handleScale}
              routeLoading={routeLoading}
              scaleLoading={scaleLoading}
            />
          );
        })
      )}

      {/* 新建域 Modal */}
      {showCreateModal && (
        <div
          onClick={function() { setShowCreateModal(false); }}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 100,
          }}
        >
          <div
            onClick={function(e) { e.stopPropagation(); }}
            style={{
              background: 'var(--bg-card)', borderRadius: 8, padding: 24,
              width: 360, border: '1px solid var(--border)',
              boxShadow: '0 8px 32px rgba(0,0,0,0.3)',
            }}
          >
            <h4 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 16px' }}>
              {uiText('新建隔离域', 'New isolation domain')}
            </h4>
            <input
              autoFocus
              value={newDomainName}
              onChange={function(e) { setNewDomainName(e.target.value); }}
              onKeyDown={function(e) { if (e.key === 'Enter') handleCreate(); }}
              placeholder="输入域名称"
              style={{
                width: '100%', padding: '8px 12px',
                border: '1px solid var(--border)', borderRadius: 4,
                background: 'var(--bg-input)', color: 'var(--text)',
                fontSize: 13, outline: 'none', boxSizing: 'border-box',
              }}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 }}>
              <button
                onClick={function() { setShowCreateModal(false); }}
                style={{
                  padding: '7px 16px', background: 'var(--bg-input)',
                  border: '1px solid var(--border)', borderRadius: 4,
                  cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12,
                }}
              >
                {uiText('取消', 'Cancel')}
              </button>
              <button
                onClick={handleCreate}
                style={{
                  padding: '7px 16px', background: 'var(--blue)', color: '#fff',
                  border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12,
                }}
              >
                {uiText('创建', 'Create')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 删除确认 */}
      {deleteConfirm !== null && (
        <div
          onClick={function() { setDeleteConfirm(null); }}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 100,
          }}
        >
          <div
            onClick={function(e) { e.stopPropagation(); }}
            style={{
              background: 'var(--bg-card)', borderRadius: 8, padding: 24,
              width: 360, border: '1px solid var(--border)',
              boxShadow: '0 8px 32px rgba(0,0,0,0.3)',
            }}
          >
            <h4 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 8px', color: 'var(--red)' }}>
              {uiText('⚠ 确认删除', '⚠ Confirm deletion')}
            </h4>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', margin: '0 0 16px', lineHeight: 1.6 }}>
              删除该域后，域内所有 Agent 将自动回归默认域（domain_id 置为 NULL）。
              此操作不可撤销。
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button
                onClick={function() { setDeleteConfirm(null); }}
                style={{
                  padding: '7px 16px', background: 'var(--bg-input)',
                  border: '1px solid var(--border)', borderRadius: 4,
                  cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12,
                }}
              >
                {uiText('取消', 'Cancel')}
              </button>
              <button
                onClick={function() { handleDelete(deleteConfirm); }}
                style={{
                  padding: '7px 16px', background: 'var(--red)', color: '#fff',
                  border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12,
                }}
              >
                {uiText('确认删除', 'Confirm deletion')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── 详情面板 ──
function DetailPanel({
  agent,
  onClose,
  onAction,
  actionLoading,
}: {
  agent: AgentStatus;
  onClose: () => void;
  onAction: (action: 'reschedule' | 'restart' | 'pause') => void;
  actionLoading: string | null; // action name or null
}) {
  const uiText = useTranslation();
  const tokenHardPct = agent.token_hard_limit > 0
    ? Math.min(100, Math.round(agent.tokens_used / agent.token_hard_limit * 100))
    : 0;
  const tokenSoftPct = agent.token_soft_limit > 0
    ? Math.min(100, Math.round(agent.tokens_used / agent.token_soft_limit * 100))
    : 0;

  return (
    <div style={{
      position: 'absolute', top: 0, right: 0, bottom: 0, width: 420, maxWidth: '100%', boxSizing: 'border-box',
      background: 'var(--bg-sidebar)', borderLeft: '1px solid var(--border)',
      overflow: 'auto', zIndex: 10, padding: 20,
      display: 'flex', flexDirection: 'column', gap: 16,
      boxShadow: '-4px 0 20px rgba(0,0,0,0.3)',
    }}>
      {/* 头部 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h3 style={{ fontSize: 16, fontWeight: 600, margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: getStatusConfig(agent.status).color, display: 'inline-block' }} />
            {agent.agent_name}
          </h3>
          <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>Agent #{agent.agent_id} · {agent.runtime}</div>
        </div>
        <button onClick={onClose}
          style={{ padding: 4, background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', borderRadius: 4 }}
        >
          <X size={18} />
        </button>
      </div>

      <div style={{ height: 1, background: 'var(--border)' }} />

      <div className="card" style={{ padding: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 600 }}>{uiText('最近探测', 'Last probe')}</div>
        <div style={{ color: getHealthColor(agent.health) }}>{getHealthLabel(agent.health)}</div>
        <div>{agent.last_heartbeat ? new Date(agent.last_heartbeat).toLocaleString('zh-CN') : '无记录'}</div>
        <div className="muted">探针结果独立于执行状态；未配置探针不能判断存活。</div>
      </div>

      {/* 探针区 2: 能力检查 */}
      <div className="card" style={{ padding: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Cpu size={14} color="var(--blue)" />
          能力检查
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>{uiText('模型', 'Model')}</span>
            <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--blue)' }}>{agent.model_name}</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>{uiText('运行时', 'Runtime')}</span>
            <span style={{ fontFamily: 'var(--font-mono)' }}>{agent.runtime}</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>{uiText('运行状态', 'Run status')}</span>
            <span style={{ color: getStatusConfig(agent.status).color }}>{getStatusConfig(agent.status).label}</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>健康状态</span>
            <span style={{ color: getHealthColor(agent.health) }}>
              {getHealthLabel(agent.health)}
            </span>
          </div>
        </div>
      </div>

      {/* 探针区 3: 依赖状态 */}
      <div className="card" style={{ padding: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Link2 size={14} color="var(--purple)" />
          依赖状态
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>Agent 注册</span>
            <span style={{ color: 'var(--green)' }}>✓ 已连接</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>服务连接</span>
            <span style={{ color: 'var(--green)' }}>✓ 可达</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>工作流绑定</span>
            <span style={{ color: 'var(--text-muted)' }}>—</span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--text-secondary)' }}>知识库连接</span>
            <span style={{ color: 'var(--text-muted)' }}>—</span>
          </div>
        </div>
      </div>

      {/* 探针区 4: 负载条 */}
      <div className="card" style={{ padding: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
          <BarChart3 size={14} color="var(--orange)" />
          负载监控
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 4 }}>
              <span style={{ color: 'var(--text-secondary)' }}>{uiText('今日含预留', 'Today incl. reservations')}</span>
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text)' }}>
                {(agent.tokens_used ?? 0).toLocaleString()} / {(agent.token_hard_limit ?? 0).toLocaleString()}
              </span>
            </div>
            <div style={{ height: 6, background: 'var(--bg-input)', borderRadius: 3, overflow: 'hidden' }}>
              <div style={{
                height: '100%', width: tokenHardPct + '%',
                background: tokenHardPct > 80 ? 'var(--red)' : tokenHardPct > 50 ? 'var(--orange)' : 'var(--green)',
                borderRadius: 3, transition: 'width 0.4s',
              }} />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 9, color: 'var(--text-muted)', marginTop: 2 }}>
              <span>软限制: {(agent.token_soft_limit ?? 0).toLocaleString()}</span>
              <span>{tokenHardPct}% 硬限制</span>
            </div>
          </div>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 4 }}>
              <span style={{ color: 'var(--text-secondary)' }}>软限制使用率</span>
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text)' }}>{tokenSoftPct}%</span>
            </div>
            <div style={{ height: 6, background: 'var(--bg-input)', borderRadius: 3, overflow: 'hidden' }}>
              <div style={{
                height: '100%', width: tokenSoftPct + '%',
                background: tokenSoftPct > 90 ? 'var(--red)' : tokenSoftPct > 60 ? 'var(--orange)' : 'var(--blue)',
                borderRadius: 3, transition: 'width 0.4s',
              }} />
            </div>
          </div>
        </div>
      </div>

      <div style={{ height: 1, background: 'var(--border)' }} />

      {/* 操作按钮 */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
          {uiText('操作', 'Actions')}
        </div>

        <button
          title="尚未接入执行适配器"
          disabled
          style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
            padding: '10px 14px', background: 'var(--blue)', color: '#fff',
            border: 'none', borderRadius: 6, cursor: actionLoading ? 'wait' : 'pointer',
            fontSize: 13, fontWeight: 500, opacity: actionLoading ? 0.7 : 1,
            transition: 'opacity 0.2s',
          }}
        >
          {actionLoading === 'reschedule' ? (
            <><RefreshCw size={14} style={{ animation: 'spin 1s linear infinite' }} /> 重新调度中...</>
          ) : (
            <><RotateCcw size={14} /> 重新调度未接入</>
          )}
        </button>

        <button
          title="尚未接入执行适配器"
          disabled
          style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
            padding: '10px 14px', background: 'var(--bg-card)',
            color: 'var(--orange)', border: '1px solid var(--orange)',
            borderRadius: 6, cursor: actionLoading ? 'wait' : 'pointer',
            fontSize: 13, fontWeight: 500, opacity: actionLoading ? 0.7 : 1,
            transition: 'opacity 0.2s',
          }}
        >
          {actionLoading === 'restart' ? (
            <><RefreshCw size={14} style={{ animation: 'spin 1s linear infinite' }} /> 强制重启中...</>
          ) : (
            <><RefreshCw size={14} /> 重启未接入</>
          )}
        </button>

        <button
          onClick={function() { onAction('pause'); }}
          disabled={actionLoading !== null}
          style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
            padding: '10px 14px', background: 'var(--bg-card)',
            color: 'var(--text-secondary)', border: '1px solid var(--border)',
            borderRadius: 6, cursor: actionLoading ? 'wait' : 'pointer',
            fontSize: 13, fontWeight: 500, opacity: actionLoading ? 0.7 : 1,
            transition: 'opacity 0.2s',
          }}
        >
          {actionLoading === 'pause' ? (
            <><RefreshCw size={14} style={{ animation: 'spin 1s linear infinite' }} /> 暂停中...</>
          ) : (
            <><Pause size={14} /> 暂停接收</>
          )}
        </button>
      </div>
    </div>
  );
}

function ClusterStrip({ cluster }: { cluster: ClusterStatus | null }) {
  const uiText = useTranslation();
  if (!cluster) return null;
  const leaseNames: Record<string, string> = {
    'cron-scheduler': '定时任务',
    'runtime-watcher': 'runtime 监控',
    'reconcile-loop': '调和循环',
  };
  const active = Object.keys(cluster.leases || {}).filter(function(k) {
    return cluster.leases[k] && cluster.leases[k].active;
  });

  return (
    <details className="panel" style={{ marginBottom: 14, padding: '10px 14px' }}>
      <summary style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12 }}>
        <Server size={14} />
        <strong style={{ color: 'var(--text)' }}>实例与调度信息</strong>
        <span className="chip mono">{cluster.instance_id || '—'}</span>
        <span className="chip">{cluster.deploy_mode || 'standalone'}</span>
        <span className="chip">队列 {cluster.queue?.total ?? 0} · 执行中 {cluster.queue?.leased ?? 0}</span>
        <span className="chip">活动循环 {active.length}</span>
      </summary>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8, marginTop: 12, fontSize: 11.5 }}>
        <div className="panel" style={{ padding: 10 }}><strong>活动循环</strong>
          {active.length === 0 ? <p className="page-note">当前没有活动循环。</p> : active.map((key) => <div key={key} style={{ marginTop: 6 }}>{leaseNames[key] || key} <span className="chip mono">{(cluster.leases?.[key]?.owner || '').split(':')[0] || '—'}</span></div>)}
        </div>
        <div className="panel" style={{ padding: 10 }}><strong>运行配置</strong>
          <div style={{ marginTop: 6 }}>选主租约 · {cluster.lease_ttl_seconds ?? 30} 秒</div>
          <div style={{ marginTop: 6, color: 'var(--text-muted)' }}>进程内任务 · {(cluster.process_local || []).length ? cluster.process_local.join('、') : uiText('无', 'None')}</div>
        </div>
      </div>
    </details>
  );
}

// ── 主页面 ──
export default function AgentControlPlane() {
  const uiText = useTranslation();
  const isAdmin = useAuth((state) => state.isAdmin);
  const {
    probes, queue, reconcile, cluster, selectedAgent, loading,
    fetchProbes, fetchQueue, fetchReconcile, fetchCluster, fetchRsi,
    restartAgent, setSelectedAgent,
  } = useControlPlane();

  const [activeTab, setActiveTab] = useState<TabKey>('agents');
  const tabButtons = useRef<Partial<Record<TabKey, HTMLButtonElement | null>>>({});
  const [actionLoading, setActionLoading] = useState<string | null>(null);

  const refreshAll = useCallback(function() {
    fetchProbes();
    if (isAdmin) {
      fetchQueue();
      fetchReconcile();
      fetchCluster();
      fetchRsi();
    }
  }, [isAdmin, fetchProbes, fetchQueue, fetchReconcile, fetchCluster, fetchRsi]);

  // 初始加载 + 3 秒轮询（useRef 防泄漏）
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(function() {
    refreshAll();
    intervalRef.current = setInterval(function() {
      fetchProbes();
      if (isAdmin) {
        fetchQueue();
        fetchReconcile();
      }
    }, 3000);
    return function() {
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, [refreshAll, fetchProbes, fetchQueue, fetchReconcile, isAdmin]);

  const selectedAgentData = selectedAgent !== null
    ? probes.find(function(a) { return a.agent_id === selectedAgent; }) || null
    : null;

  const handleAction = useCallback(async function(action: 'reschedule' | 'restart' | 'pause') {
    if (!selectedAgentData) return;
    setActionLoading(action);
    try {
      if (action === 'restart') {
        await restartAgent(selectedAgentData.agent_id);
      } else if (action === 'reschedule') {
        await fetch('/api/control-plane/agent/' + selectedAgentData.agent_id + '/reschedule', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
        });
      } else if (action === 'pause') {
        await fetch('/api/control-plane/agent/' + selectedAgentData.agent_id + '/pause', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
        });
      }
      // 操作完成后刷新数据
      await fetchProbes();
    } catch {
      // silently handled
    } finally {
      setActionLoading(null);
    }
  }, [selectedAgentData, restartAgent, fetchProbes]);

  const allTabs: { key: TabKey; label: string; icon: React.ReactNode; count: number }[] = [
    { key: 'agents', label: 'Agent 状态', icon: <Server size={15} />, count: probes.length },
    { key: 'queue', label: '调度队列', icon: <Clock size={15} />, count: queue.length },
    { key: 'domains', label: '隔离域', icon: <Layers size={15} />, count: 0 },
    { key: 'reconcile', label: '调和记录', icon: <RotateCcw size={15} />, count: reconcile.length },
    { key: 'scheduler', label: '调度配置', icon: <Cpu size={15} />, count: 0 },
    { key: 'improvement', label: '改进开关', icon: <Activity size={15} />, count: 0 },
    { key: 'golden-sets', label: '金标集', icon: <BarChart3 size={15} />, count: 0 },
  ];
  const tabs = isAdmin ? allTabs : allTabs.filter((tab) => tab.key === 'agents');

  return (
    <div className="agent-control-page page" style={{ gap: 12, height: '100%', overflow: 'auto', position: 'relative' }}>
      {/* 原型顶部 4 列 KPI 卡（全局常驻） + 工具条 */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <span className="pill pill-neutral">自动刷新 · 3 秒</span>
          {isAdmin && <span className="pill pill-neutral mono">副本 {cluster ? cluster.instance_id : '未接入'}</span>}
        </div>
        <button
          className="btn btn-sm"
          onClick={refreshAll}
          title={isAdmin ? '刷新控制面数据' : '刷新你拥有的 Agent 状态'}
        >
          <RefreshCw size={13} style={loading ? { animation: 'spin 1s linear infinite' } : undefined} />
          {uiText('刷新', 'Refresh')}
        </button>
      </div>

      <OverviewCards probes={probes} queue={isAdmin ? queue : []} />

      <div className="underline-tabs control-view-tabs" role="tablist" aria-label="Agent 管控页面" style={{ overflowX: 'auto', whiteSpace: 'nowrap', marginBottom: 0 }}>
        {tabs.map(function(t) {
          return (
            <button
              key={`tab-${t.key}`}
              role="tab"
              id={`control-tab-${t.key}`}
              aria-controls={`control-panel-${t.key}`}
              aria-selected={activeTab === t.key}
              tabIndex={activeTab === t.key ? 0 : -1}
              ref={(button) => { tabButtons.current[t.key] = button; }}
              onKeyDown={(event) => {
                if (event.altKey || event.ctrlKey || event.metaKey) return;
                const index = tabs.findIndex((tab) => tab.key === t.key);
                const target = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1
                  : event.key === 'ArrowRight' ? (index + 1) % tabs.length
                  : event.key === 'ArrowLeft' ? (index - 1 + tabs.length) % tabs.length : -1;
                if (target < 0) return;
                event.preventDefault();
                const key = tabs[target].key;
                setActiveTab(key);
                if (key !== 'agents') setSelectedAgent(null);
                tabButtons.current[key]?.focus();
              }}
              onClick={function() { setActiveTab(t.key); if (t.key !== 'agents') setSelectedAgent(null); }}
              className={'utab' + (activeTab === t.key ? ' active' : '')}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              {t.icon}
              <span>{t.label}</span>
              {t.count > 0 && (
                <span className={`pill ${activeTab === t.key ? 'pill-accent' : 'pill-neutral'}`} style={{ fontSize: 10.5, padding: '0 6px' }}>
                  {t.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className={isAdmin && activeTab !== 'improvement' ? 'grid-main-side' : undefined} style={{ alignItems: 'start' }}>
        <div className="card card-pad" style={{ minWidth: 0 }}>
          <section role="tabpanel" id="control-panel-agents" aria-labelledby="control-tab-agents" hidden={activeTab !== 'agents'}>
            {isAdmin && <ClusterStrip cluster={cluster} />}
            <div style={{ display: 'flex', position: 'relative' }}>
              <div style={{ flex: 1, minWidth: 0, transition: 'margin-right 0.25s var(--ease)', marginRight: selectedAgentData ? 436 : 0 }}>
                <AgentListTab
                  probes={probes}
                  selectedAgent={selectedAgent}
                  onSelectAgent={function(id) { setSelectedAgent(id); }}
                />
              </div>
              {selectedAgentData && <DetailPanel agent={selectedAgentData} onClose={function() { setSelectedAgent(null); }} onAction={handleAction} actionLoading={actionLoading} />}
            </div>
          </section>
          {isAdmin && <section role="tabpanel" id="control-panel-queue" aria-labelledby="control-tab-queue" hidden={activeTab !== 'queue'}><QueueTab queue={queue} /></section>}
          {isAdmin && <section role="tabpanel" id="control-panel-domains" aria-labelledby="control-tab-domains" hidden={activeTab !== 'domains'}><DomainTreeTab /></section>}
          {isAdmin && <section role="tabpanel" id="control-panel-reconcile" aria-labelledby="control-tab-reconcile" hidden={activeTab !== 'reconcile'}><ReconcileTab entries={reconcile} /></section>}
          {isAdmin && <section role="tabpanel" id="control-panel-scheduler" aria-labelledby="control-tab-scheduler" hidden={activeTab !== 'scheduler'}><SchedulerBaseCard /></section>}
          {isAdmin && <section role="tabpanel" id="control-panel-improvement" aria-labelledby="control-tab-improvement" hidden={activeTab !== 'improvement'}><RsiSwitchesCard /></section>}
          {isAdmin && <section role="tabpanel" id="control-panel-golden-sets" aria-labelledby="control-tab-golden-sets" hidden={activeTab !== 'golden-sets'}><GoldenSetsCard /></section>}
        </div>

        {isAdmin && activeTab !== 'improvement' && (
          <aside className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="section-header" style={{ marginBottom: 4 }}>
              <span className="section-title">RSI 自动体总闸与开关</span>
              <button type="button" className="btn btn-sm btn-soft" onClick={() => setActiveTab('improvement')}>
                管理开关 →
              </button>
            </div>
            <div className="action-row" style={{ paddingInline: 0 }}>
              <div>
                <strong style={{ fontSize: 12.5 }}>探针与健康守护</strong>
                <div className="muted" style={{ fontSize: 11 }}>仅检查已配置的健康检查地址；暂不支持自动重启</div>
              </div>
              <span className="pill">按配置探测</span>
            </div>
            <div className="action-row" style={{ paddingInline: 0 }}>
              <div>
                <strong style={{ fontSize: 12.5 }}>域隔离与归因护栏</strong>
                <div className="muted" style={{ fontSize: 11 }}>originator ⟂ accountable 双列归因约束</div>
              </div>
              <span className="pill pill-accent">生效中</span>
            </div>
            <div className="action-row" style={{ paddingInline: 0 }}>
              <div>
                <strong style={{ fontSize: 12.5 }}>RSI 改进提案与金标门禁</strong>
                <div className="muted" style={{ fontSize: 11 }}>两拍评估 + 冻结金标集影子重放校验</div>
              </div>
              <button type="button" className="btn btn-sm" onClick={() => setActiveTab('golden-sets')}>查看金标集</button>
            </div>
          </aside>
        )}
      </div>

    </div>
  );
}
