"""FastAPI service for real multi-role analysis and synthesis."""

import asyncio
import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="Autonomous Multi-Agent Q&A", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=10000)


class AgentResult(BaseModel):
    role: str
    analysis: str


class AskResponse(BaseModel):
    status: Literal["completed"]
    agents: list[AgentResult]
    answer: str


ROLES = (
    ("分析师", "从问题的事实、背景和关键假设出发，给出独立、具体的分析。"),
    ("批判性审阅者", "独立分析问题，检查风险、反例、遗漏和可行性，并给出理由。"),
)


def inference_config() -> tuple[str, str]:
    url = os.getenv("AF_PROJECT_INFERENCE_URL", "").strip()
    token = os.getenv("AF_PROJECT_INFERENCE_TOKEN", "").strip()
    if not url or not token:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "failed",
                "error": "推理服务尚未配置。请通过项目托管运行时注入推理端点和令牌后重试。",
            },
        )
    return url, token


async def infer(client: httpx.AsyncClient, url: str, token: str, prompt: str) -> str:
    try:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json={"prompt": prompt},
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.TimeoutException as exc:
        raise RuntimeError("推理服务响应超时") from exc
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(f"推理服务返回 HTTP {exc.response.status_code}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError("无法连接推理服务或解析其响应") from exc
    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("推理服务未返回非空 answer")
    return answer.strip()


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "healthy", "service": "multi-agent-qa"}


@app.post("/api/ask", response_model=AskResponse)
async def ask(request: AskRequest) -> AskResponse:
    url, token = inference_config()
    timeout = httpx.Timeout(600.0, connect=20.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            # Each role makes exactly one independent inference request.
            analyses = await asyncio.gather(*(
                infer(client, url, token, f"角色：{role}。{instruction}\n\n用户问题：{request.question}")
                for role, instruction in ROLES
            ))
            agents = [AgentResult(role=role, analysis=analysis) for (role, _), analysis in zip(ROLES, analyses)]
            synthesis_prompt = (
                "你是汇总者。请综合以下不同角色的独立分析，直接回答用户问题；指出关键结论，"
                "妥善处理分歧，不要声称不存在的事实。\n\n"
                f"用户问题：{request.question}\n\n"
                + "\n\n".join(f"{agent.role}的分析：\n{agent.analysis}" for agent in agents)
            )
            # Synthesis is a separate final inference request.
            answer = await infer(client, url, token, synthesis_prompt)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=502,
            detail={"status": "failed", "error": f"多角色问答未完成：{exc}"},
        ) from exc
    return AskResponse(status="completed", agents=agents, answer=answer)
