import { useTranslation } from '../language';
import React, { useCallback, useEffect, useRef, useMemo } from 'react';
import {
  ReactFlow, ReactFlowProvider, Background, Controls, MiniMap,
  Node, Edge,
  MarkerType, Handle, Position, Connection,
  NodeChange, EdgeChange,
  useReactFlow,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Bot, ArrowRight, Circle, ExternalLink } from 'lucide-react';
import { customEdgeTypes } from './edges';

const STATUS_COLORS: Record<string, string> = {
  healthy: '#5cb878', running: '#5cb878', success: '#5cb878',
  failed: '#e05555', crashed: '#e05555', error: '#e05555',
  degraded: '#e8a450', waiting: '#e8a450', pending: '#e8a450',
  not_started: '#5d6068', standby: '#5d6068',
};

const RUNTIME_ICONS: Record<string, string> = {
  langgraph: '#548cf0', langchain: '#5cb878', default: '#9699a0',
};
const RUNTIME_LABELS: Record<string, string> = {
  langgraph: 'LangGraph', langchain: 'LangChain', default: 'Agent',
};

function StartNodeComp({ data }: { data: any }) {
  return (
    <div style={{ width: 56, height: 56, borderRadius: '50%', background: '#ffffff', border: '2px solid #21936b', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 3px 14px rgba(30,50,80,0.15)' }}>
      <ArrowRight size={20} color="#5cb878" />
      <Handle type="source" position={Position.Right} style={{ width: 14, height: 14, background: '#5cb878', border: '3px solid var(--bg-card)', right: -7 }} />
      <div style={{ position: 'absolute', bottom: -24, fontSize: 10, fontWeight: 600, color: '#334155', whiteSpace: 'nowrap' }}>{data.label || 'START'}</div>
    </div>
  );
}

function EndNodeComp({ data }: { data: any }) {
  return (
    <div style={{ width: 56, height: 56, borderRadius: '50%', background: '#ffffff', border: '2px solid #dc5964', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 3px 14px rgba(30,50,80,0.15)' }}>
      <Circle size={20} color="#e05555" fill="#e05555" fillOpacity={0.2} />
      <Handle type="target" position={Position.Left} style={{ width: 14, height: 14, background: '#e05555', border: '3px solid var(--bg-card)', left: -7 }} />
      <div style={{ position: 'absolute', bottom: -24, fontSize: 10, fontWeight: 600, color: '#334155', whiteSpace: 'nowrap' }}>{data.label || 'END · 返回调用方'}</div>
    </div>
  );
}

function AgentNodeComp({ data }: { data: any }) {
  const uiText = useTranslation();
  const statusColor = STATUS_COLORS[data.status] || '#5d6068';
  const runtime = data.runtime || 'default';
  const accentColor = RUNTIME_ICONS[runtime] || RUNTIME_ICONS.default;
  return (
    <div style={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderTop: `3px solid ${accentColor}`, borderRadius: 12, width: 220, boxShadow: '0 2px 8px rgba(0,0,0,0.2)', transition: 'box-shadow 150ms', cursor: 'pointer' }}
      onMouseEnter={(e) => { (e.currentTarget as HTMLElement).style.boxShadow = `0 0 0 2px ${accentColor}40, 0 4px 16px rgba(0,0,0,0.3)`; (e.currentTarget as HTMLElement).style.borderColor = accentColor; }}
      onMouseLeave={(e) => { (e.currentTarget as HTMLElement).style.boxShadow = '0 2px 8px rgba(0,0,0,0.2)'; (e.currentTarget as HTMLElement).style.borderColor = 'var(--border)'; }}
    >
      <Handle type="target" position={Position.Left} style={{ width: 14, height: 14, background: 'var(--text-muted)', border: '3px solid var(--bg-card)', left: -7, top: '50%' }} />
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px 6px', borderBottom: '1px solid var(--border)' }}>
        <Bot size={18} color={accentColor} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 600, fontSize: 13, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{data.label || 'Agent'}</div>
          <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 1 }}>{RUNTIME_LABELS[runtime]}</div>
        </div>
      </div>
      <div style={{ padding: '8px 14px 10px' }}>
        {data.model && <span style={{ fontSize: 10, padding: '2px 8px', borderRadius: 10, background: 'var(--bg-input)', color: 'var(--text-secondary)' }}>{data.model}</span>}
      </div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '6px 14px 8px', borderTop: '1px solid var(--border)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <div style={{ width: 6, height: 6, borderRadius: '50%', backgroundColor: statusColor }} />
          <span style={{ fontSize: 9, color: 'var(--text-muted)' }}>{data.status || 'not_started'}</span>
        </div>
        {data.onDetailClick && <button onClick={(e) => { e.stopPropagation(); data.onDetailClick(); }} style={{ display: 'flex', alignItems: 'center', gap: 2, padding: '2px 6px', borderRadius: 4, background: 'none', border: '1px solid var(--border)', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 9 }}><ExternalLink size={10} /> {uiText('详情', 'Details')}</button>}
      </div>
      <Handle type="source" position={Position.Right} style={{ width: 14, height: 14, background: accentColor, border: '3px solid var(--bg-card)', right: -7, top: '50%' }} />
    </div>
  );
}

// 定义在组件外
const nodeTypes = { orchestrationNode: AgentNodeComp, startNode: StartNodeComp, endNode: EndNodeComp };
const edgeTypes = { ...customEdgeTypes };

interface Props {
  nodes: Node[];
  edges: Edge[];
  edgeConfigs?: Map<string, any>;
  onNodesChange?: (changes: NodeChange[]) => void;
  onEdgesChange?: (changes: EdgeChange[]) => void;
  onConnect?: (connection: Connection) => void;
  onReconnect?: (edge: Edge, connection: Connection) => void;
  isValidConnection?: (connection: Connection) => boolean;
  onNodeClick?: (nodeId: string) => void;
  onEdgeClick?: (edgeId: string) => void;
  onNodeDetailClick?: (nodeId: string) => void;
  onDrop?: (agent: any, position: { x: number; y: number }) => void;
  readOnly?: boolean;
}

export default function OrchestrationCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <CanvasInner {...props} />
    </ReactFlowProvider>
  );
}

