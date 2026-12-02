"""Single-use browser authorization handoff for the human CLI identity."""

from __future__ import annotations

import datetime
import ipaddress
import re
import secrets
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from models.session import CliLoginGrant, PatToken
from services import session_service
from time_utils import utcnow

_PRIVATE_NETWORKS = tuple(ipaddress.ip_network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.1/32",
))
_STATE = re.compile(r"[0-9a-f]{32,128}\Z")
GRANT_TTL = datetime.timedelta(minutes=5)


class InvalidGrant(ValueError):
    pass


def validate_callback(value: str) -> str:
    if not isinstance(value, str) or len(value) > 512:
        raise ValueError("CLI 回调地址无效")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        address = ipaddress.ip_address(host) if host != "localhost" else None
        allowed = host == "localhost" or (
            isinstance(address, ipaddress.IPv4Address)
            and any(address in network for network in _PRIVATE_NETWORKS)
        )
        if (parsed.scheme != "http" or not allowed or not parsed.port
                or parsed.path != "/callback" or parsed.query or parsed.fragment
                or parsed.username or parsed.password):
            raise ValueError
    except (ValueError, AttributeError) as exc:
        raise ValueError("CLI 回调地址仅允许本机或 RFC1918 私网 HTTP /callback") from exc
    return value


def issue(db: Session, user_id: str, callback_url: str, state: str) -> str:
    validate_callback(callback_url)
    if not isinstance(state, str) or not _STATE.fullmatch(state):
        raise ValueError("CLI state 必须是 32–128 位十六进制随机值")
    code = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(CliLoginGrant(
        user_id=user_id, code_hash=session_service.hash_token(code),
        state_hash=session_service.hash_token(state), callback_url=callback_url,
        created_at=now, expires_at=now + GRANT_TTL,
    ))
    db.commit()
    return code


def redeem(db: Session, code: str, state: str) -> dict:
    if not isinstance(code, str) or len(code) > 128 or not isinstance(state, str):
        raise InvalidGrant("CLI 授权码无效或已过期")
    now = utcnow()
    grant = db.query(CliLoginGrant).filter(
        CliLoginGrant.code_hash == session_service.hash_token(code),
    ).with_for_update().first()
    if (not grant or grant.redeemed_at is not None or now >= grant.expires_at
            or grant.state_hash != session_service.hash_token(state)):
        db.rollback()
        raise InvalidGrant("CLI 授权码无效或已过期")

    from auth import get_user
    user = get_user(grant.user_id)
    if not user or not user.get("active", True) or user.get("must_change_password"):
        db.rollback()
        raise InvalidGrant("CLI 授权用户已不可用")

    pat = session_service.PAT_PREFIX + secrets.token_urlsafe(32)
    row = PatToken(
        name="AgentFlow CLI", user_id=grant.user_id,
        token_hash=session_service.hash_token(pat), scopes_json="[]",
        created_at=now, expires_at=now + datetime.timedelta(days=90),
    )
    grant.redeemed_at = now
    db.add(row)
    db.commit()
    return {"token": pat, "user_id": grant.user_id, "expires_at": row.expires_at.isoformat() + "Z"}
