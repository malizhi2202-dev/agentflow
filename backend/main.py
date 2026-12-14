"""AgentFlow FastAPI 入口."""
import sys

# Windows redirected logs may use GBK. A diagnostic symbol must never abort startup.
for _log_stream in (sys.stdout, sys.stderr):
    if hasattr(_log_stream, 'reconfigure'):
        _log_stream.reconfigure(errors='backslashreplace')

from time_utils import utcnow
import asyncio
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError
import config
from config import CORS_ORIGIN, HOST, PORT
from auth import apply_pat_scopes, get_user, load_users, write_audit
from services import deploy_guard, session_service
from routes.changes import router as changes_router
from routes.change_detail import router as detail_router
from routes.artifact import router as artifact_router
from routes.health import router as health_router
from routes.token_usage import router as token_router
from routes.git_safety import router as git_router
from routes.search import router as search_router
from routes.roles_api import router as roles_router
from routes.admin_api import router as admin_router
from routes.runtime_api import router as runtime_router
from routes.daemon_api import router as daemon_router
from routes.runtimes_api import router as runtimes_router
from routes.sync_api import router as sync_router
from routes.auth_api import router as auth_router
from routes.public_config_api import router as public_config_router
from routes.audit_api import router as audit_router
from routes.tools_api import router as tools_router
from routes.workflows_api import router as workflows_router
from routes.agents_api import router as agents_router
from routes.orchestration_api import router as orchestration_router
from routes.metrics_api import router as metrics_router
from routes.observability_api import router as observability_router
from routes.projects_api import router as projects_router
from routes.roles_custom_api import router as roles_custom_router
from routes.assembly_api import router as assembly_router
from routes.agent_knowledge_api import router as agent_knowledge_router
from routes.knowledge_mounts_api import router as knowledge_mounts_router
from routes.acl_api import router as acl_router
from routes.chat_api import router as chat_router
from routes.group_chat_api import router as group_chat_router
from routes.group_decisions_api import router as group_decisions_router
from routes.group_model_connections_api import router as group_model_connections_router
from routes.channel_api import router as channel_router
from routes.control_plane_api import router as control_plane_router
from routes.domain_api import router as domain_router
from routes.gateway_api import router as gateway_router
from routes.alerts_api import router as alerts_router
from routes.human_approval_api import router as human_approval_router
from routes.tasks_api import router as tasks_router
from routes.task_statuses_api import router as task_statuses_router
from routes.requirement_specs_api import router as requirement_specs_router
from routes.workspaces_api import (router as workspaces_router,
                                   invitation_router as invitations_router,
                                   share_link_router as share_links_router)
from routes.workspace_mcp_api import (workspace_router as workspace_mcp_router,
                                      agent_router as agent_workspace_mcp_router)
from routes.workspace_runtime_profiles_api import router as workspace_runtime_profiles_router
from routes.plugin_packages_api import router as plugin_packages_router
from routes.quick_actions_api import router as quick_actions_router
from routes.inbox_api import router as inbox_router
from routes.notification_preferences_api import router as notification_preferences_router
from routes.feedback_api import router as feedback_router
from routes.client_usage_api import router as client_usage_router
from routes.teams_api import router as teams_router
from routes.prom_metrics import router as prom_metrics_router
from routes.watch_api import router as watch_router
from routes.execution_api import router as execution_router
from routes.rsi_api import router as rsi_router
from routes.skill_drafts_api import router as skill_drafts_router
from routes.a2a_api import router as a2a_router
from routes.automations_api import router as automations_router
from routes.decision_api import router as decision_router


async def _observability_cleanup_loop():
    from database import SessionLocal
    from services import cluster_store
    from services.observability import cleanup_traces, reconcile_terminal_run_spans
    def sweep():
        if not cluster_store.acquire_lease('observability-cleanup', config.CLUSTER_LEASE_TTL_SECONDS):
            return
        with SessionLocal() as db:
            reconcile_terminal_run_spans(db)
            cleanup_traces(db, days=config.OBSERVABILITY_RETENTION_DAYS, batch_size=100)
    while True:
        try:
            await asyncio.sleep(60)
            await asyncio.to_thread(sweep)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning('Telemetry cleanup failed: %s', type(exc).__name__)


async def _l0_extract_once():
    # Both Session creation and use must stay in the worker, not the ASGI loop.
    def work():
        from database import SessionLocal
        from services import l0_job
        with SessionLocal() as db:
            db.bind = db.get_bind().execution_options(isolation_level='READ COMMITTED')
            return l0_job.tick(db)
    return await asyncio.to_thread(work)


async def _memory_materialize_once():
    def work():
        from database import SessionLocal
        from services import memory_pipeline, memory_consolidation, public_skill_pipeline
        from sqlalchemy import text
        with SessionLocal() as db, db.get_bind().connect() as lock:
            db.bind = db.get_bind().execution_options(isolation_level='READ COMMITTED')
            key = "CONCAT('af:materialize:',LEFT(SHA2(DATABASE(),256),40))"
            if lock.execute(text(f'SELECT GET_LOCK({key},0)')).scalar() != 1:
                return None
            try:
                runs = memory_pipeline.extract_runs(db, max_sources=2)
                try:
                    consolidated = memory_consolidation.run_once(db)
                    db.commit()
                except Exception:
                    db.rollback()
                    consolidated = {'created':0, 'paused_or_failed':True}
                skills = public_skill_pipeline.run_once(db, max_sources=2)
                db.commit()
                return {'runs':runs, 'consolidation':consolidated, 'skills':skills}
            finally:
                lock.execute(text(f'SELECT RELEASE_LOCK({key})'))
    return await asyncio.to_thread(work)


