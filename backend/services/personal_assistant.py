"""Per-binding dialogue. Only IDs from live ACL-filtered lists can reach a business service."""
import datetime
import json
import re
import secrets
import time
from collections import Counter
from types import SimpleNamespace

from fastapi import BackgroundTasks, HTTPException

from auth import has_permission
from models.agent import Agent
from models.collab import WorkItem
from models.project import Project
from models.user import AppUser
from models.workspace import WorkspaceMember
from services import group_conversations as groups
from services.chat_agent_access import can_invoke_chat_agent
from services.conversation_access import can_invoke_group_agent, require_workspace_member
from services.encryption_service import decrypt, encrypt
from services.project_access import can_use_project
from services.contact_book import normalize, preferences


def actor_for(db, link):
    user = require_workspace_member(db, {"id": link.user_id, "workspace_id": link.workspace_id})
    if not link.enabled or user.get("must_change_password"):
        raise HTTPException(403, "请先在平台确认账号状态")
    return user


def task_query(db, user, project=None, mine=False, due=None):
    from routes.tasks_api import _filtered_task_query
    today = due == "today"
    if today:
        due = None
    query = _filtered_task_query(db, user, status=None, triage_state=None, assignee_kind=None,
        assignee_id=None, q_text=None, priority=None, priority_level=None, due=due,
        scheduled=False, properties=None, mine=mine, project_id=project, label_id=None,
        include_archived=False)
    if today:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        query = query.filter(WorkItem.due_date == now.date().isoformat())
    return query


def request_for(user):
    return SimpleNamespace(state=SimpleNamespace(user=user, workspace_user=user),
                           headers={}, client=SimpleNamespace(host="personal-channel"))


def numbered(rows):
    return "\n".join(f"{i}. {label}" for i, (_, label) in enumerate(rows, 1))


def clean(text):
    return " ".join(str(text).split())[:100]


