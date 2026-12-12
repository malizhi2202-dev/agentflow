"""Personal WeChat iLink, self-binding and text messages only."""
import base64
import json
import secrets
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit

import httpx

from services.channel_adapter import ChannelAdapter, ChannelMeta, UniversalMessage
from services.oauth_provider import OAuthPollResult, OAuthStartResult

BASE = "https://ilinkai.weixin.qq.com"
APP = {"iLink-App-Id": "bot", "iLink-App-ClientVersion": str(0x020408)}


class SessionExpired(Exception):
    pass


def origin(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in (
        "ilinkai.weixin.qq.com", "ilinkai.wechat.com",
    ):
        raise ValueError("Unexpected WeChat server")
    return "https://" + parsed.netloc


def request_args(method, payload, credentials=None):
    headers = {**APP, "AuthorizationType": "ilink_bot_token",
               "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode()).decode()}
    base = BASE
    if credentials:
        base = origin(credentials["baseurl"])
        headers["Authorization"] = "Bearer " + credentials["bot_token"]
        payload = {**payload, "base_info": {"channel_version": "2.4.8", "bot_agent": "AgentFlow/1.0"}}
    return dict(url=f"{base}/ilink/bot/{method}", headers=headers, json=payload, follow_redirects=False)


def unpack(response):
    if response.status_code == 401:
        raise SessionExpired()
    response.raise_for_status()
    data = response.json()
    codes = (data.get("ret"), data.get("errcode"))
    if -14 in codes:
        raise SessionExpired()
    if any(codes):
        raise ValueError("WeChat request failed")
    return data


class WeChatOAuth:
    def start_oauth(self, app_config=None):
        self.base = BASE
        data = unpack(httpx.post(**request_args("get_bot_qrcode?bot_type=3", {"local_token_list": []}), timeout=10))
        self.ticket = data["qrcode"]
        if not self.ticket or not data["qrcode_img_content"]:
            raise ValueError("Missing QR code")
        return OAuthStartResult(data["qrcode_img_content"], secrets.token_urlsafe(32), 300)

    def poll_oauth(self, device_code, verify_code=None):
        # Keep the ticket and PIN out of HTTP client URL logs.
        query = {"qrcode": self.ticket}
        if verify_code:
            query["verify_code"] = verify_code
        conn = HTTPSConnection(urlsplit(self.base).hostname, timeout=12)
        try:
            conn.request("GET", "/ilink/bot/get_qrcode_status?" + urlencode(query), headers=APP)
            response = conn.getresponse()
            if response.status != 200:
                return OAuthPollResult("error", error_detail="微信暂时无法连接，请重试")
            data = json.loads(response.read())
        except TimeoutError:
            return OAuthPollResult("pending")
        finally:
            conn.close()
        status = data.get("status", "")
        if "need_verifycode" in status or status == "verify_code_failed":
            return OAuthPollResult("need_verifycode")
        if status == "scaned_but_redirect":
            self.base = origin("https://" + data["redirect_host"])
        elif status == "confirmed":
            creds = {key: data[key] for key in ("bot_token", "ilink_bot_id", "ilink_user_id")}
            if not all(isinstance(v, str) and v for v in creds.values()):
                raise ValueError("Incomplete credentials")
            creds["baseurl"] = origin(data.get("baseurl") or self.base)
            return OAuthPollResult("authorized", credentials=creds)
        elif status in ("expired", "verify_code_blocked"):
            return OAuthPollResult("expired")
        elif status == "binded_redirect":
            return OAuthPollResult("error", error_detail="该微信已经绑定，请检查现有渠道")
        elif status not in ("wait", "scaned"):
            return OAuthPollResult("error", error_detail="请在微信中检查授权后重新扫码")
        return OAuthPollResult("pending")


class WeChatAdapter(ChannelAdapter):
    def get_channel_info(self):
        return ChannelMeta("wechat", "微信", "💬")

    def check_connection(self, credentials):
        unpack(httpx.post(**request_args("getconfig", {"ilink_user_id": credentials["ilink_user_id"]},
                                         credentials), timeout=10))

    def parse_message(self, raw):
        if raw.get("message_type") != 1 or raw.get("group_id") or not raw.get("context_token"):
            return UniversalMessage("")
        sender = raw.get("from_user_id", "")
        text = "\n".join(item["text_item"]["text"] for item in raw.get("item_list") or []
                         if item.get("type") == 1 and (item.get("text_item") or {}).get("text"))
        return UniversalMessage(text, sender_id=sender, conversation_id=sender)

    def send_message(self, msg, credentials, conversation_id):
        sender, context = json.loads(conversation_id)
        if sender != credentials["ilink_user_id"] or not context:
            raise ValueError("Invalid WeChat reply target")
        client_id = secrets.token_hex(16)
        payload = {"msg": {
            "from_user_id": "", "to_user_id": sender, "client_id": client_id,
            "message_type": 2, "message_state": 2, "context_token": context,
            "item_list": [{"type": 1, "text_item": {"text": msg.content}}],
        }}
        unpack(httpx.post(**request_args("sendmessage", payload, credentials), timeout=15))
        return client_id