async def _project_knowledge_once():
    def work():
        from database import SessionLocal
        from services import project_knowledge_pipeline, project_file_knowledge
        from models.memory_pipeline import MaterializationCursor
        from models.project import Project
        from sqlalchemy import text
        with SessionLocal() as db, db.get_bind().connect() as lock:
            db.bind = db.get_bind().execution_options(isolation_level='READ COMMITTED')
            key = "CONCAT('af:project-knowledge:',LEFT(SHA2(DATABASE(),256),40))"
            if lock.execute(text(f'SELECT GET_LOCK({key},0)')).scalar() != 1:
                return None
            try:
                cursor = db.get(MaterializationCursor, 'project-knowledge')
                if cursor is None:
                    cursor = MaterializationCursor(name='project-knowledge', position_json={})
                    db.add(cursor)
                    db.flush()
                project = db.query(Project).filter(Project.id >= int((cursor.position_json or {}).get('project_id',0))).order_by(Project.id).first()
                result = project_knowledge_pipeline.run_once(db, max_sources=5, cursor=cursor.position_json)
                files = project_file_knowledge.run_once(db, project.id, max_files=2) if project else {'indexed':0}
                result['file_indexed'] = files['indexed']
                cursor.position_json = result['next_cursor']
                db.commit()
                return result
            finally:
                lock.execute(text(f'SELECT RELEASE_LOCK({key})'))
    return await asyncio.to_thread(work)


async def _project_knowledge_loop():
    # Indexing metadata never waits behind slow model extraction requests.
    while True:
        try:
            result = await _project_knowledge_once()
            if result and (result['indexed'] or result.get('file_indexed')):
                print(f"[knowledge] 自动索引项目资料 {result['indexed']} 份 · 文档与代码资料 {result.get('file_indexed',0)} 份")
            await asyncio.sleep(15)
        except asyncio.CancelledError:
            break
        except Exception as error:
            code = getattr(getattr(error, 'orig', None), 'args', (None,))[0]
            print(f"[knowledge] 索引失败: {type(error).__name__} code={code if isinstance(code,int) else 'unknown'}")
            await asyncio.sleep(15)


async def _l0_extract_loop():
    """L0→L1 定时抽取（默认关闭：`L0_EXTRACT_INTERVAL_SECONDS=0`）。

    单例租约与 cron 一致：多副本只有一个跑；未配置抽取器时只统计规模（dry-run），不花钱。
    """
    from database import SessionLocal
    from services import cluster_store, l0_job

    interval = int(config.L0_EXTRACT_INTERVAL_SECONDS or 0)
    print(f"[l0] 自动抽取作业启动，每 {interval}s 一次")
    standby_logged = False
    while True:
        try:
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            break
        try:
            out = await _l0_extract_once()
            materialized = await _memory_materialize_once()
            if out is None:
                if not standby_logged:
                    print("[l0] 待命：租约由其他副本持有")
                    standby_logged = True
            else:
                standby_logged = False
                print(f"[l0] 本轮：会话 {out['conversations']} · 候选 {out['candidates']} · 入库 {out['created']}")
                if materialized:
                    print(f"[memory] 任务记忆 {materialized['runs']['created']} · 场景候选 {materialized['consolidation']['created']} · 技能草稿 {materialized['skills']['generated']}")
        except Exception as e:  # noqa: BLE001 — 作业失败不拖垮进程
            print(f"[l0] 本轮失败: {e}")


async def _cron_scheduler_loop():
    """后台定时任务调度器 — 每 30s 检查 cron 表达式（受数据库租约保护）."""
    import datetime
    import calendar
    from database import SessionLocal
    from models.scheduled_task import ScheduledTask
    from services import cluster_store

    print("[cron] 定时任务调度器已启动，每 30s 检查一次")
    standby_logged = False

    def tick():
        nonlocal standby_logged
        # P1-7：多副本下只有一个副本的 cron 生效，否则同一任务会被触发多次
        try:
            if not cluster_store.acquire_lease("cron-scheduler", config.CLUSTER_LEASE_TTL_SECONDS):
                if not standby_logged:
                    print("[cron] 待命：租约由其他副本持有")
                    standby_logged = True
                return
            standby_logged = False
        except Exception as e:
            print(f"[cron] 租约失败，跳过本轮: {e}")
            return

        try:
            now = utcnow()
            db = SessionLocal()
            try:
                tasks = db.query(ScheduledTask).filter(
                    ScheduledTask.enabled == True,
                ).all()

                for task in tasks:
                    if _cron_matches(task.cron_expr, now, task.last_run):
                        print(f"[cron] 触发任务: agent={task.agent_id} capability={task.capability} cron={task.cron_expr}")
                        task.last_run = now
                        db.commit()
                        # 直调 service（P0-1 AC-1.5）：不再回环 HTTP、不再伪造 X-User-Id
                        try:
                            from services.agent_trigger import AgentRunError, trigger_agent_run
                            try:
                                result = trigger_agent_run(task.agent_id, task.owner_id)
                            except AgentRunError as e:
                                print(f"[cron] 跳过 agent={task.agent_id}: {e}")
                            else:
                                if result is None:
                                    print(f"[cron] 跳过 agent={task.agent_id}: 不存在或不属于 owner={task.owner_id}")
                        except Exception as e:
                            print(f"[cron] 触发失败 agent={task.agent_id}: {e}")
                from services.automation_executor import enqueue_due_schedules
                due = enqueue_due_schedules(db, now)
                if due:
                    print(f"[automations] 已派发 {due} 条到期 schedule 运行")
            finally:
                db.close()
        except Exception as e:
            print(f"[cron] 调度器错误: {e}")
    while True:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            break

        await asyncio.to_thread(tick)


