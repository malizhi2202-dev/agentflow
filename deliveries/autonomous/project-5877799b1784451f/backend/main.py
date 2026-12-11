from __future__ import annotations

import asyncio
import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="Collaborative Q&A API")

# Process-local history is sufficient for this single-instance project service.
_history: list[dict[str, Any]] = []
_history_lock = threading.Lock()
MAX_HISTORY = 100
INFERENCE_TIMEOUT_SECONDS = 600

ROLES = (
    ("analyst", "你是严谨的分析师。分析用户问题，给出清晰、具体的推理结论。"),
    ("critic", "你是审慎的质疑者。独立分析用户问题，指出关键因素、风险和不同角度。"),
)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000)


def _request_inference(prompt: str) -> str:
    endpoint = os.environ.get("AF_PROJECT_INFERENCE_URL")
    token = os.environ.get("AF_PROJECT_INFERENCE_TOKEN")
    if not endpoint or not token:
        raise RuntimeError("Inference service is not configured")

    body = json.dumps({"prompt": prompt}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=INFERENCE_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Avoid propagating upstream bodies/headers, which may contain secrets.
        raise RuntimeError("Inference service returned an error") from exc
    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Inference service returned an empty answer")
    return answer.strip()


async def _infer(prompt: str) -> str:
    answer = await asyncio.to_thread(_request_inference, prompt)
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Inference service returned an empty answer")
    return answer.strip()


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/ask")
async def ask(request: AskRequest) -> dict[str, Any]:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question must not be blank")

    try:
        analyses: list[dict[str, str]] = []
        for role, instruction in ROLES:
            analysis = await _infer(f"{instruction}\n\n用户问题：{question}")
            analyses.append({"role": role, "analysis": analysis})
        synthesis_prompt = (
            "你是汇总助手。请综合以下两个独立角色的分析，直接回答用户问题；"
            "指出共识并处理分歧，避免重复。\n"
            f"用户问题：{question}\n"
            f"分析一（{analyses[0]['role']}）：{analyses[0]['analysis']}\n"
            f"分析二（{analyses[1]['role']}）：{analyses[1]['analysis']}"
        )
        answer = await _infer(synthesis_prompt)
    except (TimeoutError, asyncio.TimeoutError):
        raise HTTPException(status_code=504, detail="推理服务超时，请稍后重试") from None
    except Exception as exc:
        # Exception messages are deliberately not returned or logged.
        if isinstance(exc.__cause__, TimeoutError):
            raise HTTPException(status_code=504, detail="推理服务超时，请稍后重试") from None
        raise HTTPException(status_code=502, detail="推理服务暂不可用或返回了空结果") from None

    item = {
        "id": str(uuid4()),
        "question": question,
        "agents": analyses,
        "answer": answer,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with _history_lock:
        _history.insert(0, item)
        del _history[MAX_HISTORY:]
    return {key: item[key] for key in ("id", "question", "agents", "answer")}


@app.get("/api/history")
async def history() -> dict[str, list[dict[str, Any]]]:
    with _history_lock:
        items = [dict(item) for item in _history]
    return {"items": items}
