"""YAML Schema 校验器 — 解析 + 校验 Agent 编排 YAML."""
from __future__ import annotations

import re
from collections import deque
from typing import Any

import yaml

# ── jsonschema 校验 ──
ORCHESTRATION_SCHEMA = {
    "type": "object",
    "required": ["apiVersion", "kind", "metadata", "spec"],
    "properties": {
        "apiVersion": {"type": "string", "enum": ["ai-platform/v1"]},
        "kind": {"type": "string", "enum": ["AgentOrchestration"]},
        "metadata": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string", "minLength": 1},
                "description": {"type": "string"},
            },
        },
        "spec": {
            "type": "object",
            "required": ["agents", "routes"],
            "properties": {
                "strategy": {
                    "type": "object",
                    "properties": {
                        "priority": {"type": "integer", "minimum": 0, "maximum": 100},
                        "token_soft_limit": {"type": "integer", "minimum": 0},
                        "token_hard_limit": {"type": "integer", "minimum": 0},
                        "max_retries": {"type": "integer", "minimum": 0, "maximum": 10},
                        "retry_backoff": {"type": "string", "enum": ["exponential", "linear", "fixed"]},
                        "on_failure": {"type": "string", "enum": ["degrade", "halt", "ignore"]},
                    },
                },
                "agents": {
                    "type": "array",
                    "minItems": 0,
                    "items": {
                        "type": "object",
                        "required": ["name", "kind", "spec"],
                        "properties": {
                            "name": {"type": "string", "minLength": 1},
                            "kind": {"type": "string", "enum": ["Agent"]},
                            "spec": {
                                "type": "object",
                                "required": ["runtime", "model"],
                                "anyOf": [{"required": ["agent_id"]}, {"required": ["workflow_id"]}],
                                "properties": {
                                    "runtime": {"type": "string"},
                                    "model": {
                                        "type": "object",
                                        "required": ["provider", "name"],
                                        "properties": {
                                            "provider": {"type": "string"},
                                            "name": {"type": "string"},
                                            "api_key_ref": {"type": "string"},
                                        },
                                    },
                                    "agent_id": {"type": "integer", "minimum": 1},
                                    "workflow_id": {"type": "integer"},
                                    "token_soft_limit": {"type": "integer"},
                                    "token_hard_limit": {"type": "integer"},
                                    "gate_pre": {"type": "string"},
                                    "gate_post": {"type": "string"},
                                    "io_filter": {"type": "string"},
                                },
                            },
                        },
                    },
                },
                # Reserved canvas nodes are metadata, not Agent route endpoints.
                "entrypoints": {"type": "array", "items": {"type": "string", "minLength": 1}},
                "outputs": {"type": "array", "items": {"type": "string", "minLength": 1}},
                "routes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["from", "to", "type"],
                        "properties": {
                            "from": {"type": "string", "minLength": 1},
                            "to": {"type": "string", "minLength": 1},
                            "type": {"type": "string", "enum": ["sequential", "pipeline", "parallel", "fan-out", "fan-in", "map-reduce", "fork", "condition", "master-slave", "event-trigger", "human-approval", "retry-fallback", "dead-letter"]},
                            "condition": {"type": "string"},
                        },
                    },
                },
            },
        },
    },
}

MAX_YAML_SIZE = 1 * 1024 * 1024  # 1MB
MAX_NESTING_DEPTH = 50


def _check_nesting(obj: Any, depth: int = 0) -> int:
    """递归计算最大嵌套深度."""
    if depth > MAX_NESTING_DEPTH:
        return depth
    if isinstance(obj, dict):
        return max((_check_nesting(v, depth + 1) for v in obj.values()), default=depth)
    if isinstance(obj, list):
        return max((_check_nesting(v, depth + 1) for v in obj), default=depth)
    return depth


