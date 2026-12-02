"""Real endpoint evaluation and server-side calibration metrics for fine-tuned models."""
from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from time_utils import utcnow
from models.decision import FinetuneBatch
from models.domain import Domain
from models.rsi import GoldenSet
from services.finetune_runtime import llamafactory_cli_path, validate_base_model

BENCHMARK_VERSION = "agentflow-decision-eval-v2"
SMOKE_BENCHMARK_VERSION = "agentflow-smoke-v1"
PUBLIC_BENCHMARK_VERSION = "boolq-validation-64-v1"
ECE_BINS = 10
REQUEST_TIMEOUT_SECONDS = 45.0
SERVER_START_TIMEOUT_SECONDS = 180.0

# Fixed, deterministic classification cases in the BoolQ / SST-2 / AG News task formats.
# These are a smoke benchmark for comparing versions, not official leaderboard scores.
BENCHMARK_CASES: tuple[dict, ...] = (
    {"id": "boolq-01", "task": "boolq", "expected": "yes",
     "prompt": "Passage: Water freezes at 0 degrees Celsius under standard atmospheric pressure.\nQuestion: Does water freeze at 0 degrees Celsius under standard atmospheric pressure?",
     "options": {"yes": "Yes", "no": "No"}},
    {"id": "boolq-02", "task": "boolq", "expected": "no",
     "prompt": "Passage: The Earth orbits the Sun once approximately every 365 days.\nQuestion: Does the Earth orbit the Sun once every 24 hours?",
     "options": {"yes": "Yes", "no": "No"}},
    {"id": "boolq-03", "task": "boolq", "expected": "yes",
     "prompt": "Passage: A triangle has three sides and three interior angles.\nQuestion: Does a triangle have three sides?",
     "options": {"yes": "Yes", "no": "No"}},
    {"id": "boolq-04", "task": "boolq", "expected": "no",
     "prompt": "Passage: Penguins are birds, but they cannot fly.\nQuestion: Can penguins fly?",
     "options": {"yes": "Yes", "no": "No"}},
    {"id": "sst2-01", "task": "sst2", "expected": "positive",
     "prompt": "Classify the sentiment of this review: 'A warm, clever story with a terrific cast.'",
     "options": {"positive": "Positive", "negative": "Negative"}},
    {"id": "sst2-02", "task": "sst2", "expected": "negative",
     "prompt": "Classify the sentiment of this review: 'The plot is dull and the dialogue never improves.'",
     "options": {"positive": "Positive", "negative": "Negative"}},
    {"id": "sst2-03", "task": "sst2", "expected": "positive",
     "prompt": "Classify the sentiment of this review: 'Funny, thoughtful, and beautifully acted.'",
     "options": {"positive": "Positive", "negative": "Negative"}},
    {"id": "sst2-04", "task": "sst2", "expected": "negative",
     "prompt": "Classify the sentiment of this review: 'A tedious film that wastes a talented cast.'",
     "options": {"positive": "Positive", "negative": "Negative"}},
    {"id": "agnews-01", "task": "ag_news", "expected": "sports",
     "prompt": "Choose the news topic: 'The home side won the final after scoring twice in extra time.'",
     "options": {"world": "World", "sports": "Sports", "business": "Business", "science": "Science and technology"}},
    {"id": "agnews-02", "task": "ag_news", "expected": "business",
     "prompt": "Choose the news topic: 'The company reported higher quarterly revenue as demand increased.'",
     "options": {"world": "World", "sports": "Sports", "business": "Business", "science": "Science and technology"}},
    {"id": "agnews-03", "task": "ag_news", "expected": "world",
     "prompt": "Choose the news topic: 'Foreign ministers met to discuss a ceasefire agreement.'",
     "options": {"world": "World", "sports": "Sports", "business": "Business", "science": "Science and technology"}},
    {"id": "agnews-04", "task": "ag_news", "expected": "science",
     "prompt": "Choose the news topic: 'Researchers published a new method for detecting distant planets.'",
     "options": {"world": "World", "sports": "Sports", "business": "Business", "science": "Science and technology"}},
)