def _task_dispatch_pending(db, capacity: int) -> list[tuple[str, int, int]]:
    """Recover dead runs on every dispatcher tick, independent of worker slots."""
    from models.agent import Agent
    from models.collab import WorkItemRun
    from services.collab_service import recover_expired_runs, reconcile_cancelled_queued_runs

    recover_expired_runs(db)
    reconcile_cancelled_queued_runs(db)
    if capacity <= 0:
        return []
    queued = db.query(WorkItemRun).filter(
        WorkItemRun.status == "queued", WorkItemRun.agent_id.is_not(None),
    ).join(Agent, Agent.id == WorkItemRun.agent_id).filter(
        Agent.runtime_registry_id.is_(None),
        Agent.runtime_profile_id.is_(None),
    ).order_by(WorkItemRun.created_at.asc()).limit(1000).all()
    from models.collab import WorkItem
    from services.task_execution_policy import admission_reason
    pending = []
    from services.delivery_coordination import rank_queue
    for run in rank_queue(db,queued):
        item = db.get(WorkItem, run.work_item_id)
        if item is not None and admission_reason(db, item, run.run_id, current_read=False) is None:
            pending.append((run.run_id, run.work_item_id, int(run.agent_id)))
            if len(pending) >= capacity:
                break
    return pending


async def _task_dispatch_loop():
    """恢复并消费持久化的任务运行队列；API 后台任务负责即时启动，此处负责重启恢复。"""
    from database import SessionLocal
    from services.collab_service import execute_queued_task_run
    from services.dispatch_wakeup import signal

    inflight: set[asyncio.Task] = set()
    next_incident_check = 0
    incident_job = None
    next_consult = 0
    consult_job = None
    def consult_project():
        from services.delivery_recovery import consult_once
        try:
            consult_once(SessionLocal)
        except Exception as exc:
            print(f"[delivery] 项目诊断暂不可用 {type(exc).__name__}")
    def collect_incidents():
        from services.delivery_incidents import collect, reflect_once
        from services.delivery_health import reconcile_failures
        from services.orchestration_executor import recover_dispatch_handoffs
        try:
            with SessionLocal() as db:
                recover_dispatch_handoffs(db)
                collect(db)
            with SessionLocal() as db:
                reconcile_failures(db)
            from services.delivery_reassessment import scan_upgrades
            with SessionLocal() as db:
                scan_upgrades(db)
            from services.delivery_receipts import scan_receipts
            with SessionLocal() as db:
                scan_receipts(db)
            reflect_once(SessionLocal)
        except Exception as exc:
            print(f"[delivery] 经验归纳失败，将在下轮重试 {type(exc).__name__}")

    def poll(capacity):
        with SessionLocal() as db:
            return _task_dispatch_pending(db, capacity)
    while True:
        try:
            dispatch_version = signal.version()
            now = asyncio.get_running_loop().time()
            if now >= next_consult and (consult_job is None or consult_job.done()):
                next_consult = now + 5
                consult_job = asyncio.create_task(asyncio.to_thread(consult_project))
            if now >= next_incident_check and (incident_job is None or incident_job.done()):
                next_incident_check = now + 60
                incident_job = asyncio.create_task(asyncio.to_thread(collect_incidents))
            from services.execution_progress_outbox import deliver_pending
            await asyncio.to_thread(deliver_pending, SessionLocal)
            inflight = {task for task in inflight if not task.done()}
            capacity = max(0, 4 - len(inflight))
            pending = await asyncio.to_thread(poll, capacity)
            for run_id, work_item_id, agent_id in pending:
                inflight.add(asyncio.create_task(asyncio.to_thread(
                    execute_queued_task_run, run_id, work_item_id, agent_id,
                )))
            await asyncio.to_thread(signal.wait, dispatch_version, .5)
        except asyncio.CancelledError:
            if consult_job:
                consult_job.cancel()
            if incident_job:
                incident_job.cancel()
            for task in inflight:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
            raise
        except Exception as exc:  # noqa: BLE001 — worker 查询故障不影响 API 与其他调度器
            print(f"[tasks] 队列轮询失败: {exc}")
            await asyncio.sleep(5)


async def _human_wait_liveness_loop():
    """Run the task-thread wait liveness sweep at startup and once per minute."""
    from database import SessionLocal
    from services.collab_service import (
        sweep_environment_default_rulings, sweep_unanswered_human_requests,
    )

    def sweep():
        db = SessionLocal()
        try:
            notified = sweep_unanswered_human_requests(db)
            if notified:
                print(f"[human-wait] 已通知 {notified} 个任务负责人处理等待中的任务")
            ruled = sweep_environment_default_rulings(db)
            if ruled:
                print(f"[human-wait] 已记录 {ruled} 条环境问题默认裁决并恢复任务")
        except asyncio.CancelledError:
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            print(f"[human-wait] liveness 扫描失败: {exc}")
        finally:
            db.close()
    while True:
        await asyncio.to_thread(sweep)
        await asyncio.sleep(60)


async def _chat_dispatch_loop():
    """领取持久聊天运行；离线时留在库里，进程重启后继续扫描。"""
    from services.chat_queue import consume_one_queued_chat, consume_one_queued_group, consume_one_auto_route
    from services.dispatch_wakeup import signal
    direct_inflight: set[asyncio.Task] = set()
    group_inflight: set[asyncio.Task] = set()
    route_inflight: set[asyncio.Task] = set()
    while True:
        try:
            dispatch_version = signal.version()
            direct_inflight = {task for task in direct_inflight if not task.done()}
            group_inflight = {task for task in group_inflight if not task.done()}
            route_inflight = {task for task in route_inflight if not task.done()}
            for _ in range(max(0, 4 - len(direct_inflight))):
                direct_inflight.add(asyncio.create_task(asyncio.to_thread(consume_one_queued_chat)))
            for _ in range(max(0, 4 - len(group_inflight))):
                group_inflight.add(asyncio.create_task(asyncio.to_thread(consume_one_queued_group)))
            for _ in range(max(0, 1 - len(route_inflight))):
                route_inflight.add(asyncio.create_task(asyncio.to_thread(consume_one_auto_route)))
            await asyncio.to_thread(signal.wait, dispatch_version, .5)
        except asyncio.CancelledError:
            for task in direct_inflight | group_inflight | route_inflight:
                task.cancel()
            await asyncio.gather(*(direct_inflight | group_inflight | route_inflight), return_exceptions=True)
            raise
        except Exception as exc:
            print(f'[chat-queue] 队列轮询失败: {exc}')
            await asyncio.sleep(5)