def _check_dag(agents: list[dict], routes: list[dict],
               entrypoints: list[str] | None = None,
               outputs: list[str] | None = None) -> list[dict]:
    """检测 DAG 合法性：无孤立节点、无自环、无循环引用."""
    agent_names = {a["name"] for a in agents}
    errors: list[dict] = []

    if "START" in agent_names or "END" in agent_names:
        errors.append({"line": 0, "field": "spec.agents", "message": "START 和 END 是保留节点名，请重命名对应 Agent"})

    explicit_entries = set(entrypoints or [])
    explicit_outputs = set(outputs or [])
    legacy_entries = {r.get("to") for r in routes if r.get("from") == "START"}
    legacy_outputs = {r.get("from") for r in routes if r.get("to") == "END"}
    start_nodes = explicit_entries or legacy_entries
    end_nodes = explicit_outputs or legacy_outputs

    # Route records connect Agents only. Convert old START/END route syntax to
    # equivalent metadata for validation while accepting both formats.
    normalized_routes = [r for r in routes if r.get("from") not in ("START", "END")
                         and r.get("to") not in ("START", "END")]
    for i, route in enumerate(routes):
        frm = route.get("from", "")
        to = route.get("to", "")
        if frm not in agent_names and frm not in ("START", "END"):
            errors.append({"line": 0, "field": f"routes[{i}].from", "message": f"引用不存在的 agent: '{frm}'"})
        if to not in agent_names and to not in ("START", "END"):
            errors.append({"line": 0, "field": f"routes[{i}].to", "message": f"引用不存在的 agent: '{to}'"})
        if frm == "END" or to == "START":
            errors.append({"line": 0, "field": f"routes[{i}]", "message": "连线方向无效：START 只能出边，END 只能入边"})
        if frm == to and route.get("type") != "fork":
            errors.append({"line": 0, "field": f"routes[{i}]", "message": f"自环连线仅在 fork 类型中允许: {frm} → {to}"})

    # 检测循环引用 (BFS)
    for i, name in enumerate(sorted(start_nodes)):
        if name not in agent_names:
            errors.append({"line": 0, "field": f"spec.entrypoints[{i}]", "message": f"开始入口引用不存在的 agent: '{name}'"})
    for i, name in enumerate(sorted(end_nodes)):
        if name not in agent_names:
            errors.append({"line": 0, "field": f"spec.outputs[{i}]", "message": f"结束输出引用不存在的 agent: '{name}'"})

    adj: dict[str, list[str]] = {n: [] for n in agent_names}
    for route in normalized_routes:
        frm = route.get("from", "")
        to = route.get("to", "")
        if frm in adj and to in adj:
            adj[frm].append(to)

    # DFS 拓扑排序检测环
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in agent_names}

    def has_cycle(node: str) -> bool:
        color[node] = GRAY
        for nb in adj.get(node, []):
            if color[nb] == GRAY:
                return True
            if color[nb] == WHITE and has_cycle(nb):
                return True
        color[node] = BLACK
        return False

    if len(agent_names) > 1:
        for n in agent_names:
            if color[n] == WHITE and has_cycle(n):
                errors.append({"line": 0, "field": "spec.routes", "message": "拓扑存在循环引用，必须为 DAG"})
                break

    # 调用时从 entrypoints 输入开始执行，并从 outputs 收集输出。
    if agent_names:
        graph: dict[str, list[str]] = {name: [] for name in agent_names}
        reverse: dict[str, list[str]] = {name: [] for name in agent_names}
        for route in normalized_routes:
            frm, to = route.get("from", ""), route.get("to", "")
            if frm in graph and to in graph:
                graph[frm].append(to)
                reverse[to].append(frm)
        if not start_nodes:
            errors.append({"line": 0, "field": "spec.entrypoints", "message": "至少需要一个开始入口"})
        if not end_nodes:
            errors.append({"line": 0, "field": "spec.outputs", "message": "至少需要一个结束输出"})
        reachable = set(start_nodes) & agent_names
        pending = list(reachable)
        while pending:
            current = pending.pop()
            for target in graph.get(current, []):
                if target not in reachable:
                    reachable.add(target)
                    pending.append(target)
        unreachable = sorted(agent_names - reachable)
        if unreachable:
            errors.append({"line": 0, "field": "spec.routes", "message": f"这些 Agent 无法从开始入口到达: {', '.join(unreachable)}"})
        reaches_output = set(end_nodes) & agent_names
        pending = list(reaches_output)
        while pending:
            current = pending.pop()
            for source in reverse.get(current, []):
                if source not in reaches_output:
                    reaches_output.add(source)
                    pending.append(source)
        without_output = sorted(agent_names - reaches_output)
        if without_output:
            errors.append({"line": 0, "field": "spec.outputs", "message": f"这些 Agent 无法到达结束输出: {', '.join(without_output)}"})

    # 检测孤立节点（单节点允许无路由）
    referenced = set()
    referenced.update(start_nodes)
    referenced.update(end_nodes)
    for route in routes:
        if route.get("from") in agent_names:
            referenced.add(route.get("from"))
        if route.get("to") in agent_names:
            referenced.add(route.get("to"))
    if len(agent_names) > 1:
        for n in agent_names:
            if n not in referenced:
                errors.append({"line": 0, "field": f"spec.agents[name={n}]", "message": f"Agent '{n}' 无任何连线引用（孤立节点）"})

    return errors


