#!/usr/bin/env python3
"""AgentFlow CLI: browser-approved login and user-scoped runtime reads."""

from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


def _service_url(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.netloc
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("服务地址必须是无用户凭据的 HTTP(S) 地址")
    return value.rstrip("/")


def _config_path() -> Path:
    configured = os.environ.get("AGENTFLOW_CLI_CONFIG")
    if configured:
        return Path(configured).expanduser()
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "agentflow" / "cli.json"


def _load_config() -> dict:
    path = _config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, OSError, ValueError):
        return {}


def _save_config(data: dict) -> None:
    path = _config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".cli-", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _post_json(url: str, payload: dict) -> dict:
    request = Request(url, data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as exc:
        raise ValueError(f"CLI 登录请求失败：HTTP {exc.code}") from None
    except URLError as exc:
        raise ValueError(f"CLI 登录请求失败：{exc.reason}") from None
    if not isinstance(data, dict):
        raise ValueError("CLI 登录响应格式无效")
    return data


def auth_login(*, api_url: str, app_url: str, no_browser: bool = False,
               callback_host: str = "127.0.0.1", timeout: int = 300) -> str:
    api_url = _service_url(api_url)
    app_url = _service_url(app_url)
    try:
        address = ipaddress.ip_address(callback_host)
        allowed = isinstance(address, ipaddress.IPv4Address) and (
            address == ipaddress.ip_address("127.0.0.1")
            or any(address in ipaddress.ip_network(network) for network in (
                "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
            ))
        )
        if not allowed:
            raise ValueError
    except ValueError as exc:
        raise ValueError("回调主机必须是本机或 RFC1918 私网 IPv4 地址") from exc
    state = secrets.token_hex(16)
    received: dict[str, str] = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query)
            code = query.get("code", [""])[0]
            returned_state = query.get("state", [""])[0]
            if (parsed.path != "/callback" or not code
                    or not hmac.compare_digest(returned_state, state)):
                self.send_error(400, "Invalid CLI callback")
                return
            received["code"] = code
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write("<p>已收到 AgentFlow CLI 授权，请返回终端。</p>".encode("utf-8"))

        def log_message(self, *_args):
            pass

    try:
        listener = HTTPServer((callback_host, 0), Callback)
    except OSError as exc:
        raise ValueError(f"无法监听 CLI 回调地址 {callback_host}：{exc}") from None
    with listener as server:
        callback_url = f"http://{callback_host}:{server.server_port}/callback"
        login_url = f"{app_url}/auth/cli?{urlencode({'callback_url': callback_url, 'state': state})}"
        print(f"在浏览器确认 CLI 授权：{login_url}", file=sys.stderr)
        if not no_browser:
            webbrowser.open(login_url)
        deadline = time.monotonic() + timeout
        while "code" not in received and time.monotonic() < deadline:
            server.timeout = min(0.5, max(0.01, deadline - time.monotonic()))
            server.handle_request()
    if "code" not in received:
        raise ValueError("等待浏览器授权超时")

    result = _post_json(f"{api_url}/api/auth/cli-grants/redeem",
                        {"code": received["code"], "state": state})
    token = result.get("token")
    if not isinstance(token, str) or not token.startswith("af_pat_"):
        raise ValueError("CLI 登录响应没有有效令牌")
    request = Request(f"{api_url}/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, timeout=15) as response:
            identity = json.load(response)
    except HTTPError as exc:
        raise ValueError(f"CLI 凭据验证失败：HTTP {exc.code}") from None
    if not isinstance(identity, dict) or identity.get("user", {}).get("id") != result.get("user_id"):
        raise ValueError("CLI 凭据身份验证失败")
    _save_config({"api_url": api_url, "app_url": app_url,
                  "token": token, "user_id": result["user_id"]})
    return str(result["user_id"])


def runtime_activity(runtime_id: int, *, base_url: str, token: str, output: str) -> str:
    base_url = _service_url(base_url)
    if not token:
        raise ValueError("请通过 AGENTFLOW_API_TOKEN 提供用户访问令牌")
    request = Request(
        f"{base_url.rstrip('/')}/api/runtimes/{runtime_id}/activity",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            rows = json.load(response)
    except HTTPError as exc:
        if exc.code == 401:
            raise ValueError("运行时活动请求失败：HTTP 401；请运行 agentflow_cli.py auth login 重新登录") from None
        raise ValueError(f"运行时活动请求失败：HTTP {exc.code}") from None
    except URLError as exc:
        raise ValueError(f"运行时活动请求失败：{exc.reason}") from None
    if not isinstance(rows, list) or any(
        not isinstance(row, dict)
        or type(row.get("hour")) is not int or not 0 <= row["hour"] <= 23
        or type(row.get("count")) is not int or row["count"] < 0
        for row in rows
    ):
        raise ValueError("运行时活动响应格式无效")
    if output == "json":
        return json.dumps(rows, ensure_ascii=False)
    return "\n".join(["HOUR  COUNT", *(
        f"{row['hour']:<4}  {row['count']}" for row in rows
    )])


def runtime_usage(runtime_id: int, *, base_url: str, token: str, output: str,
                  dimension: str, days: int, tz: str) -> str:
    base_url = _service_url(base_url)
    if not token:
        raise ValueError("请通过 AGENTFLOW_API_TOKEN 提供用户访问令牌")
    suffix = {"daily": "", "agent": "/by-agent", "hour": "/by-hour"}[dimension]
    request = Request(
        f"{base_url.rstrip('/')}/api/runtimes/{runtime_id}/usage{suffix}?"
        + urlencode({"days": days, "tz": tz}),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            rows = json.load(response)
    except HTTPError as exc:
        if exc.code == 401:
            raise ValueError("运行时用量请求失败：HTTP 401；请运行 agentflow_cli.py auth login 重新登录") from None
        raise ValueError(f"运行时用量请求失败：HTTP {exc.code}") from None
    except URLError as exc:
        raise ValueError(f"运行时用量请求失败：{exc.reason}") from None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("运行时用量响应格式无效")
    if output == "json":
        return json.dumps(rows, ensure_ascii=False)
    if dimension == "daily":
        header = "DATE        PROVIDER  MODEL  INPUT  OUTPUT  COST(USD)  UNCOSTED"
        lines = [f"{row.get('date', ''):<10}  {row.get('provider', ''):<8}  {row.get('model', '')}  "
                 f"{row.get('input_tokens', 0)}  {row.get('output_tokens', 0)}  "
                 f"{int(row.get('cost_usd_ticks', 0)) / 1e10:.4f}  "
                 f"{row.get('uncosted_input_tokens', 0) + row.get('uncosted_output_tokens', 0)}"
                 for row in rows]
    else:
        key = "agent_id" if dimension == "agent" else "hour"
        header = f"{key.upper()}  MODEL  INPUT  OUTPUT  RUNS  COST(USD)  UNCOSTED"
        lines = [f"{row.get(key, '')}  {row.get('model', '')}  {row.get('input_tokens', 0)}  "
                 f"{row.get('output_tokens', 0)}  {row.get('task_count', 0)}  "
                 f"{int(row.get('cost_usd_ticks', 0)) / 1e10:.4f}  "
                 f"{row.get('uncosted_input_tokens', 0) + row.get('uncosted_output_tokens', 0)}"
                 for row in rows]
    return "\n".join([header, *lines])


def project_request(method: str, path: str, *, base_url: str, token: str,
                    workspace_id: int, payload: dict | None = None):
    """Call a workspace-scoped project API using the caller's PAT identity."""
    base_url = _service_url(base_url)
    if not token:
        raise ValueError("请通过 AGENTFLOW_API_TOKEN 提供用户访问令牌")
    if type(workspace_id) is not int or workspace_id < 1:
        raise ValueError("workspace_id 必须是正整数")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "X-Workspace-ID": str(workspace_id)}
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(f"{base_url}{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:
            if response.status == 204:
                return None
            data = json.load(response)
    except HTTPError as exc:
        detail = ""
        try:
            error_data = json.loads(exc.read().decode("utf-8"))
            detail = error_data.get("detail", "") if isinstance(error_data, dict) else ""
        except (UnicodeDecodeError, ValueError):
            pass
        if exc.code == 401:
            raise ValueError("项目请求失败：HTTP 401；请运行 agentflow_cli.py auth login 重新登录") from None
        message = f"项目请求失败：HTTP {exc.code}"
        if isinstance(detail, str) and detail:
            message += f"；{detail}"
        raise ValueError(message) from None
    except URLError as exc:
        raise ValueError(f"项目请求失败：{exc.reason}") from None
    return data


def _project_workspace_id(value: str | None, saved: dict) -> int:
    raw = value or os.environ.get("AGENTFLOW_WORKSPACE_ID") or saved.get("workspace_id")
    try:
        workspace_id = int(raw)
    except (TypeError, ValueError):
        raise ValueError("项目命令需要 --workspace-id 或 AGENTFLOW_WORKSPACE_ID") from None
    if workspace_id < 1:
        raise ValueError("workspace_id 必须是正整数")
    return workspace_id


def _project_list(base_url: str, token: str, workspace_id: int,
                  status: str | None = None) -> list[dict]:
    query = ""
    if status:
        query = "?" + urlencode({"planning_status": status})
    result = project_request("GET", f"/api/projects{query}", base_url=base_url,
                             token=token, workspace_id=workspace_id)
    rows = result.get("projects") if isinstance(result, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("项目列表响应格式无效")
    return rows


def _project_task_counts(*, base_url: str, token: str, workspace_id: int) -> dict[int, tuple[int, int]]:
    """Return ACL-filtered all-status project task and terminal-task counts."""
    page_size = 500
    offset = 0
    expected_total = None
    counts: dict[int, list[int]] = {}
    while True:
        query = urlencode({"group_by": "project_status", "include_archived": "true",
                           "limit": str(page_size), "offset": str(offset)})
        result = project_request("GET", f"/api/tasks/groups?{query}", base_url=base_url,
                                 token=token, workspace_id=workspace_id)
        groups = result.get("groups") if isinstance(result, dict) else None
        group_total = result.get("group_total") if isinstance(result, dict) else None
        page_offset = result.get("offset") if isinstance(result, dict) else None
        if (not isinstance(groups, list) or any(not isinstance(group, dict) for group in groups)
                or type(group_total) is not int or group_total < 0
                or page_offset != offset):
            raise ValueError("项目任务计数响应格式无效")
        if expected_total is None:
            expected_total = group_total
        elif group_total != expected_total:
            raise ValueError("项目任务计数分页期间发生变化，请重试")
        if not groups and offset < group_total:
            raise ValueError("项目任务计数分页响应不完整")
        for group in groups:
            project_id = group.get("project_id")
            task_count = group.get("count")
            done = group.get("done")
            if (project_id is not None and (type(project_id) is not int or project_id < 1)) or (
                type(task_count) is not int or task_count < 0 or type(done) is not bool
            ):
                raise ValueError("项目任务计数行无效")
            if project_id is None:
                continue
            tally = counts.setdefault(project_id, [0, 0])
            tally[0] += task_count
            if done:
                tally[1] += task_count
        if offset + len(groups) >= group_total:
            break
        offset += len(groups)
    return {project_id: (values[0], values[1]) for project_id, values in counts.items()}


def _resolve_project_id(reference: str, *, base_url: str, token: str,
                        workspace_id: int) -> str:
    if reference.isdecimal():
        project_id = int(reference)
        if project_id < 1:
            raise ValueError("project_id 必须是正整数")
        return str(project_id)
    matches = [row for row in _project_list(base_url, token, workspace_id)
               if row.get("name") == reference]
    if not matches:
        raise ValueError(f"找不到项目：{reference}")
    if len(matches) > 1:
        raise ValueError(f"项目名称“{reference}”匹配多个项目，请使用数字 ID")
    project_id = matches[0].get("id")
    if type(project_id) is not int or project_id < 1:
        raise ValueError("项目列表响应缺少有效 ID")
    return str(project_id)


def project_list(*, base_url: str, token: str, workspace_id: int,
                 status: str | None, output: str) -> str:
    rows = _project_list(base_url, token, workspace_id, status)
    rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    if output == "json":
        task_counts = _project_task_counts(base_url=base_url, token=token,
                                           workspace_id=workspace_id) if rows else {}
        cli_rows = []
        for row in rows:
            cli_row = _project_cli_row(row)
            cli_row["issue_count"], cli_row["done_count"] = task_counts.get(row.get("id"), (0, 0))
            cli_rows.append(cli_row)
        return json.dumps(cli_rows, ensure_ascii=False)
    lines = ["ID  TITLE  STATUS  LEAD  CREATED"]
    for row in rows:
        lead = str(row.get("lead_name") or "")
        lead_kind = row.get("lead_kind")
        if lead and lead != "未设置" and lead_kind:
            lead = f"{lead_kind}:{lead}"
        elif (not lead or lead == "未设置") and lead_kind and row.get("lead_id"):
            lead = f"{lead_kind}:{row['lead_id']}"
        elif not lead or lead == "未设置":
            lead = ""
        created = str(row.get("created_at") or "")[:10]
        lines.append("  ".join((
            str(row.get("id", "")),
            str(row.get("name") or row.get("title") or ""),
            str(row.get("planning_status") or row.get("status") or ""),
            str(lead),
            created,
        )))
    return "\n".join(lines)


def _project_cli_row(row: dict) -> dict:
    """Expose Mutica-compatible project CLI aliases without losing native fields."""
    result = dict(row)
    if "name" in row and "title" not in result:
        result["title"] = row["name"]
    if "lead_kind" in row and "lead_type" not in result:
        result["lead_type"] = row["lead_kind"]
    resources = row.get("resources")
    if "resource_count" not in result and isinstance(resources, list):
        result["resource_count"] = len(resources)
    planning_status = row.get("planning_status")
    if planning_status is not None:
        if row.get("status") is not None:
            result["runtime_status"] = row["status"]
        result["status"] = planning_status
    return result


def project_get(reference: str, *, base_url: str, token: str,
                workspace_id: int, output: str) -> str:
    project_id = _resolve_project_id(reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    result = project_request("GET", f"/api/projects/{project_id}", base_url=base_url,
                             token=token, workspace_id=workspace_id)
    if not isinstance(result, dict):
        raise ValueError("项目详情响应格式无效")
    cli_row = _project_cli_row(result)
    resource_count = cli_row.get("resource_count")
    if type(resource_count) is int and resource_count > 0:
        print(f"{resource_count} 个资源已关联；运行 `agentflow project resource list {project_id}` 查看。",
              file=sys.stderr)
    if output == "json":
        task_counts = _project_task_counts(base_url=base_url, token=token,
                                           workspace_id=workspace_id)
        cli_row["issue_count"], cli_row["done_count"] = task_counts.get(result.get("id"), (0, 0))
        return json.dumps(cli_row, ensure_ascii=False)
    lead_kind = result.get("lead_kind") or result.get("lead_type")
    lead_id = result.get("lead_id")
    lead_name = result.get("lead_name")
    lead = ""
    if lead_kind and lead_id:
        lead = f"{lead_kind}:{lead_name if lead_name and lead_name != '未设置' else lead_id}"
    return "\n".join([
        "ID  TITLE  STATUS  LEAD  DESCRIPTION",
        "  ".join(str(value or "") for value in (
            cli_row.get("id"), cli_row.get("title"), cli_row.get("status"), lead,
            result.get("description"),
        )),
    ])


def _project_lead(value: str, *, base_url: str, token: str,
                  workspace_id: int) -> tuple[str, str]:
    raw = value.strip()
    if not raw:
        raise ValueError("负责人不能为空")

    kind, separator, reference = raw.partition(":")
    if separator and kind in {"user", "member", "agent", "team"}:
        if not reference.strip():
            raise ValueError("负责人类型前缀后必须填写 ID")
        return ("member" if kind == "user" else kind), reference.strip()

    # Names are resolved from the caller's workspace-member directory and the
    # Agent API's already-filtered visible set. The update API validates the
    # selected reference again before persisting it.
    query = raw.lstrip("@＠").strip()
    if not query:
        raise ValueError("负责人名称不能为空")
    try:
        member_result = project_request(
            "GET", f"/api/workspaces/{workspace_id}/members", base_url=base_url,
            token=token, workspace_id=workspace_id,
        )
        agent_result = project_request(
            "GET", "/api/agents", base_url=base_url,
            token=token, workspace_id=workspace_id,
        )
    except ValueError as exc:
        raise ValueError(f"负责人名称解析失败：{exc}") from None

    members = member_result.get("members") if isinstance(member_result, dict) else None
    agents = agent_result.get("agents") if isinstance(agent_result, dict) else None
    if not isinstance(members, list) or not isinstance(agents, list):
        raise ValueError("负责人名称解析失败：成员或 Agent 列表响应格式无效")

    candidates: list[dict[str, str]] = []
    for entity_kind, rows, id_field in (("member", members, "user_id"), ("agent", agents, "id")):
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("负责人名称解析失败：目录包含无效条目")
            identifier = row.get(id_field)
            if isinstance(identifier, bool) or not isinstance(identifier, (str, int)):
                raise ValueError("负责人名称解析失败：目录条目缺少有效 ID")
            identifier = str(identifier).strip()
            name = row.get("name")
            if not identifier or not isinstance(name, str) or not name.strip():
                raise ValueError("负责人名称解析失败：目录条目缺少有效名称或 ID")
            candidates.append({"kind": entity_kind, "id": identifier, "name": name.strip()})

    folded_query = query.casefold()
    id_matches = [candidate for candidate in candidates
                  if candidate["id"].casefold() == folded_query]
    exact_matches = [candidate for candidate in candidates
                     if candidate["name"].casefold() == folded_query]
    partial_matches = [candidate for candidate in candidates
                       if folded_query in candidate["name"].casefold()]
    for matches in (id_matches, exact_matches, partial_matches):
        if len(matches) == 1:
            candidate = matches[0]
            return candidate["kind"], candidate["id"]
        if len(matches) > 1:
            labels = ", ".join(
                f"{'成员' if candidate['kind'] == 'member' else 'Agent'}“{candidate['name']}”(ID: {candidate['id']})"
                for candidate in matches
            )
            typed_ids = "、".join(f"{candidate['kind']}:{candidate['id']}" for candidate in matches)
            raise ValueError(
                f"负责人“{query}”匹配多个对象：{labels}；请用 --lead <typed-id> 指定，如 {typed_ids}"
            )
    raise ValueError(f"负责人“{query}”未匹配到工作区成员或可见 Agent")


def project_update(reference: str, fields: dict, *, base_url: str, token: str,
                   workspace_id: int, output: str) -> str:
    if not fields:
        raise ValueError("没有可更新的字段；请使用 --title、--description、--status、--icon、--lead、--clear-lead、--start-date 或 --due-date")
    if fields.get("clear_lead") and "lead" in fields:
        raise ValueError("--lead 和 --clear-lead 不能同时使用")
    project_id = _resolve_project_id(reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    # Collect caller-visible counts before mutation so a count-query failure
    # cannot make an already-committed project update look unsuccessful.
    task_counts = (_project_task_counts(base_url=base_url, token=token,
                                        workspace_id=workspace_id)
                   if output == "json" else {})
    body = {}
    for source, target in (("title", "name"), ("description", "description"),
                           ("icon", "icon"), ("start_date", "start_date"),
                           ("due_date", "due_date")):
        if source in fields:
            body[target] = fields[source]
    if "status" in fields:
        body["planning_status"] = fields["status"]
    if fields.get("clear_lead"):
        body["lead_kind"], body["lead_id"] = None, None
    elif "lead" in fields:
        body["lead_kind"], body["lead_id"] = _project_lead(
            fields["lead"], base_url=base_url, token=token, workspace_id=workspace_id,
        )
    result = project_request("PUT", f"/api/projects/{project_id}", base_url=base_url,
                             token=token, workspace_id=workspace_id, payload=body)
    if not isinstance(result, dict):
        raise ValueError("项目更新响应格式无效")
    cli_result = _project_cli_row(result)
    if output == "json":
        cli_result["issue_count"], cli_result["done_count"] = task_counts.get(
            result.get("id"), (0, 0),
        )
        return json.dumps(cli_result, ensure_ascii=False)
    return (f"ID  TITLE  STATUS\n{result.get('id', '')}  "
            f"{cli_result.get('title', '')}  {cli_result.get('status', '')}")


def project_delete(reference: str, *, base_url: str, token: str,
                   workspace_id: int) -> str:
    project_id = _resolve_project_id(reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    project_request("DELETE", f"/api/projects/{project_id}", base_url=base_url,
                    token=token, workspace_id=workspace_id)
    return f"项目 {reference} 已删除"


def project_create(fields: dict, *, base_url: str, token: str,
                   workspace_id: int, output: str) -> str:
    title = fields.get("title", "").strip()
    if not title:
        raise ValueError("项目标题不能为空")
    body = {"name": title}
    for key in ("description", "icon", "start_date", "due_date"):
        if key in fields:
            body[key] = fields[key]
    if "status" in fields:
        body["planning_status"] = fields["status"]
    if "lead" in fields:
        body["lead_kind"], body["lead_id"] = _project_lead(
            fields["lead"], base_url=base_url, token=token, workspace_id=workspace_id,
        )
    repositories = []
    for repository in fields.get("repos", []):
        if not isinstance(repository, str):
            raise ValueError("仓库地址无效")
        repository = repository.strip()
        if repository:
            repositories.append(repository)
    if repositories:
        body["resources"] = [{"type": "github_repo", "url": url} for url in repositories]
    result = project_request("POST", "/api/projects", base_url=base_url,
                             token=token, workspace_id=workspace_id, payload=body)
    if not isinstance(result, dict):
        raise ValueError("项目创建响应格式无效")
    cli_row = _project_cli_row(result)
    cli_row.setdefault("issue_count", 0)
    cli_row.setdefault("done_count", 0)
    if output == "json":
        return json.dumps(cli_row, ensure_ascii=False)
    return f"ID  TITLE  STATUS\n{cli_row.get('id', '')}  {cli_row.get('title', '')}  {cli_row.get('status', '')}"


def _project_resources(project_id: str, *, base_url: str, token: str,
                       workspace_id: int) -> list[dict]:
    result = project_request("GET", f"/api/projects/{project_id}/resources", base_url=base_url,
                             token=token, workspace_id=workspace_id)
    rows = result.get("resources") if isinstance(result, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("项目资源列表响应格式无效")
    return rows


def _project_resource_cli_row(row: dict) -> dict:
    """Add Mutica-compatible typed refs while retaining AgentFlow's native fields."""
    result = dict(row)
    resource_type = row.get("resource_type") or row.get("type", "")
    result.setdefault("resource_type", resource_type)

    if resource_type == "github_repo":
        resource_ref = {"url": row.get("url", "")}
        for field in ("ref", "default_branch_hint"):
            value = row.get(field)
            if value not in (None, ""):
                resource_ref[field] = value
    elif resource_type == "local_directory":
        # The API intentionally returns an empty URL to viewers who cannot read
        # the path. Preserve that redaction in the alias and do not map an
        # AgentFlow executor ID to Mutica's distinct daemon ID.
        resource_ref = {
            "local_path": row.get("local_path", row.get("url", "")),
            "path_configured": bool(row.get("path_configured")),
        }
        if row.get("execution_mode") not in (None, "", "in_place"):
            resource_ref["execution_mode"] = row["execution_mode"]
    else:
        native_ref = row.get("resource_ref")
        resource_ref = dict(native_ref) if isinstance(native_ref, dict) else {}

    result["resource_ref"] = resource_ref
    return result


def _project_resource_ref_summary(row: dict) -> str:
    resource_type = row.get("resource_type") or row.get("type", "")
    if resource_type == "github_repo":
        url = row.get("url", "")
        ref = row.get("ref", "")
        return f"{url} @ {ref}" if url and ref else url
    if resource_type == "local_directory":
        path = row.get("local_path", row.get("url", ""))
        if path:
            return path
        if row.get("path_configured"):
            return "（本地路径不可见）"
        return ""
    native_ref = row.get("resource_ref")
    return json.dumps(native_ref, ensure_ascii=False, separators=(",", ":")) \
        if isinstance(native_ref, dict) else ""


def project_resource_add(reference: str, fields: dict, *, base_url: str, token: str,
                         workspace_id: int, output: str) -> str:
    resource_type = fields.get("type", "github_repo")
    raw_ref = fields.get("ref")
    typed_ref = None
    if isinstance(raw_ref, str) and raw_ref.lstrip().startswith(("{", "[")):
        try:
            typed_ref = json.loads(raw_ref)
        except json.JSONDecodeError as exc:
            raise ValueError(f"--ref 不是有效 JSON: {exc.msg}") from exc
        if not isinstance(typed_ref, dict):
            raise ValueError("--ref JSON 必须是资源引用对象")
    elif resource_type == "local_directory" and raw_ref is not None:
        raise ValueError("local_directory 的 --ref 必须是 JSON 资源引用对象")

    if resource_type == "github_repo":
        if typed_ref is not None:
            url = typed_ref.get("url", "")
            ref = typed_ref.get("ref", "")
            branch_hint = typed_ref.get("default_branch_hint", "")
            if not all(isinstance(value, str) for value in (url, ref, branch_hint)):
                raise ValueError("github_repo --ref 的 url/ref/default_branch_hint 必须是文本")
            url, ref, branch_hint = url.strip(), ref.strip(), branch_hint.strip()
        else:
            url = (fields.get("url") or "").strip()
            ref = fields.get("ref")
            branch_hint = fields.get("default_branch_hint")
        if not url:
            raise ValueError("Git 仓库资源需要 --url 或包含 url 的 JSON --ref")
        if fields.get("local_path") or fields.get("executor_id"):
            raise ValueError("Git 仓库不能设置本地目录或执行器参数")
        payload = {"type": resource_type, "url": url}
        if ref is not None:
            payload["ref"] = ref
        if branch_hint is not None:
            payload["default_branch_hint"] = branch_hint
    elif resource_type == "local_directory":
        if fields.get("url"):
            raise ValueError("本地目录不能设置 --url")
        if typed_ref is not None:
            local_path = typed_ref.get("local_path")
            executor_id = typed_ref.get("daemon_id")
            execution_mode = typed_ref.get("execution_mode") or "in_place"
            ref_label = typed_ref.get("label")
        else:
            local_path = fields.get("local_path")
            executor_id = fields.get("executor_id")
            execution_mode = fields.get("execution_mode") or "in_place"
            ref_label = None
        if not isinstance(local_path, str) or not local_path.strip():
            raise ValueError("本地目录需要 --local-path 或 JSON --ref.local_path")
        if not isinstance(executor_id, str) or not executor_id.strip():
            raise ValueError("本地目录需要 --daemon-id/--executor-id 或 JSON --ref.daemon_id")
        payload = {"type": resource_type, "local_path": local_path.strip(),
                   "executor_id": executor_id.strip(), "execution_mode": execution_mode}
        if fields.get("label") is None and isinstance(ref_label, str) and ref_label.strip():
            payload["label"] = ref_label.strip()
    else:
        raise ValueError(f"不支持的项目资源类型：{resource_type}")
    if fields.get("label") is not None:
        payload["label"] = fields["label"]
    project_id = _resolve_project_id(reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    result = project_request("POST", f"/api/projects/{project_id}/resources", base_url=base_url,
                             token=token, workspace_id=workspace_id, payload=payload)
    resource = result.get("resource") if isinstance(result, dict) else None
    if not isinstance(resource, dict):
        raise ValueError("项目资源创建响应格式无效")
    cli_resource = _project_resource_cli_row(resource)
    return json.dumps(cli_resource, ensure_ascii=False) if output == "json" else (
        "ID  TYPE  REF\n"
        f"{cli_resource.get('id', '')}  {cli_resource.get('resource_type', '')}  "
        f"{_project_resource_ref_summary(cli_resource)}")


def project_resource_list(reference: str, *, base_url: str, token: str,
                          workspace_id: int, output: str) -> str:
    project_id = _resolve_project_id(reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    rows = _project_resources(project_id, base_url=base_url, token=token,
                              workspace_id=workspace_id)
    rows = [_project_resource_cli_row(row) for row in rows]
    if output == "json":
        return json.dumps(rows, ensure_ascii=False)
    return "\n".join(["ID  TYPE  REF  LABEL", *(
        f"{row.get('id', '')}  {row.get('resource_type', '')}  "
        f"{_project_resource_ref_summary(row)}  {row.get('label') or ''}" for row in rows
    )])


def _resolve_project_resource_id(project_id: str, reference: str, *, base_url: str,
                                 token: str, workspace_id: int) -> str:
    if reference.isdecimal() and int(reference) > 0:
        return str(int(reference))
    matches = [row for row in _project_resources(project_id, base_url=base_url,
                                                  token=token, workspace_id=workspace_id)
               if row.get("url") == reference]
    if not matches:
        raise ValueError(f"找不到项目资源：{reference}")
    if len(matches) > 1:
        raise ValueError(f"资源“{reference}”匹配多个条目，请使用资源 ID")
    resource_id = matches[0].get("id")
    if type(resource_id) is not int or resource_id < 1:
        raise ValueError("项目资源列表响应缺少有效 ID")
    return str(resource_id)


def _resolve_project_resource(project_id: str, reference: str, *, base_url: str,
                              token: str, workspace_id: int) -> tuple[str, dict]:
    rows = _project_resources(project_id, base_url=base_url, token=token,
                              workspace_id=workspace_id)
    if reference.isdecimal() and int(reference) > 0:
        matches = [row for row in rows if str(row.get("id", "")) == str(int(reference))]
        if not matches:
            # Keep the numeric identifier and let the scoped mutation endpoint
            # preserve its 404 contract for missing or ACL-hidden resources.
            return str(int(reference)), {}
    else:
        matches = [row for row in rows if row.get("url") == reference]
    if not matches:
        raise ValueError(f"找不到项目资源：{reference}")
    if len(matches) > 1:
        raise ValueError(f"资源“{reference}”匹配多个条目，请使用资源 ID")
    resource = matches[0]
    resource_id = resource.get("id")
    if not str(resource_id or "").isdecimal() or int(resource_id) < 1:
        raise ValueError("项目资源列表响应缺少有效 ID")
    return str(int(resource_id)), resource


def project_resource_update(project_reference: str, resource_reference: str, fields: dict, *,
                            base_url: str, token: str, workspace_id: int,
                            output: str) -> str:
    if not fields:
        raise ValueError("请至少提供一个资源更新字段")
    raw_ref = fields.get("ref")
    typed_ref = None
    if isinstance(raw_ref, str) and raw_ref.lstrip().startswith(("{", "[")):
        try:
            typed_ref = json.loads(raw_ref)
        except json.JSONDecodeError as exc:
            raise ValueError(f"--ref 不是有效 JSON: {exc.msg}") from exc
        if not isinstance(typed_ref, dict):
            raise ValueError("--ref JSON 必须是资源引用对象")

    payload = {key: fields[key] for key in (
        "url", "local_path", "executor_id", "execution_mode", "ref", "default_branch_hint", "position"
    ) if key in fields and fields[key] is not None}
    ref_label = fields.get("ref_label")
    if typed_ref is not None:
        payload = {}
        if "local_path" in typed_ref or "daemon_id" in typed_ref:
            local_path = typed_ref.get("local_path")
            executor_id = typed_ref.get("daemon_id")
            execution_mode = typed_ref.get("execution_mode") or "in_place"
            ref_label = typed_ref.get("label")
            if not isinstance(local_path, str) or not local_path.strip():
                raise ValueError("local_directory --ref.local_path 必须是非空文本")
            if not isinstance(executor_id, str) or not executor_id.strip():
                raise ValueError("local_directory --ref.daemon_id 必须是非空文本")
            if not isinstance(execution_mode, str):
                raise ValueError("local_directory --ref.execution_mode 必须是文本")
            payload.update({"local_path": local_path.strip(),
                            "executor_id": executor_id.strip(),
                            "execution_mode": execution_mode})
        elif "url" in typed_ref:
            url = typed_ref.get("url")
            ref = typed_ref.get("ref", "")
            branch_hint = typed_ref.get("default_branch_hint", "")
            if not isinstance(url, str) or not url.strip():
                raise ValueError("github_repo --ref.url 必须是非空文本")
            if not isinstance(ref, str) or not isinstance(branch_hint, str):
                raise ValueError("github_repo --ref.ref/default_branch_hint 必须是文本")
            payload.update({"url": url.strip(), "ref": ref,
                            "default_branch_hint": branch_hint})
        else:
            raise ValueError("--ref JSON 必须包含 github_repo.url 或 local_directory.local_path/daemon_id")
        if fields.get("position") is not None:
            payload["position"] = fields["position"]
    project_id = _resolve_project_id(project_reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    resource_id, current_resource = _resolve_project_resource(
        project_id, resource_reference, base_url=base_url,
        token=token, workspace_id=workspace_id,
    )
    resource_type = current_resource.get("resource_type") or current_resource.get("type")
    if typed_ref is not None:
        typed_resource_type = (
            "local_directory" if "local_path" in typed_ref or "daemon_id" in typed_ref
            else "github_repo" if "url" in typed_ref else None
        )
        if typed_resource_type is None:
            raise ValueError("--ref JSON 必须包含 github_repo.url 或 local_directory.local_path/daemon_id")
        if resource_type is not None and typed_resource_type != resource_type:
            raise ValueError(f"--ref 资源类型与当前 {resource_type} 资源不匹配")
    else:
        local_fields = {"local_path", "executor_id", "ref_label", "execution_mode"}
        git_fields = {"url", "default_branch_hint"}
        if raw_ref is not None and resource_type not in (None, "github_repo"):
            raise ValueError(f"标量 --ref 仅适用于 github_repo，当前资源类型为 {resource_type}")
        if local_fields.intersection(fields) and resource_type not in (None, "local_directory"):
            raise ValueError(f"本地目录参数不适用于当前 {resource_type} 资源")
        if git_fields.intersection(fields) and resource_type not in (None, "github_repo"):
            raise ValueError(f"Git 仓库参数不适用于当前 {resource_type} 资源")
    if fields.get("clear_label"):
        payload["label"] = None
    elif fields.get("label") is not None:
        payload["label"] = fields["label"]
    elif isinstance(ref_label, str):
        payload["label"] = ref_label
    if not payload:
        raise ValueError("请至少提供一个资源更新字段")
    result = project_request("PUT", f"/api/projects/{project_id}/resources/{resource_id}",
                             base_url=base_url, token=token, workspace_id=workspace_id,
                             payload=payload)
    resource = result.get("resource") if isinstance(result, dict) else None
    if not isinstance(resource, dict):
        raise ValueError("项目资源更新响应格式无效")
    cli_resource = _project_resource_cli_row(resource)
    return json.dumps(cli_resource, ensure_ascii=False) if output == "json" else (
        "ID  TYPE  REF  LABEL\n"
        f"{cli_resource.get('id', '')}  {cli_resource.get('resource_type', '')}  "
        f"{_project_resource_ref_summary(cli_resource)}  {cli_resource.get('label') or ''}")


def project_resource_remove(project_reference: str, resource_reference: str, *,
                            base_url: str, token: str, workspace_id: int) -> str:
    project_id = _resolve_project_id(project_reference, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
    resource_id = _resolve_project_resource_id(project_id, resource_reference,
                                              base_url=base_url, token=token,
                                              workspace_id=workspace_id)
    project_request("DELETE", f"/api/projects/{project_id}/resources/{resource_id}",
                    base_url=base_url, token=token, workspace_id=workspace_id)
    return f"项目资源 {resource_reference} 已移除"


def issue_request(method: str, path: str, *, base_url: str, token: str,
                  workspace_id: int, payload: dict | None = None):
    """Call a task API with the caller's PAT and an explicit workspace."""
    base_url = _service_url(base_url)
    if not token:
        raise ValueError("请通过 AGENTFLOW_API_TOKEN 提供用户访问令牌")
    if type(workspace_id) is not int or workspace_id < 1:
        raise ValueError("workspace_id 必须是正整数")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
               "X-Workspace-ID": str(workspace_id)}
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(f"{base_url}{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:
            if response.status == 204:
                return None
            data = json.load(response)
    except HTTPError as exc:
        detail = ""
        try:
            error_data = json.loads(exc.read().decode("utf-8"))
            detail = error_data.get("detail", "") if isinstance(error_data, dict) else ""
        except (UnicodeDecodeError, ValueError):
            pass
        finally:
            exc.close()
        if exc.code == 401:
            raise ValueError("任务请求失败：HTTP 401；请运行 agentflow_cli.py auth login 重新登录") from None
        message = f"任务请求失败：HTTP {exc.code}"
        if isinstance(detail, str) and detail:
            message += f"；{detail}"
        raise ValueError(message) from None
    except URLError as exc:
        raise ValueError(f"任务请求失败：{exc.reason}") from None
    return data


def _issue_workspace_id(value: str | None, saved: dict) -> int:
    raw = value or os.environ.get("AGENTFLOW_WORKSPACE_ID") or saved.get("workspace_id")
    try:
        workspace_id = int(raw)
    except (TypeError, ValueError):
        raise ValueError("issue assign 需要 --workspace-id 或 AGENTFLOW_WORKSPACE_ID") from None
    if workspace_id < 1:
        raise ValueError("workspace_id 必须是正整数")
    return workspace_id


def _issue_actor_candidates(*, base_url: str, token: str, workspace_id: int) -> list[dict[str, str]]:
    directories = (
        (f"/api/workspaces/{workspace_id}/members", "members", "member", "user_id"),
        (f"/api/agents?{urlencode({'workspace_id': workspace_id})}", "agents", "agent", "id"),
        ("/api/teams", "teams", "team", "id"),
    )
    candidates: list[dict[str, str]] = []
    errors: list[str] = []
    for path, collection, kind, id_key in directories:
        try:
            response = issue_request("GET", path, base_url=base_url, token=token,
                                     workspace_id=workspace_id)
            rows = response.get(collection) if isinstance(response, dict) else None
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ValueError(f"{collection} 响应格式无效")
        except ValueError as exc:
            errors.append(str(exc))
            continue
        for row in rows:
            actor_id = row.get(id_key)
            if actor_id is None or str(actor_id).strip() == "":
                continue
            if kind == "agent" and row.get("status") in {"archived", "disabled"}:
                continue
            if kind == "team" and (row.get("status", "active") != "active" or not row.get("leader_agent_id")):
                continue
            candidates.append({"kind": kind, "id": str(actor_id),
                               "name": str(row.get("name") or actor_id)})
    if errors and len(errors) == len(directories):
        raise ValueError("无法读取工作区负责人目录：" + "; ".join(errors))
    return candidates


def _resolve_issue_assignee(reference: str, candidates: list[dict[str, str]], *, by_id: bool) -> dict[str, str]:
    value = reference.strip()
    if not value:
        raise ValueError("负责人不能为空")
    kind_filter = None
    if not by_id:
        lowered = value.lower()
        for prefix, kind in (("@member:", "member"), ("@user:", "member"),
                             ("@agent:", "agent"), ("@team:", "team"), ("@squad:", "team")):
            if lowered.startswith(prefix):
                kind_filter = kind
                value = value[len(prefix):].strip()
                break
    scoped = [candidate for candidate in candidates
              if kind_filter is None or candidate["kind"] == kind_filter]
    if by_id:
        matches = [candidate for candidate in scoped if candidate["id"].casefold() == value.casefold()]
    else:
        id_matches = [candidate for candidate in scoped
                      if candidate["id"].casefold() == value.casefold()]
        exact = [candidate for candidate in scoped
                 if candidate["name"].casefold() == value.casefold()]
        partial = [candidate for candidate in scoped
                   if value.casefold() in candidate["name"].casefold()]
        matches = id_matches or exact or partial
    if not matches:
        raise ValueError(f"找不到负责人：{value}")
    if len(matches) > 1:
        choices = ", ".join(f"{row['kind']} {row['name']} ({row['id']})" for row in matches)
        raise ValueError(f"负责人“{value}”匹配多个负责人：{choices}；请使用 --to-id 或类型前缀")
    return matches[0]


def issue_assign(task_id: int, *, base_url: str, token: str, workspace_id: int,
                 to: str | None, to_id: str | None, unassign: bool, no_start: bool,
                 expected_revision: int | None, output: str) -> str:
    if task_id < 1:
        raise ValueError("task_id 必须是正整数")
    if to is not None and to_id is not None:
        raise ValueError("--to 和 --to-id 不能同时使用")
    if unassign and (to is not None or to_id is not None):
        raise ValueError("--to/--to-id 和 --unassign 不能同时使用")
    if no_start and unassign:
        raise ValueError("--no-start 不能与 --unassign 同时使用")
    if not unassign and to is None and to_id is None:
        raise ValueError("请提供 --to <名称>、--to-id <ID> 或 --unassign")
    if expected_revision is not None and expected_revision < 1:
        raise ValueError("expected_revision 必须是正整数")
    payload: dict = {}
    if unassign:
        payload.update({"assignee_kind": None, "assignee_id": None})
    else:
        candidates = _issue_actor_candidates(base_url=base_url, token=token,
                                             workspace_id=workspace_id)
        assignee = _resolve_issue_assignee(to if to is not None else to_id or "",
                                           candidates, by_id=to_id is not None)
        payload.update({"assignee_kind": assignee["kind"], "assignee_id": assignee["id"]})
    if no_start:
        payload["start"] = False
    if expected_revision is not None:
        payload["expected_revision"] = expected_revision
    result = issue_request("POST", f"/api/tasks/{task_id}/assign", base_url=base_url,
                           token=token, workspace_id=workspace_id, payload=payload)
    if not isinstance(result, dict):
        raise ValueError("任务指派响应格式无效")
    if output == "json":
        return json.dumps(result, ensure_ascii=False)
    task = result.get("task") if isinstance(result.get("task"), dict) else {}
    owner = "未指派" if unassign else f"{payload['assignee_kind']}:{payload['assignee_id']}"
    return f"任务 {task.get('id', task_id)} 已指派给 {owner}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentFlow 命令行")
    commands = parser.add_subparsers(dest="resource", required=True)
    auth = commands.add_parser("auth", help="浏览器授权 CLI")
    auth_commands = auth.add_subparsers(dest="action", required=True)
    login = auth_commands.add_parser("login", help="登录并保存本机 PAT")
    login.add_argument("--api-url", default=os.environ.get("AGENTFLOW_API_URL", "http://127.0.0.1:8000"))
    login.add_argument("--app-url", default=os.environ.get("AGENTFLOW_APP_URL", "http://127.0.0.1:5173"))
    login.add_argument("--callback-host", default=os.environ.get("AGENTFLOW_CALLBACK_HOST", "127.0.0.1"))
    login.add_argument("--no-browser", action="store_true")
    issue = commands.add_parser("issue", help="任务操作")
    issue_commands = issue.add_subparsers(dest="action", required=True)
    issue_assign_parser = issue_commands.add_parser("assign", help="指派或取消指派任务")
    issue_assign_parser.add_argument("task_id", type=int, help="任务数字 ID")
    issue_assign_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    issue_assign_parser.add_argument("--to", help="负责人名称或 @member:/@agent:/@team: 类型限定名称")
    issue_assign_parser.add_argument("--to-id", help="负责人精确 ID")
    issue_assign_parser.add_argument("--unassign", action="store_true", help="取消当前指派")
    issue_assign_parser.add_argument("--no-start", action="store_true", help="保存指派但不派发运行")
    issue_assign_parser.add_argument("--expected-revision", type=int, help="任务当前 revision，防止覆盖并发修改")
    issue_assign_parser.add_argument("--output", choices=("table", "json"), default="json")
    runtime = commands.add_parser("runtime", help="运行时操作")
    runtime_commands = runtime.add_subparsers(dest="action", required=True)
    activity = runtime_commands.add_parser("activity", help="按本地小时查看任务启动次数")
    activity.add_argument("runtime_id", type=int)
    activity.add_argument("--output", choices=("table", "json"), default="table")
    usage = runtime_commands.add_parser("usage", help="按运行时查看远程任务 token 用量")
    usage.add_argument("runtime_id", type=int)
    usage.add_argument("--dimension", choices=("daily", "agent", "hour"), default="daily")
    usage.add_argument("--days", type=int, choices=range(1, 366), metavar="1-365", default=30)
    usage.add_argument("--tz", default="UTC")
    usage.add_argument("--output", choices=("table", "json"), default="table")
    project = commands.add_parser("project", help="项目操作")
    project_commands = project.add_subparsers(dest="action", required=True)
    project_create_parser = project_commands.add_parser("create", help="创建项目，可关联多个 Git 仓库")
    project_create_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_create_parser.add_argument("--title", required=True)
    project_create_parser.add_argument("--description")
    project_create_parser.add_argument("--status", choices=("planned", "in_progress", "paused", "completed", "cancelled"))
    project_create_parser.add_argument("--icon")
    project_create_parser.add_argument("--lead", help="成员或 Agent 名称，或 user:<id>、member:<id>、agent:<id>、team:<id>")
    project_create_parser.add_argument("--start-date")
    project_create_parser.add_argument("--due-date")
    project_create_parser.add_argument("--repo", action="append", default=[])
    project_create_parser.add_argument("--output", choices=("table", "json"), default="table")
    project_list_parser = project_commands.add_parser("list", help="列出工作区项目")
    project_list_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_list_parser.add_argument("--status", choices=("planned", "in_progress", "paused", "completed", "cancelled"))
    project_list_parser.add_argument("--output", choices=("table", "json"), default="table")
    project_get_parser = project_commands.add_parser("get", help="读取项目详情，可使用 ID 或唯一名称")
    project_get_parser.add_argument("project", help="项目数字 ID 或精确名称")
    project_get_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_get_parser.add_argument("--output", choices=("table", "json"), default="table")
    project_update_parser = project_commands.add_parser("update", help="更新项目资料")
    project_update_parser.add_argument("project", help="项目数字 ID 或精确名称")
    project_update_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_update_parser.add_argument("--title")
    project_update_parser.add_argument("--description")
    project_update_parser.add_argument("--status", choices=("planned", "in_progress", "paused", "completed", "cancelled"))
    project_update_parser.add_argument("--icon")
    project_update_parser.add_argument("--lead", help="成员或 Agent 名称，或 user:<id>、member:<id>、agent:<id>、team:<id>")
    project_update_parser.add_argument("--clear-lead", action="store_true", help="清除当前负责人")
    project_update_parser.add_argument("--start-date", help="YYYY-MM-DD；传空字符串可清除")
    project_update_parser.add_argument("--due-date", help="YYYY-MM-DD；传空字符串可清除")
    project_update_parser.add_argument("--output", choices=("table", "json"), default="table")
    project_status_parser = project_commands.add_parser("status", help="更改项目规划状态")
    project_status_parser.add_argument("project", help="项目数字 ID 或精确名称")
    project_status_parser.add_argument("status", choices=("planned", "in_progress", "paused", "completed", "cancelled"))
    project_status_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_status_parser.add_argument("--output", choices=("table", "json"), default="table")
    project_delete_parser = project_commands.add_parser("delete", help="删除项目")
    project_delete_parser.add_argument("project", help="项目数字 ID 或精确名称")
    project_delete_parser.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    project_resource = project_commands.add_parser("resource", help="管理项目资源")
    resource_commands = project_resource.add_subparsers(dest="resource_action", required=True)
    resource_add = resource_commands.add_parser("add", help="添加 Git 仓库或本地目录")
    resource_add.add_argument("project", help="项目数字 ID 或精确名称")
    resource_add.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    resource_add.add_argument("--type", choices=("github_repo", "local_directory"), default="github_repo")
    resource_add.add_argument("--url")
    resource_add.add_argument("--ref")
    resource_add.add_argument("--default-branch-hint")
    resource_add.add_argument("--local-path")
    resource_add.add_argument("--executor-id", "--daemon-id", dest="executor_id",
                              help="本地目录所属的 AgentFlow 执行器 ID（兼容 --daemon-id）")
    resource_add.add_argument("--execution-mode")
    resource_add.add_argument("--label")
    resource_add.add_argument("--output", choices=("table", "json"), default="table")
    resource_list = resource_commands.add_parser("list", help="列出项目资源")
    resource_list.add_argument("project", help="项目数字 ID 或精确名称")
    resource_list.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    resource_list.add_argument("--output", choices=("table", "json"), default="table")
    resource_update = resource_commands.add_parser("update", help="更新项目资源")
    resource_update.add_argument("project", help="项目数字 ID 或精确名称")
    resource_update.add_argument("resource_reference", help="资源数字 ID 或唯一 URL")
    resource_update.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    resource_update.add_argument("--ref")
    resource_update.add_argument("--url", help="更新 Git 仓库地址")
    resource_update.add_argument("--default-branch-hint")
    resource_update.add_argument("--local-path")
    resource_update.add_argument("--executor-id", "--daemon-id", dest="executor_id",
                                 help="更换本地目录绑定的执行器（兼容 --daemon-id）")
    resource_update.add_argument("--ref-label", help="本地目录引用标签（映射到资源标签）")
    resource_update.add_argument("--execution-mode", choices=("in_place", "worktree"))
    resource_update.add_argument("--label")
    resource_update.add_argument("--clear-label", action="store_true")
    resource_update.add_argument("--position", type=int)
    resource_update.add_argument("--output", choices=("table", "json"), default="table")
    resource_remove = resource_commands.add_parser("remove", help="移除项目资源")
    resource_remove.add_argument("project", help="项目数字 ID 或精确名称")
    resource_remove.add_argument("resource_reference", help="资源数字 ID 或唯一 URL")
    resource_remove.add_argument("--workspace-id", default=os.environ.get("AGENTFLOW_WORKSPACE_ID"))
    resource_remove.add_argument("--output", choices=("table", "json"), default="table")
    args = parser.parse_args(argv)
    if args.resource == "auth":
        try:
            user_id = auth_login(api_url=args.api_url, app_url=args.app_url,
                                 no_browser=args.no_browser, callback_host=args.callback_host)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"已登录为 {user_id}；凭据已保存到 {_config_path()}")
        return 0
    saved = _load_config()
    base_url = os.environ.get("AGENTFLOW_API_URL") or saved.get("api_url") or "http://127.0.0.1:8000"
    token = os.environ.get("AGENTFLOW_API_TOKEN") or (
        saved.get("token") if base_url == saved.get("api_url") else ""
    )
    if args.resource == "issue":
        try:
            workspace_id = _issue_workspace_id(args.workspace_id, saved)
            result = issue_assign(args.task_id, base_url=base_url, token=token or "",
                                  workspace_id=workspace_id, to=args.to, to_id=args.to_id,
                                  unassign=args.unassign, no_start=args.no_start,
                                  expected_revision=args.expected_revision, output=args.output)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(result)
        return 0
    if args.resource == "project":
        try:
            workspace_id = _project_workspace_id(args.workspace_id, saved)
            if args.action == "create":
                fields = {key: getattr(args, key) for key in (
                    "title", "description", "status", "icon", "lead", "start_date", "due_date"
                ) if getattr(args, key) is not None}
                fields["repos"] = args.repo
                result = project_create(fields, base_url=base_url, token=token or "",
                                        workspace_id=workspace_id, output=args.output)
            elif args.action == "list":
                result = project_list(base_url=base_url, token=token or "",
                                      workspace_id=workspace_id, status=args.status,
                                      output=args.output)
            elif args.action == "get":
                result = project_get(args.project, base_url=base_url, token=token or "",
                                     workspace_id=workspace_id, output=args.output)
            elif args.action == "status":
                result = project_update(args.project, {"status": args.status}, base_url=base_url,
                                        token=token or "", workspace_id=workspace_id,
                                        output=args.output)
            elif args.action == "update":
                fields = {key: getattr(args, key) for key in (
                    "title", "description", "status", "icon", "lead", "start_date", "due_date"
                ) if getattr(args, key) is not None}
                if args.clear_lead:
                    fields["clear_lead"] = True
                result = project_update(args.project, fields, base_url=base_url,
                                        token=token or "", workspace_id=workspace_id,
                                        output=args.output)
            elif args.action == "resource":
                if args.resource_action == "add":
                    fields = {key: getattr(args, key) for key in (
                        "type", "url", "ref", "default_branch_hint", "local_path",
                        "executor_id", "execution_mode", "label"
                    )}
                    result = project_resource_add(args.project, fields, base_url=base_url,
                                                  token=token or "", workspace_id=workspace_id,
                                                  output=args.output)
                elif args.resource_action == "list":
                    result = project_resource_list(args.project, base_url=base_url,
                                                   token=token or "", workspace_id=workspace_id,
                                                   output=args.output)
                elif args.resource_action == "update":
                    fields = {key: getattr(args, key) for key in (
                        "url", "ref", "default_branch_hint", "local_path", "executor_id", "ref_label",
                        "execution_mode", "label", "position"
                    ) if getattr(args, key) is not None}
                    if args.clear_label:
                        fields["clear_label"] = True
                    result = project_resource_update(args.project, args.resource_reference, fields,
                                                     base_url=base_url, token=token or "",
                                                     workspace_id=workspace_id,
                                                     output=args.output)
                else:
                    result = project_resource_remove(args.project, args.resource_reference,
                                                     base_url=base_url, token=token or "",
                                                     workspace_id=workspace_id)
            else:
                result = project_delete(args.project, base_url=base_url, token=token or "",
                                        workspace_id=workspace_id)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if args.action == "resource" and args.resource_action == "remove":
            print(result, file=sys.stderr)
        else:
            print(result)
        return 0
    if args.runtime_id < 1:
        parser.error("runtime_id 必须是正整数")
    try:
        if args.action == "usage":
            result = runtime_usage(args.runtime_id, base_url=base_url, token=token or "",
                                   output=args.output, dimension=args.dimension,
                                   days=args.days, tz=args.tz)
        else:
            result = runtime_activity(
                args.runtime_id,
                base_url=base_url, token=token or "", output=args.output,
            )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
