"""SQLAlchemy 数据库引擎与 session 管理."""
import os
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker, Session

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("必须配置 MySQL DATABASE_URL；数据库不提供嵌入式回退")
if make_url(DATABASE_URL).get_backend_name() != "mysql":
    raise RuntimeError("AgentFlow 仅支持 MySQL DATABASE_URL")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    # Shared by HTTP requests, background dispatch and fresh permission reads.
    pool_size=int(os.environ.get("AF_DB_POOL_SIZE", "12")),
    max_overflow=int(os.environ.get("AF_DB_MAX_OVERFLOW", "16")),
    pool_timeout=5,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """建表 + 应用未执行的 schema 迁移。

    迁移账本见 `migrations.py`：一行一版、幂等、失败即抛（旧实现是 5 段内联
    try/except + PRAGMA 探测，无账本、失败静默、不能可靠升级生产 schema）。
    """
    from models import Base

    from migrations import apply_migrations, ensure_work_item_source_context_parent_index
    # ORM create_all does not add indexes to existing tables. This FK support
    # index must exist before it attempts to create work_item_source_contexts;
    # the ledgered migration repeats the same idempotent operation below.
    conn = engine.raw_connection()
    try:
        ensure_work_item_source_context_parent_index(conn, "mysql")
        conn.commit()
    finally:
        conn.close()

    # On an existing installation, new ORM tables may reference columns added
    # by a pending migration (group_requests -> messages.sender_user_id is one
    # example).  Upgrade the ledgered schema before creating newly introduced
    # ORM tables.  A fresh installation has no legacy tables, so bootstrap it
    # with the ORM first and then apply idempotent migrations.
    existing = inspect(engine)
    upgrade_first = existing.has_table("schema_migrations") and existing.has_table("messages")
    if not upgrade_first:
        Base.metadata.create_all(bind=engine)
    conn = engine.raw_connection()
    try:
        applied = apply_migrations(conn, "mysql")
    finally:
        conn.close()
    if upgrade_first:
        Base.metadata.create_all(bind=engine)
    if applied:
        print(f"[migrate] 已应用 {len(applied)} 个迁移: {', '.join(applied)}")
    else:
        print("[migrate] 无待应用迁移")


def get_db() -> Session:
    """FastAPI 依赖注入：获取数据库 session。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
