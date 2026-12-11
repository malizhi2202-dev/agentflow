"""API contract tests; synchronous pytest entry points avoid optional async plugins."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx
import pytest

from backend import main


def run(request):
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            return await request(client)

    return asyncio.run(exercise())


def test_health_does_not_call_inference(monkeypatch):
    async def forbidden(_prompt):
        raise AssertionError("health must not invoke inference")

    monkeypatch.setattr(main, "infer", forbidden)
    response = run(lambda client: client.get("/health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ask_uses_two_distinct_role_calls_then_separate_synthesis(monkeypatch):
    calls = []

    async def inference(prompt):
        calls.append(prompt)
        if "综合汇总者" in prompt:
            return "综合后的可执行答案"
        if "严谨的分析师" in prompt:
            return "独立分析结论一"
        if "注重可执行性" in prompt:
            return "独立分析结论二"
        raise AssertionError("unexpected inference prompt")

    async def request(client):
        return await client.post("/api/ask", json={"question": "  如何评估方案？  "})

    monkeypatch.setattr(main, "infer", inference)
    response = run(request)
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == "如何评估方案？"
    assert len(calls) == 3
    assert len(set(calls[:2])) == 2
    assert all("综合汇总者" not in call for call in calls[:2])
    assert "综合汇总者" in calls[2]
    assert all(text in calls[2] for text in ("独立分析结论一", "独立分析结论二"))
    assert len(data["agents"]) >= 2
    assert len({agent["role"] for agent in data["agents"]}) == 2
    assert all(agent["role"].strip() and agent["analysis"].strip() for agent in data["agents"])
    assert data["answer"] == "综合后的可执行答案"


@pytest.mark.parametrize("payload", [{}, {"question": "  "}, {"question": "x" * 4001}, {"question": "valid", "extra": 1}])
def test_invalid_input_is_422_and_never_calls_inference(monkeypatch, payload):
    async def forbidden(_prompt):
        raise AssertionError("invalid request must not call inference")

    monkeypatch.setattr(main, "infer", forbidden)
    response = run(lambda client: client.post("/api/ask", json=payload))
    assert response.status_code == 422
    assert response.json().get("detail")


@pytest.mark.parametrize("status,detail", [(503, "upstream unavailable"), (502, "upstream malformed"), (504, "upstream timeout")])
def test_upstream_failure_is_propagated_without_synthetic_answer(monkeypatch, status, detail):
    calls = 0

    async def fail(_prompt):
        nonlocal calls
        calls += 1
        raise main.InferenceFailure(status, detail)

    monkeypatch.setattr(main, "infer", fail)
    response = run(lambda client: client.post("/api/ask", json={"question": "真实失败路径"}))
    assert response.status_code == status
    assert detail in response.json()["detail"]
    assert "answer" not in response.json()
    assert calls in (1, 2)  # concurrent role fan-out may start one or both calls
