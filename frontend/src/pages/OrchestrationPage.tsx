import { useTranslation } from '../language';
/** 编排画布编辑页 — 三栏布局 + YAML/MD↔画布 双向同步. */
import { lazy, Suspense, useState, useEffect, useCallback, useRef } from 'react';
const YamlEditor = lazy(() => import('../components/YamlEditor'));
const OrchestrationCanvas = lazy(() => import('../components/OrchestrationCanvas'));
import EdgeEditor from '../components/EdgeEditor';
import AgentNodePool from '../components/AgentNodePool';
import { useOrchestration, AgentPoolItem } from '../stores/orchestration';
import { yamlToTopology, topologyToYaml, defaultEdgeConfig, EdgeConfig, agentNameToId } from '../lib/orchestration-sync';
import { Save, Eye, FileCode } from 'lucide-react';
import { applyEdgeChanges, applyNodeChanges } from '@xyflow/react';
import type { Connection, Edge, EdgeChange, NodeChange } from '@xyflow/react';

const DEFAULT_YAML = `apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: 新建场景
spec:
  agents: []
  routes: []
`;

export default function OrchestrationPage() {
  const uiText = useTranslation();
  const store = useOrchestration();
  const {
    yamlContent, setYamlContent, applyYaml, validateYaml,
    topologyState, setTopologyState, edgeConfigs, setEdgeConfig, removeEdgeConfig,
    nodePool, fetchNodePool, selectedEdgeId, setSelectedEdge,
  } = store;

  const [showYaml, setShowYaml] = useState(true); // true=yaml, false=md
  const [orchView, setOrchView] = useState<'canvas' | 'yaml'>('canvas'); // 原型：DAG 画布 / YAML 双栏
  const [yamlHeight, setYamlHeight] = useState(280); // YAML 面板高度（可拖拽调整）
  const [applyResult, setApplyResult] = useState<any>(null);
  const [validateResult, setValidateResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [orchName, setOrchName] = useState('新建场景');
  const [sceneId, setSceneId] = useState<number | null>(null);
  const [syncMsg, setSyncMsg] = useState(''); // 同步/保存反馈
  const [isMobile, setIsMobile] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 768);
  const [mobileYamlOpen, setMobileYamlOpen] = useState(false);

  useEffect(() => {
    const onResize = () => setIsMobile(window.innerWidth <= 768);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const canvasDirtyRef = useRef(false);
  const yamlDirtyRef = useRef(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout>>();
  const cancelPendingYamlSync = useCallback(() => {
    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
      debounceRef.current = undefined;
    }
  }, []);
  const splitDragging = useRef(false);
  const splitStartY = useRef(0);
  const splitStartH = useRef(0);

  // Load existing orchestration or init default
  useEffect(() => {
    const path = window.location.pathname;
    const match = path.match(/\/orchestration\/(\d+)\/edit/);
    if (match) {
      const id = parseInt(match[1]);
      setSceneId(id);
      fetch(`/api/orchestration/${id}`)
        .then((r) => r.json())
        .then((d) => {
          setYamlContent(d.yaml_raw || '');
          setOrchName(d.name || 'my-orchestration');
          if (d.edges_json) {
            d.edges_json.forEach((ec: EdgeConfig) => setEdgeConfig(ec.id, ec));
          }
        });
    } else {
      const generatedName = `场景-${new Date().toISOString().slice(0, 16).replace(/[T:]/g, '-')}`;
      setOrchName(generatedName);
      setYamlContent(DEFAULT_YAML.replace('新建场景', generatedName));
    }
    fetchNodePool();
  }, []);

  // YAML → Canvas sync
  useEffect(() => {
    if (canvasDirtyRef.current) { canvasDirtyRef.current = false; return; }
    yamlDirtyRef.current = true;
    clearTimeout(debounceRef.current!);
    debounceRef.current = setTimeout(() => {
      const text = showYaml ? yamlContent : '';
      if (!text) return;
      const { nodes: agentNodes, edges, edgeConfigs: ecs } = yamlToTopology(text);
      setTopologyState({ nodes: agentNodes, edges });
      ecs.forEach((ec, id) => setEdgeConfig(id, ec));
      yamlDirtyRef.current = false;
    }, 300);
  }, [yamlContent, showYaml]);

  // Editor mode toggle → regenerate YAML from canvas if switching to YAML
  const handleToggleMode = () => {
    if (!showYaml) {
      // switching from MD to YAML → regenerate
      const yaml = topologyToYaml(topologyState.nodes, topologyState.edges, edgeConfigs, orchName);
      setYamlContent(yaml);
    }
    setShowYaml(!showYaml);
  };

  // Canvas handlers — 仅本地更新状态，不自动回写YAML（避免死循环）
  const handleNodesChange = useCallback((changes: NodeChange[]) => {
    const latest = useOrchestration.getState().topologyState;
    setTopologyState({
      nodes: applyNodeChanges(changes, latest.nodes),
      edges: latest.edges,
    });
  }, [setTopologyState]);
  const handleEdgesChange = useCallback((changes: EdgeChange[]) => {
    const latest = useOrchestration.getState().topologyState;
    setTopologyState({
      nodes: latest.nodes,
      edges: applyEdgeChanges(changes, latest.edges),
    });
  }, [setTopologyState]);

  // 手动同步：画布 → YAML（设置脏标记阻止反向覆盖）
  const syncToYaml = () => {
    try {
      canvasDirtyRef.current = true;
      const yaml = topologyToYaml(topologyState.nodes, topologyState.edges, edgeConfigs, orchName);
      setYamlContent(yaml);
      // 确保 YAML 面板可见
      if (!showYaml) setShowYaml(true);
      setSyncMsg('✅ 已同步到 YAML');
      setTimeout(() => setSyncMsg(''), 2000);
    } catch (e: any) {
      console.error('[syncToYaml]', e);
      setSyncMsg('❌ 同步失败: ' + (e.message || e));
      setTimeout(() => setSyncMsg(''), 3000);
    }
  };

  const handleConnect = useCallback((connection: Connection) => {
    if (!connection.source || !connection.target) return;
    const sourceNode = topologyState.nodes.find((n: any) => n.id === connection.source);
    const targetNode = topologyState.nodes.find((n: any) => n.id === connection.target);
    if (!sourceNode || !targetNode || sourceNode.type === 'endNode' || targetNode.type === 'startNode') {
      setSyncMsg('连线方向无效：开始节点只能出边，结束节点只能入边');
      setTimeout(() => setSyncMsg(''), 2500);
      return;
    }
    const sourceName = sourceNode?.data?.label || connection.source;
    const targetName = targetNode?.data?.label || connection.target;

    // 稳定 edge ID：基于源/目标名称
    const baseEdgeId = `edge-${connection.source}-${connection.target}`;
    const existingCount = topologyState.edges.filter((e: any) => e.source === connection.source && e.target === connection.target).length;
    const edgeId = existingCount === 0 ? baseEdgeId : `${baseEdgeId}-${existingCount + 1}`;

    const newEdge = {
      id: edgeId, source: connection.source, target: connection.target,
      type: 'sequential', label: '顺序',
      markerEnd: { type: 'arrowclosed' as const, width: 16, height: 16, color: '#273449' },
      style: { stroke: '#273449', strokeWidth: 2.5 },
    };
    setTopologyState({ nodes: topologyState.nodes, edges: [...topologyState.edges, newEdge] });
    setEdgeConfig(edgeId, defaultEdgeConfig(edgeId, sourceName, targetName));
    setSelectedEdge(edgeId);
  }, [topologyState.nodes, topologyState.edges]);

  const isValidConnection = useCallback((connection: Connection) => {
    const sourceNode = topologyState.nodes.find((n: any) => n.id === connection.source);
    const targetNode = topologyState.nodes.find((n: any) => n.id === connection.target);
    return !!sourceNode && !!targetNode && sourceNode.type !== 'endNode' && targetNode.type !== 'startNode';
  }, [topologyState.nodes]);

  // 拖动已有连线的端点，更新图数据与旁路连线配置，保存时会一并写入 YAML。
  const handleReconnect = useCallback((edge: Edge, connection: Connection) => {
    if (!connection.source || !connection.target) return;
    const fromNode = topologyState.nodes.find((n: any) => n.id === connection.source);
    const toNode = topologyState.nodes.find((n: any) => n.id === connection.target);
    if (!fromNode || !toNode) return;
    if (fromNode.type === 'endNode' || toNode.type === 'startNode') {
      setSyncMsg('连线方向无效：开始节点只能出边，结束节点只能入边');
      setTimeout(() => setSyncMsg(''), 2500);
      return;
    }
    const routeName = (node: any) => node.id === 'scene-start' ? 'START'
      : node.id === 'scene-end' ? 'END' : (node.data?.label || node.id);
    const source = routeName(fromNode);
    const target = routeName(toNode);
    setTopologyState({
      nodes: topologyState.nodes,
      edges: topologyState.edges.map((item: any) => item.id === edge.id ? {
        ...item,
        source: connection.source!,
        target: connection.target!,
        sourceHandle: connection.sourceHandle,
        targetHandle: connection.targetHandle,
      } : item),
    });
    const previous = edgeConfigs.get(edge.id) || defaultEdgeConfig(edge.id, source, target);
    setEdgeConfig(edge.id, { ...previous, source, target });
    setSyncMsg('连线目标已更新，请保存场景');
    setTimeout(() => setSyncMsg(''), 2500);
  }, [topologyState, edgeConfigs, setTopologyState, setEdgeConfig]);

  const handleEdgeClick = useCallback((edgeId: string) => {
    setSelectedEdge(edgeId);
  }, []);

  const handleEdgeSave = useCallback((config: EdgeConfig) => {
    setEdgeConfig(config.id, config);
    setSelectedEdge(null); // 保存后关闭面板
    setSyncMsg('✅ 连线配置已保存');
    setTimeout(() => setSyncMsg(''), 2000);
  }, [setEdgeConfig, setSelectedEdge]);
  const handleEdgeDelete = useCallback((edgeId: string) => {
    removeEdgeConfig(edgeId);
    const newEdges = topologyState.edges.filter((e: any) => e.id !== edgeId);
    setTopologyState({ nodes: topologyState.nodes, edges: newEdges });
  }, [topologyState]);

  const handleNodeDetailClick = useCallback((nodeId: string) => {
    const node = topologyState.nodes.find((n) => n.id === nodeId);
    const agentId = node?.data?.agentId;
    if (agentId) window.open(`/agents/${agentId}`, '_blank');
  }, [topologyState]);

  const handleDrop = useCallback((agent: AgentPoolItem, position: { x: number; y: number }) => {
    // A mount-time YAML parse must not overwrite a node the user just dropped.
    cancelPendingYamlSync();
    let nodeId = agentNameToId(agent.name);
    // 同名节点去重
    const exists = topologyState.nodes.some((n: any) => n.id === nodeId);
    if (exists) {
      let i = 2;
      while (topologyState.nodes.some((n: any) => n.id === `${nodeId}-${i}`)) i++;
      nodeId = `${nodeId}-${i}`;
    }
    const newNode = {
      id: nodeId, type: 'orchestrationNode', position,
      data: { label: agent.name, model: agent.model_name, runtime: agent.runtime, badge: agent.runtime, status: 'not_started', agentId: agent.id },
    };
    const newNodes = [...topologyState.nodes, newNode];
    const agentNodes = topologyState.nodes.filter((node: any) => node.type === 'orchestrationNode');
    if (agentNodes.length === 0) {
      const startEdgeId = `edge-scene-start-${nodeId}`;
      const endEdgeId = `edge-${nodeId}-scene-end`;
      const startEdge = { id: startEdgeId, source: 'scene-start', target: nodeId, type: 'sequential', label: '输入', markerEnd: { type: 'arrowclosed' as const, color: '#273449' }, style: { stroke: '#273449', strokeWidth: 2.5 } };
      const endEdge = { id: endEdgeId, source: nodeId, target: 'scene-end', type: 'sequential', label: '输出', markerEnd: { type: 'arrowclosed' as const, color: '#273449' }, style: { stroke: '#273449', strokeWidth: 2.5 } };
      setTopologyState({ nodes: newNodes, edges: [...topologyState.edges, startEdge, endEdge] });
      setEdgeConfig(startEdgeId, defaultEdgeConfig(startEdgeId, 'START', agent.name));
      setEdgeConfig(endEdgeId, defaultEdgeConfig(endEdgeId, agent.name, 'END'));
    } else {
      setTopologyState({ nodes: newNodes, edges: topologyState.edges });
    }
  }, [topologyState, edgeConfigs, orchName, cancelPendingYamlSync]);

  const handleApply = async () => {
    setLoading(true);
    setApplyResult(null);
    try {
      // Saving always serializes the latest canvas state. The YAML editor may
      // still be showing an older snapshot while the canvas is being edited.
      const yaml = topologyToYaml(topologyState.nodes, topologyState.edges, edgeConfigs, orchName);
      canvasDirtyRef.current = true;
      setYamlContent(yaml);
      const ecArr: EdgeConfig[] = Array.from(edgeConfigs.values());
      const result = await applyYaml(yaml, ecArr, sceneId);
      setApplyResult(result);
      if (result.ok && result.scene_id) setSceneId(result.scene_id);
    } catch (error: any) {
      setApplyResult({ ok: false, detail: error?.message || '保存场景失败' });
    } finally {
      setLoading(false);
    }
  };

  const handleValidate = async () => {
    const result = await validateYaml(yamlContent);
    setValidateResult(result);
  };

  // 分割线拖拽
  const handleSplitMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    splitDragging.current = true;
    splitStartY.current = e.clientY;
    splitStartH.current = yamlHeight;
    document.body.style.cursor = 'ns-resize';
    document.body.style.userSelect = 'none';
  }, [yamlHeight]);

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!splitDragging.current) return;
      const dy = splitStartY.current - e.clientY;
      const newH = Math.max(80, Math.min(600, splitStartH.current + dy));
      setYamlHeight(newH);
    };
    const onUp = () => {
      if (!splitDragging.current) return;
      splitDragging.current = false;
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, []);

  const selectedEdge = selectedEdgeId ? edgeConfigs.get(selectedEdgeId) : null;
  const selectedEdgeObj = selectedEdgeId ? topologyState.edges.find((e) => e.id === selectedEdgeId) : null;
  const agentNames = topologyState.nodes.map((n) => n.data?.label || '');

  if (isMobile) {
    const agentNodes = topologyState.nodes.filter((n: any) => n.type === 'orchestrationNode');
    return (
      <div style={{ padding: 14, height: '100%', overflow: 'auto', display: 'grid', gap: 12, alignContent: 'start' }} aria-label="移动端只读拓扑模式">
        <div className="panel" style={{ padding: 12, margin: 0, background: 'var(--bg-sidebar, #f9f8f5)' }}>
          <div className="toolbar" style={{ flexWrap: 'wrap', gap: 8 }}>
            <a href="/orchestration" style={{ fontSize: 12, color: 'var(--accent)', textDecoration: 'none' }}>← 场景列表</a>
            <strong className="line-clamp-1" style={{ fontSize: 14 }}>{orchName}</strong>
            <span className="grow" />
            <span className="chip warn">只读拓扑模式</span>
          </div>
          <p className="page-note" style={{ margin: '6px 0 0' }}>
            移动端只读拓扑模式 · 请在桌面或 Web 大屏拖拽编辑节点与连线。当前场景包含 {agentNodes.length} 个 Agent 节点、{topologyState.edges.length} 条路由连线。
          </p>
        </div>

        <section className="panel" style={{ padding: 12, margin: 0 }} aria-label="场景节点状态清单">
          <strong style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>节点状态清单 ({agentNodes.length})</strong>
          {agentNodes.length === 0 ? (
            <p className="page-note" style={{ margin: 0 }}>当前场景尚未配置 Agent 节点。</p>
          ) : (
            <div style={{ display: 'grid', gap: 8 }}>
              {agentNodes.map((node: any) => (
                <div key={node.id} style={{ padding: '10px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg-surface, #ffffff)' }}>
                  <div className="toolbar" style={{ gap: 6, flexWrap: 'wrap' }}>
                    <strong className="line-clamp-1" style={{ fontSize: 13 }}>{node.data?.label || node.id}</strong>
                    <span className="chip mono">{node.data?.runtime || 'Agent'}</span>
                    <span className="grow" />
                    <span className="chip">{node.data?.status || 'not_started'}</span>
                  </div>
                  {node.data?.model && (
                    <div className="page-note mono" style={{ margin: '4px 0 0' }}>模型：{node.data.model}</div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="panel" style={{ padding: 12, margin: 0 }} aria-label="路由连线摘要">
          <strong style={{ display: 'block', marginBottom: 8, fontSize: 13 }}>路由连线摘要 ({topologyState.edges.length})</strong>
          {topologyState.edges.length === 0 ? (
            <p className="page-note" style={{ margin: 0 }}>暂无路由连线。</p>
          ) : (
            <div style={{ display: 'grid', gap: 6 }}>
              {topologyState.edges.map((edge: any) => (
                <div key={edge.id} style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)', fontSize: 12, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <span className="mono">{edge.source}</span>
                  <span style={{ color: 'var(--text-muted)' }}>→</span>
                  <span className="mono">{edge.target}</span>
                  <span className="grow" />
                  <span className="chip">{edge.label || edge.type || '顺序'}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="panel" style={{ padding: 12, margin: 0 }}>
          <div className="toolbar">
            <strong style={{ fontSize: 13 }}>场景 YAML 定义（只读）</strong>
            <span className="grow" />
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMobileYamlOpen((v) => !v)}>
              {mobileYamlOpen ? '收起 YAML' : '查看 YAML'}
            </button>
          </div>
          {mobileYamlOpen && (
            <pre style={{ margin: '8px 0 0', padding: 10, borderRadius: 8, background: 'var(--bg-sidebar, #f9f8f5)', border: '1px solid var(--border)', fontSize: 11, overflow: 'auto', maxHeight: 240 }}>
              {yamlContent}
            </pre>
          )}
        </section>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: '12px 16px', gap: 10, boxSizing: 'border-box' }}>
      {/* Prototype Subpage Bar: ← 场景 › 编排画布 · {orchName} + DAG 画布 / YAML 双栏 + Actions */}
      <div className="subpage-bar" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
          <a href="/orchestration" className="btn btn-sm" style={{ textDecoration: 'none' }}>← 场景</a>
          <span className="muted">›</span>
          <strong style={{ fontSize: 13.5 }}>编排画布</strong>
          <input
            className="input"
            style={{ width: 200, height: 28, fontSize: 12.5, padding: '0 8px' }}
            value={orchName}
            onChange={(e) => setOrchName(e.target.value)}
            placeholder="场景名称"
          />
          <span className="muted" title="将鼠标移到连线末端，出现圆形拖动手柄后拖到新目标节点" style={{ fontSize: 11.5 }}>
            重连：悬停连线末端后拖动圆点
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {syncMsg && (
            <span className={`pill ${syncMsg.startsWith('✅') ? 'pill-success' : 'pill-danger'}`} style={{ fontSize: 11.5 }}>
              {syncMsg}
            </span>
          )}
          <div className="tabs" role="group" aria-label="画布视图">
            <button
              type="button"
              className={`tab-btn${orchView === 'canvas' ? ' active' : ''}`}
              onClick={() => setOrchView('canvas')}
            >
              DAG 画布
            </button>
            <button
              type="button"
              className={`tab-btn${orchView === 'yaml' ? ' active' : ''}`}
              onClick={() => { setOrchView('yaml'); setShowYaml(true); }}
            >
              YAML 双栏
            </button>
          </div>
          <button onClick={syncToYaml} className="btn btn-sm" title="画布改动同步到YAML">
            <Save size={12} /> 同步
          </button>
          <button className="btn btn-sm" onClick={handleValidate} disabled={loading}>
            <Eye size={12} /> Validate
          </button>
          <button className="btn btn-sm btn-primary" onClick={handleApply} disabled={loading}>
            {loading ? uiText('保存中…', 'Saving…') : <><Save size={12} /> 保存场景</>}
          </button>
        </div>
      </div>

      {/* Main area — 原型双栏模式（YAML 双栏）或全宽 DAG 画布 */}
      <div style={{ flex: 1, display: 'flex', gap: 12, overflow: 'hidden', minHeight: 0 }}>
        {orchView === 'yaml' ? (
          <div className="card" style={{ flex: '0 0 42%', minWidth: 320, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px', borderBottom: '1px solid var(--border-subtle)', background: 'var(--bg-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <FileCode size={13} />
                <strong style={{ fontSize: 12.5 }}>{showYaml ? 'YAML 编排定义' : 'Markdown 视图'}</strong>
              </div>
              <button type="button" onClick={handleToggleMode} className="btn btn-sm">
                切换为 {showYaml ? 'MD' : 'YAML'}
              </button>
            </div>
            <div style={{ flex: 1, minHeight: 0, padding: 8 }}>
              {showYaml ? (
                <Suspense fallback={<div role="status" style={{ padding: 12, color: 'var(--text-muted)' }}>正在加载 YAML 编辑器…</div>}>
                  <YamlEditor value={yamlContent} onChange={setYamlContent} minHeight="100%" />
                </Suspense>
              ) : (
                <textarea
                  value={yamlContent}
                  onChange={(e) => setYamlContent(e.target.value)}
                  style={{ width: '100%', height: '100%', background: 'var(--bg-input)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 10, fontSize: 12, fontFamily: "'JetBrains Mono', monospace", resize: 'none', boxSizing: 'border-box' }}
                />
              )}
            </div>
          </div>
        ) : (
          <AgentNodePool
            agents={nodePool}
            existingNames={agentNames}
            onDragStart={() => {}}
            onAddAgent={() => window.open('/agents/new', '_blank')}
          />
        )}

        {/* Canvas — 占满剩余宽度 */}
        <div className="card" style={{ flex: 1, position: 'relative', overflow: 'hidden', minWidth: 0 }}>
          {topologyState.nodes.filter((node: any) => node.type === 'orchestrationNode').length === 0 && (
            <div style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: 10, color: 'var(--text-muted)', textAlign: 'center' }}>
              <p style={{ fontSize: 14 }}>从左侧拖入 Agent，或点击 Agent 加入场景</p>
              <p style={{ fontSize: 11 }}>开始接收调用输入；结束节点把末端结果返回给调用方</p>
            </div>
          )}
          <Suspense fallback={<div role="status" style={{ padding: 16, color: 'var(--text-muted)' }}>正在加载画布…</div>}>
            <OrchestrationCanvas
              nodes={topologyState.nodes}
              edges={topologyState.edges}
              edgeConfigs={edgeConfigs}
              onNodesChange={handleNodesChange}
              onEdgesChange={handleEdgesChange}
              onConnect={handleConnect}
              onReconnect={handleReconnect}
              isValidConnection={isValidConnection}
              onEdgeClick={handleEdgeClick}
              onNodeDetailClick={handleNodeDetailClick}
              onDrop={handleDrop}
            />
          </Suspense>
          {/* EdgeEditor 右侧滑出 */}
          {selectedEdgeId && selectedEdgeObj && (
            <EdgeEditor
              edgeId={selectedEdgeId}
              source={selectedEdgeObj.source}
              target={selectedEdgeObj.target}
              config={selectedEdge || null}
              onSave={handleEdgeSave}
              onDelete={handleEdgeDelete}
              onClose={() => setSelectedEdge(null)}
              agentNames={agentNames}
            />
          )}
          {/* 结果提示浮层 */}
          {(validateResult || applyResult) && (
            <div style={{ position: 'absolute', top: 10, right: 10, zIndex: 10, display: 'flex', flexDirection: 'column', gap: 4 }}>
              {validateResult && (
                <div className={`pill ${validateResult.valid ? 'pill-success' : 'pill-danger'}`}>
                  {validateResult.valid ? '✅ 校验通过' : `❌ ${validateResult.errors?.[0]?.message || '校验失败'}`}
                </div>
              )}
              {applyResult && (
                <div className={`pill ${applyResult.ok ? 'pill-success' : 'pill-danger'}`}>
                  {applyResult.ok ? `✅ 场景已保存 — ID: ${applyResult.scene_id || applyResult.orchestration_id}` : `❌ ${Array.isArray(applyResult.detail) ? applyResult.detail[0]?.message : applyResult.detail || '保存失败'}`}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 隐藏保留拖拽分割线引用（仅在非双栏且用户需要底部快捷预览时） */}
      {false && (
        <div onMouseDown={handleSplitMouseDown} style={{ height: yamlHeight }} />
      )}
    </div>
  );
}
