"""Chat invocation gate for ordinary Agents and workspace built-ins."""
from models.workspace import WorkspaceMember


def can_invoke_chat_agent(db, agent, user: dict | None, workspace_id: int | None) -> bool:
    if agent is None or not user or not user.get("active", True):
        return False
    if agent.system_key == "mika":
        return bool(workspace_id and agent.workspace_id == int(workspace_id) and
                    db.query(WorkspaceMember.id).filter_by(
                        workspace_id=int(workspace_id), user_id=user["id"],
                    ).first())
    if agent.system_key is not None:
        return False
    return bool(user.get("role") == "admin" or agent.owner_id == user["id"] or
                agent.visibility == "public")