class EvaluationInvalid(ValueError):
    """The evaluator cannot produce a trustworthy report from the supplied evidence."""


def validate_probabilities(value: object, option_ids: Sequence[str]) -> dict[str, float]:
    if not isinstance(value, Mapping) or set(value.keys()) != set(option_ids):
        raise EvaluationInvalid("模型必须返回覆盖全部选项的概率分布")
    normalized: dict[str, float] = {}
    for key in option_ids:
        raw = value[key]
        if isinstance(raw, bool):
            raise EvaluationInvalid("模型概率必须是有限数值")
        try:
            number = float(raw)
        except (TypeError, ValueError):
            raise EvaluationInvalid("模型概率必须是有限数值") from None
        if not math.isfinite(number) or number < 0:
            raise EvaluationInvalid("模型概率必须是非负有限数值")
        normalized[key] = number
    total = sum(normalized.values())
    if total <= 0 or abs(total - 1.0) > 0.02:
        raise EvaluationInvalid("模型概率总和必须为 1（容差 0.02）")
    return {key: probability / total for key, probability in normalized.items()}


def compute_metrics(cases: Sequence[dict], candidate_distributions: Mapping[str, Mapping[str, float]],
                    baseline_predictions: Mapping[str, str]) -> dict:
    if not cases:
        raise EvaluationInvalid("评测集为空，不能计算指标")
    if set(candidate_distributions) != {case["id"] for case in cases}:
        raise EvaluationInvalid("候选模型输出缺失或包含多余评测样本")
    if set(baseline_predictions) != {case["id"] for case in cases}:
        raise EvaluationInvalid("基线模型输出缺失或包含多余评测样本")

    correct = 0
    agreement = 0
    bins = [{"lower": index / ECE_BINS, "upper": (index + 1) / ECE_BINS,
             "count": 0, "confidence_sum": 0.0, "correct_count": 0}
            for index in range(ECE_BINS)]
    details = []
    for case in cases:
        case_id = case["id"]
        options = list(case["options"])
        distribution = validate_probabilities(candidate_distributions[case_id], options)
        prediction = max(options, key=lambda key: distribution[key])
        confidence = distribution[prediction]
        is_correct = prediction == case["expected"]
        is_agreement = prediction == baseline_predictions[case_id]
        correct += int(is_correct)
        agreement += int(is_agreement)
        bin_index = min(ECE_BINS - 1, int(confidence * ECE_BINS))
        bins[bin_index]["count"] += 1
        bins[bin_index]["confidence_sum"] += confidence
        bins[bin_index]["correct_count"] += int(is_correct)
        prompt_digest = hashlib.sha256(case["prompt"].encode("utf-8")).hexdigest()
        details.append({"case_id": case_id, "input_sha256": prompt_digest,
                        "prediction": prediction, "confidence": round(confidence, 8),
                        "correct": is_correct, "baseline_prediction": baseline_predictions[case_id]})

    count = len(cases)
    ece = 0.0
    for bucket in bins:
        if bucket["count"]:
            avg_confidence = bucket["confidence_sum"] / bucket["count"]
            avg_accuracy = bucket["correct_count"] / bucket["count"]
            bucket["confidence"] = round(avg_confidence, 8)
            bucket["accuracy"] = round(avg_accuracy, 8)
            ece += bucket["count"] / count * abs(avg_accuracy - avg_confidence)
        else:
            bucket["confidence"] = None
            bucket["accuracy"] = None
        del bucket["confidence_sum"]
        del bucket["correct_count"]

    return {
        "sample_count": count,
        "correct_count": correct,
        "accuracy": round(correct / count * 100, 4),
        "ece": round(ece, 8),
        "baseline_agreement": round(agreement / count * 100, 4),
        "bins": bins,
        "cases": details,
    }