def _run_workspace_file_cleanup():
    """Own the DB session inside the background thread, including rollback/close."""
    from database import SessionLocal
    db = SessionLocal()
    try:
        from services.workspace_file_cleanup import process_pending_cleanup
        completed = process_pending_cleanup(db)
        if completed:
            print(f"[workspaces] 已清理 {completed} 个工作区私有上传文件")
        from services.task_attachments import process_pending_cleanup as process_task_attachment_cleanup
        task_completed = process_task_attachment_cleanup(db)
        if task_completed:
            print(f"[tasks] 已清理 {task_completed} 个任务附件文件")
        from services.conversation_media import process_pending_cleanup as process_group_attachment_cleanup
        group_completed = process_group_attachment_cleanup(db)
        if group_completed:
            print(f"[groups] 已清理 {group_completed} 个群附件文件")
        from services.agent_upload_cleanup import process_pending_cleanup as process_agent_upload_cleanup
        agent_completed = process_agent_upload_cleanup(db)
        if agent_completed:
            print(f"[agents] 已清理 {agent_completed} 个 Agent 资料上传文件")
        from services.finetune_artifact_cleanup import process_pending_cleanup as process_finetune_cleanup
        finetune_completed = process_finetune_cleanup(db)
        if finetune_completed:
            print(f"[finetune] 已清理 {finetune_completed} 个撤权训练目录")
    except Exception as exc:  # noqa: BLE001 — cleanup cannot take API down
        db.rollback()
        print(f"[uploads] 上传文件清理轮询失败: {exc}")
    finally:
        db.close()


async def _workspace_file_cleanup_loop():
    """Retry file deletion without blocking request dependency finalizers."""
    while True:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            break
        await asyncio.to_thread(_run_workspace_file_cleanup)


async def _source_context_cleanup_loop():
    """Recover files left by interrupted comment-source child creation."""
    from database import SessionLocal
    from services.source_context_cleanup import process_pending_cleanup

    def sweep():
        db = SessionLocal()
        try:
            completed = process_pending_cleanup(db)
            if completed:
                print(f"[tasks] 已回收 {completed} 个评论来源子任务孤儿附件")
        except Exception as exc:  # noqa: BLE001 — cleanup cannot take API down
            db.rollback()
            print(f"[tasks] 评论来源附件清理失败，将从持久意图重试: {exc}")
        finally:
            db.close()
    while True:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            break
        await asyncio.to_thread(sweep)


async def _channel_outbound_dispatch_loop():
    """Recover durable channel replies with bounded at-most-once sends."""
    from services.channel_outbound_delivery import deliver_one_pending_channel_message
    inflight: set[asyncio.Task] = set()
    while True:
        try:
            inflight = {task for task in inflight if not task.done()}
            for _ in range(max(0, 4 - len(inflight))):
                inflight.add(asyncio.create_task(asyncio.to_thread(
                    deliver_one_pending_channel_message,
                )))
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            for task in inflight:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
            raise
        except Exception as exc:
            print(f"[channel-outbound] 投递队列轮询失败: {exc}")
            await asyncio.sleep(5)


async def _automation_dispatch_loop():
    """Consume durable webhook/API automation runs and fail stale interrupted runs."""
    from database import SessionLocal
    from services.automation_executor import (
        execute_automation_run, pending_run_ids, reconcile_linked_task_runs, recover_stuck_runs,
    )

    inflight: set[asyncio.Task] = set()
    def poll(capacity):
        with SessionLocal() as db:
            reconcile_linked_task_runs(db)
            recover_stuck_runs(db)
            return pending_run_ids(db, capacity)
    while True:
        try:
            inflight = {task for task in inflight if not task.done()}
            capacity = max(0, 4 - len(inflight))
            pending = await asyncio.to_thread(poll, capacity)
            for run_id in pending:
                inflight.add(asyncio.create_task(asyncio.to_thread(execute_automation_run, run_id)))
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            for task in inflight:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
            raise
        except Exception as exc:  # noqa: BLE001 — bad run must not stop service
            print(f"[automations] 队列轮询失败: {exc}")
            await asyncio.sleep(5)


async def _scene_dispatch_loop():
    """Resume durable scene invocations once their local CLI runtimes are ready."""
    from database import SessionLocal
    from services.orchestration_executor import execute_queued_scene_run, pending_scene_run_ids

    inflight: set[asyncio.Task] = set()
    def poll(capacity):
        with SessionLocal() as db:
            return pending_scene_run_ids(db, capacity) if capacity else []
    while True:
        try:
            inflight = {task for task in inflight if not task.done()}
            capacity = max(0, 4 - len(inflight))
            pending = await asyncio.to_thread(poll, capacity)
            for run_id in pending:
                inflight.add(asyncio.create_task(asyncio.to_thread(execute_queued_scene_run, run_id)))
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            for task in inflight:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
            raise
        except Exception as exc:  # noqa: BLE001 — one bad scene must not stop other dispatchers
            print(f"[scenes] 队列轮询失败: {exc}")
            await asyncio.sleep(5)


