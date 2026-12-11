"""Commit-triggered wakeups. Durable DB queues remain authoritative across processes."""
import threading
from sqlalchemy import event
from sqlalchemy.orm import Session


class DispatchSignal:
    def __init__(self):
        self._condition = threading.Condition()
        self._version = 0

    def version(self):
        with self._condition:
            return self._version

    def notify(self):
        with self._condition:
            self._version += 1
            self._condition.notify_all()

    def wait(self, version, timeout):
        with self._condition:
            self._condition.wait_for(lambda: self._version != version, timeout=timeout)
            return self._version


signal = DispatchSignal()


@event.listens_for(Session, 'after_flush')
def _queued_change(session, flush_context):
    if any(type(row).__name__ in ('WorkItemRun', 'ChatRun', 'GroupRouteJob')
           for row in (*session.new, *session.dirty)):
        session.info['_dispatch_changed'] = True


@event.listens_for(Session, 'after_commit')
def _committed(session):
    if session.info.pop('_dispatch_changed', False):
        signal.notify()


@event.listens_for(Session, 'after_rollback')
def _rolled_back(session):
    session.info.pop('_dispatch_changed', None)