def validate_replay_cases(cases: object, set_id: int) -> list[dict]:
    """Validate frozen user replay cases and namespace IDs to keep reports unambiguous."""
    if not isinstance(cases, list) or not cases or len(cases) > 100:
        raise EvaluationInvalid("冻结回放集必须包含 1 到 100 条有效分类样例")
    result = []
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise EvaluationInvalid("冻结回放集包含无效样例")
        case_id = case.get("id")
        prompt = case.get("prompt")
        options = case.get("options")
        expected = case.get("expected")
        if (not isinstance(case_id, str) or not case_id.strip() or len(case_id) > 128
                or case_id.strip() in seen or not isinstance(prompt, str) or not prompt.strip()
                or len(prompt) > 8000 or not isinstance(options, dict)
                or not 2 <= len(options) <= 26
                or not all(isinstance(key, str) and key and isinstance(label, str)
                           for key, label in options.items())
                or not isinstance(expected, str) or expected not in options):
            raise EvaluationInvalid("冻结回放集样例格式无效；需提供唯一 id、prompt、options 和有效 expected")
        case_id = case_id.strip()
        seen.add(case_id)
        result.append({"id": f"replay-{int(set_id)}-{case_id}",
                       "task": "user_replay", "prompt": prompt,
                       "options": dict(options), "expected": expected})
    return result


def _load_public_benchmark() -> tuple[dict, ...]:
    path = Path(__file__).resolve().parents[1] / "data" / "public_benchmarks" / "boolq_validation_64.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        cases = payload["cases"]
        if (payload.get("dataset") != "BoolQ" or payload.get("split") != "validation"
                or payload.get("license") != "CC-BY-SA-3.0"
                or payload.get("case_count") != 64 or len(cases) != 64):
            raise ValueError("public benchmark metadata mismatch")
        normalized = []
        for case in cases:
            if (not isinstance(case.get("id"), str) or not case["id"].startswith("boolq-dev-")
                    or case.get("task") != "boolq" or not isinstance(case.get("prompt"), str)
                    or len(case["prompt"]) > 8000
                    or case.get("options") != {"yes": "Yes", "no": "No"}
                    or case.get("expected") not in ("yes", "no")):
                raise ValueError("public benchmark case invalid")
            normalized.append(dict(case))
        labels = [case["expected"] for case in normalized]
        if labels.count("yes") != 32 or labels.count("no") != 32:
            raise ValueError("public benchmark label balance mismatch")
        fingerprint = hashlib.sha256(json.dumps(
            normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        if fingerprint != payload.get("cases_fingerprint"):
            raise ValueError("public benchmark fingerprint mismatch")
        return tuple(normalized)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Bundled public decision benchmark is invalid: {exc}") from None


PUBLIC_BENCHMARK_CASES = _load_public_benchmark()
EVALUATION_CASES = (*BENCHMARK_CASES, *PUBLIC_BENCHMARK_CASES)


def resolve_replay_cases(db: Session, owner_id: str, domain_id: int,
                         set_ids: object) -> list[dict]:
    if set_ids is None:
        return []
    if (not isinstance(set_ids, list) or len(set_ids) > 20
            or any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in set_ids)
            or len(set(set_ids)) != len(set_ids)):
        raise EvaluationInvalid("evaluation_set_ids 必须是最多 20 个不重复正整数")
    if not set_ids:
        return []
    rows = db.query(GoldenSet).filter(
        GoldenSet.id.in_(set_ids), GoldenSet.owner_id == owner_id,
        GoldenSet.domain_id == int(domain_id),
    ).all()
    by_id = {int(row.id): row for row in rows}
    if len(by_id) != len(set_ids):
        raise LookupError("回放集不存在")
    cases: list[dict] = []
    for set_id in set_ids:
        row = by_id[set_id]
        if row.kind != "decision_eval":
            raise EvaluationInvalid("所选金标集不是决策模型评测集")
        if not row.frozen:
            raise EvaluationInvalid("用户回放集必须先冻结，冻结后才能用于评测")
        try:
            payload = json.loads(row.cases_json or "[]")
        except (TypeError, json.JSONDecodeError):
            raise EvaluationInvalid("冻结回放集内容无法读取") from None
        cases.extend(validate_replay_cases(payload, set_id))
    if len(cases) > 500:
        raise EvaluationInvalid("所选回放样例总数不能超过 500 条")
    if len({case["id"] for case in cases}) != len(cases):
        raise EvaluationInvalid("所选回放集包含重复样例")
    return cases


def _model_probabilities(base_url: str, api_key: str, case: dict) -> dict[str, float]:
    options = case["options"]
    option_ids = list(options)
    user_content = json.dumps({"input": case["prompt"], "options": options}, ensure_ascii=False)
    messages = [
        {"role": "system", "content": (
            "You are evaluating a classifier. Return only a JSON object with a `probabilities` object. "
            "Include every supplied option ID exactly once, assign finite non-negative probabilities, "
            "and make them sum to 1. Do not add option IDs."
        )},
        {"role": "user", "content": user_content},
    ]
    endpoint = base_url.rstrip("/") + "/v1/chat/completions"
    try:
        with httpx.Client(timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS)) as client:
            response = client.post(endpoint, headers={"Authorization": f"Bearer {api_key}"}, json={
                "model": "default", "messages": messages,
                "temperature": 0, "max_tokens": 256,
                "response_format": {"type": "json_object"},
            })
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            body = json.loads(content) if isinstance(content, str) else content
            return validate_probabilities(body.get("probabilities"), option_ids)
    except EvaluationInvalid:
        raise
    except Exception as exc:  # noqa: BLE001 — persist a generic, credential-safe failure
        raise EvaluationInvalid("真实模型评测调用失败或响应格式无效") from exc


