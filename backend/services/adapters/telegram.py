"""Telegram Bot 适配器 — 第一个样板实现."""
import json
import hmac
import re
import urllib.request
from services.channel_adapter import ChannelAdapter, UniversalMessage, ChannelMeta
from services.channel_adapter import nonce_cache


class TelegramAdapter(ChannelAdapter):
    """Telegram Bot API adapter, verified with setWebhook's secret_token."""

    def check_connection(self, credentials: dict) -> None:
        token = credentials.get("bot_token", "")
        if not isinstance(token, str) or not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("Telegram bot_token 格式无效")
        try:
            request = urllib.request.Request(f"https://api.telegram.org/bot{token}/getMe")
            with urllib.request.urlopen(request, timeout=5) as response:
                data = json.loads(response.read(65536).decode("utf-8"))
            result = data.get("result") if isinstance(data, dict) else None
            if (data.get("ok") is not True or not isinstance(result, dict)
                    or result.get("is_bot") is not True or type(result.get("id")) is not int):
                raise ValueError("invalid bot response")
        except Exception:
            # Transport exceptions can contain the token embedded in the request URL.
            raise ValueError("Telegram 连接测试失败，请检查凭证和网络后重试") from None

    def validate_request(self, headers: dict, body: bytes, credentials: dict) -> bool:
        """Telegram has no body signature; require its configured webhook secret header."""
        headers = {str(key).lower(): value for key, value in (headers or {}).items()}
        secret = credentials.get("webhook_secret", "")
        supplied = headers.get("x-telegram-bot-api-secret-token", "")
        if (not isinstance(secret, str) or not secret or len(secret) > 256
                or not re.fullmatch(r"[A-Za-z0-9_-]+", secret)
                or not isinstance(supplied, str) or not supplied):
            return False
        return hmac.compare_digest(secret, supplied)

    def parse_message(self, raw: dict) -> UniversalMessage:
        """解析 Telegram Update JSON → UniversalMessage."""
        msg = raw.get("message", {})
        chat = msg.get("chat", {})
        text = msg.get("text", "")
        sender = msg.get("from", {})

        return UniversalMessage(
            content=text,
            sender_id=str(sender.get("id", "")),
            conversation_id=str(chat.get("id", "")),
        )

    def send_message(self, msg: UniversalMessage, credentials: dict, conversation_id: str) -> str:
        """通过 Telegram Bot API 发送消息."""
        token = credentials.get("bot_token", "")
        if not token:
            raise ValueError("Telegram bot_token 未配置")

        body = json.dumps({"chat_id": conversation_id, "text": msg.content, "parse_mode": "HTML"}).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        resp = urllib.request.urlopen(req, timeout=30)
        data = json.loads(resp.read().decode("utf-8"))
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API error: {data.get('description', '')}")
        return str(data["result"]["message_id"])

    def update_message(self, channel_message_id: str, new_content: str, credentials: dict) -> bool:
        """编辑已发送的消息."""
        token = credentials.get("bot_token", "")
        chat_id = credentials.get("_last_chat_id", "")
        if not token or not channel_message_id:
            return False
        try:
            body = json.dumps({"chat_id": chat_id or "0", "message_id": int(channel_message_id), "text": new_content, "parse_mode": "HTML"}).encode("utf-8")
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/editMessageText",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            resp = urllib.request.urlopen(req, timeout=10)
            return json.loads(resp.read().decode("utf-8")).get("ok", False)
        except Exception:
            return False

    def get_channel_info(self) -> ChannelMeta:
        return ChannelMeta(channel_type="telegram", display_name="Telegram", icon="📱")
