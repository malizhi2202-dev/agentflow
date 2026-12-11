"""Notification failures cannot turn an admitted/claimed task into an API error."""
import datetime
import logging
from sqlalchemy import delete, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import sessionmaker
from models.execution_progress_outbox import ExecutionProgressOutbox as Outbox
from time_utils import utcnow


def enqueue(db, run):
    if run.status not in ('queued','running','succeeded','failed','cancelled'):
        return
    db.flush()
    # MySQL DATETIME without fsp can round a fractional timestamp into the
    # future. A newly enqueued notification must already be due.
    statement = insert(Outbox).values(run_id=run.run_id,version=1,attempts=0,
        next_attempt_at=utcnow().replace(microsecond=0))
    db.execute(statement.on_duplicate_key_update(version=Outbox.version+1,attempts=0,
        next_attempt_at=statement.inserted.next_attempt_at))


def deliver_pending(factory, *, run_id=None, limit=10):
    from services.task_group_progress import publish
    # Discovery holds no locks. Group publication takes the workspace parent
    # first; never hold an outbox row lock while acquiring that parent.
    with factory() as db:
        query = db.query(Outbox.run_id,Outbox.version).filter(Outbox.next_attempt_at<=utcnow())
        if run_id:
            query = query.filter(Outbox.run_id==run_id)
        pending = query.order_by(Outbox.next_attempt_at).limit(limit).all()
    delivered = 0
    for key, version in pending:
        try:
            with factory() as db:
                from models.collab import WorkItemRun
                source=db.query(WorkItemRun).filter_by(run_id=key).first()
                publish(db,key,progress=bool(source and source.status in ('queued','running')))
                from services.task_failure_handoff import queue_failed_worker
                queue_failed_worker(db,key)
                db.execute(delete(Outbox).where(Outbox.run_id==key,Outbox.version==version))
                db.commit()
            delivered += 1
        except Exception as exc:
            original=getattr(exc,'orig',None)
            code=original.args[0] if original is not None and getattr(original,'args',None) else None
            logging.getLogger(__name__).warning('Task progress deferred: %s code=%s',type(exc).__name__,code)
            try:
                with factory() as db:
                    db.execute(update(Outbox).where(Outbox.run_id==key,Outbox.version==version).values(
                        attempts=Outbox.attempts+1,next_attempt_at=utcnow()+datetime.timedelta(seconds=5)))
                    db.commit()
            except Exception:
                pass  # The durable entry is still pending.
    return delivered


def try_deliver(db, run_id):
    try:
        return deliver_pending(sessionmaker(bind=db.get_bind()),run_id=run_id,limit=1)
    except Exception as exc:
        logging.getLogger(__name__).warning('Task progress retry pending: %s',type(exc).__name__)
        return 0
