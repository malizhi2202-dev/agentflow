"""群策略纯合同。输入必须来自服务端当前鉴权，不能使用客户端自报权限。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class DispatchPolicy:
    source: str
    needs_confirmation: bool
    execution_confirmation_satisfied: bool


def dispatch_policy(mode: str, *, agent_mentioned: bool = False,
                    human_mentioned: bool = False, linked_request: bool = False,
                    confirmed: bool = False) -> DispatchPolicy:
    """决定触发路径；infer 仅允许路由推断，仍须意图、候选及执行授权校验。"""
    if mode not in ("mention_only", "auto", "suggest"):
        raise ValueError("未知群触发模式")
    if any(type(value) is not bool for value in (
            agent_mentioned, human_mentioned, linked_request, confirmed)):
        raise ValueError("群触发标志必须是布尔值")
    if agent_mentioned:
        source = "explicit"
    elif human_mentioned:
        source = "none"
    elif linked_request:
        source = "followup"
    else:
        source = "none" if mode == "mention_only" else "infer"
    needs_confirmation = source != "none" and mode == "suggest" and not confirmed
    return DispatchPolicy(source, needs_confirmation, source != "none" and not needs_confirmation)


@dataclass(frozen=True)
class GroupActor:
    identity: str
    kind: str
    workspace_member: bool = False
    group_member: bool = False
    resource_access: bool = False
    manager: bool = False


@dataclass(frozen=True)
class RequestOwnership:
    requester_id: str
    assignee_kind: str | None = None
    assignee_id: str | None = None
    reviewer_id: str | None = None
    transfer_target_id: str | None = None


def can_act(action: str, actor: GroupActor, request: RequestOwnership) -> bool:
    """群动作许可；版本/请求状态/审批门仍须由事务写入层检查。"""
    if (not isinstance(actor.identity, str) or not actor.identity.strip()
            or actor.kind not in ("member", "agent")
            or any(value is not True for value in (
                actor.workspace_member, actor.group_member, actor.resource_access))):
        return False
    if action == "contribute":
        return True
    if action in ("progress", "submit", "request_help"):
        return (actor.kind, actor.identity) == (request.assignee_kind, request.assignee_id)
    if actor.kind != "member":
        return False
    if action == "claim":
        return request.assignee_kind is None and request.assignee_id is None
    if action == "accept_transfer":
        return actor.identity == request.transfer_target_id
    manages = actor.identity == request.requester_id or actor.manager is True
    if action in ("edit_goal", "cancel", "reassign"):
        return manages
    if action == "review":
        return manages or actor.identity == request.reviewer_id
    return False
