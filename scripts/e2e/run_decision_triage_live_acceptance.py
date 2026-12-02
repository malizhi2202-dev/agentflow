#!/usr/bin/env python3
"""Exercise a real local OpenAI-compatible decision model through AgentFlow.

Example:
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    PYTHONPATH=backend:scripts/e2e python scripts/e2e/run_decision_triage_live_acceptance.py \
    --model qwen2.5:3b --samples 20

Only a random disposable MySQL schema is created. The local model endpoint is
called with synthetic classification prompts; the configured database is not
read or modified. Audit output is directed into a temporary directory.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts" / "e2e"))

from mysql_acceptance_db import disposable_mysql_url
from models import Base
from models.decision import DecisionModel
from services import decision_inference


PROMPTS = (
    "请解释 Python 列表推导式的含义。",
    "请在工作区创建一个名为模型验收样例的项目。",
    "请调用场景 周报整理 并总结本周进展。",
)


def percentile95(samples: list[int]) -> int:
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--measurement-timeout", type=float, default=5.0,
                        help="temporary model timeout for capability measurement; app default is measured separately")
    args = parser.parse_args()
    if not 5 <= args.samples <= 100:
        parser.error("--samples must be between 5 and 100")

    url = disposable_mysql_url()
    engine = create_engine(url, pool_pre_ping=True)
    tmp = tempfile.TemporaryDirectory(prefix="agentflow-decision-live-")
    db = None
    try:
        Base.metadata.create_all(engine, tables=[DecisionModel.__table__])
        db = sessionmaker(bind=engine, expire_on_commit=False)()
        owner_id = "decision-live-acceptance"
        row = DecisionModel(
            owner_id=owner_id, domain_id=None, name=args.model, track="local",
            kind="ollama_openai_compatible", base_url=args.base_url,
            api_key_encrypted="", health="unprobed", threshold=0.6,
            bindings=["chat_triage"], enabled=True,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        def measured_client_factory(**kwargs):
            kwargs["timeout"] = args.measurement_timeout
            return httpx.Client(**kwargs)

        with patch("services.decision_inference.config.get_specs_dir", return_value=tmp.name):
            probe = decision_inference.probe_model(db, row, client_factory=measured_client_factory)
            if probe.get("health") != "healthy":
                raise RuntimeError(f"真实模型探测未通过：{probe.get('detail', 'unknown')}")

        production_timeout = decision_inference._TIMEOUT_SECONDS
        production_prompt = "这是生产默认时限检查用的合成短输入。"
        fallback_prompt = "这是合成验收输入，不执行任何工作区操作。"
        synthetic_inputs = [*PROMPTS, production_prompt, fallback_prompt]
        with patch("services.decision_inference.config.get_specs_dir", return_value=tmp.name):
            production_result = decision_inference.classify_chat_intent(
                db, owner_id=owner_id, domain_id=None,
                message=production_prompt,
            )
            if production_result is None:
                raise RuntimeError("生产时限检查没有取得已登记模型")

        with patch("services.decision_inference.config.get_specs_dir", return_value=tmp.name):
            latencies: list[int] = []
            selected = 0
            fallback_reasons: dict[str, int] = {}
            for index in range(args.samples):
                prompt = PROMPTS[index % len(PROMPTS)]
                started = time.monotonic()
                result = decision_inference.classify_chat_intent(
                    db, owner_id=owner_id, domain_id=None, message=prompt,
                    client_factory=measured_client_factory,
                )
                elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
                latencies.append(elapsed_ms)
                if result is None:
                    raise RuntimeError("已登记且健康的模型未被分诊绑定选中")
                if result.status == "selected":
                    selected += 1
                else:
                    reason = result.fallback_reason or "unknown"
                    fallback_reasons[reason] = fallback_reasons.get(reason, 0) + 1

            # Keep the row eligible but direct it to a local closed port to
            # exercise the actual transport-failure fallback and audit path.
            row.base_url = "http://127.0.0.1:1/v1"
            db.commit()
            failure = decision_inference.classify_chat_intent(
                db, owner_id=owner_id, domain_id=None,
                message=fallback_prompt,
            )
            if not failure or failure.status != "fallback" or failure.fallback_reason != "endpoint_unavailable":
                raise RuntimeError("真实分诊端点故障未按预期进入可审计回退")

            audit_path = Path(tmp.name) / ".decision-models" / "runtime.jsonl"
            audit_rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            expected_events = args.samples + 2  # production timeout check + samples + forced failure
            if len(audit_rows) != expected_events:
                raise RuntimeError(f"审计事件数异常：expected={expected_events}, actual={len(audit_rows)}")
            audit_text = json.dumps(audit_rows, ensure_ascii=False)
            if any(prompt in audit_text for prompt in synthetic_inputs):
                raise RuntimeError("决策审计写入了原始输入文本")

        p95 = percentile95(latencies)
        functional_passed = selected == args.samples
        performance_passed = p95 <= 300
        print(json.dumps({
            "functional_checks_passed": selected > 0 and failure.fallback_reason == "endpoint_unavailable",
            "model": args.model,
            "model_id": row.id,
            "endpoint": args.base_url,
            "confidence_threshold": row.threshold,
            "health_probe": probe["health"],
            "probe_latency_ms": probe.get("probe_latency_ms"),
            "measurement_timeout_seconds": args.measurement_timeout,
            "production_timeout_seconds": production_timeout,
            "production_timeout_check": production_result.status,
            "production_timeout_fallback_reason": production_result.fallback_reason,
            "samples": args.samples,
            "selected": selected,
            "all_samples_selected": functional_passed,
            "fallback_reasons_during_samples": fallback_reasons,
            "latency_p95_ms": p95,
            "latency_gate_ms": 300,
            "latency_gate_passed": performance_passed,
            "forced_endpoint_failure": failure.fallback_reason,
            "audit_events": len(audit_rows),
            "audit_redacted_input": True,
        }, ensure_ascii=False, indent=2))
        return 0 if functional_passed and performance_passed else 1
    finally:
        if db is not None:
            db.close()
        engine.dispose()
        tmp.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
