"""Bounded, ordered event history for task runs executed by local daemons."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class ExecutionEvent(Base):
    __tablename__ = "execution_events"
    __table_args__ = (UniqueConstraint("run_id", "sequence", name="uq_execution_events_run_sequence"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self) -> dict:
        import hashlib
        import json
        try:
            payload = json.loads(self.payload_json or "{}")
        except (TypeError, ValueError):
            payload = {}
        if self.event_type == "tool_result" and isinstance(payload, dict):
            # Older releases persisted MCP response bodies directly in events.
            # Hide them on every serialization path, including task timelines.
            if payload.get("name") in ("call_mcp_tool", "list_mcp_tools"):
                output = payload.pop("output", None)
                if output is not None:
                    encoded = (output if isinstance(output, str) else
                               json.dumps(output, ensure_ascii=False, sort_keys=True, default=str))
                    payload["output_sha256"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
                    payload["output_redacted"] = True
            # These identifiers belong to the private run source ledger, never
            # to task-visible event payloads (including legacy rows).
            payload.pop("context_sources", None)
        return {"id": self.id, "run_id": self.run_id, "sequence": self.sequence,
                "type": self.event_type, "data": payload,
                "created_at": self.created_at.isoformat() if self.created_at else None}
