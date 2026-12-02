/** 编排画布 v2: YAML ↔ 画布 双向同步 + MD 转换工具函数. */
import type { Node, Edge } from '@xyflow/react';
import * as jsyaml from 'js-yaml';

// ═══════════════════════════════════════════
// Types
// ═══════════════════════════════════════════

// ── 15 种连线模式（v1 实现 13 种，v2 补 sub-orch / dynamic-router）──
export type EdgeType =
  // 顺序型
  | 'sequential' | 'pipeline'
  // 并发型
  | 'parallel' | 'fan-out'
  // 聚合型
  | 'fan-in' | 'map-reduce'
  // 路由型
  | 'fork' | 'condition'  // v2: 'dynamic-router'
  // 层级型
  | 'master-slave'  // v2: 'sub-orch'
  // 事件/人工型
  | 'event-trigger' | 'human-approval'
  // 容错/归档型
  | 'retry-fallback' | 'dead-letter';

export type TriggerType = 'auto' | 'event' | 'schedule' | 'manual' | 'human';
export type BackoffType = 'fixed' | 'exponential';
export type IoFilterType = 'none' | 'mask_pii' | 'schema_only';
export type WaitStrategy = 'wait_all' | 'wait_any' | 'wait_first' | 'wait_n' | 'no_wait';
export type MergeStrategy = 'merge_all' | 'merge_first' | 'merge_concat' | 'merge_pick' | 'no_merge';
export type DataScope = 'all' | 'subset' | 'masked';
export type TimeoutAction = 'degrade' | 'skip' | 'fail' | 'retry';

export interface RetryPolicy {
  max_retries: number;
  backoff: BackoffType;
  fallback_node: string | null;
}

export interface EdgeConfig {
  id: string;
  source: string;
  target: string;
  // 路由
  type: EdgeType;
  color: string;
  description: string;
  // 触发
  trigger_type: TriggerType;
  trigger_condition: string;
  // 数据
  data_scope: DataScope;
  subset_fields: string[];
  transform_expr: string;
  // IO Schema
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  // 等待与合并
  wait_strategy: WaitStrategy;
  wait_n_count: number;
  merge_strategy: MergeStrategy;
  timeout_seconds: number;
  timeout_action: TimeoutAction;
  // 安全
  gate_pre: string;
  gate_post: string;
  io_filter: IoFilterType;
  // 资源
  token_soft_limit: number;
  token_hard_limit: number;
  // 容错
  retry_policy: RetryPolicy;
  // 循环防护
  max_invocations: number;
}

export function defaultEdgeConfig(id: string, source: string, target: string): EdgeConfig {
  return {
    id, source, target,
    type: 'sequential',
    color: '#273449',
    description: '',
    trigger_type: 'auto',
    trigger_condition: '',
    data_scope: 'all',
    subset_fields: [],
    transform_expr: '',
    input_schema: { type: 'object', properties: {} },
    output_schema: { type: 'object', properties: {} },
    wait_strategy: 'wait_all',
    wait_n_count: 1,
    merge_strategy: 'merge_all',
    timeout_seconds: 60,
    timeout_action: 'degrade',
    gate_pre: 'noop',
    gate_post: 'noop',
    io_filter: 'none',
    token_soft_limit: 80000,
    token_hard_limit: 100000,
    retry_policy: { max_retries: 3, backoff: 'exponential', fallback_node: null },
    max_invocations: 1,
  };
}

export interface TopologyState {
  nodes: Node[];
  edges: Edge[];
}

// ═══════════════════════════════════════════
// YAML → Topology
// ═══════════════════════════════════════════

interface YamlAgent {
  name: string;
  kind?: string;
  spec?: {
    runtime?: string;
    model?: { provider?: string; name?: string };
    agent_id?: number;
    /** Legacy scene files stored Agent ids in this field. */
    workflow_id?: number;
  };
  position?: { x: number; y: number };
}

interface YamlRoute {
  from: string;
  to: string;
  type?: string;
  trigger_condition?: string;
  trigger_type?: string;
  description?: string;
}

