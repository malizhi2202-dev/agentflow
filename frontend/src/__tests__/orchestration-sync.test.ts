import { describe, expect, it } from 'vitest';
import { topologyToYaml } from '../lib/orchestration-sync';

describe('场景画布 YAML 序列化', () => {
  it('即使边界节点未出现在当前节点快照中，也序列化为 START / END 保留端点', () => {
    const nodes: any[] = [
      { id: 'agent-review', type: 'orchestrationNode', position: { x: 300, y: 260 },
        data: { label: '审查助手', agentId: 7, runtime: 'dsh' } },
    ];
    const edges: any[] = [
      { id: 'edge-scene-start-agent-review', source: 'scene-start', target: 'agent-review', type: 'sequential' },
      { id: 'edge-agent-review-scene-end', source: 'agent-review', target: 'scene-end', type: 'sequential' },
    ];

    const yaml = topologyToYaml(nodes, edges, new Map(), '保存场景');

    expect(yaml).not.toContain('scene-start');
    expect(yaml).not.toContain('scene-end');
    expect(yaml).toContain('entrypoints:');
    expect(yaml).toContain('outputs:');
    expect(yaml).toContain('审查助手');
  });
});
