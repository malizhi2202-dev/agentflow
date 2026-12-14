"""Cooperative execution cancellation, including bounded waiting for remote providers."""
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
import queue
import threading
import time

_cancel = ContextVar("execution_cancel", default=None)
_task_run = ContextVar("execution_task_run", default=None)
_scene_node = ContextVar("execution_scene_node", default=None)
_dynamic_context_guards = ContextVar("execution_dynamic_context_guards", default=None)
_dynamic_context_sources = ContextVar("execution_dynamic_context_sources", default=None)
_scene_node_propagated_guards = ContextVar("execution_scene_node_propagated_guards", default=None)


def current_task_run():
    return _task_run.get()


def current_cancel_event():
    return _cancel.get()


def current_scene_node():
    """Return the stable scene-node execution context, if this is a scene node call."""
    return _scene_node.get()


def mark_scene_node_replayed_receipt() -> None:
    """Allow the next distinct tool after this retry reused a completed receipt."""
    context = _scene_node.get()
    if context is not None:
        context["replayed_receipt"] = True


class ExecutionCancelled(RuntimeError):
    pass


class ExecutionLeaseLost(RuntimeError):
    """A recovered worker no longer owns the durable execution lease."""


def assert_scene_message_write_lease(db, *, allow_cancel_requested: bool = True) -> None:
    """Lock the scene run before a worker writes its reusable node message."""
    context = _scene_node.get()
    if context is None or context.get("lease_owner") is None:
        return
    from models.orchestration import SceneRun
    from time_utils import utcnow

    with db.no_autoflush:
        run = db.query(SceneRun).filter(
            SceneRun.id == int(context["scene_run_id"]),
        ).with_for_update().populate_existing().first()
    if run is None or run.status != "running" or run.lease_owner != context.get("lease_owner"):
        raise ExecutionLeaseLost("场景运行租约已转交给其他 worker")
    if (context.get("lease_owner") is not None
            and (run.lease_expires_at is None or run.lease_expires_at <= utcnow())):
        raise ExecutionLeaseLost("场景运行租约已过期")
    if run.cancel_requested_at is not None and not allow_cancel_requested:
        raise ExecutionCancelled("场景运行已取消")


@contextmanager
def execution_scope(cancel: threading.Event, task_run_id: str | None = None):
    token = _cancel.set(cancel)
    run_token = _task_run.set(task_run_id)
    guards_token = None
    sources_token = None
    if _dynamic_context_guards.get() is None:
        guards_token = _dynamic_context_guards.set([])
    if _dynamic_context_sources.get() is None:
        sources_token = _dynamic_context_sources.set([])
    try:
        check_cancelled()
        yield
    finally:
        if guards_token is not None:
            _dynamic_context_guards.reset(guards_token)
        if sources_token is not None:
            _dynamic_context_sources.reset(sources_token)
        _cancel.reset(token)
        _task_run.reset(run_token)


def register_dynamic_context_guard(guard, *, propagate: bool = False) -> None:
    """Register a live authorization check for data returned during this run."""
    guards = _dynamic_context_guards.get()
    if guards is not None:
        guards.append(guard)
        propagated = _scene_node_propagated_guards.get()
        if propagate and propagated is not None:
            propagated.append(guard)


def check_dynamic_context_guards() -> None:
    """Recheck authorization for dynamic tool results before another model call/write."""
    guards = _dynamic_context_guards.get()
    if guards is None:
        return
    for guard in tuple(guards):
        guard()


def register_dynamic_context_source(source: dict) -> None:
    """Collect payload-free provenance for external data returned in this run."""
    sources = _dynamic_context_sources.get()
    if sources is not None and isinstance(source, dict):
        sources.append(dict(source))


def current_dynamic_context_sources() -> list[dict]:
    """Return only the opaque metadata registered by this execution scope."""
    sources = _dynamic_context_sources.get()
    return [dict(source) for source in sources] if sources is not None else []


@contextmanager
def scene_node_scope(*, scene_run_id: int, scene_node_run_id: int,
                     agent_message_id: int, lease_owner: str | None,
                     recovery: bool, attempt: int = 0):
    context = {
        "scene_run_id": int(scene_run_id),
        "scene_node_run_id": int(scene_node_run_id),
        "agent_message_id": int(agent_message_id),
        "lease_owner": lease_owner,
        "recovery": bool(recovery),
        "attempt": attempt,
        "replayed_receipt": False,
    }
    token = _scene_node.set(context)
    # Scene runs may start outside an existing ChatService execution scope
    # (for example, direct API calls). Give this node a private guard list. Only
    # explicitly marked source guards (such as MCP live authorization) return to
    # a direct @scene caller; scene-access guards must not outlive the SceneRun.
    parent_guards = _dynamic_context_guards.get()
    parent_propagated = _scene_node_propagated_guards.get()
    guards_token = _dynamic_context_guards.set(list(parent_guards or ()))
    propagated_token = _scene_node_propagated_guards.set([])
    try:
        yield context
    finally:
        propagated_guards = _scene_node_propagated_guards.get() or []
        _dynamic_context_guards.reset(guards_token)
        _scene_node_propagated_guards.reset(propagated_token)
        if parent_guards is not None:
            # Do not merge scene access fences into the caller: a scene which
            # completed while public must remain a valid completed result if it
            # is made private afterward. MCP-derived sources keep their own
            # live fence through the outer Agent's response boundary.
            parent_guards.extend(propagated_guards)
        if parent_propagated is not None:
            parent_propagated.extend(propagated_guards)
        _scene_node.reset(token)


def check_cancelled():
    event = _cancel.get()
    if event is not None and event.is_set():
        raise ExecutionCancelled("执行已停止")


def invoke(call, *, guard=None, wait_guard=None):
    """Remote calls may still bill after cancellation; discard their late results."""
    def check_guard():
        if guard is not None:
            guard()

    if _cancel.get() is None:
        check_guard()
        result = call()
        check_guard()
        return result
    check_cancelled()
    check_guard()
    result = queue.Queue(maxsize=1)
    context = copy_context()
    def run():
        try:
            result.put((True, context.run(call)))
        except BaseException as exc:
            result.put((False, exc))
    threading.Thread(target=run, daemon=True, name="cancellable-model-call").start()
    next_guard_check = time.monotonic() + .5
    while True:
        check_cancelled()
        now = time.monotonic()
        if (guard is not None or wait_guard is not None) and now >= next_guard_check:
            if wait_guard is not None:
                wait_guard()
            else:
                check_guard()
            next_guard_check = now + .5
        try:
            ok, value = result.get(timeout=.05)
        except queue.Empty:
            continue
        check_cancelled()
        check_guard()
        if not ok:
            raise value
        return value
