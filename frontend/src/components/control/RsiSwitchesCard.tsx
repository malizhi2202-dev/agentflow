import { useTranslation } from '../../language';
/**
 * ① RSI 开关卡组（原型 `control-plane.html`「自动化改进（RSI 开关）」）
 *
 * 三条硬口径：
 * 1. **类目与可改面全部来自接口**（`/api/rsi/switches`、`/api/rsi/surfaces`），
 *    组件里不写死四类目、不写死路径模式——真源在后端 `RSI_CATEGORIES` / `surface_manifests`。
 * 2. **后端没有的列必须标「未接入」**；v25（R25-2）起 `path_pattern / cap_bytes /
 *    structure_rules / exclusions` 已落库并被门禁消费——已接入的真值照画，
 *    **未配置的项显示「—（未配置）」**（声明可选，不再是「后端未提供」）。
 * 3. **写操作走既有端点** `POST /api/rsi/switches/{category}`（停用 = 危险动作，先二次确认；
 *    失败把后端 `detail` 原样显示）。v25 R25-7：总闸 = **`global` 真行**（后端转换层
 *    短路一切类目）；旧后端无 global 行时如实回退为逐类目聚合（store 内分支）。
 */
import { useState } from 'react';
import { AlertCircle, ArrowDownToLine, ShieldAlert } from 'lucide-react';
import {
  useControlPlane,
  rsiCategoryLabel,
  type RsiSurfaceRow,
} from '../../stores/controlPlane';

/** 后端未提供的列统一用这个字面量（用例会断言它在页面上） */
export const NOT_PROVIDED = '未接入';

function SurfaceRow({ surface }: { surface: RsiSurfaceRow }) {
  const allow = (surface.allow_edit || []).filter(Boolean);
  const exclude = (surface.exclusions || []).filter(Boolean);
  const rules = (surface.structure_rules || []).filter((r) => r != null);
  return (
    <tr>
      <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{surface.name}</td>
      <td style={{ fontSize: 11.5 }}>
        {/* 可写路径模式：声明了 path_pattern 画声明；否则画白名单（两者后端语义互补） */}
        {surface.path_pattern ? (
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5 }}>{surface.path_pattern}</span>
        ) : allow.length === 0 ? (
          <span className="chip warn">空 · 无可写路径</span>
        ) : (
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5 }}>{allow.join(' · ')}</span>
        )}
      </td>
      <td style={{ fontSize: 11.5 }}>
        {surface.cap_bytes ? (
          <span className="chip mono" title="体量上限（字节）：门禁在有正文时判">{surface.cap_bytes} B</span>
        ) : (
          <span style={{ color: 'var(--text-muted)' }}>—（未配置）</span>
        )}
      </td>
      <td style={{ fontSize: 11 }}>
        {rules.length === 0 ? (
          <span style={{ color: 'var(--text-muted)' }}>—（未配置）</span>
        ) : (
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>
            {rules.map((r) => (typeof r === 'string' ? r : JSON.stringify(r))).join(' ∧ ')}
          </span>
        )}
      </td>
      <td style={{ fontSize: 11 }}>
        {exclude.length === 0 ? (
          <span style={{ color: 'var(--text-muted)' }}>—</span>
        ) : (
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5 }}>{exclude.join(' · ')}</span>
        )}
      </td>
    </tr>
  );
}

