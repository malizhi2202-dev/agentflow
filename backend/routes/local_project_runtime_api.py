"""Project-only inference capability. No general user or executor credentials."""
import asyncio
import uuid
import os
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from services.local_project_runtime import inference_authorized

router = APIRouter()
_capacity = asyncio.Semaphore(4)


class Prompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)


def _project_context(project_id):
    from database import SessionLocal
    from models.project import Project
    from services.observability import TraceContext
    with SessionLocal() as db:
        project=db.get(Project,project_id)
        if project is None:
            return None
        return TraceContext(trace_id=uuid.uuid4().hex,owner_id=project.owner_id,
            workspace_id=project.workspace_id,project_id=project.id)


@router.post('/api/local-project-inference/{project_id}')
async def infer(project_id: int, payload: Prompt, request: Request):
    token = request.headers.get('authorization', '').removeprefix('Bearer ')
    if not inference_authorized(project_id, token):
        raise HTTPException(404, '项目推理能力不存在')
    context=await asyncio.to_thread(_project_context,project_id)
    if context is None:
        raise HTTPException(404, '项目不存在')
    from services.cli_provider import CliProvider
    from services.observability import observe_call
    from database import SessionLocal
    async with _capacity:
        try:
            def generate():
                model=os.environ.get(f'AF_PROJECT_INFERENCE_MODEL_{project_id}',
                    os.environ.get('AF_PROJECT_INFERENCE_MODEL','')).strip()
                return CliProvider('codex',inference_only=True).chat(
                    [{'role': 'system', 'content': '仅回答问题，不使用工具，不读取文件。'},
                     {'role': 'user', 'content': payload.prompt}], '', model, 180, 'low')
            answer, _ = await asyncio.to_thread(observe_call,SessionLocal,context=context,
                source_key='project-inference:'+context.trace_id,kind='model',
                name='project_inference',call=generate)
        except Exception as exc:
            import logging
            from services.cli_provider import safe_cli_diagnostic
            logging.getLogger(__name__).error('Project inference %s failed: %s',
                project_id, safe_cli_diagnostic(str(exc)))
            raise HTTPException(502, '真实推理调用失败，请重试或查平台运行日志')
    if not inference_authorized(project_id, token):
        raise HTTPException(404, '项目推理能力已失效')
    return {'answer': answer}
