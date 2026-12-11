import asyncio
import json
import os
import urllib.error

import pytest
from fastapi.testclient import TestClient

from backend import main

client = TestClient(main.app)


def test_health_and_input_validation():
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.post("/api/ask", json={"question": "   "}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "extra": True}).status_code == 422


def test_ask_calls_two_roles_then_synthesis_and_saves_history(monkeypatch):
    prompts = []

    async def infer(prompt):
        prompts.append(prompt)
        return f"analysis-{len(prompts)}"

    monkeypatch.setattr(main, "_infer", infer)
    main._history.clear()
    response = client.post("/api/ask", json={"question": "如何规划？"})
    data = response.json()
    assert response.status_code == 200
    assert [agent["role"] for agent in data["agents"]] == ["analyst", "critic"]
    assert len(prompts) == 3 and "analysis-1" in prompts[2] and "analysis-2" in prompts[2]
    assert data["answer"] == "analysis-3"
    assert client.get("/api/history").json()["items"][0]["id"] == data["id"]


def test_inference_failure_does_not_leak_credentials_or_save(monkeypatch):
    main._history.clear()

    async def fail(_prompt):
        raise RuntimeError("token-secret")

    monkeypatch.setattr(main, "_infer", fail)
    response = client.post("/api/ask", json={"question": "问题"})
    assert response.status_code == 502
    assert "token-secret" not in response.text
    assert main._history == []


def test_empty_inference_result_is_rejected():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("AF_PROJECT_INFERENCE_URL", "http://example.invalid")
    monkeypatch.setenv("AF_PROJECT_INFERENCE_TOKEN", "secret")
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *a, **k: _Response(b'{"answer":"  "}'))
    with pytest.raises(ValueError):
        main._request_inference("prompt")
    monkeypatch.undo()


class _Response:
    def __init__(self, body): self.body = body
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return self.body
