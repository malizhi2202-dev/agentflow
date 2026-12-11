"""决策模型登记与用途绑定（P4 · 原型 6.23）。

口径：
- **未绑定 ⇒ 直通**：登记 ≠ 在用；绑定是每行独立开关，默认全关。
- 健康态只由**探测**得出；没配探测适配器时 `reprobe` 一律返回 `unprobed`（fail-closed，不假装健康）。
- 可见性：owner 或平台管理员（与平台其它资源一致）。
"""
from __future__ import annotations
from time_utils import utcnow

import datetime
import math

from sqlalchemy.orm import Session

from models.domain import Domain
from models.decision import BINDINGS, DecisionModel
from services.encryption_service import encrypt


class DecisionError(ValueError):
    """入参/状态非法（路由 400）。"""


class NotFound(LookupError):
    """资源不存在或不可见（路由 404，不用 403 探测他人资源）。"""


def _threshold_value(value) -> float:
    if isinstance(value, bool):
        raise DecisionError("threshold 必须是 0 到 1 之间的数字")
    try:
        threshold = float(value)
    except (TypeError, ValueError):
        raise DecisionError("threshold 必须是 0 到 1 之间的数字") from None
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise DecisionError("threshold 必须是 0 到 1 之间的数字")
    return threshold


def _now() -> datetime.datetime:
    return utcnow()


def list_models(db: Session, owner_id: str, is_admin: bool = False) -> list[dict]:
    q = db.query(DecisionModel)
    if not is_admin:
        q = q.filter(DecisionModel.owner_id == owner_id)
    return [m.to_dict() for m in q.order_by(DecisionModel.id.asc()).all()]


def get_visible(db: Session, model_id: int, owner_id: str, is_admin: bool = False) -> DecisionModel:
    q = db.query(DecisionModel).filter(DecisionModel.id == model_id)
    if not is_admin:
        q = q.filter(DecisionModel.owner_id == owner_id)
    row = q.first()
    if row is None:
        raise NotFound("决策模型不存在")
    return row


def register(db: Session, owner_id: str, payload: dict) -> DecisionModel:
    name = (payload.get("name") or "").strip()
    if not name:
        raise DecisionError("name 不能为空")
    track = (payload.get("track") or "local").strip()
    if track not in ("local", "cloud"):
        raise DecisionError("track 必须是 local 或 cloud")
    base_url = (payload.get("base_url") or "").strip()
    if base_url and not base_url.startswith(("http://", "https://")):
        raise DecisionError("base_url 必须是 http(s) 地址")
    if track == "cloud" and not base_url:
        raise DecisionError("云端模型必须填写调用地址 base_url")
    domain_id = payload.get("domain_id")
    if domain_id is not None:
        try:
            domain_id = int(domain_id)
        except (TypeError, ValueError):
            raise DecisionError("domain_id 必须是有效域编号") from None
        if domain_id <= 0 or db.query(Domain).filter_by(id=domain_id, owner_id=owner_id).first() is None:
            raise NotFound("域不存在")
    api_key = payload.get("api_key") or ""
    if not isinstance(api_key, str):
        raise DecisionError("api_key 必须是字符串")
    api_key = api_key.strip()
    if db.query(DecisionModel).filter(DecisionModel.name == name,
                                      DecisionModel.owner_id == owner_id).first():
        raise DecisionError("同名模型已登记")
    purpose = str(payload.get("purpose") or "").strip()[:500]
    raw_tags = payload.get("scene_tags")
    scene_tags = [str(t).strip()[:40] for t in raw_tags if str(t).strip()][:12] if isinstance(raw_tags, list) else []
    auto_selectable = bool(payload.get("auto_selectable", False))
    row = DecisionModel(
        owner_id=owner_id, domain_id=domain_id, name=name, track=track,
        kind=(payload.get("kind") or "").strip(),
        base_url=base_url or None,
        api_key_encrypted=encrypt(api_key) if api_key else "",
        threshold=_threshold_value(payload.get("threshold", 0.6)),
        # 健康态默认 unprobed：登记不产生健康事实
        health="unprobed",
        bindings=[],           # 默认全关（未绑定 ⇒ 直通）
        purpose=purpose,
        scene_tags=scene_tags,
        auto_selectable=auto_selectable,
        enabled=True,
    )
    db.add(row); db.commit(); db.refresh(row)
    return row


def update_metadata(db: Session, row: DecisionModel, payload: dict) -> DecisionModel:
    if "purpose" in payload:
        row.purpose = str(payload.get("purpose") or "").strip()[:500]
    if "scene_tags" in payload:
        raw = payload.get("scene_tags")
        if isinstance(raw, list):
            row.scene_tags = [str(t).strip()[:40] for t in raw if str(t).strip()][:12]
        elif isinstance(raw, str):
            row.scene_tags = [t.strip()[:40] for t in raw.split(",") if t.strip()][:12]
    if "auto_selectable" in payload:
        row.auto_selectable = bool(payload.get("auto_selectable"))
    row.updated_at = _now()
    db.commit(); db.refresh(row)
    return row


def set_binding(db: Session, row: DecisionModel, binding: str, enabled: bool) -> DecisionModel:
    if binding not in BINDINGS:
        raise DecisionError(f"binding 必须是 {sorted(BINDINGS)} 之一")
    from services.arch_router_adapter import is_arch_router
    if enabled and is_arch_router(row):
        raise DecisionError('专用路由标签模型须在群路由绑定中显式授权，不适用通用概率分诊或文本任务入口')
    if enabled and binding == "route":
        if not row.base_url:
            raise DecisionError("路由模型必须先配置调用地址并完成探测")
        if row.health != "healthy":
            raise DecisionError("路由模型必须先完成成功探测")
    current = [b for b in (row.bindings or []) if b in BINDINGS]
    if enabled and binding not in current:
        current.append(binding)
    if not enabled:
        current = [b for b in current if b != binding]
    row.bindings = current
    row.updated_at = _now()
    db.commit(); db.refresh(row)
    return row


def reprobe(db: Session, row: DecisionModel) -> dict:
    """调用配置的 OpenAI 兼容接口进行真实探测。"""
    from services.decision_inference import probe_model
    return probe_model(db, row)


def set_enabled(db: Session, row: DecisionModel, enabled: bool) -> DecisionModel:
    row.enabled = bool(enabled)
    row.updated_at = _now()
    db.commit(); db.refresh(row)
    return row


def set_threshold(db: Session, row: DecisionModel, value) -> DecisionModel:
    row.threshold = _threshold_value(value)
    row.updated_at = _now()
    db.commit(); db.refresh(row)
    return row
