"""L0 抽取器的 LLM 适配器（本地 ollama 或远端厂商；**未配置即返回 None**）。

口径：抽取结果只是**候选**——写入仍走 `rsi_service.propose_memory` 的三字段门 + confounded 默认。
"""
from __future__ import annotations

import json

import config
from services.llm_providers import get_provider

MAX_INPUT_CHARS = 8000

PROVIDERS_WITHOUT_KEY = ("ollama", "cli")

# 实测（hermes CLI，v21 T-04）：prompt 里写「抽不出就输出 []」会被保守模型当成逃生口，
# 同一段故障复盘对话稳定回 []；改成正面界定「现象/排查顺序/结论都算可复用」后稳定抽出 1 条。
# 不要求编造：evidence 仍必须引用对话原话。
PROMPT = (
    "你是记忆抽取器。从下面这段对话里抽取 1-3 条**可复用**的原子经验："
    "故障现象、排查顺序、结论都属于可复用经验，不要因为对话短就跳过。\n"
    "只输出 JSON 数组，每项必须是**对象**，字段：cue（什么场景）、lesson（学到什么）、"
    "evidence（字符串数组，引用对话里的原话）。不要任何解释。\n"
    '示例：[{"cue":"构建失败时","lesson":"先看第一个类型错误，后面的多为级联",'
    '"evidence":["助手原话：先看第一个类型错误"]}]'
)


def _items_from(data) -> list:
    """把模型回复解析成条目列表：list 直接用；dict 取常见容器键。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("candidates", "experiences", "items", "memories", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def _as_evidence(value) -> list:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _field(item: dict, *names: str) -> str:
    for n in names:
        v = item.get(n)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def parse_reply(raw: str) -> list[dict]:
    """从（不可信）模型输出里抠出候选。

    真实 CLI（hermes/dsh）未必照 prompt 的 schema 回：可能包着 ```json 围栏、
    额外寒暄、或把字段叫 title/content/notes。这里只做**形状容错**，
    字段仍按三字段门（cue/lesson/evidence）归一，缺字段的条目不猜、直接丢。
    """
    text = (raw or "").strip()
    start, end = text.find("["), text.rfind("]")
    data = None
    if start != -1 and end > start:
        try:
            data = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            data = None
    if data is None:
        # 也可能整段是 {"experiences": [...]} 对象（围栏内 JSON 对象）
        o_start, o_end = text.find("{"), text.rfind("}")
        if o_start != -1 and o_end > o_start:
            try:
                data = json.loads(text[o_start:o_end + 1])
            except json.JSONDecodeError:
                return []
    out = []
    for item in _items_from(data):
        # 除对象外，也接受 [cue, lesson, evidence] 三元组（小模型常这么回）
        if isinstance(item, dict):
            cue = _field(item, "cue", "title", "trigger", "scene")
            lesson = _field(item, "lesson", "content", "summary")
            evidence = _as_evidence(
                item.get("evidence") or item.get("notes") or item.get("reasoning"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            cue = str(item[0]).strip()
            lesson = str(item[1]).strip()
            evidence = _as_evidence(item[2] if len(item) > 2 else None)
        else:
            continue
        if not cue or not lesson:
            continue  # 三字段门的前置：缺字段不猜
        out.append({"cue": cue, "lesson": lesson, "evidence": evidence})
    return out


def configured() -> bool:
    if config.RSI_EXTRACTOR_PROVIDER == 'cli':
        return config.RSI_EXTRACTOR_RUNTIME in ('codex','claude_code')
    if not (config.RSI_EXTRACTOR_PROVIDER and config.RSI_EXTRACTOR_MODEL):
        return False
    if config.RSI_EXTRACTOR_PROVIDER in PROVIDERS_WITHOUT_KEY:
        return True
    return bool(config.RSI_EXTRACTOR_API_KEY)


def build_extractor(provider=None):
    """返回 `(messages: list[str]) -> list[dict]`；未配置返回 None（调用方走 dry-run）。"""
    if provider is None and not configured():
        return None
    if provider is None:
        provider = (get_provider(config.RSI_EXTRACTOR_PROVIDER, config.RSI_EXTRACTOR_RUNTIME)
                    if config.RSI_EXTRACTOR_PROVIDER == "cli"
                    else get_provider(config.RSI_EXTRACTOR_PROVIDER))
        if config.RSI_EXTRACTOR_PROVIDER == "cli":
            from services.cli_provider import CliProvider
            if isinstance(provider, CliProvider):
                provider = CliProvider(kind=provider.kind, inference_only=True)
    model = config.RSI_EXTRACTOR_MODEL
    key = config.RSI_EXTRACTOR_API_KEY

    def extract(messages: list[str]) -> list[dict]:
        text = "\n".join(messages)
        if len(text) > MAX_INPUT_CHARS:
            raise ValueError(f"Memory extraction input exceeds {MAX_INPUT_CHARS} characters")
        def call():
            from services.cli_provider import CliProvider
            options = {'timeout_seconds':config.RSI_EXTRACTOR_TIMEOUT_SECONDS} if isinstance(provider, CliProvider) else {}
            return provider.chat([{"role": "system", "content": PROMPT},
                                  {"role": "user", "content": text}], key, model, **options)
        from services.observability import current_context, observe_call
        context = current_context()
        if context is None:
            reply, _usage = call()
        else:
            from database import SessionLocal
            assert_daily_budget()
            reply, _usage = observe_call(SessionLocal, context=context,
                source_key=f'memory-extraction:{context.trace_id}', kind='model',
                name='memory_extraction', call=call)
        return parse_reply(str(reply))

    return extract


class BudgetExhausted(RuntimeError):
    def __init__(self):
        super().__init__('extraction_daily_budget_exhausted')


def is_budget_exhausted(error):
    return budget_pause_code(error) is not None


def budget_pause_code(error):
    from services.token_budgets import BudgetDenied
    seen = set()
    while error is not None and id(error) not in seen:
        if isinstance(error, BudgetExhausted):
            return 'daily_budget_exhausted'
        if isinstance(error,BudgetDenied):
            return 'token_budget_wait'
        seen.add(id(error))
        error = error.__cause__
    return None


def next_budget_window(now=None,*,error=None):
    import datetime
    from time_utils import utcnow
    if budget_pause_code(error)=='token_budget_wait':
        return (now or utcnow())+datetime.timedelta(seconds=30)
    return ((now or utcnow()) + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def daily_budget_status():
    """Count actual receipts, including failed requests; never unlimited by accident."""
    from database import SessionLocal
    from models.metrics import SessionMetric
    from models.orchestration import TraceSpan
    from time_utils import utcnow
    with SessionLocal() as db:
        count = db.query(SessionMetric.id).join(TraceSpan, TraceSpan.id == SessionMetric.span_id).filter(
            TraceSpan.name.in_(('memory_extraction', 'public_skill_extraction')),
            SessionMetric.timestamp >= utcnow().replace(hour=0, minute=0, second=0, microsecond=0)).count()
    limit = max(0, int(config.RSI_EXTRACTOR_MAX_CALLS_PER_DAY))
    return {'used':count, 'limit':limit,
            'paused_reason':'daily_budget_exhausted' if count >= limit else None,
            'resumes_at':next_budget_window() if count >= limit else None}


def assert_daily_budget():
    if daily_budget_status()['paused_reason']:
        raise BudgetExhausted()