async def _finetune_dispatch_loop():
    """Run at most one explicit local training or evaluation job at a time."""
    from database import SessionLocal
    from services.finetune_executor import (
        execute_training_batch, pending_training_batch_ids, recover_interrupted_training_jobs,
    )
    from services.finetune_evaluation_executor import (
        execute_evaluation_batch, pending_evaluation_batch_ids, recover_interrupted_evaluations,
    )

    inflight: set[asyncio.Task] = set()
    recovered = False
    def poll(busy):
        nonlocal recovered
        db = SessionLocal()
        try:
            if not recovered:
                count = recover_interrupted_training_jobs(db)
                if count:
                    print(f"[finetune] 已标记 {count} 个中断批次，可检查日志后重试")
                eval_count = recover_interrupted_evaluations(db)
                if eval_count:
                    print(f"[finetune] 已标记 {eval_count} 个中断评测，可重新发起")
                recovered = True
            pending = pending_training_batch_ids(db, limit=1 if not busy else 0)
            pending_evals = pending_evaluation_batch_ids(db, limit=1 if not busy and not pending else 0)
        finally:
            db.close()
        return pending, pending_evals
    while True:
        try:
            inflight = {task for task in inflight if not task.done()}
            pending, pending_evals = await asyncio.to_thread(poll, bool(inflight))
            for batch_id in pending:
                inflight.add(asyncio.create_task(
                    asyncio.to_thread(execute_training_batch, batch_id),
                ))
            for batch_id in pending_evals:
                inflight.add(asyncio.create_task(
                    asyncio.to_thread(execute_evaluation_batch, batch_id),
                ))
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            for task in inflight:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
            raise
        except Exception as exc:  # noqa: BLE001 — training queue failure must not stop the API
            print(f"[finetune] 队列轮询失败: {exc}")
            await asyncio.sleep(5)