def _load_evaluation_inputs(db: Session, owner_id: str, batch_id: int):
    batch = db.query(FinetuneBatch).filter_by(id=int(batch_id), owner_id=owner_id).first()
    if batch is None:
        raise LookupError("微调批次不存在")
    if batch.status not in ("trained", "evaluated"):
        raise EvaluationInvalid("只有训练成功的批次可发起评测")
    if not batch.domain_id:
        raise EvaluationInvalid("批次没有训练域，不能评测")
    domain = db.query(Domain).filter_by(id=batch.domain_id, owner_id=owner_id).first()
    if domain is None:
        raise LookupError("微调批次不存在")
    if not domain.finetune_enabled:
        raise EvaluationInvalid("该域微调授权已关闭")
    from services.finetune_dataset import snapshot_sources_currently_allowed
    manifest = batch.source_manifest_json or {}
    if int(manifest.get("sample_count", 0) or 0) <= 0 or not manifest.get("training_label_ids"):
        raise EvaluationInvalid("该批次没有人工确认标签的数据集；请用当前授权来源重新训练")
    if batch.cancel_requested_at is not None or not snapshot_sources_currently_allowed(
            db, owner_id, int(batch.domain_id), batch.source_manifest_json):
        raise EvaluationInvalid("训练来源授权已撤回；该批次不能再评测或发布")
    if not batch.training_artifact_dir:
        raise EvaluationInvalid("训练产物不可用，不能评测")
    configured_root = Path(os.environ.get("AGENTFLOW_FINETUNE_ROOT")
                           or "~/.agentflow/finetune").expanduser().resolve()
    try:
        artifact = Path(batch.training_artifact_dir).resolve(strict=True)
        if configured_root not in artifact.parents or not artifact.is_dir():
            raise EvaluationInvalid("训练产物不在微调私有目录中")
        if not (artifact / "adapter_config.json").is_file() or not list(artifact.glob("adapter_model.*")):
            raise EvaluationInvalid("训练产物缺少有效 LoRA adapter 文件")
    except (OSError, RuntimeError):
        raise EvaluationInvalid("训练产物不可用，不能评测") from None
    if not validate_base_model(batch.base_model):
        raise EvaluationInvalid("训练基座当前不可用，不能评测")
    if not llamafactory_cli_path():
        raise EvaluationInvalid("未找到 LLaMA-Factory CLI；无法启动真实模型评测")
    return batch, domain, artifact


def _next_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _child_environment(api_key: str) -> dict[str, str]:
    allowed = {
        "PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP",
        "VIRTUAL_ENV", "PYTHONNOUSERSITE", "CUDA_HOME", "CUDA_VISIBLE_DEVICES",
        "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "ROCR_VISIBLE_DEVICES",
        "HIP_VISIBLE_DEVICES", "HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE",
        "HF_ENDPOINT", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN",
    }
    env = {key: value for key, value in os.environ.items() if key in allowed}
    env.update({"API_HOST": "127.0.0.1", "API_PORT": str(_next_port()),
                "API_KEY": api_key, "API_MODEL_NAME": "default"})
    return env


