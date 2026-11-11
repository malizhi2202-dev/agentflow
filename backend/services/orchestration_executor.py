"""在调用请求内执行可运行的顺序场景并把 END 汇总结果返回调用方。"""
from __future__ import annotations

import json
from typing import Any

import yaml
from sqlalchemy.orm import Session

from models.agent import Agent
from models.orchestration import OrchestrationInstance
from services.encryption_service import decrypt
from services.llm_providers import get_provider


class SceneExecutionError(ValueError):
    pass


def execute_scene(db: Session, scene: OrchestrationInstance, caller_id: str,
                  scene_input: Any) -> dict:
    """执行 sequential/pipeline 节点；结束节点汇总输出，直接作为调用结果返回。"""
    if scene.owner_id != caller_id:
        raise SceneExecutionError("场景不存在或无权调用")
    if len(json.dumps(scene_input, ensure_ascii=False, default=str).encode("utf-8")) > 64 * 1024:
        raise SceneExecutionError("场景输入不能超过 64 KiB")
    try:
        doc = yaml.safe_load(scene.yaml_raw or "") or {}
        spec = doc["spec"]
        definitions = spec.get("agents", [])
        routes = spec.get("routes", [])
        entrypoints = spec.get("entrypoints", [])
        outputs = spec.get("outputs", [])
    except (yaml.YAMLError, KeyError, TypeError) as exc:
        raise SceneExecutionError("场景定义无法解析") from exc
    if not definitions:
        raise SceneExecutionError("空场景不能执行，请先添加 Agent")

    unsupported = sorted({route.get("type", "sequential") for route in routes
                          if route.get("type", "sequential") not in ("sequential", "pipeline")})
    if unsupported:
        raise SceneExecutionError(f"当前可执行的连线类型为 sequential / pipeline；尚未接入：{', '.join(unsupported)}")

    names = [item.get("name", "") for item in definitions]
    if any(not name for name in names) or len(set(names)) != len(names):
        raise SceneExecutionError("场景 Agent 名称缺失或重复")
    by_name: dict[str, Agent] = {}
    for item in definitions:
        agent_id = (item.get("spec") or {}).get("agent_id") or (item.get("spec") or {}).get("workflow_id")
        agent = db.query(Agent).filter(Agent.id == agent_id).first()
        if agent is None or (agent.owner_id != caller_id and agent.visibility != "public"):
            raise SceneExecutionError(f"Agent「{item['name']}」不存在或当前用户无权调用")
        if agent.status in ("archived", "disabled"):
            raise SceneExecutionError(f"Agent「{agent.name}」已停用")
        by_name[item["name"]] = agent

    incoming: dict[str, list[str]] = {name: [] for name in names}
    outgoing: dict[str, list[str]] = {name: [] for name in names}
    indegree = {name: 0 for name in names}
    # Legacy scene files stored pseudo-node edges in routes. New definitions
    # keep these out of routes for compatibility with older schema validators.
    if not entrypoints:
        entrypoints = [route.get("to") for route in routes if route.get("from") == "START"]
    if not outputs:
        outputs = [route.get("from") for route in routes if route.get("to") == "END"]
    end_sources = list(dict.fromkeys(name for name in outputs if name in by_name))
    for route in routes:
        source, target = route.get("from"), route.get("to")
        if source in by_name and target in by_name:
            outgoing[source].append(target)
            incoming[target].append(source)
            indegree[target] += 1
    entrypoints = list(dict.fromkeys(name for name in entrypoints if name in by_name))
    if not entrypoints or not end_sources:
        raise SceneExecutionError("场景需要至少一个开始入口和一个结束输出")

    # Standard Kahn traversal: entry nodes with no Agent predecessors are
    # eligible first; downstream nodes wait for all incoming Agent nodes.
    ready = [name for name in entrypoints if indegree[name] == 0]
    order: list[str] = []
    while ready:
        name = ready.pop(0)
        if name in order:
            continue
        order.append(name)
        for target in outgoing[name]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if len(order) != len(names):
        raise SceneExecutionError("场景存在不可达节点或循环连线")

    can_reach_output = set(end_sources)
    pending = list(end_sources)
    while pending:
        current = pending.pop()
        for source in incoming[current]:
            if source not in can_reach_output:
                can_reach_output.add(source)
                pending.append(source)
    if can_reach_output != set(names):
        raise SceneExecutionError("场景中存在无法到达结束输出的 Agent")

    from services import execution_contract
    execution_contract.assert_can_execute()
    outputs: dict[str, str] = {}
    for name in order:
        agent = by_name[name]
        upstream = {source: outputs[source] for source in incoming[name] if source in outputs}
        payload = {"input": scene_input, "upstream": upstream}
        system_prompt = agent.system_prompt or agent.description or "You are a helpful assistant."
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
        ]
        api_key = decrypt(agent.api_key_encrypted) if agent.api_key_encrypted else ""
        reply, _usage = get_provider(agent.model_provider, agent.runtime).chat(
            messages, api_key, agent.model_name or "gpt-3.5-turbo",
        )
        outputs[name] = reply

    end_outputs = {name: outputs[name] for name in end_sources if name in outputs}
    result: Any = next(iter(end_outputs.values())) if len(end_outputs) == 1 else end_outputs
    return {"scene_id": scene.id, "scene_name": scene.name, "output": result, "node_outputs": outputs}