def _cron_matches(cron_expr: str, now, last_run) -> bool:
    """简单 cron 表达式匹配（5 字段：分 时 日 月 周）.
    返回 True 表示当前时间匹配且距离上次运行超过 60 秒."""
    import datetime
    try:
        parts = cron_expr.strip().split()
        if len(parts) != 5:
            return False

        minute, hour, day, month, weekday = parts

        def _matches(field: str, value: int) -> bool:
            if field == "*":
                return True
            if field == str(value):
                return True
            if "/" in field:
                step = int(field.split("/")[1])
                return value % step == 0
            if "," in field:
                return str(value) in field.split(",")
            return False

        # 检查每个字段
        if not _matches(minute, now.minute):
            return False
        if not _matches(hour, now.hour):
            return False
        if not _matches(day, now.day):
            return False
        if not _matches(month, now.month):
            return False

        # weekday: 0=Monday, 6=Sunday (Python datetime: 0=Monday)
        if not _matches(weekday, now.weekday()):
            return False

        # 避免同一分钟内重复触发
        if last_run and (now - last_run).total_seconds() < 55:
            return False

        return True
    except Exception:
        return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 部署配置先响亮失败（P0-3）：非法配置不启动，绝不静默降级
    deploy_guard.validate_deploy_config()
    # 执行隔离契约（P2-3）：选了未实现的 tier 就拒绝启动，不静默降级到 inproc
    from services.execution_contract import validate_startup as _validate_exec
    print(f"[exec] 执行隔离契约：{_validate_exec().to_dict()}")
    print(
        f"[deploy] 模式={config.DEPLOY_MODE} · 可信代理={config.TRUSTED_PROXY_IPS or '无'} · "
        f"网段={config.ALLOW_CIDRS or '无'} · TLS={config.TLS_TERMINATED} · "
        f"会话 cookie={deploy_guard.session_cookie_name()}"
    )
    if not deploy_guard.cookie_secure():
        print("[deploy] ⚠ 非 TLS：会话 cookie 退化为 af_session（__Host- 前缀需要 Secure）")
    if deploy_guard.debug_header_enabled():
        print(
            "[deploy] ⚠⚠ X-User-Id 调试通道已开启（env ∧ localhost ∧ admit 白名单）："
            f"{config.AUTH_DEBUG_HEADER_ADMIT_USERS} —— 每个请求都会写 auth:debug_header 审计"
        )
    print(f"[monitor] 启动中... 数据源: .specs/ 扫描间隔: 5s")
    from database import init_db
    # 迁移失败必须让启动失败（P0-8：失败即抛；旧实现把它 try/except 成「跳过」）
    init_db()
    from services.user_store import bootstrap_legacy_users
    imported_users = bootstrap_legacy_users()
    if imported_users:
        print(f"[auth] 已将 {imported_users} 个旧账号导入 MySQL")
    print("[monitor] 数据库表已就绪")
    from services.local_project_runtime import restore_hosts
    await asyncio.to_thread(restore_hosts)
    try:
        from routes.agent_knowledge_api import recover_interrupted_document_indexes
        recovered_indexes = recover_interrupted_document_indexes()
        if recovered_indexes:
            print(f"[monitor] 已恢复 {recovered_indexes} 个中断的资料索引任务")
    except Exception as e:
        # Do not mark interrupted sources as complete; a future restart can retry.
        print(f"[monitor] 资料索引恢复失败，将保留待恢复状态: {e}")
    try:
        session_service.cleanup_expired()
    except Exception as e:
        print(f"[monitor] 会话清理跳过: {e}")
    # 自动创建默认域（可失败：MySQL 未起时上面 init_db 已经先挂了）
    from models.domain import Domain
    from database import SessionLocal
    _db = SessionLocal()
    try:
        if not _db.query(Domain).filter(Domain.name == "默认域", Domain.owner_id == "admin").first():
            _db.add(Domain(name="默认域", owner_id="admin"))
            _db.commit()
            print("[monitor] 默认域 '默认域' 已创建")
        try:
            from services import runtime_registry as _runtime_registry
            shared_count = _runtime_registry.sync_server_shared_runtimes(_db)
            if shared_count:
                print(f"[runtimes] 已同步 {shared_count} 个服务端共享运行时")
        except Exception as exc:  # noqa: BLE001 — optional host CLI probe cannot block startup
            _db.rollback()
            print(f"[runtimes] 服务端共享运行时同步跳过: {exc}")
    finally:
        _db.close()
    # 启动 runtime.jsonl 文件监控器（每 30s 增量导入运行时数据）
    from services.runtime_watcher import start_watcher
    start_watcher()
    # 启动 Agent 探针服务（每 3s 采集 Agent 健康状态）
    from services.agent_probe_service import probe_service
    probe_service.start()
    # 启动告警服务（每 30s 检测）
    from services.alert_service import alert_service
    alert_service.start()
    # 启动 metrics 模拟数据生成器（仅 METRICS_DEMO=true 时启用）
    import os
    if os.getenv("METRICS_DEMO", "").lower() in ("1", "true", "yes"):
        from services.metrics_scheduler import start_scheduler
        start_scheduler(owner_id="admin", interval_seconds=300)
        print("[monitor] 📊 演示数据生成器已启动（每 5min）")
    from services.instance_telemetry import build_worker as build_instance_telemetry_worker
    _instance_telemetry_worker = build_instance_telemetry_worker(os.getenv("DO_NOT_TRACK"))
    _instance_telemetry_task = None
    if _instance_telemetry_worker is not None:
        print("[telemetry] self-host instance snapshots enabled")
        _instance_telemetry_task = asyncio.create_task(_instance_telemetry_worker.run())
    else:
        print("[telemetry] self-host instance snapshots disabled via DO_NOT_TRACK")
    # 启动定时任务 cron 调度器
    _cron_task = asyncio.create_task(_cron_scheduler_loop())
    _task_task = asyncio.create_task(_task_dispatch_loop())
    _human_wait_task = asyncio.create_task(_human_wait_liveness_loop())
    _chat_task = asyncio.create_task(_chat_dispatch_loop())
    from services.wechat_poll import supervise_wechat
    _wechat_task = asyncio.create_task(supervise_wechat())
    _channel_outbound_task = asyncio.create_task(_channel_outbound_dispatch_loop())
    _automation_task = asyncio.create_task(_automation_dispatch_loop())
    _scene_task = asyncio.create_task(_scene_dispatch_loop())
    _finetune_task = asyncio.create_task(_finetune_dispatch_loop())
    _workspace_file_cleanup_task = asyncio.create_task(_workspace_file_cleanup_loop())
    _source_context_cleanup_task = asyncio.create_task(_source_context_cleanup_loop())
    _observability_cleanup_task = asyncio.create_task(_observability_cleanup_loop())
    _l0_task = None
    _project_knowledge_task = asyncio.create_task(_project_knowledge_loop())
    if int(config.L0_EXTRACT_INTERVAL_SECONDS or 0) > 0:
        _l0_task = asyncio.create_task(_l0_extract_loop())
    yield
    if _instance_telemetry_task is not None:
        _instance_telemetry_task.cancel()
        try:
            await _instance_telemetry_task
        except asyncio.CancelledError:
            pass
    _cron_task.cancel()
    try:
        await _cron_task
    except asyncio.CancelledError:
        pass
    _task_task.cancel()
    try:
        await _task_task
    except asyncio.CancelledError:
        pass
    _human_wait_task.cancel()
    try:
        await _human_wait_task
    except asyncio.CancelledError:
        pass
    _chat_task.cancel()
    try:
        await _chat_task
    except asyncio.CancelledError:
        pass
    _wechat_task.cancel()
    await asyncio.gather(_wechat_task, return_exceptions=True)
    _channel_outbound_task.cancel()
    try:
        await _channel_outbound_task
    except asyncio.CancelledError:
        pass
    _automation_task.cancel()
    try:
        await _automation_task
    except asyncio.CancelledError:
        pass
    _scene_task.cancel()
    try:
        await _scene_task
    except asyncio.CancelledError:
        pass
    _finetune_task.cancel()
    try:
        await _finetune_task
    except asyncio.CancelledError:
        pass
    _workspace_file_cleanup_task.cancel()
    try:
        await _workspace_file_cleanup_task
    except asyncio.CancelledError:
        pass
    _source_context_cleanup_task.cancel()
    try:
        await _source_context_cleanup_task
    except asyncio.CancelledError:
        pass
    if _l0_task is not None:
        _l0_task.cancel()
        try:
            await _l0_task
        except asyncio.CancelledError:
            pass
    _project_knowledge_task.cancel()
    try:
        await _project_knowledge_task
    except asyncio.CancelledError:
        pass
    _observability_cleanup_task.cancel()
    try:
        await _observability_cleanup_task
    except asyncio.CancelledError:
        pass
    print("[monitor] 关闭.")


app = FastAPI(title="AgentFlow", version="0.1.0", lifespan=lifespan)


@app.exception_handler(StaleDataError)
async def stale_task_revision_handler(_request: Request, _exc: StaleDataError):
    # WorkItem is the only mapped model using SQLAlchemy's version column.
    # Convert a lost compare-and-swap race to the same reloadable conflict as
    # an explicit stale `expected_revision` instead of leaking a 500.
    return JSONResponse(status_code=409, content={
        "detail": "任务已被其他操作更新，请重新加载后重试",
    })


# ── 认证中间件（P0-1 重写）───────────────────────────────
# 身份唯一来源：cookie 会话 > Bearer PAT > 三重 opt-in 的 debug header > 401。
# X-User-Id 默认**不产生身份**；开启调试通道要 env ∧ localhost ∧ admit 白名单
# 三者同时成立，且每个请求都写 auth:debug_header 审计。
_PUBLIC_PATHS = frozenset({"/api/health", "/api/ping"})
# daemon 上报自带机器级 token（routes/daemon_api）：跳过用户会话；
# 来源闸门不跳过（deploy_guard.peer_allowed 在它之前执行）。
_DAEMON_PATHS = frozenset({"/api/daemon/report", "/api/executor/report", "/api/executor/claim",
                           "/api/executor/project-file-operations/claim",
                           "/api/executor/runtimes",
                           "/api/executor/runtime-profiles"})
