from sqlalchemy import Boolean, Column, Integer, String, JSON, DateTime, Index
from models import Base
from time_utils import utcnow


class DeliveryPolicy(Base):
    __tablename__ = 'delivery_policies'
    project_id = Column(Integer, primary_key=True)
    workspace_id = Column(Integer, nullable=False)
    owner = Column(String(64), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    auto_learn = Column(Boolean, nullable=False, default=False)


class DeliveryCoordination(Base):
    __tablename__ = 'delivery_coordination'
    project_id = Column(Integer, primary_key=True)
    workspace_id = Column(Integer, nullable=False)
    owner = Column(String(64), nullable=False)
    experts = Column(JSON, default=list, nullable=False)
    prioritize = Column(Boolean, default=False, nullable=False)


class DeliveryIncident(Base):
    """One reusable observation per skill version and failure class."""
    __tablename__ = 'delivery_incidents'
    key = Column(String(64), primary_key=True)
    workspace_id = Column(Integer, nullable=False)
    project_id = Column(Integer, nullable=False)
    owner = Column(String(64), nullable=False)
    agent_id = Column(Integer, nullable=False)
    skill_id = Column(Integer)
    skill_version = Column(String(64))
    category = Column(String(40), nullable=False)
    reflection = Column(JSON, nullable=True)
    task_id = Column(Integer, nullable=False)
    run_id = Column(Integer, nullable=False)
    lesson = Column(String(24), nullable=False)
    created_at = Column(DateTime, default=utcnow)
    __table_args__ = (Index('ix_incident_scope','project_id','agent_id','lesson'),)


class DeliveryDecision(Base):
    __tablename__ = 'delivery_decisions'
    run_id = Column(Integer, primary_key=True)
    project_id = Column(Integer, nullable=False)
    workspace_id = Column(Integer, nullable=False)
    owner = Column(String(64), nullable=False)
    task_id = Column(Integer, nullable=False)
    agent_id = Column(Integer, nullable=False)
    action = Column(String(24), nullable=False)
    report = Column(JSON, nullable=False)
    attempt = Column(Integer, nullable=False)
    skill_id = Column(Integer)
    skill_version = Column(String(64))
    lesson = Column(String(24), default='none', nullable=False)
    verified_scene_id = Column(Integer)
    created_at = Column(DateTime, default=utcnow)
    __table_args__ = (Index('ix_delivery_history','project_id','owner','run_id'),
                      Index('ix_delivery_task','task_id','run_id'),
                      Index('ix_delivery_skill','project_id','agent_id','lesson','run_id'))
