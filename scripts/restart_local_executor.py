"""Restart the configured local executor while idle; never prints credentials."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-pid', type=int, default=0)
    parser.add_argument('--start-if-stopped', action='store_true')
    parser.add_argument('--wait-seconds', type=int, default=45)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    launch_environment = dict(os.environ)
    if os.name != 'nt' or (args.expected_pid <= 0 and not args.start_if_stopped) or not 0 <= args.wait_seconds <= 60:
        raise SystemExit('Requires Windows, an explicit PID, and a 0–60 second idle wait')
    for line in (ROOT / 'backend/.env').read_text(encoding='utf-8-sig').splitlines():
        if line.strip() and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            os.environ[key.strip()] = value.strip()
    sys.path.insert(0, str(ROOT / 'backend'))
    from database import SessionLocal
    from models.runtime_executor import RuntimeExecutor
    from models.collab import WorkItemRun
    from services.runtime_executor_service import rotate
    executor_id = os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID')
    if not executor_id:
        raise SystemExit('No configured local executor')
    deadline = time.monotonic() + args.wait_seconds
    while True:
        with SessionLocal() as db:
            row = db.get(RuntimeExecutor, executor_id)
            if not row or row.revoked_at is not None:
                raise SystemExit('Configured executor is unavailable')
            owner_id = row.owner_id
            active = db.query(WorkItemRun.id).filter_by(executor_id=row.id, status='running').first()
        if not active:
            break
        if time.monotonic() >= deadline:
            print(json.dumps({'status':'deferred_active_run'}))
            return 2
        time.sleep(1)
    if not args.apply:
        print(json.dumps({'status':'ready', 'executor_id':executor_id, 'expected_pid':args.expected_pid}))
        return 0
    # Only the explicitly identified daemon in this checkout may be stopped.
    escaped_root = str(ROOT).replace("'", "''")
    command = (
        f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={args.expected_pid}'; "
        f"if ($p -and $p.CommandLine -like '*runtime-daemon.py*' -and $p.CommandLine.Contains('{escaped_root}')) "
        f"{{ Stop-Process -Id {args.expected_pid} -Force }} else {{ throw 'Daemon identity mismatch' }}")
    if args.start_if_stopped:
        command = (f"$p=Get-CimInstance Win32_Process | Where-Object {{ $_.Name -like 'python*' -and $_.CommandLine -like '*runtime-daemon.py*' -and $_.CommandLine.Contains('{escaped_root}') }}; "
                   "if ($p) { throw 'An executor daemon is already running' }")
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    with SessionLocal() as db:
        if db.query(WorkItemRun.id).filter_by(executor_id=executor_id, status='running').first():
            raise SystemExit('A run was admitted during shutdown; restart deferred without rotating credentials')
        _, token = rotate(db, executor_id, owner_id)
    from services.cli_environment import is_database_credential_env
    clean = {key: value for key, value in launch_environment.items()
             if not is_database_credential_env(key) and key.upper() not in ('ENCRYPTION_KEY', 'JWT_SECRET', 'SECRET_KEY')}
    env = dict(clean, AF_EXECUTOR_ID=executor_id, AF_EXECUTOR_TOKEN=token,
               AF_DAEMON_API='http://127.0.0.1:8000')
    stamp = time.strftime('%Y%m%d-%H%M%S')
    stdout = ROOT / f'backend/data/qa-executor-{stamp}.stdout.log'
    stderr = ROOT / f'backend/data/qa-executor-{stamp}.stderr.log'
    pid_file = ROOT / f'backend/data/qa-executor-{stamp}.pid'
    def quoted(value):
        return "'" + str(value).replace("'", "''") + "'"
    command = (f"$p=Start-Process -FilePath {quoted(ROOT / 'backend/.venv/Scripts/python.exe')} "
        f"-ArgumentList @({quoted(ROOT / 'scripts/runtime-daemon.py')},'--interval','15','--refresh-models') "
        f"-WorkingDirectory {quoted(ROOT)} -WindowStyle Hidden -PassThru "
        f"-RedirectStandardOutput {quoted(stdout)} -RedirectStandardError {quoted(stderr)}; "
        f"[System.IO.File]::WriteAllText({quoted(pid_file)}, [string]$p.Id)")
    launched = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command],
        check=True, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    print(json.dumps({'status':'started', 'pid':int(pid_file.read_text().strip()), 'executor_id':executor_id,
                      'stdout_log':str(stdout), 'stderr_log':str(stderr)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