# 无需身份、但仍受来源闸门约束的入口（登录页要拿用户列表/权限表）
_ANON_AUTH_PATHS = frozenset({"/api/auth/login", "/api/auth/list", "/api/auth/permissions",
                              "/api/auth/cli-grants/redeem", "/api/config"})
_MUST_CHANGE_EXEMPT_PREFIX = "/api/auth/"


def _resolve_identity(request: Request):
    """解析身份；返回 (user, session_info, source)。任一层无效即整体 401。"""
    cookie_token = (
        request.cookies.get("__Host-session") or request.cookies.get("af_session")
    )
    if cookie_token:
        row = session_service.resolve_session(cookie_token)
        if not row:
            return None, None, "invalid_session"
        user = get_user(row["user_id"])
        if not user:
            return None, None, "unknown_user"
        return user, row, "session"

    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        pat = session_service.resolve_pat(header[7:].strip())
        if not pat:
            return None, None, "invalid_pat"
        user = get_user(pat["user_id"])
        if not user:
            return None, None, "unknown_user"
        user = apply_pat_scopes(user, pat.get("scopes") or [])
        return user, pat, "pat"

    # 最后一档：调试头（默认关闭；三重 opt-in、开启有红条、逐请求审计）
    if deploy_guard.debug_header_enabled():
        debug_uid = request.headers.get("x-user-id")
        if debug_uid and deploy_guard.debug_header_allows(debug_uid):
            user = get_user(debug_uid)
            if not user:
                return None, None, "unknown_user"
            return user, {"debug_header": True}, "debug_header"

    return None, None, None


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    peer = request.client.host if request.client else "unknown"
    # health/ping 是探活面：不要求身份、也不受来源闸门限制（仅 GET，无副作用）
    if path in _PUBLIC_PATHS:
        request.state.client_ip = peer
        return await call_next(request)

    # 1) 来源闸门：DEPLOY_MODE 三值（localhost 仅回环 / lan 网段 / behind-proxy 只收可信反代）
    if not deploy_guard.peer_allowed(peer):
        return JSONResponse(
            {"detail": f"forbidden: 来源不在允许范围（DEPLOY_MODE={config.DEPLOY_MODE}）"},
            status_code=403,
        )
    # 2) 客户端 IP 只用于审计/节流；XFF 仅在 peer 是可信代理时采纳，取右起首个非可信
    client_ip = deploy_guard.effective_client_ip(peer, request.headers.get("x-forwarded-for"))
    request.state.client_ip = client_ip

    # 2.5) /metrics 开关：未开启连 401 都不给（404，不暴露端点存在）
    if path == "/metrics" and not config.METRICS_ENDPOINT_ENABLED:
        return JSONResponse({"detail": "metrics endpoint disabled"}, status_code=404)

    # 2.6) daemon 上报：机器级 token 在路由里校验；这里不解析用户会话
    if re.fullmatch(r'/api/local-project-inference/[1-9][0-9]*', path):
        request.state.user = None
        return await call_next(request)  # Route validates the project-only inference capability.
    if path in _DAEMON_PATHS or (
        path.startswith("/api/executor/runtimes/") and
        (path.endswith("/models/claim") or ("/models/" in path and path.endswith("/result"))
         or path.endswith("/local-skills/claim")
         or ("/local-skills/" in path and path.endswith("/result")))
    ) or (
        re.fullmatch(r"/api/executor/project-file-operations/[^/]+/complete", path)
    ) or (
        path.startswith("/api/executor/runs/")
        and path.endswith(("/heartbeat", "/cancel-ack", "/events", "/tools", "/complete"))
    ):
        request.state.user = None
        return await call_next(request)

    # 2.7) 自动化 webhook 入口：外部系统没有会话，**token 即凭据**（路由里按 sha256 反查触发器，
    #      未知/已轮换一律 404）。来源闸门（上一档）仍然生效，不放行跨网段投递。
    if path.startswith("/api/webhooks/automations/"):
        request.state.user = None
        return await call_next(request)

    # Channel callbacks are anonymous only at the transport layer. The route
    # verifies the provider signature/secret before resolving a sender binding;
    # an unverified/unknown sender cannot reach ChatService. Do not widen this
    # exception to channel configuration CRUD endpoints.
    path_parts = path.split("/")
    if (request.method == "POST" and len(path_parts) == 6
            and path_parts[1:3] == ["api", "channels"]
            and path_parts[4] == "callback" and path_parts[5]):
        request.state.user = None
        return await call_next(request)

    # 3) 匿名入口（登录/用户列表/权限表）：不需要身份，来源闸门仍然生效
    if path in _ANON_AUTH_PATHS:
        if path == "/api/auth/list":
            # 登录页在 localhost 可匿名读取目录；已登录后的协作页也需要目录，
            # 非 localhost 下由 auth_api 根据 request.state.user 决定是否返回。
            user, session_info, source = await asyncio.to_thread(_resolve_identity, request)
            if user and not user.get("active", True):
                return JSONResponse({"detail": "用户已被禁用"}, status_code=403)
            request.state.user = user
            if user:
                request.state.session = session_info
                request.state.auth_source = source
        else:
            request.state.user = None
        return await call_next(request)

    # Share-link preview is read-only and discloses only join details. Keep it
    # after the deployment source gate above; only the exact GET preview path
    # is anonymous. Joining and all workspace management still require auth.
    if (request.method == "GET" and len(path_parts := path.split("/")) == 4
            and path_parts[1:3] == ["api", "share-links"]
            and re.fullmatch(r"[0-9a-f]{24}", path_parts[3] or "")):
        request.state.user = None
        return await call_next(request)

    # 4) 凭证解析（cookie 会话 / Bearer PAT / debug 头）
    # A session touch may wait for a task response's authorization fence.
    # Blocking this event loop would prevent that response/transaction cleanup.
    user, session_info, source = await asyncio.to_thread(_resolve_identity, request)
    if not user:
        return JSONResponse({"detail": "未认证"}, status_code=401)
    if not user.get("active", True):
        return JSONResponse({"detail": "用户已被禁用"}, status_code=403)

    request.state.user = user
    request.state.session = session_info
    request.state.auth_source = source

    if source == "debug_header":
        # 开启=逐请求审计（设计口径：知道谁在用后门）
        await asyncio.to_thread(write_audit, user, "auth:debug_header", user["id"], "auth",
                    f"X-User-Id 调试通道；path={path}", request=request)

    # 5) 首登强制改密：除 /api/auth/* 外一律 403（服务端才是门，前端弹窗只是体验）
    if user.get("must_change_password") and not path.startswith(_MUST_CHANGE_EXEMPT_PREFIX):
        return JSONResponse(
            {"detail": "必须先修改初始口令", "code": "password_change_required"},
            status_code=403,
        )

    return await call_next(request)


