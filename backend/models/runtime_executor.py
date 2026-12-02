"""Per-installation daemon identity used for authenticated reports and task leases."""
from time_utils import utcnow
import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class RuntimeExecutor(Base):
    __tablename__ = "runtime_executors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    machine_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    last_seen: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def safe_dict(self) -> dict:
        return {
            "id": self.id, "owner_id": self.owner_id, "machine_id": self.machine_id,
            "name": self.name, "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "revoked": self.revoked_at is not None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
