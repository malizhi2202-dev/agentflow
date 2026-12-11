from __future__ import annotations

import asyncio
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InferenceUnavailable(Exception):
    pass


def _post(prompt: str) -> str:
    url = os.getenv("AF_PROJECT_INFERENCE_URL")
    token = os.getenv("AF_PROJECT_INFERENCE_TOKEN")
    if not url or not token:
        raise InferenceUnavailable("Inference service is not configured")
    request = Request(url, data=json.dumps({"prompt": prompt}).encode(), headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
    }, method="POST")
    try:
        with urlopen(request, timeout=float(os.getenv("AF_PROJECT_INFERENCE_TIMEOUT", "90"))) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise InferenceUnavailable("Inference service is unavailable") from exc
    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise InferenceUnavailable("Inference service returned an invalid response")
    return answer.strip()


async def post_prompt(prompt: str) -> str:
    return await asyncio.to_thread(_post, prompt)