# 运行时 Metrics 收集中间件（兜底 — 自动追踪关键 API 调用）
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    import time
    start = time.time()
    response = await call_next(request)
    duration_ms = int((time.time() - start) * 1000)

    # 只追踪有副作用的 API（chat/run/execute）
    path = request.url.path
    method = request.method
    if method in ("POST", "PUT") and any(k in path for k in ("/chat", "/run", "/execute", "/stop")):
        try:
            from services.runtime_tracer import tracer
            user = getattr(request.state, "user", None)
            if not user:
                return response  # 未认证请求已在 auth 中间件被 401，不记 trace
            route = request.scope.get("route")
            route_name = getattr(route, "path", "/unmatched")
            await asyncio.to_thread(tracer.trace_http_call, owner_id=str(user["id"]),
                name=f"{method} {route_name}", duration_ms=duration_ms,
                status="success" if response.status_code < 400 else "error")
        except Exception:
            pass  # 追踪失败不影响业务

    return response


app.include_router(changes_router)
app.include_router(detail_router)
app.include_router(artifact_router)
app.include_router(health_router)
app.include_router(token_router)
app.include_router(git_router)
app.include_router(search_router)
app.include_router(roles_router)
app.include_router(admin_router)
app.include_router(runtime_router)
app.include_router(auth_router)
app.include_router(public_config_router)
app.include_router(daemon_router)      # v22 §6.28：daemon 上报（token 鉴权）
app.include_router(runtimes_router)    # v22 §6.28：运行时注册表（会话鉴权）
app.include_router(sync_router)        # v1.1 §11：独立同步服务端状态与多端握手
app.include_router(audit_router)
app.include_router(tools_router)
app.include_router(workflows_router)
app.include_router(agents_router)
app.include_router(orchestration_router)
app.include_router(metrics_router)
app.include_router(observability_router)
app.include_router(projects_router)
app.include_router(roles_custom_router)
app.include_router(agent_knowledge_router)
app.include_router(knowledge_mounts_router)
app.include_router(acl_router)
app.include_router(assembly_router)
app.include_router(chat_router)
from routes.contact_api import router as contact_router
app.include_router(contact_router)
from routes.voice_api import router as voice_router
app.include_router(voice_router)
app.include_router(group_chat_router)
app.include_router(group_decisions_router)
app.include_router(group_model_connections_router)
from routes.personal_channels_api import router as personal_channel_router
app.include_router(personal_channel_router)
app.include_router(channel_router)
app.include_router(control_plane_router)
app.include_router(domain_router)
app.include_router(gateway_router)
app.include_router(alerts_router)
app.include_router(human_approval_router)
app.include_router(tasks_router)
app.include_router(task_statuses_router)
app.include_router(requirement_specs_router)
app.include_router(workspaces_router)
app.include_router(workspace_mcp_router)
app.include_router(agent_workspace_mcp_router)
app.include_router(workspace_runtime_profiles_router)
app.include_router(plugin_packages_router)
app.include_router(quick_actions_router)
app.include_router(invitations_router)
app.include_router(share_links_router)
app.include_router(inbox_router)
app.include_router(notification_preferences_router)
app.include_router(feedback_router)
app.include_router(client_usage_router)
app.include_router(teams_router)
app.include_router(prom_metrics_router)
app.include_router(watch_router)
app.include_router(execution_router)
app.include_router(rsi_router)
app.include_router(skill_drafts_router)
app.include_router(a2a_router)
app.include_router(automations_router)
app.include_router(decision_router)
from routes.local_project_runtime_api import router as local_project_runtime_router
app.include_router(local_project_runtime_router)

# CORS 必须**最后**加（Starlette 的 add_middleware 头插 → 最后注册 = 最外层）：
# 这样来源闸门/认证返回的 403/401 与预检响应都带 CORS 头（P0-3 AC-3.3）。
_cors_origins = list(dict.fromkeys([CORS_ORIGIN, *config.CORS_ORIGINS]))
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/ping")
async def ping():
    return {"status": "ok", "version": "0.1.0"}


if __name__ == "__main__":
    import uvicorn
    # proxy_headers=False：XFF 由 deploy_guard 自己按 TRUSTED_PROXY_IPS 解析，
    # 不让 uvicorn 再按 forwarded_allow_ips 改写 request.client（避免两套真相）。
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True, proxy_headers=False, ws="wsproto")
