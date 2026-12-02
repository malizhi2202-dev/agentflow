/**
 * 微调工厂与三指标自测（原型 6.24）—— P4 后接**真后端** `/api/decision-models/finetune/batches`。
 *
 * 门禁由服务端判定（准确率门 + ECE 门 + 硬件预检），前端只展示 verdict 与原因，不本地算结论。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';
import { dedupedFetch, invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';

interface Batch {
  id: number; domain_id: number | null; task_name: string; base_model: string; data_sessions: number; data_memories: number;
  fingerprint: string; engine: string; hw_ok: boolean; status: string;
  training_attempts: number; training_started_at: string | null; training_finished_at: string | null; training_error: string;
  training_artifact_ready: boolean;
  acc: number | null; ece: number | null; agree: number | null;
  evaluation_status: string; evaluation_error: string | null;
  evaluation_set_ids: number[];
  evaluated_at: string | null;
  evaluation_report: { sample_count?: number; accuracy?: number; ece?: number; baseline_agreement?: number;
    benchmark_version?: string; public_benchmark_version?: string; public_benchmark_sample_count?: number;
    smoke_sample_count?: number; public_benchmark_metrics?: { accuracy?: number; ece?: number };
    dataset_fingerprint?: string; replay_sample_count?: number;
    evaluation_set_ids?: number[]; probability_source?: string } | null;
  gate_verdict: string; gate_reason: string;
}
interface EvaluationSet { id: number; domain_id: number | null; unbound?: boolean;
  name: string; cases_count: number; frozen: boolean; }
interface HistoryCandidate {
  id: string; source_message_id: number; created_at: string | null; agent_name: string; prompt: string;
  options: Record<string, string>; model_label_hint: string; model_confidence_hint: number | null;
}
interface DecisionModelRow {
  id: number; owner_id: string; domain_id: number | null; name: string;
  health: string; base_url: string | null; enabled: boolean; bindings: string[];
}
interface ModelVersion {
  id: number; decision_model_id: number; source_batch_id: number | null;
  kind: string; model_name: string; base_model: string; recipe: Record<string, unknown>;
  fingerprint: string; metrics: Record<string, unknown> | null; state: string;
}
interface TrainingDomain { id: number; name: string; owner_id: string; finetune_enabled: boolean; }
interface TrainingPreflight {
  platform: string; gpu_vram_gb: number | null; unified_memory_gb: number | null;
  hardware_ok: boolean; engine_available: boolean; prerequisites_met: boolean;
  reasons: string[]; probe_timeout_seconds: number;
}
interface TrainingSource {
  source_type: 'conversation' | 'memory'; source_id: number; allowed: boolean;
  title?: string; key?: string; agent_name: string; sample_count?: number; training_label_count?: number;
  memory_type?: string; updated_at: string | null;
}

export default function Finetune() {
  const currentUserId = useAuth((state) => state.currentUser?.id);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [evaluationSets, setEvaluationSets] = useState<EvaluationSet[]>([]);
  const [decisionModels, setDecisionModels] = useState<DecisionModelRow[]>([]);
  const [modelVersions, setModelVersions] = useState<Record<number, ModelVersion[]>>({});
  const [versionModelIds, setVersionModelIds] = useState<Record<number, number>>({});
  const [versionNames, setVersionNames] = useState<Record<number, string>>({});
  const [versionBusy, setVersionBusy] = useState<string | null>(null);
  const [selectedEvaluationSetIds, setSelectedEvaluationSetIds] = useState<number[]>([]);
  const [evaluationSetName, setEvaluationSetName] = useState('');
  const [historyCandidates, setHistoryCandidates] = useState<HistoryCandidate[]>([]);
  const [selectedHistoryIds, setSelectedHistoryIds] = useState<number[]>([]);
  const [historyLabels, setHistoryLabels] = useState<Record<number, string>>({});
  const [historyBeforeId, setHistoryBeforeId] = useState<number | null>(null);
  const [historyHasMore, setHistoryHasMore] = useState(false);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [trainingLabelBusy, setTrainingLabelBusy] = useState(false);
  const historyDomainRef = useRef<number | null>(null);
  const [evaluationCasesJson, setEvaluationCasesJson] = useState('[\n  {\n    "id": "case-1",\n    "prompt": "Classify this review: excellent and thoughtful",\n    "options": { "positive": "Positive", "negative": "Negative" },\n    "expected": "positive"\n  }\n]');
  const [domains, setDomains] = useState<TrainingDomain[]>([]);
  const [trainingSources, setTrainingSources] = useState<{ conversations: TrainingSource[]; memories: TrainingSource[] }>({ conversations: [], memories: [] });
  const [sourcesBusy, setSourcesBusy] = useState(false);
  const [consentBusyKey, setConsentBusyKey] = useState<string | null>(null);
  const [preflight, setPreflight] = useState<TrainingPreflight | null>(null);
  const [preflightError, setPreflightError] = useState<string | null>(null);
  const [domainId, setDomainId] = useState('');
  const [policyBusy, setPolicyBusy] = useState(false);
  const [trainingBusyId, setTrainingBusyId] = useState<number | null>(null);
  const [evaluationBusyId, setEvaluationBusyId] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState({ task_name: '', base_model: '' });

  const load = useCallback(async () => {
    setLoading(true); setErr(null);
    try {
      const [res, domainRes, preflightRes, decisionModelsRes] = await Promise.all([
        dedupedFetch('/api/decision-models/finetune/batches'), dedupedFetch('/api/domains'),
        dedupedFetch('/api/decision-models/finetune/preflight'),
        dedupedFetch('/api/decision-models'),
      ]);
      const data = await res.json().catch(() => ({}));
      const domainData = await domainRes.json().catch(() => ({}));
      const preflightData = await preflightRes.json().catch(() => ({}));
      const decisionModelsData = await decisionModelsRes.json().catch(() => ({}));
      const nextDomains: TrainingDomain[] = domainRes.ok ? (domainData.domains || []) : [];
      const scopedDomainId = nextDomains.some((domain) => String(domain.id) === domainId)
        ? domainId : String(nextDomains[0]?.id || '');
      const evaluationSetsRes = scopedDomainId
        ? await dedupedFetch(`/api/decision-models/finetune/evaluation-sets?domain_id=${encodeURIComponent(scopedDomainId)}`)
        : null;
      const evaluationSetsData = await evaluationSetsRes?.json().catch(() => ({})) || {};
      const nextModels: DecisionModelRow[] = decisionModelsRes.ok
        ? (decisionModelsData.models || []) : [];
      setDecisionModels(nextModels);
      const ownedModels = nextModels.filter((model) => model.owner_id === currentUserId);
      const versionResults = await Promise.all(ownedModels.map(async (model) => {
        const response = await dedupedFetch(`/api/decision-models/${model.id}/versions`);
        const body = await response.json().catch(() => ({}));
        return [model.id, response.ok ? (body.versions || []) : []] as const;
      }));
      setModelVersions(Object.fromEntries(versionResults));
      const nextEvaluationSets: EvaluationSet[] = evaluationSetsRes?.ok
        ? (evaluationSetsData.evaluation_sets || []).filter((set: EvaluationSet) =>
          set.domain_id == null || set.domain_id === Number(scopedDomainId)) : [];
      setEvaluationSets(nextEvaluationSets);
      setSelectedEvaluationSetIds((current) => current.filter((id) =>
        nextEvaluationSets.some((set) => set.id === id && set.frozen)));
      if (preflightRes.ok && preflightData?.preflight) {
        setPreflight(preflightData.preflight);
        setPreflightError(null);
      } else {
        setPreflight(null);
        setPreflightError(preflightData?.detail || `读取本机预检失败 (${preflightRes.status})`);
      }
      if (!res.ok) { setErr(data?.detail || `读取失败 (${res.status})`); return; }
      setBatches(data.batches || []);
      setDomains(nextDomains);
      setDomainId((current) => nextDomains.some((domain) => String(domain.id) === current)
        ? current : String(nextDomains[0]?.id || ''));
    } catch (e: any) { setErr(e?.message || '网络错误'); } finally { setLoading(false); }
  }, [currentUserId, domainId]);
  useEffect(() => { load(); }, [load]);

  const selectedDomain = domains.find((domain) => String(domain.id) === domainId);
  const ownsSelectedDomain = !!selectedDomain && selectedDomain.owner_id === currentUserId;
  useEffect(() => {
    if (!selectedDomain || !ownsSelectedDomain) {
      setTrainingSources({ conversations: [], memories: [] });
      return;
    }
    let cancelled = false;
    setSourcesBusy(true);
    dedupedFetch(`/api/decision-models/finetune/sources?domain_id=${selectedDomain.id}`)
      .then(async (response) => {
        const body = await response.json().catch(() => ({}));
        if (cancelled) return;
        if (!response.ok) throw new Error(body?.detail || `读取训练来源失败 (${response.status})`);
        setTrainingSources({ conversations: body.conversations || [], memories: body.memories || [] });
      })
      .catch((error: any) => {
        if (!cancelled) setErr(error?.message || '读取训练来源失败');
      })
      .finally(() => { if (!cancelled) setSourcesBusy(false); });
    return () => { cancelled = true; };
  }, [selectedDomain?.id, ownsSelectedDomain]);

  const toggleSourceConsent = async (source: TrainingSource, allowed: boolean) => {
    const key = `${source.source_type}:${source.source_id}`;
    setConsentBusyKey(key); setErr(null);
    try {
      const response = await dedupedFetch('/api/decision-models/finetune/consents', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_type: source.source_type, source_id: source.source_id, allowed }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) { setErr(body?.detail || `训练授权更新失败 (${response.status})`); return; }
      setTrainingSources((current) => ({
        conversations: current.conversations.map((item) => item.source_type === source.source_type
          && item.source_id === source.source_id ? { ...item, allowed } : item),
        memories: current.memories.map((item) => item.source_type === source.source_type
          && item.source_id === source.source_id ? { ...item, allowed } : item),
      }));
      invalidateCache();
    } catch (error: any) { setErr(error?.message || '训练授权更新失败'); }
    finally { setConsentBusyKey(null); }
  };
  const loadHistoryCandidates = async (beforeId: number | null = null) => {
    if (!selectedDomain || !ownsSelectedDomain || !selectedDomain.finetune_enabled) return;
    const requestedDomainId = selectedDomain.id;
    historyDomainRef.current = requestedDomainId;
    setHistoryBusy(true); setErr(null);
    try {
      const query = new URLSearchParams({ domain_id: String(selectedDomain.id), limit: '50' });
      if (beforeId) query.set('before_id', String(beforeId));
      const response = await dedupedFetch(`/api/decision-models/finetune/evaluation-candidates?${query}`);
      const body = await response.json().catch(() => ({}));
      if (historyDomainRef.current !== requestedDomainId) return;
      if (!response.ok) { setErr(body?.detail || `历史样例读取失败 (${response.status})`); return; }
      setHistoryCandidates((current) => beforeId
        ? [...current, ...(body.candidates || [])] : (body.candidates || []));
      setHistoryBeforeId(body.next_before_id || null);
      setHistoryHasMore(Boolean(body.has_more));
      if (!beforeId) { setSelectedHistoryIds([]); setHistoryLabels({}); }
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setHistoryBusy(false); }
  };
  const toggleFinetune = async () => {
    if (!selectedDomain) return;
    setPolicyBusy(true); setErr(null);
    try {
      const enabled = !selectedDomain.finetune_enabled;
      const res = await dedupedFetch(`/api/domains/${selectedDomain.id}/finetune-policy`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `策略更新失败 (${res.status})`); return; }
      setDomains((current) => current.map((domain) => domain.id === selectedDomain.id
        ? { ...domain, finetune_enabled: data.enabled } : domain));
      invalidateCache();
    } catch (e: any) { setErr(e?.message || '网络错误'); } finally { setPolicyBusy(false); }
  };

  const create = async () => {
    setErr(null);
    if (!selectedDomain) { setErr('请先选择训练数据所属域'); return; }
    if (!selectedDomain.finetune_enabled) { setErr('请由域 Owner 显式开启微调后再登记批次'); return; }
    if (!form.task_name.trim()) { setErr('任务名不能为空'); return; }
    const payload: any = {
      task_name: form.task_name.trim(), domain_id: selectedDomain.id,
      base_model: form.base_model,
    };
    const res = await dedupedFetch('/api/decision-models/finetune/batches', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    invalidateCache();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setErr(data?.detail || `创建失败 (${res.status})`); return; }
    setForm({ task_name: '', base_model: '' });
    await load();
  };

  const startTraining = async (batchId: number) => {
    setTrainingBusyId(batchId); setErr(null);
    try {
      const res = await dedupedFetch(`/api/decision-models/finetune/batches/${batchId}/train`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `训练请求失败 (${res.status})`); return; }
      invalidateCache();
      await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); } finally { setTrainingBusyId(null); }
  };

  const queueEvaluation = async (batchId: number) => {
    setEvaluationBusyId(batchId); setErr(null);
    try {
      const res = await dedupedFetch(`/api/decision-models/finetune/batches/${batchId}/evaluate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ evaluation_set_ids: selectedEvaluationSetIds }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `评测排队失败 (${res.status})`); return; }
      invalidateCache(); await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); } finally { setEvaluationBusyId(null); }
  };

  const createEvaluationSet = async () => {
    setErr(null);
    if (!selectedDomain || !ownsSelectedDomain || !selectedDomain.finetune_enabled) {
      setErr('请先选择本人拥有且已开启微调的域'); return;
    }
    let cases: unknown;
    try { cases = JSON.parse(evaluationCasesJson); } catch { setErr('回放样例必须是有效 JSON 数组'); return; }
    const res = await dedupedFetch('/api/decision-models/finetune/evaluation-sets', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: evaluationSetName, cases, domain_id: selectedDomain.id }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setErr(data?.detail || `创建回放集失败 (${res.status})`); return; }
    setEvaluationSetName('');
    invalidateCache();
    await load();
    const createdId = data?.evaluation_set?.id;
    if (createdId) setSelectedEvaluationSetIds((current) => [...new Set([...current, createdId])]);
  };

  const assignLegacyEvaluationSet = async (setId: number) => {
    if (!selectedDomain || !ownsSelectedDomain || !selectedDomain.finetune_enabled) return;
    setErr(null);
    try {
      const response = await dedupedFetch(`/api/decision-models/finetune/evaluation-sets/${setId}/assign-domain`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ domain_id: selectedDomain.id }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) { setErr(body?.detail || `旧评测集绑定失败 (${response.status})`); return; }
      invalidateCache();
      setSelectedEvaluationSetIds((current) => [...new Set([...current, setId])]);
      await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); }
  };

  const addHistoryCandidatesToDraft = () => {
    setErr(null);
    const selected = historyCandidates.filter((candidate) =>
      selectedHistoryIds.includes(candidate.source_message_id));
    if (!selected.length) { setErr('请先选择历史样例'); return; }
    if (selected.some((candidate) => !historyLabels[candidate.source_message_id])) {
      setErr('每条历史样例都需要人工选择正确类别；模型历史预测只是参考'); return;
    }
    let existing: any;
    try { existing = JSON.parse(evaluationCasesJson); } catch { setErr('当前回放 JSON 无效，先修复再加入历史样例'); return; }
    if (!Array.isArray(existing)) { setErr('当前回放 JSON 必须是数组'); return; }
    const existingIds = new Set(existing.map((item) => item?.id));
    const additions = selected.map((candidate) => ({
      id: `history-message-${candidate.source_message_id}`,
      prompt: candidate.prompt,
      options: candidate.options,
      expected: historyLabels[candidate.source_message_id],
    })).filter((item) => !existingIds.has(item.id));
    if (!additions.length) { setErr('所选历史样例已在 JSON 草稿中'); return; }
    if (existing.length + additions.length > 100) { setErr('单个回放集最多 100 条样例'); return; }
    setEvaluationCasesJson(JSON.stringify([...existing, ...additions], null, 2));
    setSelectedHistoryIds([]);
  };

  const saveHistoryAsTrainingLabels = async () => {
    const selected = historyCandidates.filter((candidate) =>
      selectedHistoryIds.includes(candidate.source_message_id));
    if (!selected.length) { setErr('请先选择已授权的历史样例'); return; }
    if (selected.some((candidate) => !historyLabels[candidate.source_message_id])) {
      setErr('每条训练样例都需要人工选择正确类别'); return;
    }
    if (!selectedDomain || !ownsSelectedDomain || !selectedDomain.finetune_enabled) {
      setErr('请先选择本人拥有且已开启微调的域'); return;
    }
    setTrainingLabelBusy(true); setErr(null);
    let saved = 0;
    try {
      for (const candidate of selected) {
        const response = await dedupedFetch('/api/decision-models/finetune/training-labels', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            domain_id: selectedDomain.id,
            source_message_id: candidate.source_message_id,
            intent_label: historyLabels[candidate.source_message_id],
          }),
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body?.detail || `训练标签保存失败 (${response.status})`);
        saved += 1;
      }
      setSelectedHistoryIds([]);
      setHistoryLabels({});
      invalidateCache();
    } catch (error: any) {
      setErr(saved ? `已保存 ${saved} 条；其余未保存：${error?.message || '网络错误'}`
        : error?.message || '训练标签保存失败');
    } finally { setTrainingLabelBusy(false); }
  };

  const registerVersion = async (batchId: number) => {
    const modelId = versionModelIds[batchId];
    const servedModelName = (versionNames[batchId] || '').trim();
    if (!modelId || !servedModelName) { setErr('请选择目标决策模型并填写已部署的模型名称'); return; }
    setVersionBusy(`register-${batchId}`); setErr(null);
    try {
      const res = await dedupedFetch(`/api/decision-models/${modelId}/versions`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ batch_id: batchId, served_model_name: servedModelName }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `版本登记失败 (${res.status})`); return; }
      invalidateCache(); await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setVersionBusy(null); }
  };

  const transitionVersion = async (modelId: number, versionId: number, action: 'promote' | 'rollback') => {
    const key = `${action}-${versionId}`;
    setVersionBusy(key); setErr(null);
    try {
      const res = await dedupedFetch(`/api/decision-models/${modelId}/versions/${versionId}/${action}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErr(data?.detail || `模型${action === 'promote' ? '切换' : '回滚'}失败 (${res.status})`); return; }
      invalidateCache(); await load();
    } catch (e: any) { setErr(e?.message || '网络错误'); }
    finally { setVersionBusy(null); }
  };

  return (
    <div className="panel">
      <div className="toolbar" style={{ marginBottom: 8 }}>
        <span className="section-title">训练批次</span>
        <span className="chip mono">{batches.length} 批</span>
        <span className="grow" />
        <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}><RefreshCw size={13} /> 刷新</button>
      </div>
      <p className="page-note">
        微调数据按域隔离；域 Owner 开启微调后，还须逐条同意会话或记忆用于训练。所有来源授权默认关闭，撤回会阻止导出/新训练并中断关联运行。训练由本机 LLaMA-Factory 执行。评测包含 64 条 BoolQ 公开验证样例、12 条冒烟样例和你勾选的私有回放。
      </p>
      {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, margin: '6px 0', display: 'flex', gap: 6 }}><AlertCircle size={14} />{err}</div>}

      <section className="panel" aria-label="本机训练预检" style={{ margin: '8px 0', padding: 12 }}>
        <div className="toolbar">
          <strong>本机训练预检</strong>
          <span className="chip mono">{preflight?.platform || '读取中'}</span>
          <span className="grow" />
          {preflight && <span className={`chip ${preflight.prerequisites_met ? 'ok' : 'bad'}`}>
            {preflight.prerequisites_met ? '硬件与引擎前置项满足' : '当前不可启动本机训练'}
          </span>}
        </div>
        {preflightError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12 }}>{preflightError}</div>}
        {preflight && <>
          <div style={{ fontSize: 12, marginTop: 6 }}>
            GPU 显存 {preflight.gpu_vram_gb == null ? '未检测到' : `${preflight.gpu_vram_gb}GB`}
            {' · '}Apple 统一内存 {preflight.unified_memory_gb == null ? '不适用/未知' : `${preflight.unified_memory_gb}GB`}
            {' · '}LLaMA-Factory {preflight.engine_available ? '已检测' : '未检测到'}
          </div>
          {preflight.reasons.map((reason) => <div key={reason} style={{ color: 'var(--text-secondary)', fontSize: 11.5, marginTop: 4 }}>{reason}</div>)}
          {preflight.prerequisites_met && <div style={{ color: 'var(--text-muted)', fontSize: 11.5, marginTop: 4 }}>
            环境前置项满足；任务将进入本机队列并登记训练产物。训练完成后需部署候选模型端点，再运行三指标评测。
          </div>}
        </>}
      </section>

      <section className="panel" aria-label="训练数据范围" style={{ margin: '8px 0', padding: 12 }}>
        <div className="toolbar">
          <label htmlFor="finetune-domain" style={{ fontWeight: 600 }}>训练数据域</label>
          <select id="finetune-domain" aria-label="训练数据域" className="input"
            value={domainId} onChange={(event) => {
              historyDomainRef.current = Number(event.target.value) || null;
              setDomainId(event.target.value); setHistoryCandidates([]); setHistoryBeforeId(null);
              setHistoryHasMore(false); setSelectedHistoryIds([]); setHistoryLabels({});
              setEvaluationSets([]); setSelectedEvaluationSetIds([]);
            }}>
            {domains.length === 0 && <option value="">没有可用域</option>}
            {domains.map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}
          </select>
          <span className="grow" />
          {selectedDomain && ownsSelectedDomain && <>
            <span className={`chip ${selectedDomain.finetune_enabled ? 'ok' : 'bad'}`}>
              {selectedDomain.finetune_enabled ? '该域微调已开启' : '该域微调默认关闭'}
            </span>
            <button className={`btn btn-sm ${selectedDomain.finetune_enabled ? 'btn-ghost' : 'btn-primary'}`}
              disabled={policyBusy} onClick={toggleFinetune}>
              {selectedDomain.finetune_enabled ? '关闭该域微调' : '开启该域微调'}
            </button>
          </>}
          {selectedDomain && !ownsSelectedDomain && <span className="chip">仅域拥有者可管理与登记</span>}
        </div>
        <p className="page-note" style={{ marginBottom: 0 }}>
          训练与回放评测集都绑定到所选域；只有域 Owner 显式开启微调后，才能授权来源、登记训练或创建评测样例。
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10, marginTop: 12 }}>
          <div>
            <strong>会话训练授权</strong>
          <p className="page-note">每段会话单独授权，默认关闭。授权只允许本人查看并标注候选；已完成轮次不会直接训练，须先人工确认意图标签。</p>
            {sourcesBusy && <span className="page-note">读取来源中…</span>}
            {!sourcesBusy && trainingSources.conversations.length === 0 && <span className="page-note">当前域没有可授权的普通会话。</span>}
            {trainingSources.conversations.map((source) => <label key={`conversation-${source.source_id}`}
              style={{ display: 'flex', gap: 8, alignItems: 'flex-start', padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
              <input type="checkbox" aria-label={`允许用于训练：${source.title || '新对话'}`}
                checked={source.allowed} disabled={!selectedDomain?.finetune_enabled
                  || consentBusyKey === `conversation:${source.source_id}`}
                onChange={(event) => void toggleSourceConsent(source, event.target.checked)} />
              <span><strong>{source.title || '新对话'}</strong><br /><small>{source.agent_name} · {source.sample_count || 0} 个完整轮次 · {source.training_label_count || 0} 条人工训练标签</small></span>
            </label>)}
          </div>
          <div>
            <strong>记忆训练授权</strong>
            <p className="page-note">每条记忆单独授权；记忆只会附加到已授权会话的样本中。默认关闭。</p>
            {!sourcesBusy && trainingSources.memories.length === 0 && <span className="page-note">当前域没有可授权的有效记忆。</span>}
            {trainingSources.memories.map((source) => <label key={`memory-${source.source_id}`}
              style={{ display: 'flex', gap: 8, alignItems: 'flex-start', padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
              <input type="checkbox" aria-label={`允许用于训练：${source.key || '未命名记忆'}`}
                checked={source.allowed} disabled={!selectedDomain?.finetune_enabled
                  || consentBusyKey === `memory:${source.source_id}`}
                onChange={(event) => void toggleSourceConsent(source, event.target.checked)} />
              <span><strong>{source.key || '未命名记忆'}</strong><br /><small>{source.agent_name} · {source.memory_type || '记忆'}</small></span>
            </label>)}
          </div>
        </div>
      </section>

      <section className="panel" aria-label="真实模型评测说明" style={{ margin: '8px 0', padding: 12 }}>
        <strong>真实模型评测</strong>
        <p className="page-note" style={{ margin: '5px 0 0' }}>
          评测 worker 会从本批次加载基座模型，再分别启动基座与 LoRA 候选推理服务。固定集包含 64 条 BoolQ 验证集子集（CC BY-SA 3.0，数据出处见随附 NOTICE）和 12 条内部冒烟样例；它不是官方排行榜结果。概率分布由模型按评测契约生成，ECE 反映模型报告的置信度，不是底层 token logprob。
        </p>
      </section>

      <section className="panel" aria-label="历史运行样例" style={{ margin: '8px 0', padding: 12 }}>
        <div className="toolbar">
          <strong>从本域历史运行挑选样例</strong>
          <span className="chip">仅域 Owner</span>
          <span className="grow" />
          <button className="btn btn-ghost btn-sm" disabled={!ownsSelectedDomain
            || !selectedDomain?.finetune_enabled || historyBusy}
            onClick={() => void loadHistoryCandidates()}>
            {historyBusy ? '读取中…' : historyCandidates.length ? '重新读取' : '读取历史运行'}
          </button>
        </div>
        <p className="page-note" style={{ margin: '5px 0 0' }}>
          只列出本人所选域中已完成的 Web 分诊运行；直接标识会先脱敏。历史预测仅作线索，必须由你逐条选择正确类别后才能加入评测。
        </p>
        {!selectedDomain?.finetune_enabled && <p className="page-note" style={{ margin: '5px 0 0' }}>
          当前域微调未开启；历史样例不会被读取，也不能创建评测集。
        </p>}
        <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
          {historyCandidates.map((candidate) => {
            const messageId = candidate.source_message_id;
            return <article key={candidate.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
              <div className="toolbar">
                <label style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                  <input type="checkbox" aria-label={`选择历史样例 ${messageId}`}
                    checked={selectedHistoryIds.includes(messageId)}
                    onChange={(event) => setSelectedHistoryIds((current) => event.target.checked
                      ? [...new Set([...current, messageId])]
                      : current.filter((id) => id !== messageId))} />
                  <strong>消息 #{messageId}</strong>
                </label>
                <span className="chip">{candidate.agent_name}</span>
                {candidate.created_at && <span className="page-note">{new Date(candidate.created_at).toLocaleString()}</span>}
                <span className="grow" />
                <span className="page-note">旧模型提示：{candidate.options[candidate.model_label_hint] || candidate.model_label_hint}
                  {typeof candidate.model_confidence_hint === 'number'
                    ? ` · ${Math.round(candidate.model_confidence_hint * 100)}%` : ''}</span>
              </div>
              <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: '8px 0' }}>{candidate.prompt}</p>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                人工金标
                <select aria-label={`历史样例 ${messageId} 人工金标`} className="input"
                  value={historyLabels[messageId] || ''}
                  onChange={(event) => setHistoryLabels((current) => ({ ...current, [messageId]: event.target.value }))}>
                  <option value="">请选择正确类别</option>
                  {Object.entries(candidate.options).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
              </label>
            </article>;
          })}
        </div>
        {historyCandidates.length === 0 && <p className="page-note" style={{ margin: '8px 0 0' }}>
          {ownsSelectedDomain && selectedDomain?.finetune_enabled
            ? '尚未读取历史样例，或本域还没有可用的已完成分诊运行。'
            : '选择本人拥有且已开启微调的域后，才能读取历史样例。'}
        </p>}
        <div className="toolbar" style={{ marginTop: 8 }}>
          <button className="btn btn-ghost btn-sm" disabled={!selectedHistoryIds.length}
            onClick={addHistoryCandidatesToDraft}>将已标注样例加入 JSON 草稿</button>
          <button className="btn btn-primary btn-sm" disabled={!selectedHistoryIds.length || trainingLabelBusy}
            onClick={() => void saveHistoryAsTrainingLabels()}>
            {trainingLabelBusy ? '保存训练标签中…' : '保存为决策训练标签'}
          </button>
          <span className="grow" />
          {historyHasMore && historyBeforeId && <button className="btn btn-ghost btn-sm"
            disabled={historyBusy} onClick={() => void loadHistoryCandidates(historyBeforeId)}>
            {historyBusy ? '读取中…' : '加载更早运行'}
          </button>}
        </div>
        <p className="page-note" style={{ margin: '5px 0 0' }}>
          训练只使用已授权且经人工确认意图的历史消息；训练标签进入下一次数据集快照。加入 JSON 草稿的样例仅用于评测，不会自动进入训练集。
        </p>
      </section>

      <section className="panel" aria-label="我的冻结回放集" style={{ margin: '8px 0', padding: 12 }}>
        <div className="toolbar">
        <strong>我的补充评测集</strong>
          <span className="chip">仅本人可见</span>
          <span className="grow" />
          <span className="page-note" style={{ margin: 0 }}>选入后与公开验证样例及冒烟样例合并计算</span>
        </div>
        {evaluationSets.map((set) => set.unbound ? <div key={set.id} className="toolbar"
          style={{ padding: '6px 8px', border: '1px dashed var(--border)', borderRadius: 6, marginTop: 6 }}>
          <span>{set.name} · {set.cases_count} 条 · 旧版未绑定域</span>
          <span className="grow" />
          <button className="btn btn-ghost btn-sm" disabled={!ownsSelectedDomain
            || !selectedDomain?.finetune_enabled}
            onClick={() => void assignLegacyEvaluationSet(set.id)}>绑定到当前域</button>
        </div> : <label key={set.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, margin: '8px 14px 4px 0', fontSize: 12 }}>
          <input type="checkbox" checked={selectedEvaluationSetIds.includes(set.id)} disabled={!set.frozen}
            onChange={(event) => setSelectedEvaluationSetIds((current) => event.target.checked
              ? [...new Set([...current, set.id])] : current.filter((id) => id !== set.id))} />
          {set.name} · {set.cases_count} 条{set.frozen ? '' : ' · 未冻结'}
        </label>)}
        {evaluationSets.length === 0 && <p className="page-note" style={{ margin: '6px 0' }}>当前域还没有补充评测集。创建后会立即冻结，之后无法编辑。</p>}
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 1fr) 2fr auto', gap: 8, marginTop: 8, alignItems: 'start' }}>
          <input aria-label="评测集名称" className="input" placeholder="评测集名称"
            maxLength={Math.max(1, 128 - `decision-eval:${currentUserId || ''}:`.length)}
            value={evaluationSetName} onChange={(event) => setEvaluationSetName(event.target.value)} />
          <textarea aria-label="补充样例 JSON" className="input" rows={5} value={evaluationCasesJson}
            onChange={(event) => setEvaluationCasesJson(event.target.value)} spellCheck={false} />
          <button className="btn btn-ghost btn-sm" onClick={createEvaluationSet}
            disabled={!evaluationSetName.trim() || !ownsSelectedDomain || !selectedDomain?.finetune_enabled}>创建并冻结</button>
        </div>
        <p className="page-note" style={{ margin: '5px 0 0' }}>每条样例格式：id、prompt、options（2–26 个选项）和 expected。历史输入先脱敏，必须人工标注正确类别；样例正文保存在本人所选域的私有冻结集，评测报告只保存输入哈希和预测结果。</p>
      </section>

      <div className="toolbar" style={{ margin: '8px 0' }}>
        <input aria-label="任务名" className="input" placeholder="任务名" value={form.task_name} onChange={(e) => setForm({ ...form, task_name: e.target.value })} />
        <input aria-label="基座" className="input" placeholder="模型 ID（如 Qwen/Qwen3.5-2B）或模型根目录内路径" value={form.base_model} onChange={(e) => setForm({ ...form, base_model: e.target.value })} />
        <button className="btn btn-primary btn-sm" onClick={create}
          disabled={!ownsSelectedDomain || !selectedDomain?.finetune_enabled}>登记批次</button>
      </div>

      <table className="tbl compact" aria-label="微调批次">
        <thead>
          <tr><th>任务 / 基座</th><th>数据台账</th><th>引擎</th><th>硬件预检</th><th>状态</th><th>准确 / ECE / 一致率</th><th>生产门禁</th></tr>
        </thead>
        <tbody>
          {batches.map((b) => {
            const batchDomain = domains.find((domain) => domain.id === b.domain_id);
            const canStart = !!preflight?.prerequisites_met
              && !!batchDomain && batchDomain.owner_id === currentUserId && batchDomain.finetune_enabled
              && !!b.base_model && ['registered', 'failed'].includes(b.status);
            return <tr key={b.id}>
              <td><div style={{ fontWeight: 600 }}>{b.task_name}</div><div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{b.base_model || '—'}</div></td>
              <td style={{ fontSize: 11 }}>{b.fingerprint
                ? `会话 ${b.data_sessions} · 记忆 ${b.data_memories} · 指纹 ${b.fingerprint}`
                : '尚未构建数据集'}</td>
              <td style={{ fontSize: 11 }}>{b.engine || '—'}</td>
              <td>{b.status === 'registered'
                ? <span className="chip">待预检</span>
                : b.hw_ok ? <span className="chip ok">通过</span> : <span className="chip bad">未通过</span>}</td>
              <td>
                <span className={`chip ${b.status === 'trained' ? 'ok' : b.status === 'failed' ? 'bad' : ''}`}>
                  {b.status === 'registered' ? '待启动' : b.status === 'queued' ? '排队中'
                    : b.status === 'running' ? '训练中' : b.status === 'trained' ? '训练完成待评测'
                      : b.status === 'failed' ? '训练失败' : b.status}
                </span>
                {b.training_attempts > 0 && <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>尝试 {b.training_attempts} 次</div>}
                {b.training_error && <div style={{ color: 'var(--red)', fontSize: 10.5, marginTop: 2 }}>{b.training_error}</div>}
                {['registered', 'failed'].includes(b.status) && <button className="btn btn-ghost btn-sm"
                  disabled={!canStart || trainingBusyId === b.id} onClick={() => startTraining(b.id)}>
                  {trainingBusyId === b.id ? '提交中…' : b.status === 'failed' ? '重试微调' : '启动微调'}
                </button>}
                {['trained', 'evaluated'].includes(b.status) && <button className="btn btn-ghost btn-sm"
                  disabled={['queued', 'running'].includes(b.evaluation_status)
                    || evaluationBusyId === b.id || !b.training_artifact_ready}
                  onClick={() => queueEvaluation(b.id)}>
                  {evaluationBusyId === b.id || b.evaluation_status === 'queued' ? '评测排队中…'
                    : b.evaluation_status === 'running' ? '评测中…'
                      : b.evaluation_status === 'completed' ? '重新评测' : '运行三指标评测'}
                </button>}
                {b.evaluation_error && <div role="alert" style={{ color: 'var(--red)', fontSize: 10.5 }}>{b.evaluation_error}</div>}
              </td>
              <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                {b.acc == null ? '—' : `${b.acc}%`} / <span style={{ color: b.ece != null && b.ece > 0.05 ? 'var(--red)' : 'var(--green)' }}>{b.ece ?? '—'}</span> / {b.agree == null ? '—' : `${b.agree}%`}
              </td>
              <td>
                <span className={`chip ${b.gate_verdict === 'promote' ? 'ok' : 'bad'}`}>{b.gate_verdict === 'promote' ? '评测门槛通过' : '禁止晋级'}</span>
                <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginTop: 2 }}>{b.gate_reason}</div>
                {b.evaluation_report && <div style={{ fontSize: 10.5, color: 'var(--text-muted)', marginTop: 3 }}>
                  {b.evaluation_report.public_benchmark_version} · BoolQ {b.evaluation_report.public_benchmark_sample_count} 条（准确率 {b.evaluation_report.public_benchmark_metrics?.accuracy ?? '—'}%）
                  {' · '}固定集共 {b.evaluation_report.sample_count} 条
                  {b.evaluation_report.replay_sample_count
                    ? `（含 ${b.evaluation_report.replay_sample_count} 条个人回放）` : ''}
                  {' · '}指纹 {b.evaluation_report.dataset_fingerprint?.slice(0, 12)}
                </div>}
                {b.training_artifact_ready && b.evaluation_status === 'completed'
                  && b.gate_verdict === 'promote' && batchDomain?.owner_id === currentUserId && <div
                    style={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 1fr) minmax(130px, 1fr) auto', gap: 5, marginTop: 7 }}>
                    <select aria-label={`版本目标模型 ${b.id}`} className="input"
                      value={versionModelIds[b.id] || ''}
                      onChange={(event) => {
                        const selected = Number(event.target.value);
                        const target = decisionModels.find((model) => model.id === selected);
                        setVersionModelIds((current) => ({ ...current, [b.id]: selected }));
                        if (target) setVersionNames((current) => ({
                          ...current, [b.id]: `${target.name}-ft-${b.id}`.slice(0, 128),
                        }));
                      }}>
                      <option value="">选择同域决策模型</option>
                      {decisionModels.filter((model) => model.owner_id === currentUserId
                        && model.domain_id === b.domain_id && model.health === 'healthy' && model.enabled
                        && model.bindings?.includes('route') && model.base_url)
                        .map((model) => <option key={model.id} value={model.id}>{model.name}</option>)}
                    </select>
                    <input aria-label={`已部署模型名称 ${b.id}`} className="input"
                      placeholder="端点中的模型名称" maxLength={128}
                      value={versionNames[b.id] || ''}
                      onChange={(event) => setVersionNames((current) => ({
                        ...current, [b.id]: event.target.value,
                      }))} />
                    <button className="btn btn-ghost btn-sm"
                      disabled={!versionModelIds[b.id] || !versionNames[b.id]?.trim()
                        || versionBusy === `register-${b.id}`}
                      onClick={() => registerVersion(b.id)}>
                      {versionBusy === `register-${b.id}` ? '探测中…' : '登记候选版本'}
                    </button>
                  </div>}
              </td>
            </tr>;
          })}
          {batches.length === 0 && !loading && !err && (
            <tr><td colSpan={7} style={{ color: 'var(--text-muted)' }}>还没有训练批次。</td></tr>
          )}
        </tbody>
      </table>
      <section aria-label="决策模型版本" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10, marginTop: 14 }}>
        {decisionModels.filter((model) => model.owner_id === currentUserId).map((model) => {
          const versions = modelVersions[model.id] || [];
          return <article className="panel" key={model.id} style={{ padding: 13, margin: 0 }}>
            <div className="toolbar">
              <strong>{model.name}</strong>
              <span className={`chip ${model.health === 'healthy' ? 'ok' : 'bad'}`}>
                {model.health === 'healthy' ? '端点可用' : '端点未就绪'}
              </span>
              <span className="grow" />
              <span className="chip">{versions.length} 版本</span>
            </div>
            {versions.length === 0 && <p className="page-note" style={{ margin: '8px 0 0' }}>
              尚无版本记录。首次切换时会先保存当前端点作为可回滚基线。
            </p>}
            <div style={{ display: 'grid', gap: 7, marginTop: 8 }}>
              {versions.map((version) => <div key={version.id} style={{
                display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto', gap: 8,
                alignItems: 'center', padding: '8px 9px', borderRadius: 8,
                background: 'var(--bg-secondary, rgba(127,127,127,.08))',
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <strong>{version.model_name}</strong>
                    <span className={`chip ${version.state === 'production' ? 'ok' : ''}`}>
                      {version.kind === 'baseline' ? '初始基线' : version.state === 'production' ? '生产中'
                        : version.state === 'retired' ? '历史版本' : '候选'}
                    </span>
                  </div>
                  <div className="page-note" style={{ margin: '3px 0 0' }}>
                    {version.source_batch_id ? `批次 #${version.source_batch_id} · 基座 ${version.base_model}` : '当前端点切换前快照'}
                    {version.fingerprint ? ` · 指纹 ${version.fingerprint.slice(0, 12)}` : ''}
                    {version.metrics?.accuracy != null ? ` · 准确率 ${version.metrics.accuracy}%` : ''}
                    {version.metrics?.ece != null ? ` · ECE ${version.metrics.ece}` : ''}
                  </div>
                </div>
                <div className="toolbar" style={{ justifyContent: 'flex-end' }}>
                  {version.state === 'candidate' && <button className="btn btn-primary btn-sm"
                    disabled={versionBusy === `promote-${version.id}`}
                    onClick={() => transitionVersion(model.id, version.id, 'promote')}>
                    {versionBusy === `promote-${version.id}` ? '探测中…' : '切为生产'}
                  </button>}
                  {version.state === 'retired' && <button className="btn btn-ghost btn-sm"
                    disabled={versionBusy === `rollback-${version.id}`}
                    onClick={() => transitionVersion(model.id, version.id, 'rollback')}>
                    {versionBusy === `rollback-${version.id}` ? '恢复中…' : '回滚到此版'}
                  </button>}
                </div>
              </div>)}
            </div>
          </article>;
        })}
      </section>
    </div>
  );
}
