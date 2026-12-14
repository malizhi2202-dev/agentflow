import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronUp, Shield } from 'lucide-react';
import Isolation from './Isolation';

interface SecurityDefaults {
  gate_pre_check: string | null;
  gate_post_check: string | null;
  token_soft_limit: number;
  token_hard_limit: number;
  io_filter: string;
  audit_enabled: boolean;
}

export default function SecurityPage() {
  const uiText = useTranslation();
  const [defaults, setDefaults] = useState<SecurityDefaults>({
    gate_pre_check: null,
    gate_post_check: null,
    token_soft_limit: 80000,
    token_hard_limit: 100000,
    io_filter: 'none',
    audit_enabled: true,
  });
  const [saved, setSaved] = useState(false);
  const [taskPrefix, setTaskPrefix] = useState('TASK');
  const [canEditTaskPrefix, setCanEditTaskPrefix] = useState(false);
  const [taskPrefixSaving, setTaskPrefixSaving] = useState(false);
  const [taskPrefixSaved, setTaskPrefixSaved] = useState(false);
  const [taskPrefixError, setTaskPrefixError] = useState('');
  const [showIsolation, setShowIsolation] = useState(false);

  useEffect(() => {
    void Promise.all([
      fetch('/api/admin/security-config').then((r) => r.json()).then((d) => {
        if (d.config) setDefaults(d.config);
      }),
      fetch('/api/admin/task-identifier-config').then((r) => r.json()).then((d) => {
        if (typeof d.prefix === 'string') setTaskPrefix(d.prefix);
        setCanEditTaskPrefix(d.can_edit === true);
      }),
    ]).catch(() => {});
  }, []);

  const save = async () => {
    await fetch('/api/admin/security-config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(defaults),
    });
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const saveTaskPrefix = async () => {
    const prefix = taskPrefix.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10);
    if (!prefix) return;
    setTaskPrefixSaving(true);
    setTaskPrefixSaved(false);
    setTaskPrefixError('');
    try {
      const response = await fetch('/api/admin/task-identifier-config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prefix }),
      });
      if (!response.ok) throw new Error('任务编号前缀保存失败');
      const result = await response.json();
      setTaskPrefix(result.prefix || prefix);
      setTaskPrefixSaved(true);
      setTimeout(() => setTaskPrefixSaved(false), 2000);
    } catch (error) {
      setTaskPrefixError(error instanceof Error ? error.message : '任务编号前缀保存失败');
    } finally {
      setTaskPrefixSaving(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="muted" style={{ fontSize: 12.5 }}>
        新建时沿用全局默认值。单独调整后，按更严格的限制执行。
      </div>

      {/* 原型 2×2 卡片网格（对齐 renderSecurityPage） */}
      <div className="grid-2">
        {/* 1. 任务编号前缀 */}
        <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div className="section-title">任务编号前缀（全局部署级）</div>
          <div className="muted" style={{ fontSize: 12 }}>
            修改会立即更新全站任务前缀，数字编号不变。
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
            <div className="field" style={{ flex: 1 }}>
              <label htmlFor="task-identifier-prefix" className="field-label">任务编号前缀（A–Z / 0–9，≤10 位）</label>
              <input
                id="task-identifier-prefix"
                aria-label="任务编号前缀"
                className="input mono"
                value={taskPrefix}
                onChange={(e) => setTaskPrefix(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10))}
                maxLength={10}
                disabled={!canEditTaskPrefix || taskPrefixSaving}
              />
            </div>
            <button
              type="button"
              className="btn btn-primary"
              aria-label="保存任务编号前缀"
              onClick={() => void saveTaskPrefix()}
              disabled={!canEditTaskPrefix || taskPrefixSaving || !taskPrefix}
            >
              {taskPrefixSaving ? uiText('保存中…', 'Saving…') : taskPrefixSaved ? uiText('已保存', 'Saved') : '保存前缀'}
            </button>
          </div>
          {taskPrefixError && <div role="alert" style={{ fontSize: 12, color: 'var(--danger)' }}>{taskPrefixError}</div>}
          {!canEditTaskPrefix && <div className="muted" style={{ fontSize: 11 }}>仅管理员可以修改部署级任务编号。</div>}
        </div>

        {/* 2. Token 限制默认值 */}
        <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div className="section-title">Token 限制默认值</div>
          <div className="grid-2">
            <div className="field">
              <label className="field-label">软限制（触发警告不中断）</label>
              <input
                className="input mono"
                type="number"
                value={defaults.token_soft_limit}
                onChange={(e) => setDefaults({ ...defaults, token_soft_limit: +e.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label">硬限制（完成后阻断后续）</label>
              <input
                className="input mono"
                type="number"
                value={defaults.token_hard_limit}
                onChange={(e) => setDefaults({ ...defaults, token_hard_limit: +e.target.value })}
              />
            </div>
          </div>
          <div style={{ padding: '7px 10px', background: 'var(--bg-canvas)', borderRadius: 7, fontSize: 11.5, color: 'var(--text-secondary)' }}>
            ⚠ 层级规则：实际限制 = <span className="mono">min(项目, Agent, 工作流, 工具)</span>，取最严值。
          </div>
        </div>

        {/* 3. 安全闸门与审计默认配置 */}
        <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div className="section-title">安全闸门与审计默认配置</div>
          <div className="field">
            <label className="field-label">前置校验规则（gate_pre_check）</label>
            <input
              className="input"
              value={defaults.gate_pre_check || ''}
              onChange={(e) => setDefaults({ ...defaults, gate_pre_check: e.target.value || null })}
              placeholder="例：输入必须包含 project_id 字段"
            />
          </div>
          <div className="field">
            <label className="field-label">后置校验规则（gate_post_check）</label>
            <input
              className="input"
              value={defaults.gate_post_check || ''}
              onChange={(e) => setDefaults({ ...defaults, gate_post_check: e.target.value || null })}
              placeholder="例：输出不能为空"
            />
          </div>
          <div className="field">
            <label className="field-label">I/O 过滤等级</label>
            <select
              className="input"
              value={defaults.io_filter}
              onChange={(e) => setDefaults({ ...defaults, io_filter: e.target.value })}
            >
              <option value="none">不过滤</option>
              <option value="sanitize">{uiText('基础过滤', 'Basic filtering')}</option>
              <option value="strict">{uiText('严格过滤', 'Strict filtering')}</option>
            </select>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={defaults.audit_enabled}
              onChange={(e) => setDefaults({ ...defaults, audit_enabled: e.target.checked })}
            />
            启用审计日志（所有 CRUD 自动记录）
          </label>
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-primary" onClick={() => void save()}>
              {saved ? uiText('已保存', 'Saved') : '保存安全配置'}
            </button>
          </div>
        </div>

        {/* 4. 分布式身份与撤权一致性 */}
        <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div className="section-title">分布式身份与撤权一致性</div>
          <div className="action-row" style={{ paddingInline: 0 }}>
            <span>无状态服务端会话</span>
            <span className="pill pill-success">共享 MySQL + Redis 撤权广播</span>
          </div>
          <div className="action-row" style={{ paddingInline: 0 }}>
            <span>口令与登录节流</span>
            <span className="pill pill-accent">argon2id · 5 败/15min 共享库</span>
          </div>
          <div className="action-row" style={{ paddingInline: 0 }}>
            <span>并发写入保护</span>
            <span className="pill pill-info">乐观锁 revision / ETag + 请求去重键</span>
          </div>
          <button
            type="button"
            className="btn btn-sm"
            style={{ alignSelf: 'flex-start', marginTop: 4 }}
            aria-expanded={showIsolation}
            onClick={() => setShowIsolation((v) => !v)}
          >
            <Shield size={13} />
            {showIsolation ? '收起高级运行隔离契约' : '展开高级运行隔离契约（T0–T4）'}
            {showIsolation ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </button>
        </div>
      </div>

      {showIsolation && (
        <section aria-label="高级运行隔离契约" className="card card-pad">
          <Isolation />
        </section>
      )}
    </div>
  );
}
