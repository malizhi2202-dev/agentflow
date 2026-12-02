"""Explicit decision-model commands for an owner's web conversation.

Commands are handled before intent classification or an Agent model call. They use
only the conversation caller's own Agent/domain/resources; public Agent visibility
does not grant access to its owner's model catalog or training data.
"""
from __future__ import annotations

import shlex

from sqlalchemy.orm import Session


COMMAND = "/决策模型"


def _help(domain_enabled: bool | None = None) -> str:
    lines = [
        "决策模型命令（只按你自己的权限执行）：",
        "/决策模型 推荐 — 查看当前域可用决策模型及本机方案建议",
        "/决策模型 登记 <名称> <本机端点> [类型] — 登记未启用的本机模型",
        "/决策模型 状态 — 查看当前域模型绑定和微调批次",
    ]
    if domain_enabled:
        lines.extend([
            "/决策模型 微调 <任务名> <基座模型> — 创建批次并尝试排队训练",
            "/决策模型 微调 <批次编号> — 为已有批次排队训练",
            "/决策模型 评测 <批次编号> [回放集编号 ...] — 排队真实评测",
        ])
    else:
        lines.append("微调和评测命令仅在当前域 Owner 显式开启微调后可用。")
    lines.extend([
        "本机模型登记默认不绑定 route/chat_triage/simple_task；需在决策模型目录分别启用用途。",
        "云端凭据不通过聊天消息登记，请在决策模型目录的凭据表单中配置。",
        "输入 /help 查看本帮助。",
    ])
    return "\n".join(lines)


def _scope(db: Session, *, owner_id: str, agent, actor: dict | None):
    from models.domain import Domain

    if not actor or actor.get("id") != owner_id or agent.owner_id != owner_id:
        return None, "决策命令仅限 Agent 拥有者在自己的会话中执行；公开 Agent 不会借出拥有者权限。"
    if agent.domain_id is None:
        return None, "该 Agent 未绑定你的决策域；请先在 Agent 配置中选择自己的域。"
    domain = db.query(Domain).filter_by(id=agent.domain_id, owner_id=owner_id).first()
    if domain is None:
        return None, "该 Agent 绑定的域不属于当前用户，命令不会读取或修改该域。"
    return domain, None


def _recommend(db: Session, owner_id: str, domain) -> str:
    from services.decision_inference import _eligible_model

    rows = []
    for binding, label in (("route", "路由决策"), ("chat_triage", "对话分诊"),
                           ("simple_task", "简单任务")):
        row = _eligible_model(db, owner_id, domain.id, binding)
        if row:
            rows.append((label, row))
    if rows:
        detail = "\n".join(
            f"- {label}：{row.name}（{row.track}，探测耗时 "
            f"{row.probe_latency_ms if row.probe_latency_ms is not None else '未知'} ms，"
            f"P95 {row.latency_p95_ms if row.latency_p95_ms is not None else '未测'} ms）"
            for label, row in rows
        )
        return ("当前域已启用且探测健康的模型：\n" + detail
                + "\n建议继续沿用当前用途绑定；如需切换，请在决策模型目录调整并重新探测。")

    from services.env_advisor import plans, probe
    profile = probe()
    first = plans(profile)[0]
    return ("当前域没有已启用且健康的决策模型，正常 Agent/调度链路保持原样。\n"
            f"本机方案建议：{first['layer']} · {first['engine']} · {first['model']}。\n"
            "登记后仍须在决策模型目录显式绑定用途，登记本身不会启用模型。")


def _status(db: Session, owner_id: str, domain) -> str:
    from models.decision import DecisionModel, FinetuneBatch

    models = db.query(DecisionModel).filter_by(
        owner_id=owner_id, domain_id=domain.id,
    ).order_by(DecisionModel.id.asc()).all()
    batches = db.query(FinetuneBatch).filter_by(
        owner_id=owner_id, domain_id=domain.id,
    ).order_by(FinetuneBatch.id.desc()).limit(10).all()
    lines = [f"域：{domain.name}（微调授权{'已开启' if domain.finetune_enabled else '未开启'}）"]
    if models:
        lines.append("决策模型：")
        lines.extend(
            f"- #{row.id} {row.name} · {'启用' if row.enabled else '停用'} · {row.health} · "
            f"用途：{', '.join(row.bindings or []) or '未绑定'}"
            for row in models
        )
    else:
        lines.append("决策模型：尚未登记。")
    if batches:
        lines.append("最近微调批次：")
        lines.extend(
            f"- #{row.id} {row.task_name} · 训练 {row.status} · 评测 {row.evaluation_status} · "
            f"门禁 {row.gate_verdict}"
            for row in batches
        )
    else:
        lines.append("微调批次：暂无。")
    return "\n".join(lines)


def _register(db: Session, owner_id: str, domain, args: list[str]) -> str:
    from services import decision_models

    if not 2 <= len(args) <= 3:
        return "用法：/决策模型 登记 <名称> <本机端点> [类型]（云端凭据请在目录表单配置）"
    name, endpoint = args[:2]
    kind = args[2] if len(args) == 3 else ""
    if "@" in endpoint or "?" in endpoint or "#" in endpoint:
        return "聊天登记不接受含凭据或查询参数的端点地址；请在决策模型目录安全配置。"
    try:
        row = decision_models.register(db, owner_id, {
            "name": name, "track": "local", "domain_id": domain.id,
            "base_url": endpoint, "kind": kind,
        })
    except (decision_models.DecisionError, decision_models.NotFound) as exc:
        return f"模型未登记：{exc}"
    from services.audit_service import log_audit
    log_audit(owner_id, owner_id, "decision_model.register", row.name,
              "decision_model", "chat command; bindings remain off", "127.0.0.1")
    return (f"已登记本机决策模型 #{row.id}「{row.name}」；状态为未探测，所有用途均未启用。"
            "模型不会因此参与调度或聊天，请在决策模型目录探测并显式启用对应用途。")


