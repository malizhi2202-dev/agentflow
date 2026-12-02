"""Read-only local training hardware and LLaMA-Factory CLI probe."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path


def _numeric_values(output: str) -> list[float]:
    values = []
    for line in output.splitlines():
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", line)
        if match:
            values.append(float(match.group(1)))
    return values


def _hardware() -> tuple[float | None, float | None]:
    """Return (largest NVIDIA GPU VRAM GB, Apple unified memory GB)."""
    if platform.system() == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True,
                timeout=1, check=False,
            )
            if result.returncode == 0:
                values = _numeric_values(result.stdout)
                if values:
                    return None, round(values[0] / (1024 ** 3), 1)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return None, None

    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=1, check=False,
        )
        if result.returncode == 0:
            values = _numeric_values(result.stdout)
            if values:
                return round(max(values) / 1024, 1), None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None, None


def llamafactory_cli_path() -> str | None:
    configured = os.environ.get("AGENTFLOW_LLAMFACTORY_CLI", "").strip()
    if configured:
        if os.path.isfile(configured) and os.access(configured, os.X_OK):
            return configured
        return None
    return shutil.which("llamafactory-cli")


def validate_base_model(value: str | None) -> str | None:
    """Accept a Hugging Face model ID or a path inside an explicit model root."""
    model = (value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+", model):
        return model
    configured_root = os.environ.get("AGENTFLOW_MODEL_ROOT", "").strip()
    if not configured_root or not model or any(ord(char) < 32 for char in model):
        return None
    try:
        root = Path(configured_root).expanduser().resolve(strict=True)
        path = Path(model).expanduser().resolve(strict=True)
        if path.is_dir() and path != root and root in path.parents:
            return str(path)
    except (OSError, RuntimeError):
        return None
    return None


def preflight() -> dict:
    """Probe in bounded time and explain every local training blocker."""
    gpu_vram_gb, unified_memory_gb = _hardware()
    hardware_ok = bool(
        gpu_vram_gb is not None and gpu_vram_gb >= 8
        or platform.system() == "Darwin" and unified_memory_gb is not None and unified_memory_gb >= 16
    )
    engine_path = llamafactory_cli_path()
    reasons = []
    if not hardware_ok:
        if platform.system() == "Darwin":
            reasons.append("本机训练需要 Apple 统一内存至少 16GB；当前未达到或无法读取")
        else:
            reasons.append("本机训练需要 NVIDIA GPU 显存至少 8GB；当前未达到或无法读取")
    if not engine_path:
        reasons.append("未找到可执行的 LLaMA-Factory CLI；请自行安装并配置 PATH 或 AGENTFLOW_LLAMFACTORY_CLI")
    return {
        "platform": platform.system(),
        "gpu_vram_gb": gpu_vram_gb,
        "unified_memory_gb": unified_memory_gb,
        "hardware_ok": hardware_ok,
        "engine_available": bool(engine_path),
        "prerequisites_met": hardware_ok and bool(engine_path),
        "reasons": reasons,
        "probe_timeout_seconds": 1,
    }
