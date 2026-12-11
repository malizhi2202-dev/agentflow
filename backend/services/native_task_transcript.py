"""Persist actual native task input/output; never reconstruct missing history."""
from models.conversation import Conversation
from models.message import Message
from time_utils import utcnow


def begin(db, run, item, agent):
    if run.conversation_id is not None:
        return
    conversation = Conversation(kind='direct', channel_type='task',
        agent_id=agent.id, owner_id=run.originator_id,
        workspace_id=item.workspace_id, project_id=item.project_id,
        title=f'任务 #{item.id} · {item.title}'[:256])
    db.add(conversation)
    db.flush()
    run.conversation_id = conversation.id
    # This is a platform task snapshot, not a newly authored human message.
    content = f'{item.title}\n\n{item.description or ""}'
    for offset in range(0,len(content),16000):
        db.add(Message(conversation_id=conversation.id, role='user',
            content=content[offset:offset+16000], status='done',
            decision_json={'source':'native_task_input','run_id':run.run_id,
                'task_id':item.id,'offset':offset}))


def append(db, run, *, text, sequence=None, final=False):
    if run.conversation_id is None or not text:
        return
    conversation = db.get(Conversation, run.conversation_id)
    if conversation is None:
        return
    terminal_status = {'succeeded':'done','failed':'error','cancelled':'cancelled'}.get(run.status,'done')
    if final:
        db.query(Message).filter_by(conversation_id=conversation.id,role='agent',status='processing').update(
            {'status':terminal_status},synchronize_session=False)
    for offset in range(0,len(text),16000):
        db.add(Message(conversation_id=conversation.id, role='agent', agent_id=run.agent_id,
            content=text[offset:offset+16000], status=terminal_status if final else 'processing',
            channel_message_id=f'native:{run.run_id}:{"final" if final else sequence}:{offset}',
            decision_json={'source':'native_task_result' if final else 'native_task_output',
                'run_id':run.run_id,'sequence':sequence,'final':final,'offset':offset}))
    conversation.updated_at = utcnow()
