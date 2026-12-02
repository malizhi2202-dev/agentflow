"""Project access helpers. Public visibility grants reading only; membership is explicit."""
from __future__ import annotations

from sqlalchemy.orm import Session

from models.project import Project, ProjectMember


def is_project_member(db: Session, project_id: int, user_id: str) -> bool:
    return db.query(ProjectMember.id).filter_by(project_id=project_id, user_id=user_id).first() is not None


def _in_workspace(project: Project, user: dict, db: Session | None = None) -> bool:
    """Require a live workspace membership; infer only an unambiguous sole workspace.

    HTTP boundaries always attach the selected workspace. A few internal callers
    have no selection parameter; they may use the sole current membership, but a
    multi-workspace identity without explicit context fails closed.
    """
    from models.workspace import WorkspaceMember

    workspace_id = user.get("workspace_id")
    user_id = str(user.get("id") or "")
    if not user_id or db is None:
        return False
    if workspace_id is None:
        memberships = [row[0] for row in db.query(WorkspaceMember.workspace_id).filter_by(
            user_id=user_id,
        ).order_by(WorkspaceMember.workspace_id).limit(2).all()]
        if len(memberships) != 1:
            return False
        workspace_id = memberships[0]
    try:
        workspace_id = int(workspace_id)
        if int(project.workspace_id) != workspace_id:
            return False
    except (TypeError, ValueError):
        return False
    return db.query(WorkspaceMember.id).filter_by(
        workspace_id=workspace_id, user_id=user_id,
    ).first() is not None


def project_in_workspace(db: Session, project: Project, user: dict) -> bool:
    """Whether this caller is a member of the Project's current workspace.

    Public visibility is still workspace-local. Resource consumers that expose
    a public child resource must check this boundary even when the parent
    Project itself is private.
    """
    return _in_workspace(project, user, db)


def can_manage_project(db: Session, project: Project, user: dict) -> bool:
    from auth import is_admin
    return _in_workspace(project, user, db) and (is_admin(user) or project.owner_id == user.get("id"))


def can_use_project(db: Session, project: Project, user: dict) -> bool:
    """Can participate in project tasks and read its private task context."""
    from auth import is_admin
    user_id = user.get("id")
    return bool(user_id and _in_workspace(project, user, db) and (
        is_admin(user) or project.owner_id == user_id
        or is_project_member(db, project.id, user_id)
    ))


def can_read_project(db: Session, project: Project, user: dict) -> bool:
    from auth import is_admin
    user_id = user.get("id")
    return bool(user_id and _in_workspace(project, user, db) and (
        is_admin(user) or project.owner_id == user_id or project.visibility == "public"
        or is_project_member(db, project.id, user_id)
    ))

