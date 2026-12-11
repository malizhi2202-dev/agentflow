from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

app = FastAPI(title="Collaborative Q&A API")


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("question")
    @classmethod
    def require_nonempty_question(cls, value: str) -> str:
        if not value:
            raise ValueError("question must not be empty")
        return value


class AgentAnalysis(BaseModel):
    role: str
    analysis: str


class AskResponse(BaseModel):
    question: str
    agents: list[AgentAnalysis]
    answer: str


class InferenceFailure(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail


async def infer(prompt: str) -> str:
    endpoint = os.getenv("AF_PROJECT_INFERENCE_URL", "").strip()
    token = os.getenv("AF_PROJECT_INFERENCE_TOKEN", "").strip()
    if not endpoint or not token:
        raise InferenceFailure(503, "Inference service is not configured.")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=10.0)) as client:
            response = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {token}"},
                json={"prompt": prompt},
            )
    except httpx.TimeoutException as exc:
        raise InferenceFailure(504, "Inference service timed out.") from exc
    except httpx.HTTPError as exc:
        raise InferenceFailure(503, "Inference service is unavailable.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        raise InferenceFailure(503, "Inference service returned an error.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise InferenceFailure(502, "Inference service returned invalid JSON.") from exc
    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise InferenceFailure(502, "Inference service returned an invalid answer.")
    return answer.strip()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/ask", response_model=AskResponse)
async def ask(request: AskRequest) -> AskResponse:
    question = request.question
    role_prompts = (
        ("分析师", f"你是一名严谨的分析师。独立分析用户问题，说明关键事实、推理和不确定性。不要假设其他角色的结论。\n\n问题：{question}"),
        ("实践顾问", f"你是一名注重可执行性的实践顾问。独立分析用户问题，给出可行方案、权衡和风险。不要假设其他角色的结论。\n\n问题：{question}"),
    )
    try:
        # Both independent role calls must complete successfully before synthesis.
        analyses = await asyncio.gather(*(infer(prompt) for _, prompt in role_prompts))
        agent_results = [
            AgentAnalysis(role=role, analysis=analysis)
            for (role, _), analysis in zip(role_prompts, analyses, strict=True)
        ]
        synthesis_prompt = (
            "你是综合汇总者。请基于下列两个独立角色的分析，回答原问题；整合共识，指出必要的分歧或限制。"
            "这是一项新的汇总任务，不要声称来自未提供的信息。\n\n"
            f"原问题：{question}\n\n"
            f"{agent_results[0].role}分析：\n{agent_results[0].analysis}\n\n"
            f"{agent_results[1].role}分析：\n{agent_results[1].analysis}"
        )
        answer = await infer(synthesis_prompt)
    except InferenceFailure as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return AskResponse(question=question, agents=agent_results, answer=answer)
