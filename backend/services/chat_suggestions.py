"""Bounded, server-generated follow-up prompts for completed chat turns."""
import json
import re
from types import SimpleNamespace

from services.encryption_service import decrypt


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _clean_actions(raw: str) -> list[dict[str, str]]:
    candidate = _FENCE.sub("", raw.strip()).strip()
    try:
        payload = json.loads(candidate)
    except (TypeError, ValueError):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start < 0 or end <= start:
            return []
        try:
            payload = json.loads(candidate[start:end + 1])
        except ValueError:
            return []
    values = payload.get("actions") if isinstance(payload, dict) else payload
    if not isinstance(values, list):
        return []
    output, seen = [], set()
    for value in values:
        if not isinstance(value, dict):
            continue
        label = " ".join(str(value.get("label", "")).split())[:80]
        prompt = " ".join(str(value.get("prompt", "")).split())[:500]
        if not label or not prompt or label.casefold() in seen:
            continue
        seen.add(label.casefold())
        output.append({"label": label, "prompt": prompt,
                       "primary": bool(value.get("primary", False))})
        if len(output) == 3:
            break
    if output and not any(action["primary"] for action in output):
        output[0]["primary"] = True
    elif output:
        primary_seen = False
        for action in output:
            action["primary"] = action["primary"] and not primary_seen
            primary_seen = primary_seen or action["primary"]
    return output


def generate_chat_suggestions(agent, messages: list[dict]) -> list[dict[str, str]]:
    """Use the Agent's configured provider without creating a chat run/message."""
    from services.chat_service import _generate

    context_parts = []
    for index, message in enumerate(messages):
        content = str(message.get("content") or "")
        if index == len(messages) - 1:
            if len(content) > 3000:
                content = content[:2000] + "\n…\n" + content[-1000:]
        else:
            content = content[:800]
        context_parts.append(f"[{message.get('role', 'user')}] {content}")
    context = "\n".join(context_parts)
    prompt = (
        "Based only on the latest assistant reply and recent conversation, return exactly "
        "three distinct, useful next requests the user may choose. The suggestions must be "
        "in the same language as the latest user message, self-contained, and must not ask "
        "the agent to report its status. Output JSON only: "
        '{"actions":[{"label":"short button text","prompt":"full user request",'
        '"primary":true}]} with exactly one primary=true.\n\nConversation:\n' + context
    )
    provider_agent = SimpleNamespace(
        runtime=agent.runtime,
        model_provider=agent.model_provider,
        model_name=agent.model_name,
        model_config_json=dict(agent.model_config_json or {}),
        custom_env=dict(agent.custom_env or {}),
        custom_args=list(agent.custom_args or []),
    )
    api_key = decrypt(agent.api_key_encrypted) if agent.api_key_encrypted else ""
    raw, _usage = _generate(
        provider_agent,
        [{"role": "system", "content": "Generate concise follow-up suggestions for the user. Do not execute tools."},
         {"role": "user", "content": prompt}],
        api_key,
        execution_mode="provider",
    )
    suggestions = _clean_actions(raw)
    if not suggestions:
        raise ValueError("模型未返回有效的后续建议")
    return suggestions
