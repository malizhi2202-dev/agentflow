"""Explicitly scoped maintenance for the user-approved workspace test reset.

Preview is the default. Apply requires the exact workspace name and writes a
local recovery snapshot before any deletion. Never disables foreign keys.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from database import engine
from sqlalchemy import MetaData, Table, and_, or_, select, text

parser = argparse.ArgumentParser()
parser.add_argument('--apply', action='store_true')
parser.add_argument('--workspace-name', required=True)
args = parser.parse_args()
assert args.workspace_name == 'ai协同工作区'
allowed = set('''projects work_items work_item_runs conversations messages memories
memory_spaces memory_space_entries memory_space_documents memory_space_document_chunks
memory_lineage memory_run_checkpoints l0_extraction_checkpoints memory_consolidation_cursors
promotion_reviews probe_evidence skill_drafts agent_memories agent_memory_space_mounts agent_rsi_memory_mounts
project_resources project_members project_knowledge_source_mounts project_file_operations
knowledge_sources knowledge_source_tags agent_knowledge_source_mounts
work_item_comments work_item_comment_reactions work_item_comment_attachments work_item_reactions
work_item_action_receipts work_item_label_links work_item_property_values work_item_status_events
work_item_subscriptions work_item_pins work_item_pull_requests work_item_run_leases
work_item_source_contexts work_item_source_context_object_intents task_group_bindings task_attachments
task_attachment_cleanups task_view_preferences conversation_attachment_cleanups conversation_attachments
conversation_members conversation_member_states conversation_agent_grants conversation_swarms
conversation_swarm_members chat_runs chat_events chat_draft_restores group_requests group_decisions
group_route_jobs group_routing_rules group_run_handoffs group_policies group_agent_model_grants
channel_outbound_deliveries rsi_memory_run_snapshots execution_events scheduler_queue inbox_items
session_metrics trace_spans metrics_raw human_approvals feedback requirement_specs
automation_runs automation_deliveries scene_runs scene_node_runs scene_node_tool_receipts
workspace_file_cleanups'''.split())
protected = ['agents', 'tools', 'teams', 'team_agent_members', 'team_members', 'app_users',
             'runtime_executors', 'runtime_registry', 'decision_models', 'workspace_members',
             'workspace_runtime_profiles', 'rsi_switches']

with engine.begin() as conn:
    workspace = conn.execute(text('select id,name from workspaces where name=:name'), {'name': args.workspace_name}).mappings().one()
    wid = workspace['id']
    assert wid == 3
    names = set(conn.execute(text('show tables')).scalars())
    meta = MetaData()
    tables = {name: Table(name, meta, autoload_with=conn) for name in sorted(allowed & names)}
    rows = {name: [dict(row) for row in conn.execute(select(table)).mappings()] for name, table in tables.items()}
    selected = {name: set() for name in tables}
    pks = {name: [col.name for col in table.primary_key] for name, table in tables.items()}
    assert all(pks.values()), 'Every cleanup table must have a primary key'
    def key(name, row): return tuple(row[col] for col in pks[name])
    def add(name, row):
        assert row.get('workspace_id') in (None, wid), f'Cross-workspace dependency in {name}'
        selected[name].add(key(name, row))
    roots = {'projects', 'work_items', 'conversations', 'memories', 'trace_spans', 'session_metrics',
             'feedback', 'requirement_specs', 'automation_runs', 'automation_deliveries', 'scene_runs', 'human_approvals'}
    for name in roots & tables.keys():
        for row in rows[name]:
            if row.get('workspace_id') == wid: add(name, row)
    aids = set(conn.execute(text('select id from agents where workspace_id=:wid'), {'wid': wid}).scalars())
    aliases = {'project_id': 'projects', 'project_id_snapshot': 'projects', 'work_item_id': 'work_items',
               'task_id': 'work_items', 'child_work_item_id': 'work_items', 'source_work_item_id': 'work_items',
               'conversation_id': 'conversations', 'group_id': 'conversations', 'source_conversation_id': 'conversations',
               'memory_space_id': 'memory_spaces', 'document_id': 'memory_space_documents',
               'knowledge_source_id': 'knowledge_sources', 'source_id': 'knowledge_sources',
               'memory_id': 'memories', 'source_run_id': 'work_item_runs', 'comment_id': 'work_item_comments',
               'agent_message_id': 'messages', 'chat_run_id': 'chat_runs', 'scene_run_id': 'scene_runs',
               'scene_node_run_id': 'scene_node_runs', 'swarm_id': 'conversation_swarms'}
    while True:
        before = sum(map(len, selected.values()))
        ids = {name: {row['id'] for row in rows[name] if key(name,row) in selected[name]} for name in tables if 'id' in tables[name].c}
        run_keys = {str(row['run_id']) for row in rows.get('work_item_runs', []) if key('work_item_runs',row) in selected['work_item_runs']}
        for name, table in tables.items():
            for row in rows[name]:
                if key(name,row) in selected[name]: continue
                linked = name == 'agent_memories' and row.get('agent_id') in aids
                for fk in table.foreign_key_constraints:
                    elements = list(fk.elements)
                    target = elements[0].column.table.name
                    if target not in selected: continue
                    linked |= any(key(target,parent) in selected[target] and all(row[e.parent.name] is not None and row[e.parent.name] == parent[e.column.name] for e in elements) for parent in rows[target])
                for col, target in aliases.items():
                    if col in row and row[col] in ids.get(target,set()) and not (col == 'source_id' and name != 'knowledge_source_tags'):
                        linked = True
                if name in {'execution_events','work_item_run_leases'} and str(row.get('run_id')) in run_keys: linked = True
                if name == 'memories' and row.get('workspace_id') is None:
                    evidence = json.loads(row.get('evidence_json') or '[]')
                    linked |= any(ev.get('ref') in {f'project:{pid}' for pid in ids.get('projects',set())} for ev in evidence if isinstance(ev,dict))
                if name == 'metrics_raw': linked |= row.get('entity_type') == 'project' and row.get('entity_id') in ids.get('projects',set())
                if linked: add(name,row)
        if before == sum(map(len, selected.values())): break
    snapshot = {name: [row for row in rows[name] if key(name,row) in selected[name]] for name in tables if selected[name]}
    counts = {name: len(items) for name,items in snapshot.items()}
    print(json.dumps({'workspace': dict(workspace), 'apply': args.apply, 'counts': counts}, ensure_ascii=False))
    if not args.apply: sys.exit(0)
    def stable(name):
        # Ignore live heartbeat fields; identity and all configuration remain protected.
        data = [dict(r) for r in conn.execute(text(f'select * from `{name}`')).mappings()]
        for row in data:
            for col in ('last_seen','updated_at','total_tokens_used','project_count','status'): row.pop(col,None)
        return hashlib.sha256(json.dumps(data,default=str,sort_keys=True).encode()).hexdigest()
    preserved = {name: stable(name) for name in protected if name in names}
    path = Path(__file__).resolve().parents[1] / 'backend/data/reset-backups' / datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    path.mkdir(parents=True)
    (path/'workspace-3.json').write_text(json.dumps(snapshot,default=str,ensure_ascii=False),encoding='utf-8')
    (path/'manifest.json').write_text(json.dumps({'workspace':dict(workspace),'counts':counts,'protected':preserved},ensure_ascii=False),encoding='utf-8')
    def predicate(name, row): return and_(*(tables[name].c[col] == row[col] for col in pks[name]))
    # Preserve business CHECK invariants; remove children before their parents.
    pending = dict(snapshot)
    while pending:
        progress = False
        for name,items in list(pending.items()):
            try:
                with conn.begin_nested():
                    for row in reversed(items): conn.execute(tables[name].delete().where(predicate(name,row)))
            except Exception as exc:
                if getattr(getattr(exc,'orig',None),'args',[None])[0] == 1451: continue
                raise
            del pending[name]; progress=True
        assert progress, f'Unresolved protected dependencies: {list(pending)}'
    assert all(stable(name)==digest for name,digest in preserved.items()), 'Protected configuration changed'
    print(json.dumps({'deleted':counts,'backup':str(path),'protected_unchanged':True},ensure_ascii=False))
