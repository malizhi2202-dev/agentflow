"""Runtime-neutral policy translation. Missing capability means unsupported."""
import json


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
