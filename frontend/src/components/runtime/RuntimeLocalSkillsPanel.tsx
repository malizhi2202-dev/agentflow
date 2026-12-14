import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import type { RuntimeRegistryRow } from '../../stores/runtimes';
import '../../styles/runtime-local-skills.css';

type LocalSkill = {
  key: string; name: string; description?: string; source_path: string;
  provider: string; file_count: number;
};
type RequestState = {
  id: string; status: 'never_scanned' | 'pending' | 'running' | 'completed' | 'failed' | 'timeout' | 'conflict';
  skills?: LocalSkill[]; supported?: boolean; error?: string; tool_id?: number;
  existing_tool_id?: number;
};

async function readJson(response: Response) {
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || '请求失败');
  return body;
}

export default function RuntimeLocalSkillsPanel({ runtime, onClose }: {
  runtime: RuntimeRegistryRow; onClose: () => void;
}) {
  const uiText = useTranslation();
  const [skills, setSkills] = useState<LocalSkill[]>([]);
  const [scanState, setScanState] = useState('idle');
  const [busyKey, setBusyKey] = useState('');
  const [renaming, setRenaming] = useState<LocalSkill | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [conflictToolId, setConflictToolId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const generation = useRef(0);
  const runtimeName = runtime.display_name || `${runtime.machine_name || runtime.machine_id} · ${runtime.cli}`;

  async function poll(path: string, request: RequestState): Promise<RequestState> {
    let current = request;
    const limit = Date.now() + 300_000;
    while (current.status === 'pending' || current.status === 'running') {
      if (Date.now() >= limit) throw new Error('运行时响应超时，请确认对应机器上的 daemon 在线后重试');
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
      current = await readJson(await fetch(path + '/' + encodeURIComponent(current.id)));
    }
    return current;
  }

  useEffect(() => {
    const task = ++generation.current;
    let active = true;
    const base = `/api/runtimes/${runtime.id}/local-skills`;
    void (async () => {
      try {
        let result = await readJson(await fetch(base)) as RequestState;
        if (result.status === 'pending' || result.status === 'running') {
          if (active && task === generation.current) setScanState('loading');
          result = await poll(base, result);
        }
        if (!active || task !== generation.current) return;
        if (result.status === 'never_scanned') { setScanState('idle'); return; }
        if (result.status !== 'completed') throw new Error(result.error || '本机技能扫描失败');
        setSkills(Array.isArray(result.skills) ? result.skills : []);
        setScanState(result.supported ? 'ready' : 'unsupported');
      } catch (cause) {
        if (active && task === generation.current) {
          setScanState('failed'); setError(cause instanceof Error ? cause.message : '读取技能目录失败');
        }
      }
    })();
    return () => { active = false; };
  }, [runtime.id]);

  async function discover() {
    const task = ++generation.current;
    setScanState('loading'); setError(''); setSkills([]); setRenaming(null);
    try {
      const base = `/api/runtimes/${runtime.id}/local-skills`;
      const request = await readJson(await fetch(base, { method: 'POST' })) as RequestState;
      const result = await poll(base, request);
      if (task !== generation.current) return;
      if (result.status !== 'completed') throw new Error(result.error || '本机技能扫描失败');
      setSkills(Array.isArray(result.skills) ? result.skills : []);
      setScanState(result.supported ? 'ready' : 'unsupported');
    } catch (cause) {
      if (task === generation.current) {
        setScanState('failed'); setError(cause instanceof Error ? cause.message : '本机技能扫描失败');
      }
    }
  }

  async function importSkill(skill: LocalSkill, name = '', action: 'create' | 'overwrite' = 'create', targetToolId?: number) {
    const task = ++generation.current;
    setBusyKey(skill.key); setError('');
    try {
      const base = `/api/runtimes/${runtime.id}/local-skills/import`;
      const request = await readJson(await fetch(base, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ skill_key: skill.key, name, action, target_tool_id: targetToolId }),
      })) as RequestState;
      const result = await poll(base, request);
      if (task !== generation.current) return;
      if (result.status === 'conflict') {
        setRenaming(skill); setRenameValue(skill.name);
        setConflictToolId(result.existing_tool_id || null);
        setError(`「${skill.name}」已存在于你的技能库。修改名称后可以另存为新技能。`);
      } else if (result.status !== 'completed') {
        throw new Error(result.error || '技能导入失败');
      } else {
        setRenaming(null); setConflictToolId(null);
        setError(`${action === 'overwrite' ? '已更新' : '已导入'}「${name || skill.name}」，技能库 ID ${result.tool_id}`);
      }
    } catch (cause) {
      if (task === generation.current) setError(cause instanceof Error ? cause.message : '技能导入失败');
    } finally {
      if (task === generation.current) setBusyKey('');
    }
  }

  return <div role="dialog" aria-modal="true" aria-label="运行时本地技能" className="runtime-local-skills-backdrop">
    <section className="runtime-local-skills-panel">
      <header className="toolbar">
        <div><strong>本机技能</strong><div className="text-muted">{runtimeName} · 在此运行时机器扫描</div></div>
        <div style={{ flex: 1 }} />
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>{uiText('关闭', 'Close')}</button>
      </header>
      <p className="text-muted">本机执行器首次接入后扫描，并每 15 分钟刷新目录；不会自动导入或授予执行权限。扫描只读取技能清单；选择导入后，技能文件会复制到你的私有技能库。不会把运行时凭据上传。</p>
      <div className="toolbar">
        <button type="button" className="btn btn-primary btn-sm" disabled={scanState === 'loading'}
          onClick={() => void discover()}>{scanState === 'loading' ? '正在扫描…' : '扫描本机技能'}</button>
        {scanState === 'ready' && <span>{skills.length} 个技能</span>}
      </div>
      {scanState === 'idle' && <p role="status">尚未扫描，等待本机执行器上报或手动扫描。</p>}
      {error && <p role="status" aria-live="polite" className="runtime-local-skills-message">{error}</p>}
      {scanState === 'unsupported' && <p role="status">此运行时暂不支持本机技能扫描。</p>}
      {scanState === 'ready' && skills.length === 0 && <p>此运行时没有发现可导入的技能。</p>}
      {skills.length > 0 && <ul className="runtime-local-skills-list">
        {skills.map((skill) => <li key={skill.key}>
          <div><strong>{skill.name}</strong><p>{skill.description || '无说明'}</p>
            <small>{skill.provider} · {skill.source_path} · {skill.file_count} 个文件</small></div>
          <button type="button" className="btn btn-secondary btn-sm" disabled={!!busyKey}
            onClick={() => void importSkill(skill)}>{busyKey === skill.key ? '导入中…' : '导入到我的技能'}</button>
        </li>)}
      </ul>}
      {renaming && <form className="runtime-local-skills-rename" onSubmit={(event) => {
        event.preventDefault(); if (renameValue.trim()) void importSkill(renaming, renameValue.trim());
      }}>
        <label htmlFor="runtime-skill-new-name">另存名称</label>
        <input id="runtime-skill-new-name" value={renameValue} maxLength={128}
          onChange={(event) => setRenameValue(event.target.value)} />
        <button type="submit" className="btn btn-primary btn-sm" disabled={!renameValue.trim() || !!busyKey}>使用新名称导入</button>
        {conflictToolId !== null && <button type="button" className="btn btn-ghost btn-sm"
          disabled={!!busyKey} onClick={() => void importSkill(renaming, renaming.name, 'overwrite', conflictToolId)}>
          覆盖我的已有技能
        </button>}
      </form>}
    </section>
  </div>;
}
