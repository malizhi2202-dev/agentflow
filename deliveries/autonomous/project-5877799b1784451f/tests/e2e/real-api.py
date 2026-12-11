import json
import time
import urllib.request

base = 'http://127.0.0.1:8207'
question = '请给出三种适合初学者的家庭绿植，并说明各自养护要点。'
print('[1/3] GET /api/health', flush=True)
with urllib.request.urlopen(base + '/api/health', timeout=15) as response:
    health = json.load(response)
    assert response.status == 200 and health.get('status') == 'ok', health
print('[2/3] POST /api/ask using hosted real inference; request timeout=600s', flush=True)
request = urllib.request.Request(base + '/api/ask', data=json.dumps({'question': question}, ensure_ascii=False).encode(), headers={'Content-Type': 'application/json'}, method='POST')
started = time.monotonic()
with urllib.request.urlopen(request, timeout=600) as response:
    result = json.load(response)
elapsed = time.monotonic() - started
roles = result.get('agents', [])
assert len(roles) >= 2, result
assert len({agent.get('role') for agent in roles}) >= 2, roles
assert all(isinstance(agent.get('analysis'), str) and agent['analysis'].strip() for agent in roles), roles
assert isinstance(result.get('answer'), str) and result['answer'].strip(), result
print(f"[evidence] question={question!r}; roles={[a['role'] for a in roles]}; analysis_chars={[len(a['analysis']) for a in roles]}; answer_chars={len(result['answer'])}; elapsed_seconds={elapsed:.1f}; id={result.get('id')}", flush=True)
print('[3/3] GET /api/history and locate created record', flush=True)
with urllib.request.urlopen(base + '/api/history', timeout=15) as response:
    history = json.load(response).get('items', [])
assert any(item.get('id') == result.get('id') and item.get('question') == question for item in history), history
print(f'[result] PASS: health, live dual-role analysis, non-empty synthesis and history; history_items={len(history)}', flush=True)
