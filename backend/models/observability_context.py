"""Shared nullable business identities for telemetry; never inferred from names."""
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column


class ObservabilityContextColumns:
    workspace_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    task_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    runtime_registry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