@contextmanager
def _llamafactory_server(batch: FinetuneBatch, adapter: Path | None):
    """Run one model on loopback in a private temp directory; never inherit DB secrets."""
    root = Path(os.environ.get("AGENTFLOW_FINETUNE_ROOT")
                or "~/.agentflow/finetune").expanduser().resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    eval_dir = Path(tempfile.mkdtemp(prefix=f"eval-{batch.id}-", dir=str(root)))
    eval_dir.chmod(0o700)
    api_key = secrets.token_urlsafe(32)
    env = _child_environment(api_key)
    config_path = eval_dir / "infer.yaml"
    settings = {"model_name_or_path": validate_base_model(batch.base_model),
                "template": "qwen", "infer_backend": "huggingface"}
    if adapter is not None:
        settings.update({"finetuning_type": "lora", "adapter_name_or_path": str(adapter)})
    config_path.write_text("".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n"
                                   for key, value in settings.items()), encoding="utf-8")
    config_path.chmod(0o600)
    log_path = eval_dir / "server.log"
    log_path.touch(mode=0o600)
    process = None
    base_url = f"http://127.0.0.1:{env['API_PORT']}"
    try:
        with log_path.open("ab") as log_file:
            process = subprocess.Popen(
                [llamafactory_cli_path(), "api", str(config_path)], cwd=str(eval_dir), env=env,
                stdin=subprocess.DEVNULL, stdout=log_file, stderr=subprocess.STDOUT,
                close_fds=True, start_new_session=True,
            )
        deadline = time.monotonic() + SERVER_START_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise EvaluationInvalid("LLaMA-Factory 推理服务启动失败；请检查本机训练环境")
            try:
                response = httpx.get(base_url + "/v1/models",
                                     headers={"Authorization": f"Bearer {api_key}"}, timeout=2.0)
                if response.is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            raise EvaluationInvalid("LLaMA-Factory 推理服务启动超时")
        yield base_url, api_key
    finally:
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
        shutil.rmtree(eval_dir, ignore_errors=True)


def _run_model(batch: FinetuneBatch, adapter: Path | None,
               predictor: Callable[[str, str, dict], dict] | None = None,
               cases: Sequence[dict] = EVALUATION_CASES) -> dict[str, dict[str, float]]:
    results = {}
    with _llamafactory_server(batch, adapter) as (base_url, api_key):
        for case in cases:
            raw = (predictor or _model_probabilities)(base_url, api_key, case)
            results[case["id"]] = validate_probabilities(raw, list(case["options"]))
    return results