def validate_yaml(yaml_str: str, strict: bool = True) -> dict:
    """校验 YAML 编排配置.

    Returns:
        {"valid": True} 或 {"valid": False, "errors": [{"line": int, "field": str, "message": str}]}
    """
    errors: list[dict] = []

    # 1. 大小限制
    if len(yaml_str.encode("utf-8")) > MAX_YAML_SIZE:
        return {"valid": False, "errors": [{"line": 0, "field": "", "message": f"文件超过 {MAX_YAML_SIZE // 1024 // 1024}MB 限制"}]}

    # 2. YAML 解析
    try:
        doc = yaml.safe_load(yaml_str)
    except yaml.YAMLError as e:
        line = getattr(e, "problem_mark", None)
        return {"valid": False, "errors": [{"line": line.line + 1 if line else 0, "field": "", "message": f"YAML 解析错误: {e}"}]}

    if doc is None:
        return {"valid": False, "errors": [{"line": 0, "field": "", "message": "YAML 内容为空"}]}
    if not isinstance(doc, dict):
        return {"valid": False, "errors": [{"line": 0, "field": "", "message": f"YAML 顶层必须是对象，实际为: {type(doc).__name__}"}]}

    # Scenes used to store Agent ids in workflow_id. Mirror the canonical
    # agent_id for validation and legacy consumers, so rolling deployments and
    # saved YAML from either generation use the same Agent identity.
    spec = doc.get("spec")
    if isinstance(spec, dict) and isinstance(spec.get("agents"), list):
        for item in spec["agents"]:
            if not isinstance(item, dict) or not isinstance(item.get("spec"), dict):
                continue
            agent_spec = item["spec"]
            if agent_spec.get("agent_id") is not None and agent_spec.get("workflow_id") is None:
                agent_spec["workflow_id"] = agent_spec["agent_id"]
            elif agent_spec.get("workflow_id") is not None and agent_spec.get("agent_id") is None:
                agent_spec["agent_id"] = agent_spec["workflow_id"]

    # 3. 嵌套深度
    depth = _check_nesting(doc)
    if depth > MAX_NESTING_DEPTH:
        return {"valid": False, "errors": [{"line": 0, "field": "", "message": f"嵌套深度 {depth} 超过限制 {MAX_NESTING_DEPTH}"}]}

    # 4. jsonschema 结构校验
    try:
        import jsonschema
        jsonschema.validate(instance=doc, schema=ORCHESTRATION_SCHEMA)
    except ImportError:
        pass  # jsonschema 未安装时跳过结构校验
    except jsonschema.ValidationError as e:
        errors.append({"line": 0, "field": ".".join(str(p) for p in e.absolute_path), "message": e.message})

    # 5. agent name 唯一性
    agents = doc.get("spec", {}).get("agents", [])
    seen_names: set[str] = set()
    for a in agents:
        name = a.get("name", "")
        if name in seen_names:
            errors.append({"line": 0, "field": f"spec.agents[name={name}]", "message": f"Agent 名称重复: '{name}'"})
        seen_names.add(name)

    # 6. 拓扑 DAG 校验
    routes = doc.get("spec", {}).get("routes", [])
    spec = doc.get("spec", {})
    dag_errors = _check_dag(agents, routes, spec.get("entrypoints"), spec.get("outputs"))
    errors.extend(dag_errors)

    if errors:
        return {"valid": False, "errors": errors}

    return {"valid": True}