class Dialogue:
    def __init__(self, db, link):
        self.db, self.link = db, link
        self.user = actor_for(db, link)
        self.state = json.loads(decrypt(link.state)) if link.state else {}
        self.nav = self.state.get("nav", {})
        self._preferences = None
        self.now = int(time.time())
        self.stack = [d for d in self.state.get("stack", []) if d["until"] > self.now]
        self.d = self.stack[-1] if self.stack else {}

    def save(self):
        self.link.state = encrypt(json.dumps({"stack": self.stack, "nav": self.nav},
            ensure_ascii=False)) if self.stack or self.nav else None
        self.db.flush()

    def suggest(self, text):
        """Use an explicitly configured personal route model only for unresolved intent."""
        from services.decision_inference import _eligible_models, _completion, _client
        options = self.menu()
        row = next((m for m in _eligible_models(self.db, self.user["id"])
                    if m.name.lower().replace(" ", "-") == "gpt-6-luna" and m.domain_id is None), None)
        if not row:
            return None
        try:
            with _client(timeout=3) as client:
                result = _completion(client, row, [
                    {"role": "system", "content": "仅识别操作意图，返回 JSON 对象 action 字段。"
                     "不确定时填空字符串。允许值为" + "、".join(options)},
                    {"role": "user", "content": text}], max_tokens=64)
            value = result.get("action")
            return value if value in options else None
        except Exception:
            return None

    def menu(self):
        actions = ["我的群", "发群消息", "查群消息", "查群成员", "我的任务", "项目进度",
                   "知识库", "记忆空间", "调用 Agent"]
        if has_permission(self.user, "project:write"):
            actions.append("创建任务")
        return actions

    def projects(self, write=False):
        from routes.projects_api import _filter_visible
        rows = _filter_visible(self.db.query(Project), self.user).order_by(Project.id).all()
        return [(p.id, p.name) for p in rows if not write or can_use_project(self.db, p, self.user)]

    def roster(self, group_id):
        rows = groups.list_members(self.db, group_id, self.user)
        people = dict(self.db.query(AppUser.id, AppUser.name).join(
            WorkspaceMember, WorkspaceMember.user_id == AppUser.id).filter(
            WorkspaceMember.workspace_id == self.user["workspace_id"], AppUser.active.is_(True),
            AppUser.id.in_([m["user_id"] for m in rows if m["user_id"]])).all())
        result = []
        for m in rows:
            uid = m["user_id"]
            if uid in people and uid != self.user["id"]:
                result.append((m["id"], people[uid] or uid, "成员", uid))
            elif m["agent_id"] and can_invoke_group_agent(self.db, group_id, m["agent_id"], self.user):
                a = self.db.get(Agent, m["agent_id"])
                result.append((m["id"], a.name, "Agent", a.description or ""))
        return result

    def aliases(self, field):
        if field not in ("group", "agent", "mention"):
            return {}
        if self._preferences is None:
            self._preferences = preferences(self.db, self.user)
        prefs = self._preferences
        if field == "mention":
            members = groups.list_members(self.db, self.d["group"], self.user)
            keys = {m["id"]: "user:" + m["user_id"] if m["user_id"] else "agent:" + str(m["agent_id"])
                    for m in members}
            return {i: prefs[key].alias for i, key in keys.items() if key in prefs and prefs[key].alias}
        return {int(key.split(":",1)[1]): pref.alias for key, pref in prefs.items()
                if key.startswith(field+":") and pref.alias}

    def resolve_name(self, field, name, choices):
        aliases = self.aliases(field)
        return [(i,n) for i,n in choices if normalize(name) in (
            normalize(n.rsplit(" · ",1)[0] if field == "mention" else n), normalize(aliases.get(i,""))) and name]

    def choices(self, field):
        if field == "group":
            return [(g["id"], g["title"]) for g in groups.list_groups(self.db, self.user)]
        if field == "project":
            return self.projects(self.d["op"] == "create")
        if field == "agent":
            return [(a.id, a.name) for a in self.db.query(Agent).filter(
                Agent.status.notin_(["disabled", "archived"])).order_by(Agent.id)
                if can_invoke_chat_agent(self.db, a, self.user, self.user["workspace_id"])
                and a.workspace_id in (None, self.user["workspace_id"])]
        if field == "mention":
            return [(-1, "不提及"), (0, "所有人")] + [
                (i, f"{name} · {kind}") for i, name, kind, _ in self.roster(self.d["group"])]
        return []

    def start(self, op, **values):
        if len(self.stack) >= 5:
            return "已有 5 件待处理事项，请回复「继续」或「取消」。"
        self.d = dict(op=op, until=self.now + 1800, **values)
        self.stack.append(self.d)
        return self.prompt()

    def finish(self, result):
        self.stack.pop()
        self.d = self.stack[-1] if self.stack else {}
        self.save()
        return result + ("\n还有未完成的操作，回复「继续」查看。" if self.stack else "")

    def prompt(self):
        d = self.d
        op = d["op"]
        fields = {"send": ["group", "mention", "body"], "history": ["group"], "members": ["group"],
                  "progress": ["project"], "create": ["project", "body"], "agent": ["agent", "body"]}[op]
        labels = {}
        for field in fields:
            if field == "body":
                if not d.get(field):
                    d["step"] = field
                    return {"send": "想在群里说什么？", "create": "任务标题是什么？",
                            "agent": "要交给 Agent 什么指令？"}[op]
                continue
            choices = self.choices(field)
            if field in d:
                name = dict(choices).get(d[field])
                if name is None or name != d.get(field + "_name"):
                    return self.finish("对象或权限已经变化，操作已取消。请重新选择。")
                labels[field] = clean(name) + (f" #{d[field]}" if d[field] > 0 else "")
                continue
            if not choices:
                return self.finish("当前工作区没有可选对象。")
            hint = d.pop(field + "_hint", "").strip()
            if hint:
                matches = self.resolve_name(field, hint, choices)
                if len(matches) == 1:
                    d[field], d[field + "_name"] = matches[0]
                    return self.prompt()
            d["step"] = field
            keyword = d.get("filter", "")
            if keyword:
                choices = [(i, n) for i, n in choices if keyword.lower() in n.lower()]
            if not choices:
                d.pop("filter", None)
                return "没有匹配项，请换个关键词或回复「继续」查看全部。"
            offset = d.get("offset", 0)
            if offset >= len(choices):
                offset = d["offset"] = 0
            page = choices[offset:offset+10]
            d["page"] = page
            title = {"group": "选择群聊", "project": "选择项目", "agent": "选择 Agent",
                     "mention": f"「{labels.get('group')}」要 @谁？"}[field]
            rows = [(i, clean(n) + (f"  #{i}" if i > 0 else "")) for i, n in page]
            return title + "\n" + numbered(rows) + "\n回复序号或名称" + (
                " · 下一页 · 搜索 名称" if len(choices) > 10 else "")
        if op == "history":
            msgs = groups.list_group_messages(self.db, d["group"], self.user, limit=8)["messages"]
            return self.finish(labels["group"] + " · 最近消息\n" + ("\n".join(
                f"{m.get('sender_user_id') or 'Agent'} · {clean(m['content'])}" for m in msgs) or "暂无消息"))
        if op == "members":
            return self.finish(labels["group"] + " · 可提及对象\n" + ("\n".join(
                f"{clean(n)} · {k} #{i}" for i, n, k, _ in self.roster(d["group"])) or "暂无其他成员"))
        if op == "progress":
            q = task_query(self.db, self.user, d["project"])
            counts = Counter(r.status for r in q.with_entities(WorkItem.status).all())
            return self.finish(labels["project"] + " · 可见任务\n" + (
                " · ".join(f"{k} {v}" for k, v in counts.items()) or "暂无任务"))
        if op == "create" and not has_permission(self.user, "project:write"):
            return self.finish("没有创建任务的权限。")
        title = {"send": "发送群消息", "create": "创建任务", "agent": "调用 Agent"}[op]
        d["step"] = "confirm"
        d["confirm"] = secrets.token_hex(2).upper()
        d["confirm_until"] = self.now + 300
        return f"{title} · {' / '.join(labels.values())}\n{d['body']}\n回复「确认 {d['confirm']}」执行，或回复「改成 …」「取消」。"

    def execute(self, code):
        d = self.d
        if code != d.get("confirm") or self.now >= d.get("confirm_until", 0):
            return "确认码不匹配或已过期，请重新核对。\n" + self.prompt()
        # Regenerate the preview from live grants and compare the selected IDs and labels.
        preview = self.prompt()
        if self.d is not d or d["step"] != "confirm":
            return preview
        self.finish("")
        if d["op"] == "send":
            result, _ = groups.send_group_message(self.db, d["group"], self.user, {
                "client_message_id": secrets.token_hex(16), "content": d["body"],
                "mentions": [d["mention"]] if d["mention"] > 0 else [], "mention_all": d["mention"] == 0})
            return f"已发送至「{clean(d['group_name'])}」。" + result.get("dispatch_notice", "")
        if d["op"] == "create":
            from routes.tasks_api import create_task
            result = create_task({"title": d["body"], "project_id": d["project"]},
                                 request_for(self.user), BackgroundTasks(), self.db)
            return f"已创建任务 #{result['task']['id']} · {clean(d['body'])}"
        from routes.chat_api import send_chat_message
        result = send_chat_message(d["agent"], {"content": d["body"], "async": True},
                                   request_for(self.user), self.db)
        return f"已提交给 {clean(d['agent_name'])}，请在对话中心查看结果。"

    def handle(self, text):
        t = text.strip().lstrip("/").strip()
        if not t or len(t) > 1200:
            return "请输入 1 至 1200 字。"
        d = self.d
        if self.nav and self.nav.get("until", 0) > self.now and t.isdigit() and len(t) <= 2:
            actions = self.nav["actions"]
            if not 1 <= int(t) <= len(actions):
                return "请回复菜单里的序号或功能名称。"
            t = actions[int(t)-1]
        self.nav = {}
        if t in ("取消", "算了", "退出"):
            return self.finish("已取消当前操作。") if d else "没有待处理操作。"
        if t == "继续":
            return self.prompt() if d else "没有待处理操作，回复「菜单」查看功能。"
        if re.search(r"^(菜单|帮助|你好|.*能做什么|.*能干什么|.*能查什么|.*有哪些功能|.*有什么功能)[？?]?$", t):
            self.nav = {"actions": self.menu(), "until": self.now+300}
            return "可以直接说需求，或回复序号\n" + numbered(list(enumerate(self.menu()))) + (
                "\n回复「继续」返回上一步。" if d else "")
        if t.startswith("确认"):
            if not d or d.get("step") != "confirm":
                return "当前没有可确认的操作，请重新发起。"
            return self.execute(t[2:].strip().upper())
        if d and t in ("上一步", "返回", "换群", "换人", "换项目"):
            fields = {"send": ["group", "mention", "body"], "create": ["project", "body"],
                      "agent": ["agent", "body"]}.get(d["op"], [d["step"]])
            step = d["step"]
            previous = fields[-1] if step == "confirm" else fields[max(0, fields.index(step)-1)]
            target = {"换群": "group", "换人": "mention", "换项目": "project"}.get(t, previous)
            if target in fields:
                d.pop(target, None)
                if target == "group":
                    d.pop("mention", None)
                d.pop("filter", None)
                d.pop("offset", None)
            return self.prompt()
        if d and t.startswith(("改成", "改为", "修改内容")) and d["op"] in ("send", "create", "agent"):
            d["body"] = re.sub(r"^(改成|改为|修改内容)[：: ]*", "", t)
            return self.prompt()
        if d and d["step"] in ("group", "project", "agent", "mention"):
            field = d["step"]
            if t in ("下一页", "上一页") or t.startswith("搜索 "):
                if t.startswith("搜索 "):
                    d.update(filter=t[3:].strip(), offset=0)
                else:
                    d["offset"] = max(0, d.get("offset", 0) + (10 if t == "下一页" else -10))
                return self.prompt()
            page = d.get("page", [])
            choice = re.fullmatch(r"第?([0-9]{1,3}|[一二三四五六七八九十])个?(?:[，, ]+(.*))?", t)
            if choice:
                index = int(choice[1]) if choice[1].isdigit() else "一二三四五六七八九十".index(choice[1])+1
                if not 1 <= index <= len(page):
                    return "请回复列表中的序号。"
                selected = [page[index-1]]
                if choice[2] and d["op"] in ("send", "create", "agent"):
                    d["body"] = choice[2]
            else:
                name = re.sub(r"^(那就|就选|选|提及|选择)?\s*[@＠]?", "", t).split("，")[0].strip()
                name = {"全员":"所有人", "全成员":"所有人", "全体成员":"所有人", "不用":"不提及"}.get(name, name)
                selected = self.resolve_name(field, name, self.choices(field))
                if len(selected) == 1 and "，" in t and field == "mention":
                    d["body"] = t.split("，", 1)[1]
            if len(selected) == 1:
                d[field], d[field + "_name"] = selected[0]
                d.pop("filter", None)
                d.pop("offset", None)
                return self.prompt()
        if d.get("step") == "body" and not re.search(r"^(先|查|帮我查|看看|查看|我的群|我的任务|有哪些|这个群)", t):
            d["body"] = t
            return self.prompt()
        if not d and len(t) <= 300:
            for field in ("agent", "group"):
                aliases = self.aliases(field)
                spoken = re.match(r"^[@＠]?([^，, ：:]+)[，, ：:]+(.+)$", t)
                if not spoken or normalize(spoken[1]) not in map(normalize, aliases.values()):
                    continue
                choices = self.choices(field)
                if len(self.resolve_name(field, spoken[1], choices)) != 1:
                    continue
                if field == "agent":
                    return self.start("agent", agent_hint=spoken[1], body=spoken[2])
                at = re.match(r"^[@＠]([^，, ：:]+)[，, ：:]+(.+)$", spoken[2])
                return self.start("send", group_hint=spoken[1], mention_hint=at[1] if at else "",
                                  body=at[2] if at else spoken[2])
        if re.search(r"有哪些群|什么群|我的群|群列表|加入了哪些群", t):
            return "我的群聊\n" + ("\n".join(f"{clean(n)} #{i}" for i,n in self.choices("group")) or "暂未加入群聊")
        if re.search(r"有哪些项目|我的项目|项目列表", t):
            return "可见项目\n" + ("\n".join(clean(n) for _, n in self.projects()) or "暂无项目")
        if "知识库" in t:
            from routes.acl_api import list_workspace_knowledge_sources
            rows = list_workspace_knowledge_sources(None, self.user, self.db)["sources"]
            return "可见知识源\n" + ("\n".join(clean(r["name"]) for r in rows[:25]) or "暂无知识源")
        if "记忆空间" in t:
            from models.memory_space import MemorySpace
            from routes.agent_knowledge_api import _can_use_memory_space
            rows = self.db.query(MemorySpace).join(Project).filter(Project.workspace_id == self.user["workspace_id"])
            return "可见记忆空间\n" + ("\n".join(clean(r.name) for r in rows if
                _can_use_memory_space(self.db, r, self.user)) or "暂无记忆空间")
        if re.search(r"(创建|新建|添加).{0,4}任务", t):
            if not has_permission(self.user, "project:write"):
                return "没有创建任务的权限。"
            return self.start("create", body=t.split("任务", 1)[1].lstrip(" ，：:"))
        if t == "任务" or ("任务" in t and re.search(r"我的|今天|今日|查|哪些|逾期|进度", t)):
            due = "overdue" if "逾期" in t else "today" if re.search("今天|今日", t) else None
            rows = task_query(self.db, self.user, mine=True, due=due).order_by(WorkItem.updated_at.desc()).limit(12)
            return "我的任务\n" + ("\n".join(f"#{r.id} {clean(r.title)} · {r.status}" for r in rows) or "暂无匹配任务")
        if ("项目" in t and "进度" in t) or t == "项目":
            names = [name for _, name in self.projects() if name in t]
            return self.start("progress", project_hint=names[0] if len(names)==1 else "")
        if "进度" in t and not d:
            self.nav = {"actions": ["项目进度", "任务进度"], "until": self.now+300}
            return "想查哪种进度？\n1. 项目进度\n2. 任务进度"
        if "群" in t or (d.get("group") and re.search("成员|有哪些人", t)):
            matches = [(i,n) for i,n in self.choices("group") if n and n in t]
            hint = matches[0][1] if len(matches) == 1 else ""
            if re.search("群成员|有哪些人|有谁|群里谁|群里有谁", t):
                return self.start("members", group_hint=hint or d.get("group_name", ""))
            if re.search("聊了|查看群|查群消息|群记录|聊天记录", t):
                return self.start("history", group_hint=hint or d.get("group_name", ""))
            if re.search("发|通知|告诉|@|＠|转达", t):
                at = re.search(r"[@＠]([^ ，,：:]+)", t.replace(hint, ""))
                body = re.split(r"[，,：:]", t, maxsplit=1)
                content = body[1].strip() if len(body) > 1 else ""
                if not hint and not content and "群" in t:
                    content = re.sub(r"^(?:帮我)?(?:给|向|在)?[^，。]*?群(?:里)?(?:发送|发|通知)(?:一条|个)?(?:消息)?[ ：:]*", "", t)
                    if content == t:
                        content = ""
                if hint and not content:
                    content = t.split(at[0] if at else hint, 1)[-1].strip(" 里，：")
                    if re.fullmatch(r"(发|发个|发送|发一条)?(消息)?", content):
                        content = ""
                return self.start("send", group_hint=hint, mention_hint=at[1] if at else "", body=content)
        if d.get("step") == "mention" and re.search("agent|智能体|后端|前端|测试", t, re.I):
            keywords = re.findall("后端|前端|测试|研发|架构|产品|设计", t)
            matches = [(i, n + " · Agent") for i,n,k,desc in self.roster(d["group"])
                       if k == "Agent" and (not keywords or any(w in n+desc for w in keywords))]
            if matches:
                d["page"] = matches
                return "请选择群内 Agent\n" + numbered(matches)
            return "没有匹配的群内 Agent，回复「继续」查看全部。"
        if re.search("调用 ?agent|找个 ?agent|让.{1,20}agent|^@|^＠", t, re.I):
            names = [n for _,n in self.choices("agent") if n in t]
            hint = names[0] if len(names) == 1 else ""
            return self.start("agent", agent_hint=hint, body=t.split(hint,1)[1].strip(" ，:：") if hint else "")
        if t in ("群聊", "发群消息"):
            return self.start("send")
        if d.get("step") == "body":
            d["body"] = t
            return self.prompt()
        if d:
            return "没有执行操作。回复「继续」重看选项，或回复「取消」。"
        if t in ("帮我发个消息", "发送消息", "发个消息", "发消息"):
            self.nav = {"actions": ["发群消息", "调用 Agent"], "until": self.now+300}
            return "想把消息发到哪里？\n1. 群聊（可以 @成员或 Agent）\n2. 单独发给 Agent"
        suggestion = self.suggest(t)
        if suggestion:
            self.nav = {"actions": [suggestion], "until": self.now+300}
            return f"你想要「{suggestion}」吗？回复 1 继续，或说「菜单」查看其他功能。"
        return "想查询还是操作？可以说「我的任务」「发群消息」「创建任务」「调用 Agent」，或回复「菜单」。"
