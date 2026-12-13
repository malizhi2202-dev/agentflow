"""Runtime-neutral policy translation. Missing capability means unsupported."""
import json
import hashlib
import os
import tempfile
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def local_encoding():
    """Never fetch a vocabulary on a live request, including on offline workers."""
    cache = os.getenv('TIKTOKEN_CACHE_DIR', os.getenv('DATA_GYM_CACHE_DIR',
                      os.path.join(tempfile.gettempdir(), 'data-gym-cache')))
    url = b'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken'
    try:
        if not cache:
            return None
        path = Path(cache) / hashlib.sha1(url).hexdigest()
        if hashlib.sha256(path.read_bytes()).hexdigest() != '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d':
            return None
        import tiktoken
        return tiktoken.get_encoding('o200k_base')
    except (ImportError, OSError, ValueError):
        return None


def visible_tokens(text):
    encoding = local_encoding()
    if encoding is None:
        return len(text.encode('utf-8'))
    return len(encoding.encode_ordinary(text))


class RunGuard:
    """Count changed usage receipts across turns, excluding resumed thread history."""
    def __init__(self, policy):
        self.policy = policy
        self.loops = self.tools = self.repeats = 0
        self.previous = self.reason = None
        self._reset_output()

    def _reset_output(self):
        self.fragments = []
        self.pending_bytes = self.counted = 0

    def delta(self, text):
        """Re-encode across chunk boundaries only when new bytes could reach the cap."""
        if self.reason or not text:
            return
        cap = min(self.policy.get(k, 10**12) for k in
                  ('output_tokens', 'loop_tokens', 'remaining_tokens', 'skill_remaining_tokens'))
        self.fragments.append(text)
        self.pending_bytes += len(text.encode('utf-8'))
        if self.counted + self.pending_bytes >= cap:
            self.counted = visible_tokens(''.join(self.fragments))
            self.pending_bytes = 0
            if self.counted >= cap:
                self.reason = 'output_tokens'

    def observe(self, totals, previous, last):
        if not totals or totals == previous or self.reason:
            return
        if not isinstance(last, dict):
            last = {}
        size = 0
        for key, source in (('input_tokens','inputTokens'), ('output_tokens','outputTokens')):
            value = last.get(source)
            if type(value) is not int:
                value = totals.get(key, 0) - (previous or {}).get(key, 0)
            size += max(0, value)
        if not size:
            return
        self._reset_output()
        self.loops += 1
        self.tools = 0
        if size > self.policy.get('loop_tokens', 10**12):
            self.reason = 'loop_tokens'
        elif self.loops >= self.policy.get('max_loops', 10**12):
            self.reason = 'max_loops'

    def tool(self, fingerprint):
        self.tools += 1
        self.repeats = self.repeats + 1 if fingerprint == self.previous else 1
        self.previous = fingerprint
        if self.repeats >= self.policy.get('stall_limit', 10**12):
            self.reason = 'stall_limit'
        elif self.tools >= self.policy.get('tool_calls', 10**12):
            self.reason = 'tool_calls'


def probe_capabilities(argv,runtime,entrypoint,*,env=None,run=None):
    """Probe exact binary/profile/entry; never infer capabilities by version."""
    import subprocess
    import tempfile
    from pathlib import Path
    run=run or subprocess.run
    def execute(args):
        return run([*argv,*args],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=10,env=env)
    try:
        help_args=['exec','--help'] if runtime=='codex' and entrypoint=='exec' else ['app-server','--help'] if runtime=='codex' and entrypoint=='app-server' else ['--help']
        response=execute(help_args)
        help_text=response.stdout if response.returncode==0 else ''
        caps=discover_capabilities(runtime,entrypoint,help_text)
        if runtime=='codex' and entrypoint=='app-server':
            response=execute(['app-server','--strict-config','--config','model_auto_compact_token_limit=45000','--print-startup-config'])
            if response.returncode==0:
                try:
                    config=json.loads(response.stdout)
                    def enabled(value):
                        return isinstance(value,dict) and (value.get('model_auto_compact_token_limit')==45000 or any(enabled(v) for v in value.values()))
                    if enabled(config):
                        caps.append('native_compaction')
                except ValueError:
                    pass
            server_help=execute(['app-server','--help'])
            if 'generate-json-schema' in (server_help.stdout or ''):
                with tempfile.TemporaryDirectory(prefix='af-protocol-probe-') as directory:
                    response=execute(['app-server','generate-json-schema','--out',directory])
                    if response.returncode==0:
                        for path in Path(directory).rglob('*.json'):
                            if path.stat().st_size>5_000_000:
                                continue
                            body=path.read_text(encoding='utf-8')
                            caps+=discover_capabilities(runtime,entrypoint,help_text,body)
                            for method,cap in [('thread/compact/start','compact_rpc'),('turn/steer','steer_rpc')] if entrypoint=='app-server' else []:
                                if '"'+method+'"' in body:
                                    caps.append(cap)
        return sorted(set(caps))
    except (OSError,subprocess.SubprocessError,ValueError):
        return []


def discover_capabilities(runtime, entrypoint, help_text='', schema_text=''):
    caps=[]
    if '--max-turns' in help_text and runtime=='claude_code' and entrypoint=='print':
        caps.append('turn_limit')
    if '--max-budget-usd' in help_text and runtime=='claude_code' and entrypoint=='print':
        caps.append('cost_limit')
    if runtime=='codex' and entrypoint=='app-server':
        try:
            schema=json.loads(schema_text)
        except (ValueError,TypeError):
            schema={}
        encoded=json.dumps(schema)
        if '"model_auto_compact_token_limit"' in encoded:
            caps.append('native_compaction')
        if '"model_context_window"' in encoded:
            caps.append('context_limit')
    return caps


def cli_budget_args(runtime,entrypoint,capabilities,policy):
    caps=set(capabilities or [])
    args=[]
    if runtime=='codex' and entrypoint=='app-server':
        for cap,key,field in [('native_compaction','model_auto_compact_token_limit','compact_at_tokens')]:
            value=policy.get(field)
            if cap in caps and type(value) is int and value>0:
                args+=['--config',f'{key}={value}']
        # Never invent/raise a model's actual context window from a quota value.
    elif runtime=='claude_code' and entrypoint=='print' and 'turn_limit' in caps:
        args+=['--max-turns','16']
    return args