def _finetune(db: Session, owner_id: str, domain, args: list[str]) -> str:
    from services import finetune

    if not domain.finetune_enabled:
        return "当前域尚未开启微调；没有创建批次或读取训练数据。请由域 Owner 在域策略中显式开启。"
    if len(args) == 1 and args[0].isdigit():
        batch_id = int(args[0])
    elif len(args) == 2:
        name, base_model = args
        try:
            batch = finetune.create_batch(db, owner_id, {
                "task_name": name, "base_model": base_model, "domain_id": domain.id,
            })
        except (LookupError, ValueError) as exc:
            return f"微调批次未创建：{exc}"
        batch_id = batch.id
    else:
        return "用法：/决策模型 微调 <任务名> <基座模型>，或 /决策模型 微调 <批次编号>"

    try:
        batch = db.query(finetune.FinetuneBatch).filter_by(
            id=batch_id, owner_id=owner_id, domain_id=domain.id,
        ).first()
        if batch is None:
            return "微调批次不存在或不属于当前域。"
        finetune.create_dataset(db, owner_id, batch_id)
        queued = finetune.queue_training(db, owner_id, batch_id)
        return f"微调批次 #{queued.id}「{queued.task_name}」已排队。"
    except (LookupError, finetune.FinetuneDisabled, finetune.DatasetEmpty,
            finetune.TrainingUnavailable, ValueError) as exc:
        batch = db.query(finetune.FinetuneBatch).filter_by(
            id=batch_id, owner_id=owner_id, domain_id=domain.id,
        ).first()
        prefix = f"批次 #{batch_id} 已登记，但没有开始训练。" if batch else "训练未开始。"
        return f"{prefix}{exc}"


def _evaluate(db: Session, owner_id: str, domain, args: list[str]) -> str:
    from models.decision import FinetuneBatch
    from services.finetune_evaluation import EvaluationInvalid, queue_evaluation

    if not domain.finetune_enabled:
        return "当前域尚未开启微调；没有启动评测。请由域 Owner 在域策略中显式开启。"
    if not args or not args[0].isdigit():
        return "用法：/决策模型 评测 <批次编号> [回放集编号 ...]"
    batch_id = int(args[0])
    batch = db.query(FinetuneBatch).filter_by(
        id=batch_id, owner_id=owner_id, domain_id=domain.id,
    ).first()
    if batch is None:
        return "微调批次不存在或不属于当前域。"
    set_ids = []
    try:
        for raw in args[1:]:
            for value in raw.split(","):
                if not value.isdigit():
                    raise EvaluationInvalid("回放集编号必须为正整数")
                set_ids.append(int(value))
        row = queue_evaluation(db, owner_id, batch_id, set_ids)
    except (LookupError, EvaluationInvalid) as exc:
        return f"评测未排队：{exc}"
    return f"批次 #{row.id} 的基座与候选模型评测已排队；完成后会保存准确率、ECE 和基线一致率。"


def handle_decision_chat_command(content: str, *, db: Session, owner_id: str,
                                 agent, actor: dict | None) -> dict | None:
    """Return a command result or None when the message is ordinary chat."""
    try:
        tokens = shlex.split((content or "").strip())
    except ValueError:
        tokens = []
    if tokens == ["/help"]:
        domain, _denial = _scope(db, owner_id=owner_id, agent=agent, actor=actor)
        return {"command": "help", "status": "completed",
                "content": _help(bool(domain and domain.finetune_enabled))}
    if not tokens or tokens[0] != COMMAND:
        return None
    subcommand = tokens[1] if len(tokens) > 1 else "帮助"
    args = tokens[2:]
    if subcommand in ("帮助", "help"):
        domain, _denial = _scope(db, owner_id=owner_id, agent=agent, actor=actor)
        return {"command": "help", "status": "completed",
                "content": _help(bool(domain and domain.finetune_enabled))}

    domain, denial = _scope(db, owner_id=owner_id, agent=agent, actor=actor)
    if denial:
        return {"command": subcommand, "status": "blocked", "content": denial}
    if domain is None:
        return {"command": subcommand, "status": "blocked", "content": "当前 Agent 没有可用的自有决策域。"}

    handlers = {
        "推荐": lambda: _recommend(db, owner_id, domain),
        "登记": lambda: _register(db, owner_id, domain, args),
        "微调": lambda: _finetune(db, owner_id, domain, args),
        "评测": lambda: _evaluate(db, owner_id, domain, args),
        "状态": lambda: _status(db, owner_id, domain),
    }
    handler = handlers.get(subcommand)
    if handler is None:
        return {"command": subcommand, "status": "blocked",
                "content": f"未知命令“{subcommand}”。\n{_help(domain.finetune_enabled)}"}
    try:
        response = handler()
    except Exception:  # command errors must not disclose endpoint, credentials, or SQL details
        db.rollback()
        response = "命令执行失败；为避免泄露凭据或内部信息，详细原因不写入对话，请检查服务日志后重试。"
        return {"command": subcommand, "status": "blocked", "content": response}
    return {"command": subcommand,
            "status": "blocked" if response.startswith(("用法：", "模型未登记：", "微调批次未创建：",
                                                         "评测未排队：", "当前域尚未开启")) else "completed",
            "content": response}