function CanvasInner({
  nodes: initialNodes, edges: initialEdges, edgeConfigs, onNodesChange, onEdgesChange,
  onConnect, onReconnect, isValidConnection, onNodeClick, onEdgeClick, onNodeDetailClick, onDrop, readOnly,
}: Props) {
  const { fitView, screenToFlowPosition } = useReactFlow();
  const initialFitDone = useRef(false);

  // 直接使用 props 作为受控组件
  const nodes = useMemo(() =>
    initialNodes.map((n: any) => ({
      ...n,
      data: { ...n.data, onDetailClick: onNodeDetailClick ? () => onNodeDetailClick(n.id) : undefined },
    })),
    [initialNodes, onNodeDetailClick]
  );

  // 首次加载时自动 fitView，确保所有节点在可视范围内（仅执行一次，避免死循环）
  useEffect(() => {
    if (!initialFitDone.current && nodes.length > 0) {
      initialFitDone.current = true;
      const timer = setTimeout(() => {
        fitView({ padding: 0.2, duration: 300 });
      }, 200);
      return () => clearTimeout(timer);
    }
  }, [nodes.length, fitView]);

  const edges = useMemo(() =>
    initialEdges.map((e: any) => ({
      ...e,
      // `type` belongs to the scene semantics. React Flow type selects a renderer;
      // keep those concerns separate so every semantic edge renders consistently.
      data: { ...e.data, semanticType: e.type || 'sequential' },
      type: 'smoothstep',
      reconnectable: !readOnly,
      animated: e.type === 'pipeline',
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: edgeConfigs?.get(e.id)?.color || '#273449' },
      style: { stroke: edgeConfigs?.get(e.id)?.color || '#273449', strokeWidth: 2.5 },
    })),
    [initialEdges, edgeConfigs, readOnly]
  );

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
  }, []);
  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    try {
      const payload = e.dataTransfer.getData('application/json') || e.dataTransfer.getData('text/plain');
      if (!payload) return;
      const agent = JSON.parse(payload);
      if (!agent || typeof agent !== 'object' || !agent.id || !agent.name) return;
      onDrop?.(agent, screenToFlowPosition({ x: e.clientX, y: e.clientY }));
    } catch {}
  }, [onDrop, screenToFlowPosition]);

  return (
    <div style={{ width: '100%', height: '100%', background: 'var(--bg-canvas, #efeee9)' }}
      onDragOverCapture={handleDragOver} onDropCapture={handleDrop}>
      <style>{`
        .scene-flow .react-flow__edgeupdater {
          fill: #fff !important;
          stroke: #273449 !important;
          stroke-width: 2px !important;
          opacity: 0;
          cursor: grab;
          transition: opacity 120ms ease, fill 120ms ease, stroke 120ms ease;
        }
        .scene-flow .react-flow__edge:hover .react-flow__edgeupdater,
        .scene-flow .react-flow__edge.selected .react-flow__edgeupdater,
        .scene-flow .react-flow__edge.updating .react-flow__edgeupdater {
          opacity: 1;
        }
        .scene-flow .react-flow__edgeupdater:hover {
          fill: #dbeafe !important;
          stroke: #2563eb !important;
          cursor: grabbing;
        }
      `}</style>
      <ReactFlow
        className="scene-flow"
        nodes={nodes}
        edges={edges}
        onNodesChange={(changes) => onNodesChange?.(changes)}
        onEdgesChange={(changes) => onEdgesChange?.(changes)}
        onConnect={(c) => onConnect?.(c)}
        isValidConnection={isValidConnection}
        edgesReconnectable={!readOnly}
        reconnectRadius={28}
        onReconnect={(edge, connection) => onReconnect?.(edge, connection)}
        onNodeClick={(_, node) => onNodeClick?.(node.id)}
        onEdgeClick={(_, edge) => onEdgeClick?.(edge.id)}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        defaultViewport={{ x: 0, y: 0, zoom: 1 }}
        nodesDraggable={!readOnly}
        nodesConnectable={!readOnly}
        elementsSelectable={!readOnly}
        deleteKeyCode={readOnly ? null : 'Delete'}
        connectionLineStyle={{ stroke: '#273449', strokeWidth: 2.5 }}
        defaultEdgeOptions={{ type: 'sequential', animated: false }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#c8c5bc" gap={22} size={1.2} />
        <Controls style={{ background: 'var(--bg-surface, #ffffff)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)' }} />
        <MiniMap
          nodeBorderRadius={4}
          style={{ width: 160, height: 90, background: 'var(--bg-sidebar, #f9f8f5)', border: '1px solid var(--border)', borderRadius: 8, boxShadow: '0 4px 18px rgba(20,19,17,0.12)' }}
          nodeColor={(n) => n.type === 'startNode' ? '#15803d' : n.type === 'endNode' ? '#b91c1c' : '#1d4ed8'}
          nodeStrokeColor="#ffffff" nodeStrokeWidth={2} maskColor="rgba(20,19,17,0.08)"
        />
      </ReactFlow>
    </div>
  );
}

