"""Read-only, explainable suggestions. Execution still requires per-message consent."""
import re
from fastapi import HTTPException
from models.agent import Agent
from services.chat_agent_access import can_invoke_chat_agent

DOMAINS = (
    ('需求与目标', ('需求', '目标', '验收', '产品', '立项'), ('产品', '需求', '立项', '分析', '评测', '验收')),
    ('技术与架构', ('技术', '架构', '代码', '项目', '实现', '方案'), ('架构', '技术', '研发', '开发', '分析')),
    ('质量与风险', ('测试', '质量', '风险', '安全', '评审'), ('测试', '质量', '评测', '安全', '审查', '评审')),
    ('交互与设计', ('界面', '交互', '设计', 'ui', 'ux'), ('设计', '交互', '前端', '产品')),
)


def recommend(db, user, coordinator_id, content, context=''):
    coordinator = db.get(Agent, coordinator_id)
    workspace = user.get('workspace_id')
    if (not coordinator or coordinator.status in ('disabled', 'archived')
            or coordinator.workspace_id not in (None, workspace)
            or not can_invoke_chat_agent(db, coordinator, user, workspace)):
        raise HTTPException(404, 'Agent不可用')
    if content.lstrip().startswith('/') or not re.search(
            r'如何|怎么样|怎么看|觉得|是否|合理|建议|评估|评价|讨论|方案|对比|选择|意见|分析', content):
        return {'candidates': []}
    query = content.lower() + '\n' + context.lower()
    domains = [(label, roles) for label, cues, roles in DOMAINS if any(word in query for word in cues)]
    ranked = []
    for agent in db.query(Agent).filter(Agent.id != coordinator_id,
            Agent.status.notin_(('disabled', 'archived')),
            ((Agent.owner_id == user['id']) | (Agent.visibility == 'public')),
            (Agent.workspace_id.is_(None) | (Agent.workspace_id == workspace))).all():
        if not can_invoke_chat_agent(db, agent, user, workspace):
            continue
        profile = ' '.join(str(getattr(agent, field, '') or '') for field in
                           ('name', 'description', 'role_def')).lower()
        matches = [label for label, roles in domains if any(role in profile for role in roles)]
        if matches:
            ranked.append((len(matches), agent.id, {'id': agent.id, 'name': agent.name,
                'reason': '职责匹配：' + '、'.join(matches)}))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    return {'candidates': [row[2] for row in ranked[:3]]}