def evaluate_batch(db: Session, owner_id: str, batch_id: int,
                   model_runner: Callable[[FinetuneBatch, Path | None], dict] | None = None) -> dict:
    """Run deterministic samples against two real registered endpoints and persist metrics."""
    batch, _domain, artifact = _load_evaluation_inputs(db, owner_id, batch_id)
    replay_cases = resolve_replay_cases(
        db, owner_id, batch.domain_id, batch.evaluation_set_ids_json)
    fixed_cases = list(EVALUATION_CASES)
    evaluation_cases = [*fixed_cases, *replay_cases]
    if model_runner is None:
        baseline_results = _run_model(batch, None, cases=evaluation_cases)
        candidate_results = _run_model(batch, artifact, cases=evaluation_cases)
    else:
        baseline_results = model_runner(batch, None)
        candidate_results = model_runner(batch, artifact)
    baseline_predictions = {
        case["id"]: max(case["options"], key=lambda key: baseline_results[case["id"]][key])
        for case in evaluation_cases
    }
    report = compute_metrics(evaluation_cases, candidate_results, baseline_predictions)
    report["benchmark_version"] = BENCHMARK_VERSION
    report["smoke_benchmark_version"] = SMOKE_BENCHMARK_VERSION
    report["public_benchmark_version"] = PUBLIC_BENCHMARK_VERSION
    report["fixed_benchmark_sample_count"] = len(fixed_cases)
    report["smoke_sample_count"] = len(BENCHMARK_CASES)
    report["public_benchmark_sample_count"] = len(PUBLIC_BENCHMARK_CASES)
    report["public_benchmark_license"] = "CC-BY-SA-3.0"
    report["public_benchmark_fingerprint"] = hashlib.sha256(json.dumps(
        [{"id": case["id"], "prompt": case["prompt"], "expected": case["expected"],
          "options": case["options"]} for case in PUBLIC_BENCHMARK_CASES],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    report["public_benchmark_metrics"] = compute_metrics(
        list(PUBLIC_BENCHMARK_CASES),
        {case["id"]: candidate_results[case["id"]] for case in PUBLIC_BENCHMARK_CASES},
        {case["id"]: baseline_predictions[case["id"]] for case in PUBLIC_BENCHMARK_CASES},
    )
    report["smoke_metrics"] = compute_metrics(
        list(BENCHMARK_CASES),
        {case["id"]: candidate_results[case["id"]] for case in BENCHMARK_CASES},
        {case["id"]: baseline_predictions[case["id"]] for case in BENCHMARK_CASES},
    )
    report["base_model"] = batch.base_model
    report["candidate_batch_id"] = batch.id
    report["dataset_fingerprint"] = hashlib.sha256(json.dumps(
        [{"id": case["id"], "prompt": case["prompt"], "expected": case["expected"],
          "options": case["options"]} for case in fixed_cases],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    if replay_cases:
        report["dataset_fingerprint"] = hashlib.sha256(json.dumps(
            {"benchmark": report["dataset_fingerprint"], "replay": [
                {"id": case["id"], "prompt": case["prompt"], "expected": case["expected"],
                 "options": case["options"]} for case in replay_cases]},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
    report["replay_sample_count"] = len(replay_cases)
    report["evaluation_set_ids"] = list(batch.evaluation_set_ids_json or [])
    report["probability_source"] = "model_generated_distribution"

    from services.finetune_dataset import snapshot_sources_currently_allowed
    db.refresh(batch)
    if batch.cancel_requested_at is not None or not snapshot_sources_currently_allowed(
            db, owner_id, int(batch.domain_id), batch.source_manifest_json):
        raise EvaluationInvalid("评测期间训练来源授权已撤回；报告未发布")
    batch.acc = report["accuracy"]
    batch.ece = report["ece"]
    batch.agree = report["baseline_agreement"]
    batch.evaluation_report_json = report
    batch.evaluated_at = utcnow()
    batch.evaluation_status = "completed"
    batch.evaluation_error = None
    batch.status = "evaluated"
    batch.gate_verdict, batch.gate_reason = _gate_evaluation(batch)
    db.commit()
    db.refresh(batch)
    return {**report, "gate_verdict": batch.gate_verdict, "gate_reason": batch.gate_reason}


def queue_evaluation(db: Session, owner_id: str, batch_id: int,
                     evaluation_set_ids: object = None) -> FinetuneBatch:
    """Validate scope before a durable evaluator job is made visible to the worker."""
    batch, _domain, _artifact = _load_evaluation_inputs(db, owner_id, batch_id)
    resolve_replay_cases(db, owner_id, batch.domain_id, evaluation_set_ids)
    if batch.evaluation_status in ("queued", "running"):
        raise EvaluationInvalid("该批次已有评测正在进行")
    batch.evaluation_status = "queued"
    batch.evaluation_set_ids_json = list(evaluation_set_ids or [])
    batch.evaluation_error = None
    batch.evaluation_report_json = None
    batch.evaluated_at = None
    batch.acc = None
    batch.ece = None
    batch.agree = None
    batch.gate_verdict = "blocked"
    batch.gate_reason = "真实模型评测排队中；完成三指标报告前禁止切生产"
    db.commit()
    db.refresh(batch)
    return batch


def _gate_evaluation(batch: FinetuneBatch) -> tuple[str, str]:
    from services.finetune import gate

    return gate(batch.acc, batch.ece, bool(batch.hw_ok), batch.agree)
