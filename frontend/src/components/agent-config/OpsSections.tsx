import { useTranslation } from '../../language';
/**
 * 15 · 健康与探活 / 16 · 危险区
 *
 * 15 区复用既有的 `AgentProbePanel`（探针数据来自 `/api/control-plane/probes`），
 * 不重写一份探活 UI；探活**配置**（health_url / 周期 / 阈值 / 退避）在 Agent 表没有列，
 * 只如实标未接入 —— 原型的这组字段属于控制面契约，不是 Agent 字段。
 *
 * 16 区沿用既有删除链路：`onDelete`（列表页壳层传下来的 handler）优先；没有 handler 时
 * 本组件自己发 `DELETE /api/agents/{id}`。**必须二次确认**：删除不可逆（记忆/渠道/知识源挂载一并失效），
 * 一次点击不落库。
 */
import { useState } from 'react';
import { Trash2 } from 'lucide-react';
import { Section } from './Section';
import { F } from './fields';
import AgentProbePanel from '../AgentProbePanel';
import ConfirmDialog from '../ConfirmDialog';

export function ProbeSection() {
  return (
    <Section
      id="sec15" no={15} title="健康与探活"
      note="探的是 AgentFlow 侧对该 Agent 服务的健康（HTTP 探活 + 上报心跳）；CLI 是否已登录是另一件事，在「运行时发现」里看。"
      extra={<span className="chip info">数据源 · /api/control-plane/probes</span>}
    >
      <AgentProbePanel />
    </Section>
  );
}

export function DangerSection({ agentId, agentName, onDelete }: {
  agentId?: number;
  agentName?: string;
  onDelete?: () => void | Promise<void>;
}) {
  const uiText = useTranslation();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function doDelete() {
    setError(null);
    if (onDelete) {
      try { await onDelete(); setConfirming(false); }
      catch (e: any) { setConfirming(false); setError(e?.message || '删除 Agent 失败'); }
      return;
    }
    if (!agentId) return;
    fetch('/api/agents/' + agentId, { method: 'DELETE' })
      .then(function (r) {
        if (!r.ok) {
          return r.json().catch(function () { return { detail: '删除失败 (' + r.status + ')' }; })
            .then(function (b: any) { setConfirming(false); setError(b.detail || ('删除失败 (' + r.status + ')')); });
        }
        setConfirming(false);
        return undefined;
      })
      .catch(function (e) { setError('删除失败：' + ((e && e.message) || String(e))); });
  }

  return (
    <Section
      id="sec16" no={16} title={uiText('危险区', 'Danger zone')}
      note="不可逆 / 影响在途的操作集中在这里；删除必须二次确认（一次点击不发请求）。"
      extra={<span className="chip bad">不可逆</span>}
    >
      <table className="tbl compact" aria-label="危险区动作">
        <thead><tr><th>{uiText('动作', 'Action')}</th><th>{uiText('语义', 'Meaning')}</th><th>{uiText('可逆性', 'Reversibility')}</th><th style={{ textAlign: 'right' }}>{uiText('操作', 'Actions')}</th></tr></thead>
        <tbody>
          <tr>
            <td>彻底删除</td>
            <td>删除该 Agent 时会一并删除其对话、消息、记忆、渠道、知识源、定时任务和技能绑定；关联项目保留并清空负责人。运行中的 Agent、团队/小队 Leader 或场景节点不能删除。</td>
            <td><span className="chip bad">不可逆</span></td>
            <td style={{ textAlign: 'right' }}>
              <button type="button" className="btn btn-sm" onClick={function () { setConfirming(true); }}
                disabled={!agentId && !onDelete}
                style={{ color: 'var(--red)' }}>
                <Trash2 size={12} /> 删除 Agent
              </button>
            </td>
          </tr>
        </tbody>
      </table>

      {error ? <p role="alert" style={F.err}>{error}</p> : null}

      <ConfirmDialog
        open={confirming}
        danger
        title="彻底删除这个 Agent？"
        message={'「' + (agentName || '未命名 Agent') + '」删除后不可恢复：对话记录、记忆、IM 通道、知识源、定时任务和技能绑定会一并删除；关联项目会保留，但默认 Agent 会清空。确认删除？'}
        onCancel={function () { setConfirming(false); }}
        onConfirm={() => { void doDelete(); }}
      />
    </Section>
  );
}
