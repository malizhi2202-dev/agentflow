"""Share the transport-only contract with standalone executor installations."""
import importlib.util
from pathlib import Path
from functools import lru_cache


@lru_cache(maxsize=1)
def contract():
    spec=importlib.util.spec_from_file_location('af_runtime_budget_contract',Path(__file__).resolve().parents[2]/'scripts/runtime_budget_contract.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=32)
def probe(binary,runtime,entrypoint):
    from services.cli_environment import build_cli_child_env
    return contract().probe_capabilities([binary],runtime,entrypoint,env=build_cli_child_env())