export default function RsiSwitchesCard() {
  const uiText = useTranslation();
  const {
    rsiSwitches, rsiSurfaces, rsiImmutablePrefixes,
    rsiError, rsiNotice, rsiLoading,
    setRsiSwitch, setRsiMaster,
  } = useControlPlane();
  /** 待二次确认的停用目标：类目 key 或 '__master__' */
  const [confirmOff, setConfirmOff] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // D11（设计 §3.3「必填原因、双入口校验、审计落可见态」）：停用原因必填
  const [offReason, setOffReason] = useState('');

  // v25 R25-7：总闸 = `global` 真行（off 由转换层短路一切类目）；缺真行 = 旧后端，
  // 如实退聚合呈现（store 的 setRsiMaster 同样按真行有无分支，不假装是新后端）
  const globalRow = rsiSwitches.find((s) => s.category === 'global') ?? null;
  const categoryRows = rsiSwitches.filter((s) => s.category !== 'global');
  const total = categoryRows.length;
  const enabledCount = categoryRows.filter((s) => s.enabled).length;
  const masterOn = globalRow ? globalRow.enabled : total > 0 && enabledCount === total;
  const masterText = globalRow
    ? (globalRow.enabled ? '已启用' : '已暂停')
    : total === 0
      ? NOT_PROVIDED
      : enabledCount === total
        ? `已启用（${total} 开）`
        : enabledCount === 0
          ? `已停用（${total} 停）`
          : `部分停用（${total - enabledCount} 关 / ${enabledCount} 开）`;

  async function runOff(category: string) {
    const reason = offReason.trim();
    if (!reason) return;  // 必填：无原因不给提交（服务端 400 是第二道）
    setBusy(category);
    try {
      if (category === '__master__') await setRsiMaster(false, reason);
      else await setRsiSwitch(category, false, reason);
    } finally {
      setBusy(null);
      setConfirmOff(null);
      setOffReason('');
    }
  }

  async function runOn(category: string) {
    setBusy(category);
    try {
      if (category === '__master__') await setRsiMaster(true);
      else await setRsiSwitch(category, true);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel" aria-label="自动化改进（RSI 开关）">
      <div className="toolbar">
        <span className="section-title">自动改进</span>
        <span className="chip mono">类目 {total === 0 ? NOT_PROVIDED : total}</span>
        <span className="chip ok">{uiText('开', 'On')} {enabledCount}</span>
        <span className={'chip ' + (total === 0 ? 'warn' : enabledCount === total ? 'ok' : enabledCount === 0 ? 'bad' : 'warn')}>
          总闸 {masterText}
        </span>
        <span className="grow" />
        {!masterOn && (total > 0 || globalRow) && (
          <button
            className="btn btn-ghost btn-sm"
            disabled={busy !== null}
            onClick={() => runOn('__master__')}
            title={globalRow ? '恢复全局自动改进' : '恢复所有自动改进类目'}
          >
            总闸 · 恢复
          </button>
        )}
        {masterOn && (
          <button
            className="btn btn-ghost btn-sm"
            disabled={busy !== null}
            onClick={() => setConfirmOff('__master__')}
            aria-label="总闸 · 一键全停"
          >
            <ShieldAlert size={12} /> 总闸 · 一键全停
          </button>
        )}
      </div>

      <p className="page-note">按类目管理自动改进。停用时需要填写原因。</p>

      {/* 四类目开关（数据来自 /api/rsi/switches） */}
      <div style={{ overflowX: 'auto', marginTop: 8 }}>
        <table className="tbl compact" aria-label="RSI 四类产物开关">
          <thead>
            <tr>
              <th>{uiText('产物类', 'Artifact type')}</th>
              <th>{uiText('开关', 'Enabled')}</th>
              <th>{uiText('状态', 'Status')}</th>
              <th>{uiText('最近更新', 'Recently updated')}</th>
            </tr>
          </thead>
          <tbody>
            {categoryRows.map((row) => {
              const label = rsiCategoryLabel(row.category);
              const key = `rsi-${row.category}`;
              return (
                <tr key={key}>
                  <td style={{ fontWeight: 500 }}>
                    {label}
                  </td>
                  <td>
                    {row.enabled ? (
                      <button
                        className="btn btn-ghost btn-xs"
                        disabled={busy !== null}
                        aria-label={`停用「${label}」自动改进`}
                        onClick={() => setConfirmOff(row.category)}
                      >
                        开 ▾
                      </button>
                    ) : (
                      <button
                        className="btn btn-ghost btn-xs"
                        disabled={busy !== null}
                        aria-label={`恢复「${label}」自动改进`}
                        onClick={() => runOn(row.category)}
                      >
                        关 ▾
                      </button>
                    )}
                  </td>
                  <td>
                    <span className={'chip ' + (row.enabled && globalRow?.enabled !== false ? 'ok' : 'warn')}>
                      {globalRow?.enabled === false && row.enabled ? '全局已暂停' : row.enabled ? uiText('已启用', 'Enabled') : uiText('已暂停', 'Paused')}
                    </span>
                  </td>
                  <td style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                    {row.updated_at ? `${new Date(row.updated_at).toLocaleString('zh-CN')} · ${row.updated_by || '-'}` : '—'}
                  </td>
                </tr>
              );
            })}
            {total === 0 && (
              <tr>
                <td colSpan={4} style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                  {rsiLoading ? uiText('读取中…', 'Loading…') : '暂无自动改进类目。'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* 危险动作二次确认（停用类目或总闸） */}
      {confirmOff !== null && (
        <div
          role="group"
          aria-label="停用自动改进的二次确认"
          style={{
            marginTop: 8, padding: 10, borderRadius: 4,
            border: '1px solid var(--orange, #c80)', background: 'var(--bg-input)',
          }}
        >
          <div style={{ fontSize: 11.5, color: 'var(--text)', lineHeight: 1.7 }}>
            <b>
              停用「{confirmOff === '__master__' ? '全部自动改进' : rsiCategoryLabel(confirmOff)}」？
            </b>
            停用后将暂停对应的自动改进，请填写原因。

          </div>
          <div className="toolbar" style={{ marginTop: 8, gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              id="rsi-off-reason"
              aria-label="停用原因（必填）"
              placeholder="停用原因（必填，入审计）"
              style={{ flex: '1 1 220px', minWidth: 200 }}
              value={offReason}
              onChange={(e) => setOffReason(e.target.value)}
              disabled={busy !== null}
            />
            <button className="btn btn-ghost btn-sm" onClick={() => { setConfirmOff(null); setOffReason(''); }} disabled={busy !== null}>
              {uiText('取消', 'Cancel')}
            </button>
            <button
              className="btn btn-primary btn-sm"
              onClick={() => runOff(confirmOff)}
              disabled={busy !== null || !offReason.trim()}
            >
              {busy !== null ? uiText('提交中…', 'Submitting…') : '确认停用'}
            </button>
          </div>
        </div>
      )}

      {/* 可改面声明对象（SurfaceSpec 四列） */}
      <div className="toolbar" style={{ marginTop: 12 }}>
        <span className="section-title">修改范围</span>
        <span className="chip mono">声明 {rsiSurfaces.length}</span>
      </div>
      <p className="page-note">
        为每类产物配置允许修改的路径、大小上限和内容规则。系统会按这些设置检查提案；留空的规则不参与限制。
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="tbl compact" aria-label="可改面声明（SurfaceSpec 四列）">
          <thead>
            <tr>
              <th>{uiText('产物类', 'Artifact type')}</th>
              <th>{uiText('可写路径模式', 'Writable path patterns')}</th>
              <th>{uiText('体量上限', 'Size limit')}</th>
              <th>{uiText('结构规则', 'Structure rules')}</th>
              <th>{uiText('显式排除', 'Exclusions')}</th>
            </tr>
          </thead>
          <tbody>
            {rsiSurfaces.map((s) => <SurfaceRow key={`surface-${s.id}`} surface={s} />)}
            {rsiSurfaces.length === 0 && (
              <tr>
                <td colSpan={5} style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                  {rsiLoading ? uiText('读取中…', 'Loading…') : '暂无修改范围，自动改进不会写入。'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {rsiImmutablePrefixes.length > 0 && (
        <p className="page-note" style={{ marginTop: 6 }}>
          <ArrowDownToLine size={11} /> 受保护路径：
          <span style={{ fontFamily: 'var(--font-mono)' }}> {rsiImmutablePrefixes.join(' / ')}</span>

        </p>
      )}

      {(rsiError) && (
        <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginTop: 8, display: 'flex', gap: 6 }}>
          <AlertCircle size={14} /> {rsiError}
        </div>
      )}
      {rsiNotice && <p className="page-note" role="status">{rsiNotice}</p>}
    </section>
  );
}
