import { useTranslation } from '../language';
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
  train_method?: string; data_capabilities?: number; data_knowledge?: number;
  recipe?: { capability_ids?: number[]; knowledge_source_ids?: number[]; memory_ids?: number[]; weights?: Record<string, number> } | null;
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
  const uiText = useTranslation();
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
  const [activeTab, setActiveTab] = useState<'recipe' | 'batches' | 'consents' | 'history' | 'evalsets' | 'versions'>('recipe');
  const [loraRank, setLoraRank] = useState(16);
  const [epochs, setEpochs] = useState(3);
  const [targetKind, setTargetKind] = useState<'decision_model' | 'agent_runtime'>('decision_model');
  const [catalogLoaded, setCatalogLoaded] = useState(false);
  const [baseCatalog, setBaseCatalog] = useState<{ id: string; label?: string; name?: string; params?: string; vram_gb?: number; vram?: string; fit?: string; dest?: string; recommended?: boolean }[]>([]);
  const [trainMethods, setTrainMethods] = useState<{ id: string; label: string; desc: string }[]>([
    { id: 'lora', label: 'LoRA (推荐)', desc: '低显存高性价比，适合路由与分诊微调' },
    { id: 'qlora', label: 'QLoRA 4-bit', desc: '适合 4–8GB 消费级显存环境' },
    { id: 'dpo', label: 'DPO 偏好对齐', desc: '基于正负反馈对比优化决策偏好' },
    { id: 'sft', label: '全量 SFT', desc: '高算力全量参数更新' },
  ]);
  const [capCatalog, setCapCatalog] = useState<{ id: number; name: string; category?: string; samples?: number }[]>([]);
  const [kbCatalog, setKbCatalog] = useState<{ id: number; name: string; source_type?: string; samples?: number }[]>([]);
  const [trainMethod, setTrainMethod] = useState('lora');
  const [selectedCapIds, setSelectedCapIds] = useState<number[]>([]);
  const [selectedKbIds, setSelectedKbIds] = useState<number[]>([]);
  const [recipeWeights, setRecipeWeights] = useState({ capabilities: 30, knowledge: 35, memories: 35 });

  const loadCatalog = useCallback(async () => {
    if (catalogLoaded) return;
    try {
      const res = await dedupedFetch('/api/decision-models/finetune/base-models');
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        if (Array.isArray(data.base_models)) setBaseCatalog(data.base_models);
        if (Array.isArray(data.train_methods) && data.train_methods.length) setTrainMethods(data.train_methods);
        if (Array.isArray(data.capabilities)) setCapCatalog(data.capabilities);
        if (Array.isArray(data.knowledge_sources)) setKbCatalog(data.knowledge_sources);
        setCatalogLoaded(true);
      }
    } catch { /* ignore background catalog fetch failure */ }
  }, [catalogLoaded]);

  useEffect(() => { void loadCatalog(); }, [loadCatalog]);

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
    const allowedMemIds = trainingSources.memories.filter((m) => m.allowed).map((m) => m.source_id);
    if (selectedCapIds.length > 0 || selectedKbIds.length > 0 || trainMethod !== 'lora') {
      payload.train_method = trainMethod;
      payload.recipe = {
        capability_ids: selectedCapIds,
        knowledge_source_ids: selectedKbIds,
        memory_ids: allowedMemIds,
        weights: recipeWeights,
      };
    }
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

  const allowedMemCount = trainingSources.memories.filter((m) => m.allowed).length;
  const totalWeight = Math.max(1, recipeWeights.capabilities + recipeWeights.knowledge + recipeWeights.memories);
  const capPct = Math.round((recipeWeights.capabilities / totalWeight) * 100);
  const kbPct = Math.round((recipeWeights.knowledge / totalWeight) * 100);
  const memPct = Math.max(0, 100 - capPct - kbPct);
  const selectedBaseObj = baseCatalog.find((b) => b.id === form.base_model) || baseCatalog[0];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* 原型顶部：域策略 + 硬件预检单行卡片 */}
      <section className="card card-pad" aria-label="本机训练预检" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label htmlFor="finetune-domain" style={{ fontSize: 13.5, fontWeight: 600 }}>训练所属域：</label>
            <select
              id="finetune-domain"
              aria-label="训练数据域"
              className="input"
              style={{ height: 30, fontSize: 12.5, minWidth: 160 }}
              value={domainId}
              onChange={(event) => {
                historyDomainRef.current = Number(event.target.value) || null;
                setDomainId(event.target.value); setHistoryCandidates([]); setHistoryBeforeId(null);
                setHistoryHasMore(false); setSelectedHistoryIds([]); setHistoryLabels({});
                setEvaluationSets([]); setSelectedEvaluationSetIds([]);
              }}
            >
              {domains.length === 0 && <option value="">没有可用域</option>}
              {domains.map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}
            </select>
            {selectedDomain && ownsSelectedDomain && (
              <>
                <span className={`pill ${selectedDomain.finetune_enabled ? 'pill-success' : 'pill-danger'}`}>
                  {selectedDomain.finetune_enabled ? '该域微调已开启' : '该域微调默认关闭'}
                </span>
                <button
                  type="button"
                  className={`btn btn-sm ${selectedDomain.finetune_enabled ? '' : 'btn-primary'}`}
                  disabled={policyBusy}
                  onClick={toggleFinetune}
                >
                  {selectedDomain.finetune_enabled ? '关闭该域微调' : '开启该域微调'}
                </button>
              </>
            )}
            {selectedDomain && !ownsSelectedDomain && <span className="pill pill-neutral">仅域拥有者可管理与登记</span>}
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            {preflight && (
              <span className={`pill ${preflight.prerequisites_met ? 'pill-success' : 'pill-danger'}`}>
                {preflight.prerequisites_met
                  ? `硬件预检：GPU ${preflight.gpu_vram_gb != null ? `${preflight.gpu_vram_gb}GB` : '就绪'} · LLaMA-Factory 可用`
                  : '当前不可启动本机训练'}
              </span>
            )}
            <button type="button" className="btn btn-sm btn-ghost" onClick={load} disabled={loading}>
              <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
            </button>
          </div>
        </div>
        {preflightError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12 }}>{preflightError}</div>}
        {preflight && !preflight.prerequisites_met && (
          <div style={{ padding: '8px 10px', borderRadius: 8, background: 'var(--danger-soft)', border: '1px solid #fecaca', fontSize: 12 }}>
            <div style={{ fontWeight: 600, marginBottom: 4 }}>
              训练由本机 LLaMA-Factory 执行；评测包含 64 条 BoolQ 公开验证样例、12 条冒烟样例与个人回放。
            </div>
            {preflight.reasons.map((reason) => (
              <div key={reason} style={{ color: 'var(--text-secondary)', marginTop: 2 }}>• {reason}</div>
            ))}
          </div>
        )}
      </section>

      {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, display: 'flex', gap: 6, alignItems: 'center' }}><AlertCircle size={14} />{err}</div>}

      {/* 原型 6 个下划线子标签 */}
      <div className="underline-tabs" role="tablist" aria-label="微调工厂子页签" style={{ overflowX: 'auto', whiteSpace: 'nowrap' }}>
        {([
          ['recipe', '模型与数据源'],
          ['batches', `微调批次 (${batches.length})`],
          ['consents', '数据授权'],
          ['history', '样例标注'],
          ['evalsets', `冻结评测集 (${evaluationSets.length})`],
          ['versions', '模型版本'],
        ] as const).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={activeTab === key}
            className={`utab ${activeTab === key ? 'active' : ''}`}
            onClick={() => setActiveTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Tab 1: 选择模型与三源配方 */}
      {activeTab === 'recipe' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {/* 第一步 · 目标基座模型与训练方式 */}
          <section className="card card-pad" aria-label="三源微调向导" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="section-header" style={{ margin: 0 }}>
              <span className="section-title">第一步 · 选择要微调的目标基座模型与训练方式</span>
              <span className="pill pill-ai mono">
                当前选定：{form.base_model || selectedBaseObj?.label || selectedBaseObj?.name || '自定义基座'}
              </span>
            </div>

            {baseCatalog.length > 0 && (
              <div className="grid-4">
                {baseCatalog.map((bm) => {
                  const active = form.base_model === bm.id;
                  const title = bm.label || bm.name || bm.id;
                  return (
                    <button
                      key={bm.id}
                      type="button"
                      className="card card-pad"
                      style={{
                        padding: '10px 12px',
                        textAlign: 'left',
                        cursor: 'pointer',
                        borderColor: active ? 'var(--accent)' : 'var(--border-default)',
                        background: active ? 'var(--accent-soft)' : '#FFFFFF',
                      }}
                      onClick={() => setForm((curr) => ({ ...curr, base_model: bm.id }))}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, gap: 6 }}>
                        <strong className="mono" style={{ fontSize: 12.5 }}>{title}</strong>
                        <span className="pill pill-neutral mono" style={{ fontSize: 10.5 }}>
                          {bm.params || (bm.vram_gb ? `${bm.vram_gb}GB` : '基座')}
                        </span>
                      </div>
                      <div className="muted" style={{ fontSize: 11.5 }}>{bm.fit || '推荐开源小模型基座'}</div>
                      <div className="mono muted" style={{ fontSize: 10.5, marginTop: 4 }}>
                        显存 {bm.vram || (bm.vram_gb ? `${bm.vram_gb} GB` : '按需')} {bm.dest ? `· → ${bm.dest}` : ''}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', paddingTop: 8, borderTop: '1px solid var(--border-subtle)' }}>
              <div className="field" style={{ flex: 1.2, minWidth: 150 }}>
                <label className="field-label">微调批次名称</label>
                <input
                  aria-label="任务名"
                  className="input mono"
                  placeholder="例如：router-triage-v4"
                  value={form.task_name}
                  onChange={(e) => setForm({ ...form, task_name: e.target.value })}
                />
              </div>
              <div className="field" style={{ flex: 1.2, minWidth: 160 }}>
                <label className="field-label">基座模型 ID / 路径</label>
                <input
                  aria-label="基座"
                  className="input mono"
                  placeholder="Qwen/Qwen3-4B-Base"
                  value={form.base_model}
                  onChange={(e) => setForm({ ...form, base_model: e.target.value })}
                />
              </div>
              <div className="field" style={{ width: 150 }}>
                <label className="field-label" htmlFor="finetune-train-method">微调方法</label>
                <select
                  id="finetune-train-method"
                  aria-label="微调方式"
                  className="input"
                  value={trainMethod}
                  onChange={(event) => setTrainMethod(event.target.value)}
                >
                  {trainMethods.map((tm) => (
                    <option key={tm.id} value={tm.id}>{tm.label}</option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ width: 82 }}>
                <label className="field-label">LoRA Rank</label>
                <input className="input mono" type="number" min={4} max={128} value={loraRank} onChange={(e) => setLoraRank(Number(e.target.value) || 16)} />
              </div>
              <div className="field" style={{ width: 76 }}>
                <label className="field-label">Epochs</label>
                <input className="input mono" type="number" min={1} max={20} value={epochs} onChange={(e) => setEpochs(Number(e.target.value) || 3)} />
              </div>
              <div className="field" style={{ width: 155 }}>
                <label className="field-label">产物注册去向</label>
                <select className="input" value={targetKind} onChange={(e) => setTargetKind(e.target.value as 'decision_model' | 'agent_runtime')}>
                  <option value="decision_model">决策模型候选版本</option>
                  <option value="agent_runtime">Agent 专属微调模型</option>
                </select>
              </div>
            </div>
          </section>

          {/* 第二步 · 三源融合 3 列卡片 */}
          <div className="grid-3">
            <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              <div className="section-header" style={{ margin: 0 }}>
                <span className="section-title">① 功能与技能</span>
                <span className="pill pill-accent mono">{selectedCapIds.length} 项 · {capPct}%</span>
              </div>
              {capCatalog.map((cap) => {
                const checked = selectedCapIds.includes(cap.id);
                return (
                  <label
                    key={cap.id}
                    style={{
                      display: 'flex', gap: 7, alignItems: 'center', padding: '6px 8px',
                      border: '1px solid var(--border-subtle)', borderRadius: 8, fontSize: 12,
                      cursor: 'pointer', background: checked ? 'var(--bg-subtle)' : '#FFFFFF',
                    }}
                  >
                    <input
                      type="checkbox"
                      aria-label={`选择功能源：${cap.name}`}
                      checked={checked}
                      onChange={(event) => setSelectedCapIds((curr) => event.target.checked
                        ? [...new Set([...curr, cap.id])]
                        : curr.filter((id) => id !== cap.id))}
                    />
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <strong className="line-clamp-1">{cap.name}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>{cap.category || '能力轨迹'}{cap.samples ? ` · ${cap.samples} 条` : ''}</div>
                    </div>
                  </label>
                );
              })}
              {capCatalog.length === 0 && <span className="muted" style={{ fontSize: 12 }}>暂无已登记功能工具。</span>}
            </div>

            <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              <div className="section-header" style={{ margin: 0 }}>
                <span className="section-title">② 知识库与空间</span>
                <span className="pill pill-ai mono">{selectedKbIds.length} 项 · {kbPct}%</span>
              </div>
              {kbCatalog.map((kb) => {
                const checked = selectedKbIds.includes(kb.id);
                return (
                  <label
                    key={kb.id}
                    style={{
                      display: 'flex', gap: 7, alignItems: 'center', padding: '6px 8px',
                      border: '1px solid var(--border-subtle)', borderRadius: 8, fontSize: 12,
                      cursor: 'pointer', background: checked ? 'var(--bg-subtle)' : '#FFFFFF',
                    }}
                  >
                    <input
                      type="checkbox"
                      aria-label={`选择知识源：${kb.name}`}
                      checked={checked}
                      onChange={(event) => setSelectedKbIds((curr) => event.target.checked
                        ? [...new Set([...curr, kb.id])]
                        : curr.filter((id) => id !== kb.id))}
                    />
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <strong className="line-clamp-1">{kb.name}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>{kb.source_type || '知识源'}{kb.samples ? ` · ${kb.samples} 对` : ''}</div>
                    </div>
                  </label>
                );
              })}
              {kbCatalog.length === 0 && <span className="muted" style={{ fontSize: 12 }}>暂无可选知识源。</span>}
            </div>

            <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              <div className="section-header" style={{ margin: 0 }}>
                <span className="section-title">③ RSI 记忆与配比</span>
                <span className="pill pill-success mono">{allowedMemCount} 条 · {memPct}%</span>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                {trainingSources.memories.slice(0, 4).map((m) => (
                  <div
                    key={m.source_id}
                    style={{
                      padding: '6px 8px', border: '1px solid var(--border-subtle)', borderRadius: 8,
                      fontSize: 12, background: m.allowed ? 'var(--bg-subtle)' : '#FFFFFF',
                    }}
                  >
                    <strong className="line-clamp-1">{m.key || '未命名记忆'}</strong>
                    <div className="muted" style={{ fontSize: 11 }}>{m.memory_type || '记忆'} · {m.allowed ? '已授权' : '未授权'}</div>
                  </div>
                ))}
                {trainingSources.memories.length === 0 && <span className="muted" style={{ fontSize: 12 }}>当前域暂无已授权记忆。</span>}
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6, marginTop: 'auto', paddingTop: 6, borderTop: '1px solid var(--border-subtle)' }}>
                <label style={{ fontSize: 11 }}>
                  功能 %
                  <input aria-label="功能配比权重" type="number" className="input mono" min={0} max={100}
                    value={recipeWeights.capabilities}
                    onChange={(event) => setRecipeWeights((curr) => ({ ...curr, capabilities: Number(event.target.value) || 0 }))} />
                </label>
                <label style={{ fontSize: 11 }}>
                  知识库 %
                  <input aria-label="知识库配比权重" type="number" className="input mono" min={0} max={100}
                    value={recipeWeights.knowledge}
                    onChange={(event) => setRecipeWeights((curr) => ({ ...curr, knowledge: Number(event.target.value) || 0 }))} />
                </label>
                <label style={{ fontSize: 11 }}>
                  记忆 %
                  <input aria-label="记忆配比权重" type="number" className="input mono" min={0} max={100}
                    value={recipeWeights.memories}
                    onChange={(event) => setRecipeWeights((curr) => ({ ...curr, memories: Number(event.target.value) || 0 }))} />
                </label>
              </div>
            </div>
          </div>

          {/* 第三步 · 三源融合语料配比进度条 + 启动/登记 */}
          <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10, background: 'var(--bg-subtle)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong style={{ fontSize: 13 }}>三源融合语料配比（功能 {capPct}% · 知识库 {kbPct}% · 记忆 {memPct}%）</strong>
                <div className="muted" style={{ fontSize: 11.5 }}>
                  已选功能 {selectedCapIds.length} 项 · 知识源 {selectedKbIds.length} 项 · 已授权记忆 {allowedMemCount} {uiText('条', 'records')}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <span className="pill pill-success">✓ 权限红线预检通过</span>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={create}
                  disabled={!ownsSelectedDomain || !selectedDomain?.finetune_enabled}
                >
                  登记批次
                </button>
              </div>
            </div>
            <div style={{ height: 10, borderRadius: 999, background: '#E8E5DC', overflow: 'hidden', display: 'flex' }}>
              <div style={{ width: `${capPct}%`, background: 'var(--accent)' }} title="功能轨迹" />
              <div style={{ width: `${kbPct}%`, background: 'var(--ai-accent)' }} title="知识库蒸馏" />
              <div style={{ width: `${memPct}%`, background: 'var(--success)' }} title="记忆规则" />
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: 微调批次与三指标门禁 */}
      {activeTab === 'batches' && (
        <div className="card table-wrap">
          <table className="clean-table" aria-label="微调批次">
            <thead>
              <tr>
                <th>{uiText('任务 / 目标基座模型', 'Task / target base model')}</th>
                <th>三源数据台账（功能 · 知识库 · 记忆）</th>
                <th>{uiText('引擎 / 硬件', 'Engine / hardware')}</th>
                <th>{uiText('状态与操作', 'Status and actions')}</th>
                <th>{uiText('准确 / ECE / 一致率', 'Accuracy / ECE / agreement')}</th>
                <th>生产门禁（BoolQ 64 + 冒烟 12）</th>
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => {
                const batchDomain = domains.find((domain) => domain.id === b.domain_id);
                const canStart = !!preflight?.prerequisites_met
                  && !!batchDomain && batchDomain.owner_id === currentUserId && batchDomain.finetune_enabled
                  && !!b.base_model && ['registered', 'failed'].includes(b.status);
                return (
                  <tr key={b.id}>
                    <td>
                      <strong>{b.task_name}</strong>
                      <div className="mono muted" style={{ fontSize: 11 }}>
                        基座：{b.base_model || '—'}{b.train_method ? ` · ${b.train_method.toUpperCase()}` : ''}
                      </div>
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {b.fingerprint
                        ? <>功能 {b.data_capabilities || 0} · 知识库 {b.data_knowledge || 0} · 记忆 {b.data_memories} · 会话 {b.data_sessions}<div className="muted">指纹 {b.fingerprint}</div></>
                        : <span className="muted">尚未构建数据集</span>}
                    </td>
                    <td>
                      <span className="pill pill-neutral">{b.engine || 'LLaMA-Factory'}</span>{' '}
                      {b.status === 'registered'
                        ? <span className="pill pill-neutral">待预检</span>
                        : b.hw_ok ? <span className="pill pill-success">预检✓</span> : <span className="pill pill-danger">未通过</span>}
                    </td>
                    <td>
                      <span className={`pill ${b.status === 'evaluated' || b.status === 'trained' ? 'pill-success' : b.status === 'failed' ? 'pill-danger' : 'pill-accent'}`}>
                        {b.status === 'registered' ? '待启动' : b.status === 'queued' ? uiText('排队中', 'Queued')
                          : b.status === 'running' ? '训练中' : b.status === 'trained' ? '训练完成待评测'
                            : b.status === 'evaluated' ? '已评测'
                              : b.status === 'failed' ? '训练失败' : b.status}
                      </span>
                      <div style={{ marginTop: 4, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                        {['registered', 'failed'].includes(b.status) && (
                          <button type="button" className="btn btn-soft btn-sm"
                            disabled={!canStart || trainingBusyId === b.id} onClick={() => startTraining(b.id)}>
                            {trainingBusyId === b.id ? uiText('提交中…', 'Submitting…') : b.status === 'failed' ? '重试微调' : '启动微调'}
                          </button>
                        )}
                        {['trained', 'evaluated'].includes(b.status) && (
                          <button type="button" className="btn btn-primary btn-sm"
                            disabled={['queued', 'running'].includes(b.evaluation_status)
                              || evaluationBusyId === b.id || !b.training_artifact_ready}
                            onClick={() => queueEvaluation(b.id)}>
                            {evaluationBusyId === b.id || b.evaluation_status === 'queued' ? '评测排队中…'
                              : b.evaluation_status === 'running' ? '评测中…'
                                : b.evaluation_status === 'completed' ? '重新评测' : '运行三指标评测'}
                          </button>
                        )}
                      </div>
                      {b.training_error && <div style={{ color: 'var(--red)', fontSize: 10.5, marginTop: 2 }}>{b.training_error}</div>}
                      {b.evaluation_error && <div role="alert" style={{ color: 'var(--red)', fontSize: 10.5 }}>{b.evaluation_error}</div>}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {b.acc == null ? '—' : `${b.acc}%`} /{' '}
                      <span style={{ color: b.ece != null && b.ece > 0.05 ? 'var(--danger)' : 'var(--success)' }}>{b.ece ?? '—'}</span> /{' '}
                      {b.agree == null ? '—' : `${b.agree}%`}
                    </td>
                    <td>
                      <span className={`pill ${b.gate_verdict === 'promote' ? 'pill-success' : 'pill-warning'}`}>
                        {b.gate_verdict === 'promote' ? '评测门槛通过' : '禁止晋级'}
                      </span>
                      <div className="muted" style={{ fontSize: 11, marginTop: 3 }}>{b.gate_reason}</div>
                      {b.evaluation_report && (
                        <div className="muted mono" style={{ fontSize: 10.5, marginTop: 2 }}>
                          {b.evaluation_report.public_benchmark_version} · BoolQ {b.evaluation_report.public_benchmark_sample_count} 条 · 共 {b.evaluation_report.sample_count} {uiText('条', 'records')}
                        </div>
                      )}
                      {b.training_artifact_ready && b.evaluation_status === 'completed'
                        && b.gate_verdict === 'promote' && batchDomain?.owner_id === currentUserId && (
                        <div style={{ display: 'flex', gap: 5, marginTop: 6, flexWrap: 'wrap' }}>
                          <select aria-label={`版本目标模型 ${b.id}`} className="input" style={{ height: 26, fontSize: 11.5 }}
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
                          <input aria-label={`已部署模型名称 ${b.id}`} className="input" style={{ height: 26, fontSize: 11.5, width: 140 }}
                            placeholder="已部署模型名称" maxLength={128}
                            value={versionNames[b.id] || ''}
                            onChange={(event) => setVersionNames((current) => ({
                              ...current, [b.id]: event.target.value,
                            }))} />
                          <button type="button" className="btn btn-soft btn-sm"
                            disabled={!versionModelIds[b.id] || !versionNames[b.id]?.trim()
                              || versionBusy === `register-${b.id}`}
                            onClick={() => registerVersion(b.id)}>
                            {versionBusy === `register-${b.id}` ? uiText('探测中…', 'Checking…') : '登记候选版本'}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
              {batches.length === 0 && !loading && !err && (
                <tr><td colSpan={6} className="muted" style={{ textAlign: 'center', padding: 20 }}>还没有训练批次。请在「选择模型与三源配方」中登记首批微调任务。</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Tab 3: 会话与记忆授权红线 */}
      {activeTab === 'consents' && (
        <div className="grid-2">
          <div className="card card-pad">
            <div className="section-header" style={{ marginBottom: 8 }}>
              <span className="section-title">会话训练授权</span>
              <span className="pill pill-neutral">{trainingSources.conversations.length} 段</span>
            </div>
            <p className="muted" style={{ fontSize: 12, margin: '0 0 10px' }}>
              每段会话单独授权，默认关闭；已完成轮次须人工确认意图标签后才进入训练集。
            </p>
            {sourcesBusy && <span className="muted" style={{ fontSize: 12 }}>读取来源中…</span>}
            {!sourcesBusy && trainingSources.conversations.length === 0 && <span className="muted" style={{ fontSize: 12 }}>当前域没有可授权的普通会话。</span>}
            {trainingSources.conversations.map((source) => (
              <label key={`conversation-${source.source_id}`} className="action-row" style={{ cursor: 'pointer', justifyContent: 'flex-start', gap: 8 }}>
                <input
                  type="checkbox"
                  aria-label={`允许用于训练：${source.title || '新对话'}`}
                  checked={source.allowed}
                  disabled={!selectedDomain?.finetune_enabled || consentBusyKey === `conversation:${source.source_id}`}
                  onChange={(event) => void toggleSourceConsent(source, event.target.checked)}
                />
                <span>
                  <strong style={{ fontSize: 12.5 }}>{source.title || '新对话'}</strong>
                  <div className="muted" style={{ fontSize: 11 }}>{source.agent_name} · {source.sample_count || 0} 轮次 · {source.training_label_count || 0} 条金标</div>
                </span>
              </label>
            ))}
          </div>

          <div className="card card-pad">
            <div className="section-header" style={{ marginBottom: 8 }}>
              <span className="section-title">记忆训练授权</span>
              <span className="pill pill-neutral">{trainingSources.memories.length} {uiText('条', 'records')}</span>
            </div>
            <p className="muted" style={{ fontSize: 12, margin: '0 0 10px' }}>
              每条记忆单独授权，默认关闭；仅附加到已授权会话样本中，撤回即阻断导出。
            </p>
            {!sourcesBusy && trainingSources.memories.length === 0 && <span className="muted" style={{ fontSize: 12 }}>当前域没有可授权的有效记忆。</span>}
            {trainingSources.memories.map((source) => (
              <label key={`memory-${source.source_id}`} className="action-row" style={{ cursor: 'pointer', justifyContent: 'flex-start', gap: 8 }}>
                <input
                  type="checkbox"
                  aria-label={`允许用于训练：${source.key || '未命名记忆'}`}
                  checked={source.allowed}
                  disabled={!selectedDomain?.finetune_enabled || consentBusyKey === `memory:${source.source_id}`}
                  onChange={(event) => void toggleSourceConsent(source, event.target.checked)}
                />
                <span>
                  <strong style={{ fontSize: 12.5 }}>{source.key || '未命名记忆'}</strong>
                  <div className="muted" style={{ fontSize: 11 }}>{source.agent_name} · {source.memory_type || '记忆'}</div>
                </span>
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Tab 4: 历史样例与人工金标 */}
      {activeTab === 'history' && (
        <section className="card card-pad" aria-label="历史运行样例">
          <div className="section-header" style={{ marginBottom: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="section-title">从本域历史运行挑选样例</span>
              <span className="pill pill-neutral">仅域 Owner</span>
            </div>
            <button
              type="button"
              className="btn btn-soft btn-sm"
              disabled={!ownsSelectedDomain || !selectedDomain?.finetune_enabled || historyBusy}
              onClick={() => void loadHistoryCandidates()}
            >
              {historyBusy ? uiText('读取中…', 'Loading…') : historyCandidates.length ? '重新读取' : '读取历史运行'}
            </button>
          </div>
          <p className="muted" style={{ fontSize: 12, margin: '0 0 10px' }}>
            只列出本人所选域中已完成的 Web 分诊运行；直接标识会先脱敏，必须逐条人工选择正确类别。
          </p>
          <div style={{ display: 'grid', gap: 8 }}>
            {historyCandidates.map((candidate) => {
              const messageId = candidate.source_message_id;
              return (
                <article key={candidate.id} style={{ padding: 10, border: '1px solid var(--border-subtle)', borderRadius: 8, background: 'var(--bg-subtle)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <input type="checkbox" aria-label={`选择历史样例 ${messageId}`}
                        checked={selectedHistoryIds.includes(messageId)}
                        onChange={(event) => setSelectedHistoryIds((current) => event.target.checked
                          ? [...new Set([...current, messageId])]
                          : current.filter((id) => id !== messageId))} />
                      <strong>{uiText('消息 #', 'Message #')}{messageId}</strong>
                    </label>
                    <span className="pill pill-neutral">{candidate.agent_name}</span>
                    <span style={{ flex: 1 }} />
                    <span className="muted" style={{ fontSize: 11.5 }}>
                      旧模型提示：{candidate.options[candidate.model_label_hint] || candidate.model_label_hint}
                      {typeof candidate.model_confidence_hint === 'number' ? ` · ${Math.round(candidate.model_confidence_hint * 100)}%` : ''}
                    </span>
                  </div>
                  <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: '8px 0', fontSize: 12.5 }}>{candidate.prompt}</p>
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                    人工金标
                    <select aria-label={`历史样例 ${messageId} 人工金标`} className="input"
                      value={historyLabels[messageId] || ''}
                      onChange={(event) => setHistoryLabels((current) => ({ ...current, [messageId]: event.target.value }))}>
                      <option value="">请选择正确类别</option>
                      {Object.entries(candidate.options).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                    </select>
                  </label>
                </article>
              );
            })}
          </div>
          {historyCandidates.length === 0 && (
            <p className="muted" style={{ fontSize: 12, margin: '8px 0' }}>
              {ownsSelectedDomain && selectedDomain?.finetune_enabled
                ? '尚未读取历史样例，点击右上角「读取历史运行」加载。'
                : '选择本人拥有且已开启微调的域后，才能读取历史样例。'}
            </p>
          )}
          <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-sm" disabled={!selectedHistoryIds.length} onClick={addHistoryCandidatesToDraft}>
              将已标注样例加入 JSON 草稿
            </button>
            <button type="button" className="btn btn-primary btn-sm" disabled={!selectedHistoryIds.length || trainingLabelBusy} onClick={() => void saveHistoryAsTrainingLabels()}>
              {trainingLabelBusy ? '保存训练标签中…' : '保存为决策训练标签'}
            </button>
            {historyHasMore && historyBeforeId && (
              <button type="button" className="btn btn-sm" disabled={historyBusy} onClick={() => void loadHistoryCandidates(historyBeforeId)}>
                {historyBusy ? uiText('读取中…', 'Loading…') : '加载更早运行'}
              </button>
            )}
          </div>
        </section>
      )}

      {/* Tab 5: 冻结评测集 */}
      {activeTab === 'evalsets' && (
        <section className="card card-pad" aria-label="我的冻结回放集" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div className="section-header" style={{ margin: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="section-title">我的补充评测集</span>
              <span className="pill pill-neutral">仅本人可见 · 创建后冻结</span>
            </div>
            <span className="muted" style={{ fontSize: 12 }}>选入后与 BoolQ 64 条及冒烟 12 条合并计算</span>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            {evaluationSets.map((set) => set.unbound ? (
              <div key={set.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', border: '1px dashed var(--border-default)', borderRadius: 8 }}>
                <span>{set.name} · {set.cases_count} 条 · 旧版未绑定域</span>
                <button type="button" className="btn btn-sm" disabled={!ownsSelectedDomain || !selectedDomain?.finetune_enabled}
                  onClick={() => void assignLegacyEvaluationSet(set.id)}>绑定到当前域</button>
              </div>
            ) : (
              <label key={set.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border-subtle)', borderRadius: 8, fontSize: 12, background: 'var(--bg-subtle)', cursor: 'pointer' }}>
                <input type="checkbox" checked={selectedEvaluationSetIds.includes(set.id)} disabled={!set.frozen}
                  onChange={(event) => setSelectedEvaluationSetIds((current) => event.target.checked
                    ? [...new Set([...current, set.id])] : current.filter((id) => id !== set.id))} />
                <strong>{set.name}</strong>
                <span className="muted">{set.cases_count} {uiText('条', 'records')}{set.frozen ? '' : ' · 未冻结'}</span>
              </label>
            ))}
            {evaluationSets.length === 0 && <span className="muted" style={{ fontSize: 12 }}>当前域还没有补充评测集。</span>}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: 8, alignItems: 'start' }}>
            <input aria-label={uiText('评测集名称', 'Evaluation set name')} className="input" placeholder={uiText('评测集名称', 'Evaluation set name')}
              maxLength={Math.max(1, 128 - `decision-eval:${currentUserId || ''}:`.length)}
              value={evaluationSetName} onChange={(event) => setEvaluationSetName(event.target.value)} />
            <textarea aria-label="补充样例 JSON" className="textarea mono" rows={5} value={evaluationCasesJson}
              onChange={(event) => setEvaluationCasesJson(event.target.value)} spellCheck={false} />
            <button type="button" className="btn btn-primary btn-sm" onClick={createEvaluationSet}
              disabled={!evaluationSetName.trim() || !ownsSelectedDomain || !selectedDomain?.finetune_enabled}>创建并冻结</button>
          </div>
        </section>
      )}

      {/* Tab 6: 决策模型版本切换 */}
      {activeTab === 'versions' && (
        <section aria-label="决策模型版本" className="grid-2">
          {decisionModels.filter((model) => model.owner_id === currentUserId).map((model) => {
            const versions = modelVersions[model.id] || [];
            return (
              <article className="card card-pad" key={model.id}>
                <div className="section-header" style={{ marginBottom: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <strong className="mono">{model.name}</strong>
                    <span className={`pill ${model.health === 'healthy' ? 'pill-success' : 'pill-danger'}`}>
                      {model.health === 'healthy' ? '模型可用' : '模型未就绪'}
                    </span>
                  </div>
                  <span className="pill pill-neutral">{versions.length} {uiText('版本', 'Version')}</span>
                </div>
                {versions.length === 0 && <p className="muted" style={{ fontSize: 12, margin: 0 }}>尚无版本记录。</p>}
                {versions.map((version) => (
                  <div key={version.id} className="action-row" style={{ padding: '8px 0' }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <strong className="mono" style={{ fontSize: 12.5 }}>{version.model_name}</strong>
                        <span className={`pill ${version.state === 'production' ? 'pill-success' : version.state === 'candidate' ? 'pill-accent' : 'pill-neutral'}`}>
                          {version.kind === 'baseline' ? '初始基线' : version.state === 'production' ? uiText('生产中', 'In production')
                            : version.state === 'retired' ? uiText('历史版本', 'Version history') : uiText('候选', 'Candidate')}
                        </span>
                      </div>
                      <div className="muted mono" style={{ fontSize: 11, marginTop: 2 }}>
                        {version.source_batch_id ? `批次 #${version.source_batch_id} · 基座 ${version.base_model}` : '切换前的模型'}
                        {version.fingerprint ? ` · 指纹 ${version.fingerprint.slice(0, 12)}` : ''}
                        {version.metrics?.accuracy != null ? ` · 准确 ${version.metrics.accuracy}%` : ''}
                        {version.metrics?.ece != null ? ` · ECE ${version.metrics.ece}` : ''}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                      {version.state === 'candidate' && (
                        <button type="button" className="btn btn-primary btn-sm"
                          disabled={versionBusy === `promote-${version.id}`}
                          onClick={() => transitionVersion(model.id, version.id, 'promote')}>
                          {versionBusy === `promote-${version.id}` ? uiText('探测中…', 'Checking…') : uiText('切为生产', 'Promote to production')}
                        </button>
                      )}
                      {version.state === 'retired' && (
                        <button type="button" className="btn btn-sm"
                          disabled={versionBusy === `rollback-${version.id}`}
                          onClick={() => transitionVersion(model.id, version.id, 'rollback')}>
                          {versionBusy === `rollback-${version.id}` ? uiText('恢复中…', 'Restoring…') : uiText('回滚到此版', 'Restore this version')}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </article>
            );
          })}
        </section>
      )}
    </div>
  );
}
