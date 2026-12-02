"""自动化中心 API（P3-1，原型 `automations.html` 九节）。

**这是 v21 T-05 三个旧端点的明确迁移（不是兼容影子）**。旧实现是「定时任务的平台视图」，
直接读写 `scheduled_tasks`：

| v21 旧端点                          | 现在                                                          |
|-------------------------------------|---------------------------------------------------------------|
| `GET /api/automations`              | 改为返回**新自动化资源**（三段构成 + 触发器摘要 + 7d 失败率）   |
| `POST /api/automations/{id}/toggle` | 拆成 `POST /{id}/pause` ⟂ `POST /{id}/resume`（旧「取反」里没有熔断与归档两态） |
| `DELETE /api/automations/{id}`      | 改为 `POST /{id}/archive`（删除 = 归档：停未来触发，两级账本全保留） |

定时任务本身**没有消失**：`scheduled_tasks` 表与 `/api/agents/{agent_id}/scheduled-tasks`
照旧（`routes/agents_api.py`），它是「挂在某个 Agent 名下的 v21 形态」；本模块是新的独立资源
（一条自动化可以是 Agent 轨或 Squad 轨、可带 N 个触发器、有两级账本）。
因此 `tests/test_automations_api.py`（v21 那 6 例）按设计变红——它断言的是旧语义
（列表 = 定时任务、toggle 取反、DELETE 真删行）；替代用例见 `tests/test_automations_v2.py`，
迁移说明见 `.specs/ui-parity/P3-automations.md`。

鉴权纪律：可见性 = owner / 平台管理员 / 明确协作者；协作者可写和触发，但仅 owner/admin
能管理授权名单。不可见资源统一 404；已可见但尝试扩展授权时返回 403。审计一律走
`services.audit_service.log_audit`，失败不阻断业务。
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from database import get_db
from services import automation_service as svc
from services.audit_service import log_audit

# 无前缀：本模块同时挂 /api/automations 与 /api/webhooks/automations/{token} 两族路径，
# 用显式全路径换「main.py 只需原有那一条 include_router」。
router = APIRouter(tags=["automations"])


# ── 公共小件 ──────────────────────────────────────────────

def _user(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="未认证")
    return user


def _ip(request: Request | None) -> str:
    if request is None:
        return "127.0.0.1"
    return getattr(request.state, "client_ip", None) or (
        request.client.host if request.client else "127.0.0.1")


def _audit(user: dict, request: Request | None, action: str, target: str, detail: str = "") -> None:
    """审计不参与业务成败：写失败只打日志（与 decision_api 同一纪律）。"""
    try:
        log_audit(user["id"], user.get("name", user["id"]), action, target,
                  "automation", detail, _ip(request))
    except Exception as e:  # noqa: BLE001
        print(f"[automations] 审计写入失败：{e}")


def _http(fn, *args, **kwargs):
    """服务层错误 → HTTP 码（404 / 409 / 400），detail 原样给前端显示。"""
    try:
        return fn(*args, **kwargs)
    except svc.AutomationNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except svc.AutomationForbidden as e:
        raise HTTPException(status_code=403, detail=str(e))
    except svc.AutomationConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except svc.AutomationError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _workspace_user(db: Session, user: dict, request: Request) -> dict:
    from services.workspaces import user_in_workspace
    return user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))


def _visible(db: Session, user: dict, auto_id: int, request: Request):
    actor = _workspace_user(db, user, request)
    return _http(svc.get_visible, db, auto_id, actor)


def _auto_row(db: Session, auto, user: dict) -> dict:
    actor = dict(user)
    actor.setdefault("workspace_id", auto.workspace_id)
    return svc.describe(db, auto, actor, with_triggers=True)


def _secret_payload(token: str | None, trigger=None) -> dict | None:
    if not token:
        return None
    out = {"token": token, "webhook_url": f"/api/webhooks/automations/{token}",
           "note": "token 写-only：明文只在本响应出现一次，之后只给遮蔽值"}
    # v25（R25-5）：webhook 创建/轮换当场附签名密钥明文（同「只此一次」纪律）；
    # 存量无签名触发器 = None 不附加（token 双通道过渡，退役另批裁）
    if trigger is not None:
        out.update(svc.reveal_webhook_secrets(trigger) or {})
    return out


# ── 清单 / 新建 / 详情 ────────────────────────────────────

@router.get("/api/automations")
def list_automations(request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    rows = svc.list_visible(db, actor)
    return {
        "automations": [svc.describe(db, a, actor, with_triggers=False) for a in rows],
        "meta": {
            # 清单四卡口径（原型 ①）：先给自己算一遍，别写死数字
            "total": len(rows),
            "enabled": sum(1 for a in rows if svc.run_gate(a)[0]),
            "paused": sum(1 for a in rows if a.status == "paused"),
            "archived": sum(1 for a in rows if a.status == "archived"),
            "breaker_open": sum(1 for a in rows if a.breaker_open),
        },
        "failure_window_days": svc.FAILURE_WINDOW_DAYS,
        "breaker_rule": (f"近 {svc.FAILURE_WINDOW_DAYS} 天 ≥{svc.BREAKER_MIN_SAMPLE} 次完结"
                         f"且失败率 ≥{int(svc.BREAKER_RATE * 100)}% → 自动暂停并通知创建者"
                         "（止损非自愈，恢复必须人点）"),
        "webhook_payload_limit": svc.DEFAULT_PAYLOAD_LIMIT,
    }


@router.post("/api/automations")
def create_automation(payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.create, db, actor, payload or {}, workspace_id=actor["workspace_id"])
    _audit(user, request, "automation.create", auto.name,
           f"exec_mode={auto.exec_mode} owner={auto.owner_track}:{auto.owner_id_ref}")
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.get("/api/automations/{auto_id}")
def get_automation(auto_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.get_visible, db, auto_id, actor)
    return {"automation": _auto_row(db, auto, user)}


@router.get("/api/automations/{auto_id}/collaborators")
def list_automation_collaborators(auto_id: int, request: Request,
                                  db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    return {"collaborators": svc.collaborators(db, auto)}


@router.get("/api/automations/{auto_id}/collaborator-candidates")
def list_automation_collaborator_candidates(auto_id: int, request: Request,
                                            db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.get_visible, db, auto_id, actor)
    candidates = _http(svc.collaborator_candidates, db, auto, actor)
    return {"users": candidates}


@router.post("/api/automations/{auto_id}/collaborators", status_code=201)
def add_automation_collaborator(auto_id: int, payload: dict, request: Request,
                                db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.get_visible, db, auto_id, actor)
    collaborators = _http(svc.grant_collaborator, db, auto, user,
                          str((payload or {}).get("user_id") or ""))
    _audit(user, request, "automation.collaborator.grant", auto.name,
           str((payload or {}).get("user_id") or ""))
    return {"collaborators": collaborators}


@router.delete("/api/automations/{auto_id}/collaborators/{user_id}")
def remove_automation_collaborator(auto_id: int, user_id: str, request: Request,
                                   db: Session = Depends(get_db)):
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.get_visible, db, auto_id, actor)
    collaborators = _http(svc.revoke_collaborator, db, auto, user, user_id)
    _audit(user, request, "automation.collaborator.revoke", auto.name, user_id)
    return {"collaborators": collaborators}


@router.put("/api/automations/{auto_id}")
def update_automation(auto_id: int, payload: dict, request: Request,
                      db: Session = Depends(get_db)):
    """三段构成分别可改：payload 里出现哪一段就只改哪一段（互不覆盖）。"""
    user = _user(request)
    actor = _workspace_user(db, user, request)
    auto = _http(svc.get_visible, db, auto_id, actor)
    auto = _http(svc.update_sections, db, auto, payload or {}, user["id"], actor=actor)
    _audit(user, request, "automation.update", auto.name,
           "sections=" + ",".join(sorted(k for k in (payload or {}))))
    return {"ok": True, "automation": _auto_row(db, auto, user)}


# ── 触发器 ────────────────────────────────────────────────

@router.get("/api/automations/{auto_id}/triggers/preview")
def preview_trigger(auto_id: int, request: Request, cron: str = "",
                    timezone: str = "Asia/Shanghai", db: Session = Depends(get_db)):
    """Next runs 预览（必显才能保存）：服务端解析，非法表达式 422 直给错因。"""
    user = _user(request)
    _visible(db, user, auto_id, request)
    try:
        return svc.preview_cron(cron, timezone, 3)
    except svc.AutomationError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/api/automations/{auto_id}/triggers")
def add_trigger(auto_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    trigger, token = _http(svc.add_trigger, db, auto, payload or {}, user["id"])
    _audit(user, request, "automation.trigger.add", auto.name,
           f"kind={trigger.kind} trigger#{trigger.id}")
    return {"ok": True, "trigger": svc._trigger_dict(trigger),
            "secret": _secret_payload(token, trigger),
            "automation": _auto_row(db, auto, user)}


@router.delete("/api/automations/{auto_id}/triggers/{trigger_id}")
def delete_trigger(auto_id: int, trigger_id: int, request: Request,
                   db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    _http(svc.delete_trigger, db, auto, trigger_id)
    _audit(user, request, "automation.trigger.delete", auto.name, f"trigger#{trigger_id}")
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/triggers/{trigger_id}/toggle")
def toggle_trigger(auto_id: int, trigger_id: int, request: Request,
                   payload: dict | None = None, db: Session = Depends(get_db)):
    """单触发器启停（原型 ③「自扩展」：multica 侧只有 CLI）。不传 enabled 即取反。"""
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    wanted = None if not payload or "enabled" not in payload else bool(payload["enabled"])
    trigger = _http(svc.toggle_trigger, db, auto, trigger_id, wanted)
    _audit(user, request, "automation.trigger.toggle", auto.name,
           f"trigger#{trigger.id} → {'on' if trigger.enabled else 'off'}")
    return {"ok": True, "trigger": svc._trigger_dict(trigger),
            "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/triggers/{trigger_id}/rotate")
def rotate_trigger(auto_id: int, trigger_id: int, request: Request,
                   db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    trigger, token = _http(svc.rotate_trigger, db, auto, trigger_id)
    _audit(user, request, "automation.trigger.rotate", auto.name,
           f"trigger#{trigger_id} 旧 URL 立即失效")
    return {"ok": True, "trigger": svc._trigger_dict(trigger),
            "secret": _secret_payload(token, trigger),
            "automation": _auto_row(db, auto, user)}


# ── 治理三态 ──────────────────────────────────────────────

@router.post("/api/automations/{auto_id}/pause")
def pause_automation(auto_id: int, request: Request, payload: dict | None = None,
                     db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    auto = _http(svc.pause, db, auto, str((payload or {}).get("reason") or ""))
    _audit(user, request, "automation.pause", auto.name, auto.paused_reason)
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/resume")
def resume_automation(auto_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    auto = _http(svc.resume, db, auto)
    _audit(user, request, "automation.resume", auto.name, "人点恢复：三入口重新接入")
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/archive")
def archive_automation(auto_id: int, request: Request, payload: dict | None = None,
                       db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    auto = _http(svc.archive, db, auto, str((payload or {}).get("reason") or ""))
    _audit(user, request, "automation.archive", auto.name, auto.paused_reason)
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/breaker")
def breaker_automation(auto_id: int, request: Request, payload: dict | None = None,
                       db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    data = payload or {}
    opened = bool(data.get("open", True))
    auto = _http(svc.set_breaker, db, auto, opened, str(data.get("reason") or ""))
    _audit(user, request, "automation.breaker", auto.name,
           f"{'打开' if opened else '复位'}：{auto.breaker_reason or '—'}")
    return {"ok": True, "automation": _auto_row(db, auto, user)}


@router.post("/api/automations/{auto_id}/run", status_code=202)
def run_automation_now(auto_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    from services.workspaces import user_in_workspace
    actor = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    raw_idempotency_key = next((value for key, value in request.scope.get("headers", [])
                                if key.lower() == b"idempotency-key"), b"")
    try:
        idempotency_key = raw_idempotency_key.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Idempotency-Key 必须是有效 UTF-8") from exc
    if len(idempotency_key.encode("utf-8")) > 255:
        raise HTTPException(status_code=400, detail="Idempotency-Key 超过 255 个 UTF-8 字节")
    run = _http(svc.enqueue_manual_run, db, auto, actor, idempotency_key or None)
    _audit(user, request, "automation.run_now", auto.name, f"run #{run.id}")
    return {"ok": True, "run": svc.run_dict(db, run)}


@router.post("/api/automations/{auto_id}/triggers/{trigger_id}/invoke")
async def invoke_api_trigger(auto_id: int, trigger_id: int, request: Request,
                             db: Session = Depends(get_db)):
    """D6：api 型触发器 = 平台内自扩展通道入口（token 即凭据，写请求头）。

    与公开 webhook 同一套闸门与两级账本；差别只在入口。收口成本限定在 kind 枚举一处。
    """
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    from services.workspaces import user_in_workspace
    user = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    trigger = svc.get_trigger(db, auto, trigger_id)
    if trigger.kind != "api":
        return JSONResponse(content={"detail": "invoke 只对 api 型触发器开放"}, status_code=400)
    token = str((request.headers.get("x-automation-token") or ""))
    raw = await request.body()
    code, body = svc.invoke_api_trigger(
        db, token, request.headers, raw, requested_by_id=str(user["id"]),
        workspace_id=user.get("workspace_id"),
        expected_automation_id=auto_id, expected_trigger_id=trigger_id,
    )
    _audit(user, request, "automation.invoke", auto.name, str(body.get("semantics")))
    return JSONResponse(content=body, status_code=code)


# ── 两级账本 ──────────────────────────────────────────────

@router.get("/api/automations/{auto_id}/runs")
def list_runs(auto_id: int, request: Request, limit: int = Query(20, ge=1, le=100),
              offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    from services.workspaces import user_in_workspace
    actor = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    return {**svc.run_page(db, auto, limit=limit, offset=offset,
                           workspace_id=actor["workspace_id"]),
            "note": "第一级账本：每条触发一行（含 skipped 这类「不跑」）；分母只算完结"}


@router.get("/api/automations/{auto_id}/deliveries")
def list_deliveries(auto_id: int, request: Request, limit: int = Query(20, ge=1, le=100),
                    offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db)):
    user = _user(request)
    auto = _visible(db, user, auto_id, request)
    from services.workspaces import user_in_workspace
    actor = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    return {**svc.delivery_page(db, auto, limit=limit, offset=offset,
                                workspace_id=actor["workspace_id"]),
            "note": "第二级账本：每个到达一行；有效 webhook 输入仅加密保留，已结束运行可由有权限用户人工重放"}


@router.post("/api/automations/{auto_id}/deliveries/{delivery_id}/replay")
def replay_delivery(auto_id: int, delivery_id: int, request: Request,
                    db: Session = Depends(get_db)):
    user = _user(request)
    _visible(db, user, auto_id, request)
    from services.workspaces import user_in_workspace
    actor = user_in_workspace(db, user, request.headers.get("X-Workspace-ID"))
    result = _http(svc.replay_delivery, db, auto_id, delivery_id, actor,
                   request.headers.get("Idempotency-Key"))
    _audit(user, request, "automation.delivery.replay", str(delivery_id),
           f"new_delivery={result['delivery_id']} run={result['run_id']}")
    return JSONResponse(content=result, status_code=202)


# ── webhook 入口（token 即凭据，无用户会话）────────────────

@router.get("/api/automations/{auto_id}/rule-versions")
def list_rule_versions(auto_id: int, request: Request, db: Session = Depends(get_db)):
    """D5：规则版本 v1…vN（不可变行账，版本 diff 只读）。越权=404。"""
    user = _user(request)
    _visible(db, user, auto_id, request)
    return {"rule_versions": svc.list_rule_versions(db, auto_id)}


@router.post("/api/webhooks/automations/{token}")
async def automation_webhook(token: str, request: Request, db: Session = Depends(get_db)):
    """外部投递入口：幂等键去重 + 载荷上限 + 六步事件推断。

    业务性「不跑」（ignored / skipped / duplicate）回 200，技术性拒绝（400/404/413）才给 4xx：
    上游只对非 2xx 重试，把「过滤掉了」回成 4xx 会让 CI 反复重投。
    """
    raw = await request.body()
    code, body = svc.ingest_webhook(db, token, request.headers, raw)
    return JSONResponse(content=body, status_code=code)


@router.get("/api/webhooks/automations/{token}")
def automation_webhook_probe(token: str, request: Request, db: Session = Depends(get_db)):
    """探活（无 body 的 GET）：只回答 URL 还在不在，不派生成运行。"""
    return _http(svc.webhook_probe, db, token)