/** 稳定的 agent 名称 → node ID 映射，统一使用避免 ID 漂移 */
export function agentNameToId(name: string): string {
  return `agent-${name.replace(/[^a-zA-Z0-9一-鿿_-]/g, '_')}`;
}

export function yamlToTopology(yamlText: string): {
  nodes: Node[];
  edges: Edge[];
  edgeConfigs: Map<string, EdgeConfig>;
} {
  const nodes: Node[] = [];
  const edges: Edge[] = [];
  const edgeConfigs = new Map<string, EdgeConfig>();

  if (!yamlText.trim()) return { nodes, edges, edgeConfigs };

  const doc = parseYamlSafe(yamlText);
  if (!doc || !doc.spec) return { nodes, edges, edgeConfigs };

  const agents: YamlAgent[] = doc.spec.agents || [];
  const routes: YamlRoute[] = doc.spec.routes || [];
  const explicitEntrypoints: string[] = Array.isArray(doc.spec.entrypoints) ? doc.spec.entrypoints : [];
  const explicitOutputs: string[] = Array.isArray(doc.spec.outputs) ? doc.spec.outputs : [];

  // 构建 name→id 映射，确保稳定性
  const nameToId = new Map<string, string>();
  agents.forEach((agent) => {
    nameToId.set(agent.name, agentNameToId(agent.name));
  });

  const maxX = Math.max(80, ...agents.map((agent) => agent.position?.x || 0));
  nodes.push({ id: 'scene-start', type: 'startNode', position: { x: 40, y: 250 }, data: { label: '开始 · 输入' } });

  agents.forEach((agent, i) => {
    const nid = agentNameToId(agent.name);
    nodes.push({
      id: nid,
      type: 'orchestrationNode',
      position: agent.position || { x: 50 + i * 250, y: 100 + (i % 2) * 150 },
      data: {
        label: agent.name,
        model: agent.spec?.model?.name || '',
        runtime: agent.spec?.runtime || 'custom',
        status: 'not_started',
        badge: agent.spec?.runtime || 'custom',
        agentId: agent.spec?.agent_id ?? agent.spec?.workflow_id,
      },
    });
  });

  nodes.push({ id: 'scene-end', type: 'endNode', position: { x: maxX + 360, y: 250 }, data: { label: '结束 · 输出' } });
  nameToId.set('START', 'scene-start');
  nameToId.set('END', 'scene-end');

  // 边 ID 去重计数
  const edgeIdCount = new Map<string, number>();
  routes.forEach((route) => {
    const sourceId = nameToId.get(route.from);
    const targetId = nameToId.get(route.to);

    // 跳过找不到源/目标的无效路由
    if (!sourceId || !targetId) return;

    const baseEdgeId = `edge-${route.from}-${route.to}`;
    const count = (edgeIdCount.get(baseEdgeId) || 0) + 1;
    edgeIdCount.set(baseEdgeId, count);
    const edgeId = count === 1 ? baseEdgeId : `${baseEdgeId}-${count}`;

    edges.push({
      id: edgeId,
      source: sourceId,
      target: targetId,
      type: route.type || 'sequential',
      label: route.type || '顺序',
    });

    edgeConfigs.set(edgeId, {
      ...defaultEdgeConfig(edgeId, route.from, route.to),
      type: (route.type as EdgeType) || 'sequential',
      trigger_condition: route.trigger_condition || '',
      trigger_type: (route.trigger_type as TriggerType) || 'auto',
      description: route.description || '',
    });
  });

  // New format keeps reserved START/END out of routes so older servers that
  // treat every route endpoint as an Agent name can still validate the scene.
  // Continue reading legacy START/END routes from already saved scenes.
  const hasLegacyReservedRoutes = routes.some((route) => route.from === 'START' || route.to === 'END');
  if (!hasLegacyReservedRoutes) {
    const addPseudoEdge = (from: string, to: string, label: string) => {
      const fromId = nameToId.get(from);
      const toId = nameToId.get(to);
      if (!fromId || !toId) return;
      const id = `edge-${from === 'START' ? 'scene-start' : fromId}-${to === 'END' ? 'scene-end' : toId}`;
      edges.push({ id, source: fromId, target: toId, type: 'sequential', label });
      edgeConfigs.set(id, defaultEdgeConfig(id, from, to));
    };
    explicitEntrypoints.forEach((name) => addPseudoEdge('START', name, '输入'));
    explicitOutputs.forEach((name) => addPseudoEdge(name, 'END', '输出'));
  }

  return { nodes, edges, edgeConfigs };
}

