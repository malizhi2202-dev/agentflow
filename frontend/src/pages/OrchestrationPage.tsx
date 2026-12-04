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
  const store = useOrchestration();
  const {
    yamlContent, setYamlContent, applyYaml, validateYaml,
    topologyState, setTopologyState, edgeConfigs, setEdgeConfig, removeEdgeConfig,
    nodePool, fetchNodePool, selectedEdgeId, setSelectedEdge,
  } = store;

  const [showYaml, setShowYaml] = useState(true); // true=yaml, false=md
  const [yamlHeight, setYamlHeight] = useState(280); // YAML 面板高度（可拖拽调整）
  const [applyResult, setApplyResult] = useState<any>(null);
  const [validateResult, setValidateResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [orchName, setOrchName] = useState('新建场景');
  const [sceneId, setSceneId] = useState<number | null>(null);
  const [syncMsg, setSyncMsg] = useState(''); // 同步/保存反馈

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

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Toolbar */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
        borderBottom: '1px solid var(--border)', background: 'var(--bg-card)',
      }}>
        <a href="/orchestration" style={{ fontSize: 11, color: 'var(--text-secondary)', textDecoration: 'none' }}>← 场景列表</a>
        <span style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 600, fontSize: 14 }}>场景画布</span>
        <span title="将鼠标移到连线末端，出现圆形拖动手柄后拖到新目标节点" style={{ fontSize: 10, color: 'var(--text-muted)' }}>重连：悬停连线末端后拖动圆点</span>
        <input
          style={{ width: 180, padding: '4px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', color: 'var(--text)', fontSize: 12 }}
          value={orchName}
          onChange={(e) => setOrchName(e.target.value)}
          placeholder="场景名称"
        />
        <div style={{ flex: 1 }} />
        {syncMsg && <span style={{ fontSize: 11, color: syncMsg.startsWith('✅') ? '#5cb878' : '#e05555', fontWeight: 500 }}>{syncMsg}</span>}
        <button onClick={syncToYaml} className="btn" style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '6px 12px', background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 11 }} title="画布改动同步到YAML">
          <Save size={12} /> 同步
        </button>
        <button onClick={() => setShowYaml(!showYaml)} className="btn" style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '6px 12px', background: showYaml ? 'var(--blue-bg)' : 'var(--bg-card)', border: `1px solid ${showYaml ? 'var(--blue)' : 'var(--border)'}`, borderRadius: 'var(--r-sm)', color: showYaml ? 'var(--blue)' : 'var(--text-secondary)', cursor: 'pointer', fontSize: 11 }}>
          <FileCode size={12} /> YAML
        </button>
        <button className="btn" onClick={handleValidate} disabled={loading} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '6px 12px', background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 11 }}>
          <Eye size={12} /> Validate
        </button>
        <button className="btn btn-primary" onClick={handleApply} disabled={loading} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '6px 14px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 'var(--r-sm)', cursor: 'pointer', fontSize: 11 }}>
          {loading ? '保存中…' : <><Save size={12} /> 保存场景</>}
        </button>
      </div>

      {/* Main area — Dify 风格: NodePool + Canvas 全宽 + 底部YAML抽屉 */}
      <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
        {/* NodePool sidebar */}
        <AgentNodePool
          agents={nodePool}
          existingNames={agentNames}
          onDragStart={() => {}}
          onAddAgent={() => window.open('/agents/new', '_blank')}
        />

        {/* Canvas — 占满剩余宽度 */}
        <div style={{ flex: 1, position: 'relative', overflow: 'hidden' }}>
          {topologyState.nodes.filter((node: any) => node.type === 'orchestrationNode').length === 0 && (
            <div style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: 10, color: 'var(--text-muted)', textAlign: 'center' }}>
              <p style={{ fontSize: 14 }}>从左侧拖入 Agent，或点击 Agent 加入场景</p>
              <p style={{ fontSize: 10 }}>开始接收调用输入；结束节点把末端结果返回给调用方</p>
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
                <div style={{ padding: '6px 12px', borderRadius: 'var(--r-sm)', background: validateResult.valid ? 'var(--green-bg)' : 'var(--red-bg)', border: `1px solid ${validateResult.valid ? '#5cb878' : '#e05555'}`, fontSize: 10, color: validateResult.valid ? '#5cb878' : '#e05555' }}>
                  {validateResult.valid ? '✅ 校验通过' : `❌ ${validateResult.errors?.[0]?.message || '校验失败'}`}
                </div>
              )}
              {applyResult && (
                <div style={{ padding: '6px 12px', borderRadius: 'var(--r-sm)', background: applyResult.ok ? 'var(--green-bg)' : 'var(--red-bg)', border: `1px solid ${applyResult.ok ? '#5cb878' : '#e05555'}`, fontSize: 10, color: applyResult.ok ? '#5cb878' : '#e05555' }}>
                  {applyResult.ok ? `✅ 场景已保存 — ID: ${applyResult.scene_id || applyResult.orchestration_id}` : `❌ ${Array.isArray(applyResult.detail) ? applyResult.detail[0]?.message : applyResult.detail || '保存失败'}`}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 可拖拽分割线（双击折叠/展开 YAML 面板） */}
      <div
        onMouseDown={handleSplitMouseDown}
        onDoubleClick={() => { if (showYaml) { setShowYaml(false); } else { setShowYaml(true); if (yamlHeight < 80) setYamlHeight(240); } }}
        style={{
          height: 6, cursor: 'ns-resize',
          background: showYaml ? 'var(--border)' : 'var(--bg-card)',
          borderTop: '1px solid var(--border)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          flexShrink: 0,
        }}
        title="拖拽调整高度 · 双击折叠/展开"
      >
        <div style={{ width: 40, height: 3, borderRadius: 2, background: 'var(--text-muted)', opacity: showYaml ? 0.4 : 0.15 }} />
      </div>

      {/* Bottom YAML/MD 面板 — 可拖拽调整高度 */}
      <div style={{
        height: showYaml ? yamlHeight : 0,
        overflow: showYaml ? 'auto' : 'hidden',
        transition: splitDragging.current ? 'none' : 'height 150ms var(--ease)',
        borderTop: '1px solid var(--border)',
        background: 'var(--bg-card)',
        flexShrink: 0,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '4px 12px', borderBottom: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 10, fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>📝 YAML 配置</span>
            <button onClick={handleToggleMode} style={{ fontSize: 9, padding: '1px 6px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', color: 'var(--text-secondary)', cursor: 'pointer' }}>
              {showYaml ? 'MD' : 'YAML'}
            </button>
          </div>
          <button onClick={() => setShowYaml(false)} style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 14 }}>✕</button>
        </div>
        <div style={{ height: 200, padding: 8 }}>
          {showYaml ? (
            <Suspense fallback={<div role="status" style={{ padding: 12, color: 'var(--text-muted)' }}>正在加载 YAML 编辑器…</div>}>
              <YamlEditor value={yamlContent} onChange={setYamlContent} minHeight="100%" />
            </Suspense>
          ) : (
            <textarea value={yamlContent} onChange={(e) => setYamlContent(e.target.value)}
              style={{ width: '100%', height: '100%', background: 'var(--bg-input)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8, fontSize: 11, fontFamily: "'JetBrains Mono', monospace", resize: 'none', boxSizing: 'border-box' }} />
          )}
        </div>
      </div>
    </div>
  );
}
