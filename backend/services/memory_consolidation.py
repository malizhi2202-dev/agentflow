"""Conservative automatic evidence grouping; human review controls activation."""
import hashlib
import json
from collections import defaultdict
from models.rsi import Memory
from models.memory_pipeline import MemoryLineage
from services import rsi_service
from services.memory_source_access import source_is_readable


def run_once(db, max_groups=5, *, generator=None):
    from services.l0_llm_extractor import configured
    if generator is not None or configured():
        from services.memory_semantic_consolidation import run_once as semantic_run
        return semantic_run(db, generator=generator)
    rsi_service.assert_category_running(db, 'memory')
    groups = defaultdict(list)
    rows = db.query(Memory).filter(Memory.layer.in_(('L1','L2')), Memory.life_status == 'active',
        Memory.status.in_(('confounded','promoted'))).order_by(Memory.id.desc()).limit(500).all()
    for memory in rows:
        if memory.pollution_flagged or (memory.quarantine_until and memory.quarantine_until > rsi_service._now()):
            continue
        if not memory.cue.strip() or (memory.layer == 'L2' and memory.status != 'promoted'):
            continue
        if not source_is_readable(db, memory.owner_id, conversation_id=memory.source_conversation_id,
                run_id=memory.source_run_id, source_ref=memory.source_ref):
            continue
        key = (memory.layer, memory.owner_id, memory.workspace_id, memory.project_id,
               memory.domain, memory.kind, ' '.join(memory.cue.split()).casefold())
        groups[key].append(memory)
    created = 0
    for key, parents in groups.items():
        parents = sorted(parents, key=lambda m:m.id)[-20:]
        sources = {json.dumps([m.source_ref, m.source_context_json], sort_keys=True) for m in parents}
        if len(sources) < 2:
            continue
        target = 'L2' if key[0] == 'L1' else 'L3'
        digest = hashlib.sha256(json.dumps([target, [m.id for m in parents]]).encode()).hexdigest()
        if db.query(Memory.id).filter_by(derivation_key=digest).first():
            continue
        with db.begin_nested():
            result = rsi_service.propose_memory(db, layer=target, owner_id=key[1],
                cue=parents[0].cue, lesson='\n'.join(f'{i+1}. {m.lesson}' for i,m in enumerate(parents)),
                evidence=[{'memory_id':m.id, 'source_ref':m.source_ref} for m in parents],
                kind=key[5], domain=key[4], scope='project' if key[3] else 'agent',
                confounded=True, commit=False)
            child = db.get(Memory, result['memory']['id'])
            child.derivation_key = digest
            child.source_ref = 'memory-lineage:' + digest
            child.workspace_id, child.project_id = key[2], key[3]
            agents = {m.agent_id for m in parents}
            child.agent_id = next(iter(agents)) if len(agents) == 1 else None
            child.source_context_json = {'kind':'evidence_group', 'parent_ids':[m.id for m in parents],
                'method':'same_scene_evidence_collection'}
            db.add_all([MemoryLineage(child_id=child.id, parent_id=m.id) for m in parents])
        created += 1
        if created >= max(1, min(int(max_groups), 100)):
            break
    db.flush()
    return {'created':created}


def approve_memory(db, memory, actor):
    from auth import is_admin
    if memory.owner_id != str(actor.get('id')) or not source_is_readable(db, str(actor.get('id')),
            conversation_id=memory.source_conversation_id, run_id=memory.source_run_id,
            source_ref=memory.source_ref, actor=actor):
        raise rsi_service.GateError('当前审核者无权读取全部来源')
    rsi_service.assert_category_running(db, 'memory')
    if memory.life_status != 'active' or memory.pollution_flagged or memory.status == 'no_entry':
        raise rsi_service.GateError('来源或记忆未满足准入要求')
    if memory.quarantine_until is not None and memory.quarantine_until > rsi_service._now():
        raise rsi_service.GateError('记忆尚在检疫期')
    if memory.layer == 'L3' and not is_admin(actor):
        raise rsi_service.GateError('核心记忆需要管理员人工审核')
    if memory.derivation_key:
        parents = db.query(Memory).join(MemoryLineage, MemoryLineage.parent_id == Memory.id).filter(MemoryLineage.child_id == memory.id).all()
        if len(parents) < 2 or (memory.layer == 'L3' and any(p.layer != 'L2' or p.status != 'promoted' for p in parents)):
            raise rsi_service.GateError('晋升来源尚未满足要求')
    memory.status = 'promoted'
    memory.confounded = 0
    rsi_service._write_review(db, memory, verdict='helped', fields_complete=True,
        causal_ok=True, polluted=False, reviewer=str(actor['id']), note='人工审核来源证据并确认生效')
    db.commit()
    return memory