// ═══════════════════════════════════════════
// Topology → YAML
// ═══════════════════════════════════════════

export function topologyToYaml(
  nodes: Node[],
  edges: Edge[],
  edgeConfigs: Map<string, EdgeConfig>,
  name: string = 'my-orchestration',
): string {
  const agents = nodes
    .filter((node) => node.type !== 'startNode' && node.type !== 'endNode')
    .map((node) => {
      const agentId = Number(node.data.agentId);
      if (!Number.isInteger(agentId) || agentId <= 0) {
        throw new Error(`Agent「${node.data.label || '未命名'}」没有有效的 Agent ID，请从左侧 Agent 节点池添加`);
      }
      return {
        name: node.data.label || 'agent',
        kind: 'Agent',
        spec: {
          runtime: node.data.runtime || 'custom',
          model: {
            provider: 'openai',
            name: node.data.model || 'gpt-4o',
          },
          agent_id: agentId,
          // Backward compatibility: older server/schema versions still require
          // workflow_id, which historically carried the Agent id in scenes.
          workflow_id: agentId,
        },
        position: node.position,
      };
    });

  const routeName = (node: Node | undefined, fallback: string): string => {
    const id = String(node?.id || fallback);
    if (id === 'scene-start') return 'START';
    if (id === 'scene-end') return 'END';
    return String(node?.data?.label || fallback);
  };
  const routes: Record<string, unknown>[] = [];
  const entrypoints: string[] = [];
  const outputs: string[] = [];
  const agentNames = new Set<string>(agents.map((agent) => String(agent.name)));
  edges.forEach((edge) => {
    const fromNode = nodes.find((n) => n.id === edge.source);
    const toNode = nodes.find((n) => n.id === edge.target);
    const config = edgeConfigs.get(edge.id);
    const from = routeName(fromNode, edge.source);
    const to = routeName(toNode, edge.target);
    if (from === 'START' && agentNames.has(to)) {
      if (!entrypoints.includes(to)) entrypoints.push(to);
      return;
    }
    if (to === 'END' && agentNames.has(from)) {
      if (!outputs.includes(from)) outputs.push(from);
      return;
    }
    if (from === 'END' || to === 'START' || from === 'START' || to === 'END') {
      throw new Error('开始节点只能指向 Agent，Agent 输出只能连到结束节点');
    }
    routes.push({
      from,
      to,
      type: config?.type || 'sequential',
      trigger_condition: config?.trigger_condition || undefined,
      trigger_type: config?.trigger_type || undefined,
      description: config?.description || undefined,
    });
  });

  const doc = {
    apiVersion: 'ai-platform/v1',
    kind: 'AgentOrchestration',
    metadata: { name },
      spec: { agents, routes, entrypoints, outputs },
  };

  return dumpYamlSafe(doc);
}

// ═══════════════════════════════════════════
// YAML ↔ MD
// ═══════════════════════════════════════════

export function yamlToMd(yamlText: string): string {
  const doc = parseYamlSafe(yamlText);
  if (!doc) return `# 编排\n\n> 无法解析 YAML`;

  const meta = doc.metadata || {};
  const spec = doc.spec || {};
  const agents: YamlAgent[] = spec.agents || [];
  const routes: YamlRoute[] = spec.routes || [];

  const lines: string[] = [];
  lines.push(`# 编排: ${meta.name || '未命名'}`);
  lines.push('');
  lines.push('## Agent 列表');
  lines.push('');
  lines.push('| # | 名称 | Runtime | 模型 | Workflow ID |');
  lines.push('|---|---|---|---|---|');
  agents.forEach((a, i) => {
    const s = a.spec || {};
    lines.push(`| ${i + 1} | ${a.name} | ${s.runtime || '-'} | ${s.model?.name || '-'} | ${s.workflow_id || '-'} |`);
  });
  lines.push('');
  if (routes.length > 0) {
    lines.push('## 路由表');
    lines.push('');
    lines.push('| # | From | To | 类型 | 触发条件 | 描述 |');
    lines.push('|---|---|---|---|---|---|');
    routes.forEach((r, i) => {
      lines.push(`| ${i + 1} | ${r.from} | ${r.to} | ${r.type || 'sequential'} | ${r.trigger_condition || '-'} | ${r.description || '-'} |`);
    });
  }
  return lines.join('\n');
}

