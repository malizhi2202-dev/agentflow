"""Agent 资料源 ORM 模型 — 轻量接入外部数据源，不做重 RAG."""
from time_utils import utcnow
import datetime
from sqlalchemy import String, Integer, DateTime, Text, JSON, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from models import Base

SOURCE_TYPES = ["rag_api", "mysql", "postgres", "redis", "http_api", "url_crawl", "local_file"]


class KnowledgeSource(Base):
    """Agent 绑定的外部资料源，执行时实时查询，不缓存数据."""
    __tablename__ = "knowledge_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("agents.id"), nullable=True, index=True)
    workspace_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # R5-3：归属（personal|team|platform）。存量行默认 personal，team_id 为空——零回填
    team_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    owner_kind: Mapped[str] = mapped_column(String(16), default="personal", index=True)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private", index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="http_api")  # rag_api/mysql/postgres/redis/http_api/url_crawl
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)  # 连接配置（加密敏感字段）
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text, default="")
    # 文件上传 & 嵌入进度
    status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)  # uploading/processing/indexing/completed/failed
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    index_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    last_test_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=utcnow)

    def to_dict(self, mask_secrets: bool = True, *, include_private_fields: bool = True) -> dict:
        cfg = dict(self.config_json or {})
        if mask_secrets:
            # 自定义配置可携带任意名称或嵌套的凭据；接口只返回是否配置。
            cfg = {key: "***" for key in cfg}
        result = {
            "id": self.id, "agent_id": self.agent_id,
            "workspace_id": self.workspace_id, "project_id": self.project_id, "team_id": self.team_id,
            "owner_id": self.owner_id,
            "name": self.name, "source_type": self.source_type, "url": self.url,
            "config_json": cfg, "enabled": self.enabled, "description": self.description,
            "visibility": self.visibility,
            "status": self.status, "file_path": self.file_path,
            "last_test_at": self.last_test_at.isoformat() if self.last_test_at else None,
            "last_test_ok": self.last_test_ok,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if not include_private_fields:
            for field in ("agent_id", "owner_id", "url", "config_json", "file_path",
                          "last_test_at", "last_test_ok"):
                result.pop(field, None)
        return result
