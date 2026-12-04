"""运行时发现注册表（v22 · PRODUCT-DESIGN §6.28）。

一条记录 = **一台机器 × 一个 CLI × 一个协议族 × 一个 profile key**，
由成员机器上的 daemon 每 15s 上报 upsert；daemon 重启只更新既有记录，不新建（AC-1）。

口径（与 DESIGN D5/D6/D7 对齐）：
- `online/offline` **不落列**：读侧按 `last_seen` 与离线阈值现算，避免状态列过期；
- `models` 与 `models_error` 分列：解析不出 ≠ 没有模型；
- `capabilities` 是离散能力位（缺失按最老客户端处理，不据版本号推断）；
- 凭据一律不进表：账号 / OAuth / API Key 始终留成员本机。
"""
from time_utils import utcnow
import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models import Base


class RuntimeRegistry(Base):
    __tablename__ = "runtime_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    machine_id: Mapped[str] = mapped_column(String(64), index=True, default="")
    machine_name: Mapped[str] = mapped_column(String(128), default="")
    custom_name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    cli: Mapped[str] = mapped_column(String(32), default="")
    protocol_family: Mapped[str] = mapped_column(String(16), default="exec")
    profile_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    # Empty string identifies a built-in CLI. UUIDs separate profiles sharing one protocol.
    profile_key: Mapped[str] = mapped_column(String(36), nullable=False, default="", server_default="")
    binary_path: Mapped[str] = mapped_column(String(512), default="")
    source_file: Mapped[str] = mapped_column(String(64), default="")
    version: Mapped[str] = mapped_column(String(64), default="")
    # JSON 文本：models 是字符串数组；capabilities 是离散能力位数组
    models_json: Mapped[str] = mapped_column("models", Text, default="[]")
    models_error: Mapped[str] = mapped_column(String(200), default="")
    capabilities_json: Mapped[str] = mapped_column("capabilities", Text, default="[]")
    # Set only by per-machine executor authentication; legacy shared-token reports stay unbound.
    executor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, default="")
    visibility: Mapped[str] = mapped_column(String(16), default="private")
    host_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="local_cli", server_default="local_cli")
    shared_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="private", server_default="private")
    accepting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    last_seen: Mapped[datetime.datetime] = mapped_column(DateTime, index=True, default=utcnow)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
