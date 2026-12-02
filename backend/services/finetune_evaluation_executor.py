"""Single-worker durable fine-tune evaluator queue."""
from __future__ import annotations

from sqlalchemy import update

from database import SessionLocal
from models.decision import FinetuneBatch
from services.finetune_evaluation import EvaluationInvalid, evaluate_batch


def pending_evaluation_batch_ids(db, limit: int = 1) -> list[int]:
    if int(limit) <= 0:
        return []
    return [int(row.id) for row in db.query(FinetuneBatch.id)
            .filter(FinetuneBatch.evaluation_status == "queued")
            .order_by(FinetuneBatch.id.asc()).limit(int(limit)).all()]


def recover_interrupted_evaluations(db) -> int:
    rows = db.query(FinetuneBatch).filter(FinetuneBatch.evaluation_status == "running").all()
    for row in rows:
        row.evaluation_status = "failed"
        row.evaluation_error = "评测进程中断；请检查本地模型服务后重新发起评测"
        row.gate_verdict = "blocked"
        row.gate_reason = row.evaluation_error
    if rows:
        db.commit()
    return len(rows)


def execute_evaluation_batch(batch_id: int, session_factory=None) -> bool:
    """Claim once, call both real endpoints, and persist one all-or-nothing report."""
    if session_factory is None:
        session_factory = SessionLocal
    db = session_factory()
    try:
        claimed = db.execute(update(FinetuneBatch).where(
            FinetuneBatch.id == int(batch_id), FinetuneBatch.evaluation_status == "queued",
        ).values(evaluation_status="running", evaluation_error=None))
        db.commit()
        if claimed.rowcount != 1:
            return False
        batch = db.query(FinetuneBatch).filter_by(id=int(batch_id)).first()
        if batch is None:
            raise EvaluationInvalid("评测任务不存在")
        evaluate_batch(db, batch.owner_id, batch.id)
        return True
    except Exception as exc:  # noqa: BLE001 — errors persisted without endpoint/prompt details
        db.rollback()
        batch = db.query(FinetuneBatch).filter_by(id=int(batch_id)).first()
        if batch is not None and batch.evaluation_status == "running":
            message = str(exc) if isinstance(exc, EvaluationInvalid) else "真实模型评测失败；请检查服务状态后重试"
            batch.evaluation_status = "failed"
            batch.evaluation_error = message[:500]
            batch.evaluation_report_json = None
            batch.acc = None
            batch.ece = None
            batch.agree = None
            batch.evaluated_at = None
            batch.gate_verdict = "blocked"
            batch.gate_reason = message[:500]
            db.commit()
        return True
    finally:
        db.close()