export function mdToYaml(mdText: string): string {
  // 简易 MD table → YAML parser
  const nameMatch = mdText.match(/^# 编排:\s*(.+)/m);
  const name = nameMatch ? nameMatch[1].trim() : 'imported-orchestration';

  const agents: YamlAgent[] = [];
  const routes: YamlRoute[] = [];

  let inAgentTable = false;
  let inRouteTable = false;

  for (const rawLine of mdText.split('\n')) {
    const line = rawLine.trim();
    if (line.startsWith('## Agent')) { inAgentTable = true; inRouteTable = false; continue; }
    if (line.startsWith('## 路由')) { inRouteTable = true; inAgentTable = false; continue; }
    if (line.startsWith('##')) { inAgentTable = false; inRouteTable = false; continue; }
    if (line.startsWith('|---') || line.startsWith('| #')) continue;

    if (inAgentTable && line.startsWith('|') && !line.includes('---')) {
      const cols = line.split('|').map((c) => c.trim()).filter(Boolean);
      if (cols.length >= 4) {
        agents.push({
          name: cols[1],
          spec: { runtime: cols[2], model: { provider: 'openai', name: cols[3] }, workflow_id: parseInt(cols[4]) || 1 },
        });
      }
    }
    if (inRouteTable && line.startsWith('|') && !line.includes('---')) {
      const cols = line.split('|').map((c) => c.trim()).filter(Boolean);
      if (cols.length >= 4) {
        routes.push({
          from: cols[1], to: cols[2],
          type: cols[3] || 'sequential',
          trigger_condition: cols[4] !== '-' ? cols[4] : undefined,
          description: cols[5] !== '-' ? cols[5] : undefined,
        });
      }
    }
  }

  return dumpYamlSafe({
    apiVersion: 'ai-platform/v1',
    kind: 'AgentOrchestration',
    metadata: { name },
    spec: { agents, routes },
  });
}

// ═══════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════

function parseYamlSafe(text: string): Record<string, any> | null {
  try {
    return jsyaml.load(text) as Record<string, any> | null;
  } catch {
    return null;
  }
}

function dumpYamlSafe(obj: Record<string, any>): string {
  try {
    return jsyaml.dump(obj, { indent: 2 });
  } catch {}
  // fallback: simple YAML dump
  let y = '';
  y += `apiVersion: ${obj.apiVersion || 'ai-platform/v1'}\n`;
  y += `kind: ${obj.kind || 'AgentOrchestration'}\n`;
  y += `metadata:\n  name: ${obj.metadata?.name || 'unnamed'}\n`;
  y += 'spec:\n  agents:\n';
  for (const a of obj.spec?.agents || []) {
    y += `    - name: ${a.name}\n      kind: Agent\n      spec:\n        runtime: ${a.spec?.runtime || 'custom'}\n        model:\n          provider: ${a.spec?.model?.provider || 'openai'}\n          name: ${a.spec?.model?.name || 'gpt-4o'}\n        workflow_id: ${a.spec?.workflow_id || 1}\n`;
    if (a.position) y += `        position: {x: ${a.position.x}, y: ${a.position.y}}\n`;
  }
  y += '  routes:\n';
  for (const r of obj.spec?.routes || []) {
    y += `    - from: ${r.from}\n      to: ${r.to}\n      type: ${r.type || 'sequential'}\n`;
    if (r.trigger_condition) y += `      trigger_condition: "${r.trigger_condition}"\n`;
    if (r.trigger_type) y += `      trigger_type: ${r.trigger_type}\n`;
    if (r.description) y += `      description: "${r.description}"\n`;
  }
  return y;
}
