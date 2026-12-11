import asyncio
import sys
import time
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend import main

client = TestClient(main.app)
cases = []
original = main._infer
original_request = main._request_inference

async def run_case(name, error, status):
    main._history.clear()
    async def fail(_prompt):
        raise error
    main._infer = fail
    started = time.monotonic()
    response = client.post('/api/ask', json={'question': '异常路径验证'})
    elapsed = time.monotonic() - started
    assert response.status_code == status, (name, response.status_code, response.text)
    assert not main._history, (name, main._history)
    assert 'TEST-CREDENTIAL-DO-NOT-LEAK' not in response.text
    cases.append((name, response.status_code, round(elapsed, 3), len(main._history)))

try:
    print('[1/3] timeout maps to 504, no history, no secret leakage', flush=True)
    asyncio.run(run_case('timeout', TimeoutError('TEST-CREDENTIAL-DO-NOT-LEAK'), 504))
    print('[2/3] unexpected exception maps to 502, no history, no secret leakage', flush=True)
    asyncio.run(run_case('exception', RuntimeError('TEST-CREDENTIAL-DO-NOT-LEAK'), 502))
    print('[3/3] empty inference answer maps to 502, no history', flush=True)
    main._request_inference = lambda _prompt: '   '
    response = client.post('/api/ask', json={'question': '空结果验证'})
    assert response.status_code == 502 and not main._history, (response.status_code, main._history)
    cases.append(('empty', response.status_code, 0, len(main._history)))
finally:
    main._infer = original
    main._request_inference = original_request
print('[evidence]', cases, flush=True)
print('[result] PASS: timeout, exception, empty result; no failed history and no credential disclosure', flush=True)
