import { useEffect, useState } from 'react';
import { getActiveWorkspaceId } from '../lib/workspaceContext';
import { useAuth } from '../stores/auth';
import type { AtItem } from './AtMenu';

type Tool = { id: number; name: string; description?: string; type: string; enabled: boolean; available: boolean };
type Capability = { name: string; description?: string; mode: string };
type Person = { user_id: string; name?: string };

// Fetch only when a mention is being composed. No catalog is shared between accounts or Agents.
export function useAtSources(enabled: boolean, agentId?: number) {
  const workspace = getActiveWorkspaceId();
  const user = useAuth(s => s.currentUser?.id);
  const key = JSON.stringify([user, workspace, agentId]);
  const [data, setData] = useState<{ key: string; items: AtItem[]; busy: boolean; error: string }>();
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
    const read = async (url: string) => {
      const result = await fetch(url, { signal, cache: 'no-store' });
      if (!result.ok) throw new Error();
      return result.json();
    };
    const requests: Promise<AtItem[]>[] = [];
    if (agentId) {
      requests.push(read('/api/agents/' + agentId + '/tools').then(data =>
        (data.tools ?? []).filter((t: Tool) => t.enabled && t.available).map((t: Tool) => {
          const kind = t.type === 'skill' ? '技能' : '工具';
          return { kind, id: t.id, name: t.name, token: '@' + kind + '「' + t.name + '」',
            payload: '请使用已挂载的' + kind + '「' + t.name + '」(ID ' + t.id + ')',
            hint: t.description || '当前 Agent 已挂载' };
        })));
      requests.push(read('/api/agents/' + agentId + '/chat/capabilities').then(data =>
        (data.capabilities ?? []).filter((c: Capability) =>
          !['begin_skill_execution', 'finish_skill_execution'].includes(c.name)).map((c: Capability) => ({
          kind: '工具', id: c.name, name: c.name, token: '@工具「' + c.name + '」',
          payload: '请调用工作区工具「' + c.name + '」',
          hint: (c.mode === 'write' ? '写入 · ' : '读取 · ') + (c.description || c.name),
        }))));
    }
    if (workspace) requests.push(read('/api/workspaces/' + workspace + '/members').then(data =>
      (data.members ?? []).filter((m: Person) => m.user_id && m.user_id !== user).map((m: Person) => ({
        kind: '成员', id: m.user_id, name: m.name || m.user_id,
        hint: agentId ? '仅引用名字，不会通知或分享私聊' : '通知成员 · ' + m.user_id,
      }))));
    setData({ key, items: [], busy: requests.length > 0, error: '' });
    let pending = requests.length;
    for (const request of requests) {
      const finish = (items: AtItem[], error = '') => {
        if (controller.signal.aborted) return;
        const busy = --pending > 0;
        setData(old => old?.key === key ? { key, items: [...old.items, ...items], busy, error: error || old.error } : old);
      };
      request.then(rows => finish(rows), () => finish([], '部分候选暂不可用'));
    }
    return () => controller.abort();
  }, [key, enabled, workspace, agentId]);
  return enabled && data?.key === key ? data : { items: [], busy: false, error: '' };
}
