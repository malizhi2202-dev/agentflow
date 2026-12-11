import os

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

app = FastAPI(title="Autonomous Ask")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=8000)

    @field_validator("question")
    @classmethod
    def question_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请输入具体问题后再提交。")
        return value


async def infer(prompt: str) -> str:
    url = os.getenv("AF_PROJECT_INFERENCE_URL")
    token = os.getenv("AF_PROJECT_INFERENCE_TOKEN")
    if not url or not token:
        raise RuntimeError("推理服务尚未由托管运行时配置。")
    async with httpx.AsyncClient(timeout=580) as client:
        response = await client.post(url, json={"prompt": prompt}, headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError("推理服务返回了无效 JSON。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("推理服务返回格式无效，缺少 answer 字段。")
    answer = payload.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("推理服务返回了空答案。")
    return answer.strip()


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/ask")
async def ask(body: AskRequest):
    roles = [
        ("产品分析师", "从用户价值、目标和关键需求角度独立分析"),
        ("技术顾问", "从技术可行性、风险和实施步骤角度独立分析"),
    ]
    try:
        agents = []
        for role, instruction in roles:
            analysis = await infer(f"你是{role}。{instruction}。请针对以下问题给出具体、独立的分析：\n{body.question}")
            agents.append({"role": role, "analysis": analysis})
        material = "\n\n".join(f"{a['role']}：{a['analysis']}" for a in agents)
        answer = await infer(f"请综合以下真实角色分析，给出清晰、可执行的最终答复。\n问题：{body.question}\n分析：\n{material}")
        return {"agents": agents, "answer": answer}
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="推理服务响应超时，请稍后重试。") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"推理服务返回错误（HTTP {exc.response.status_code}）。") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="暂时无法连接推理服务，请稍后重试。") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
