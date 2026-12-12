"""Personal QR login for enterprise bots. Do not retain provider access tokens."""
import json
import secrets
from http.client import HTTPSConnection
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException

from services.personal_channels import digest

PROVIDERS = ("feishu", "dingtalk")


def settings(provider, payload):
    origin = str(payload.get("public_origin") or "").strip().rstrip("/")
    if not origin:
        return {}
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path or parsed.query or parsed.fragment or len(origin) > 255
            or any(c.isspace() or c == "\\" for c in origin)):
        raise HTTPException(400, "请填写手机可访问的 HTTPS 域名，不含路径")
    result = {"public_origin": origin}
    if provider == "dingtalk":
        for field in ("app_id", "corp_id"):
            value = str(payload.get(field) or "").strip()
            if not value or len(value) > 128:
                raise HTTPException(400, "钉钉扫码需要 AppKey 和 CorpId")
            result[field] = value
    return result


def authorize(provider, cfg):
    state = provider + "-" + secrets.token_urlsafe(32)
    params = dict(client_id=cfg["app_id"], redirect_uri=cfg["public_origin"] + "/personal-oauth.html",
                  response_type="code", state=state)
    if provider == "feishu":
        url = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
    else:
        url = "https://login.dingtalk.com/oauth2/auth"
        params.update(scope="openid", prompt="consent")
    return state, url + "?" + urlencode(params)


def _request(method, url, **kwargs):
    resp = httpx.request(method, url, timeout=8, follow_redirects=False, **kwargs)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code", 0) not in (0, "0") or data.get("errcode"):
        raise ValueError("Provider refused OAuth")
    return data


def _staff_id(token, union):
    # This API puts its token in the query. Keep it out of HTTP client logs.
    conn = HTTPSConnection("oapi.dingtalk.com", timeout=8)
    try:
        path = "/topapi/user/getbyunionid?" + urlencode({"access_token": token})
        conn.request("POST", path, json.dumps({"unionid": union}).encode(), {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read())
        if response.status != 200 or data.get("errcode") != 0:
            raise ValueError("Not an enterprise member")
        return data["result"]["userid"]
    finally:
        conn.close()


def identify(provider, cfg, code):
    if provider == "feishu":
        base = "https://open.feishu.cn/open-apis/authen/"
        token = _request("POST", base+"v2/oauth/token", json={
            "grant_type":"authorization_code", "code":code, "client_id":cfg["app_id"],
            "client_secret":cfg["app_secret"], "redirect_uri":cfg["public_origin"]+"/personal-oauth.html"})
        info = _request("GET", base+"v1/user_info", headers={
            "Authorization":"Bearer "+token["access_token"]})["data"]
        tenant, uid = info["tenant_key"], info["open_id"]
        sender = digest(provider, tenant, uid)
    else:
        base = "https://api.dingtalk.com/v1.0/"
        app = {"appKey":cfg["app_id"], "appSecret":cfg["app_secret"]}
        token = _request("POST", base+"oauth2/userAccessToken", json={
            "clientId":cfg["app_id"], "clientSecret":cfg["app_secret"],
            "code":code, "grantType":"authorization_code"})
        info = _request("GET", base+"contact/users/me", headers={"x-acs-dingtalk-access-token":token["accessToken"]})
        access = _request("POST", base+"oauth2/accessToken", json=app)
        tenant = cfg["corp_id"]
        uid = _staff_id(access["accessToken"], info["unionId"])
        sender = digest(provider, tenant, "staff", uid)
    if not all(isinstance(s, str) and s.strip() for s in (uid, tenant)):
        raise ValueError("Missing external identity")
    label = str(info.get("name") or info.get("nick") or "扫码用户")[:60]
    return {"sender":sender, "label": f"{label} · 尾号 {uid[-4:]}"}
