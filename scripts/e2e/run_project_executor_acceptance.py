"""Exercise a real DSh/Codex executor against an isolated FastAPI + MySQL service.

Run from the repository root with:
    ACCEPTANCE_RUNTIME=codex PYTHONPATH=backend:scripts python3 scripts/e2e/run_project_executor_acceptance.py

The default harness clones a public, read-only upstream repository into a
temporary bare cache. Set ACCEPTANCE_RESOURCE=local_directory to exercise an
executor-bound local checkout in-place. Neither mode pushes to upstream.
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import hashlib
from pathlib import Path

import httpx
from passwords import hash_password
from mysql_acceptance_db import disposable_mysql_url, MySQLTestConnection

ROOT = Path(__file__).resolve().parents[2]
DATABASE_URL = disposable_mysql_url()
runtime_mode = os.environ.get('ACCEPTANCE_RUNTIME', 'codex').strip().lower()
if runtime_mode not in ('dsh', 'codex'):
    raise SystemExit('ACCEPTANCE_RUNTIME 仅支持 dsh 或 codex')
resource_mode = os.environ.get('ACCEPTANCE_RESOURCE', 'github_repo').strip().lower()
if resource_mode not in ('github_repo', 'local_directory', 'multi_github'):
    raise SystemExit('ACCEPTANCE_RESOURCE 仅支持 github_repo、local_directory 或 multi_github')
execution_mode = os.environ.get('ACCEPTANCE_EXECUTION_MODE', 'in_place').strip().lower()
if execution_mode not in ('in_place', 'worktree'):
    raise SystemExit('ACCEPTANCE_EXECUTION_MODE 仅支持 in_place 或 worktree')
area = Path(tempfile.mkdtemp(prefix='agentflow-project-executor-'))
workroot = area / 'workspaces'
workroot.mkdir()
user, password = 'acceptance', secrets.token_urlsafe(24)
peer, peer_password = 'peer', secrets.token_urlsafe(24)
(area / 'users.json').write_text(json.dumps({'users': [
    {'id': uid, 'name': uid, 'role': 'member', 'active': True,
     'password_hash': hash_password(secret), 'must_change_password': False,
     'custom_permissions': ['project:read', 'project:write'], 'project_ids': []}
    for uid, secret in ((user, password), (peer, peer_password))
]}))
with socket.socket() as probe:
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
env = dict(os.environ,
    PYTHONPATH=f"{ROOT / 'backend'}:{ROOT / 'scripts'}",
    PROJECT_ROOT=str(area / 'project-root'),
    PROJECT_CONFIG_FILE=str(area / 'projects.json'),
    MEMORY_UPLOAD_ROOT=str(area / 'uploads'),
    DATABASE_URL=DATABASE_URL,
    DEPLOY_MODE='localhost', AUTH_DEBUG_HEADER_ENABLED='false',
    RUNTIME_EXEC_ENABLED='false', METRICS_DEMO='false',
    AF_RUNTIME_WORKSPACE_ROOT=str(workroot))
server_log = (area / 'server.log').open('w')
daemon_log = (area / 'daemon.log').open('w')
server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', str(port)],
                          cwd=ROOT / 'backend', env=env, stdout=server_log, stderr=server_log)
daemon = None
try:
    base = f'http://127.0.0.1:{port}'
    last_probe = "no response"
    for _ in range(300):
        if server.poll() is not None:
            raise RuntimeError(f'server exited; log={area / "server.log"}')
        try:
            probe_response = httpx.get(base + '/api/auth/me', timeout=2, trust_env=False)
            last_probe = f'HTTP {probe_response.status_code}'
            if probe_response.status_code == 401:
                break
        except httpx.HTTPError as exc:
            last_probe = f'{type(exc).__name__}: {exc}'
        time.sleep(.2)
    else:
        raise TimeoutError(f'isolated server startup timed out; last_probe={last_probe}; log={area / "server.log"}')

    client = httpx.Client(base_url=base, timeout=180)
    login = client.post('/api/auth/login', json={'user_id': user, 'password': password})
    assert login.status_code == 200, login.text

    # These harness users live in the legacy JSON store. Create a disposable
    # workspace explicitly because migration 121 only seeds app_users rows.
    workspace_response = client.post('/api/workspaces', json={
        'name': '项目执行器验收工作区', 'issue_prefix': 'EXE'})
    assert workspace_response.status_code == 201, workspace_response.text
    workspace_id = workspace_response.json()['workspace']['id']
    member_response = client.post(f'/api/workspaces/{workspace_id}/members', json={'user_id': peer})
    assert member_response.status_code == 201, member_response.text
    client.headers['X-Workspace-ID'] = str(workspace_id)

    def call(method, path, **kwargs):
        response = client.request(method, path, **kwargs)
        assert response.is_success, f'{method} {path}: {response.status_code} {response.text}'
        return response.json()

    secret = call('POST', '/api/runtimes/executors', json={
        'name': f'Isolated {runtime_mode.upper()} Acceptance',
    })
    executor_id, token = secret['executor']['id'], secret['token']
    state_dir = area / 'daemon-state'
    daemon_entry = area / 'run_daemon.py'
    daemon_entry.write_text(
        'import importlib.util, os, sys\n'
        f'spec = importlib.util.spec_from_file_location("runtime_daemon", {str(ROOT / "scripts" / "runtime-daemon.py")!r})\n'
        'runtime_daemon = importlib.util.module_from_spec(spec)\n'
        'sys.modules[spec.name] = runtime_daemon\n'
        'spec.loader.exec_module(runtime_daemon)\n'
        f'runtime_daemon.STATE_DIR = {str(state_dir)!r}\n'
        f'runtime_daemon.STATE_FILE = {str(state_dir / "daemon.json")!r}\n'
        'sys.argv = ["runtime-daemon.py", "--api", os.environ["AF_DAEMON_API"], "--interval", "2"]\n'
        'raise SystemExit(runtime_daemon.main())\n',
        encoding='utf-8',
    )
    daemon_env = dict(env, AF_DAEMON_API=base, AF_EXECUTOR_ID=executor_id,
                      AF_EXECUTOR_TOKEN=token)
    daemon = subprocess.Popen([sys.executable, str(daemon_entry)], cwd=ROOT / 'scripts',
                              env=daemon_env, stdout=daemon_log, stderr=daemon_log)
    runtime = None
    ready_deadline = time.monotonic() + 150
    while time.monotonic() < ready_deadline:
        if daemon.poll() is not None:
            raise RuntimeError(f'runtime-daemon exited before registration; log={area / "daemon.log"}')
        try:
            rows = call('GET', '/api/runtimes')['runtimes']
            runtime = next((row for row in rows if row['executor_id'] == executor_id
                            and row['cli'] == runtime_mode), None)
            if runtime and runtime['task_execution_ready'] and runtime['status'] == 'online':
                break
        except httpx.HTTPError:
            pass
        time.sleep(.5)
    else:
        raise TimeoutError(f'runtime-daemon did not register an online {runtime_mode} executor; log={area / "daemon.log"}')

    project = call('POST', '/api/projects', json={
        'name': 'Code Workspace Acceptance',
        'requirement_raw': f'Verify an isolated local {runtime_mode.upper()} code change.',
    })
    project_id = project['id']
    resources = []
    if resource_mode == 'local_directory':
        local_checkout = area / 'local-checkout'
        local_checkout.mkdir()
        (local_checkout / 'README').write_text('AgentFlow local directory acceptance\n', encoding='utf-8')
        if execution_mode == 'worktree':
            subprocess.run(['git', 'init', '-b', 'main', str(local_checkout)], check=True,
                           capture_output=True)
            subprocess.run(['git', '-C', str(local_checkout), 'config', 'user.email',
                            'acceptance@example.invalid'], check=True)
            subprocess.run(['git', '-C', str(local_checkout), 'config', 'user.name',
                            'AgentFlow Acceptance'], check=True)
            subprocess.run(['git', '-C', str(local_checkout), 'add', 'README'], check=True)
            subprocess.run(['git', '-C', str(local_checkout), 'commit', '-m', 'acceptance baseline'],
                           check=True, capture_output=True)
            (local_checkout / 'README').write_text(
                'AgentFlow local directory acceptance\nUser uncommitted baseline\n', encoding='utf-8')
        source_status = subprocess.run(['git', '-C', str(local_checkout), 'status', '--porcelain'],
                                       capture_output=True, text=True, check=True).stdout if execution_mode == 'worktree' else None
        resource = call('POST', f'/api/projects/{project_id}/resources', json={
            'type': 'local_directory', 'executor_id': executor_id,
            'local_path': str(local_checkout), 'execution_mode': execution_mode,
        })['resource']
        resources.append(resource)
    elif resource_mode == 'multi_github':
        local_checkout = None
        for repo, ref in (('Hello-World', 'master'), ('Spoon-Knife', 'main')):
            resources.append(call('POST', f'/api/projects/{project_id}/resources', json={
                'type': 'github_repo', 'url': f'https://github.com/octocat/{repo}.git',
                'ref': ref, 'default_branch_hint': ref,
            })['resource'])
        resource = resources[0]
    else:
        local_checkout = None
        resource = call('POST', f'/api/projects/{project_id}/resources', json={
            'type': 'github_repo', 'url': 'https://github.com/octocat/Hello-World.git',
            'ref': '', 'default_branch_hint': 'master',
        })['resource']
        resources.append(resource)
    marker = 'AGENTFLOW_WORKSPACE_ACCEPTANCE_20261116'
    if resource_mode == 'multi_github':
        change_request = (
            f'Both project repositories are checked out under separate repo-<resource_id> directories. '
            f'In each repository, find its existing README file (README or README.md) and append one new '
            f'line containing exactly {marker}. Preserve existing content. Do not create files, modify '
            'other files, or push.'
        )
    else:
        change_request = (
            f'Find the existing project README file named README or README.md (prefer README if both exist). '
            f'Append one new line containing exactly {marker} and preserve all existing content. '
            'Do not create a new file, run git push, or change any other file.'
        )
    agent = call('POST', '/api/agents', json={
        'name': f'{runtime_mode.upper()} Workspace Agent', 'runtime': runtime_mode,
        'runtime_registry_id': runtime['id'], 'model_provider': 'cli',
        'model_name': 'gpt-6-luna' if runtime_mode == 'codex' else '',
        'system_prompt': 'You are a coding agent. Make only the requested changes in the project repository workspaces and report them.',
    })
    if runtime_mode == 'codex':
        assert agent['runtime'] == 'codex' and agent['model_name'] == 'gpt-6-luna', agent
    task = call('POST', '/api/tasks', json={
        'title': 'Append workspace acceptance marker',
        'description': change_request,
        'project_id': project_id, 'assignee_kind': 'agent', 'assignee_id': str(agent['id']),
        'status': 'todo', 'triage_state': 'triaged',
    })
    task_id = task['task']['id']
    assert task.get('run'), task

    run_deadline = time.monotonic() + 480
    while True:
        if daemon.poll() is not None:
            raise RuntimeError(f'runtime-daemon exited during execution; log={area / "daemon.log"}')
        runs = call('GET', f'/api/tasks/{task_id}/runs')['runs']
        if runs and runs[0]['status'] in ('succeeded', 'failed', 'cancelled'):
            break
        if time.monotonic() >= run_deadline:
            raise TimeoutError(f'runtime-daemon did not finish the project task in 480s; artifacts={area}')
        time.sleep(.5)
    assert len(runs) == 1 and runs[0]['status'] == 'succeeded', runs
    assert runs[0]['summary'].strip(), runs
    if resource_mode == 'local_directory':
        assert str(local_checkout) not in runs[0]['summary'], runs[0]['summary']
        assert 'local_directory_v1' in runtime.get('capabilities', []), runtime
        if execution_mode == 'worktree':
            assert 'local_directory_worktree_v1' in runtime.get('capabilities', []), runtime
    run_pk = runs[0]['id']
    patch_bytes = 0
    if resource_mode == 'local_directory' and execution_mode == 'in_place':
        local_result = (local_checkout / 'README').read_text(encoding='utf-8')
        assert local_result.count('AGENTFLOW_WORKSPACE_ACCEPTANCE_20261116') == 1, local_result
        patch = client.get(f'/api/tasks/{task_id}/runs/{run_pk}/diff.patch')
        assert patch.status_code == 404, (patch.status_code, patch.text)
    else:
        patch = client.get(f'/api/tasks/{task_id}/runs/{run_pk}/diff.patch')
        assert patch.status_code == 200, (patch.status_code, patch.text)
        diff = patch.text
        assert (marker in diff
                and any(name in diff for name in ('README', 'README.md'))), diff[:1000]
        if resource_mode == 'multi_github':
            assert diff.count(marker) == len(resources), diff[:3000]
            for entry in resources:
                assert f"repo-{entry['id']}/" in diff, diff[:3000]
        patch_bytes = len(patch.content)

    db = MySQLTestConnection()
    events = db.execute('SELECT event_type, payload_json FROM execution_events WHERE run_id=%s ORDER BY sequence',
                        (runs[0]['run_id'],)).fetchall()
    workspace = [json.loads(body) for kind, body in events if kind == 'workspace']
    if resource_mode == 'local_directory':
        assert all(str(local_checkout) not in body for _, body in events), events
    if resource_mode == 'local_directory' and execution_mode == 'in_place':
        assert not workspace, workspace
        assert not list(workroot.glob('task-*')), list(workroot.glob('task-*'))
        branch = None
        changed_files = ['README']
    else:
        assert len(workspace) == len(resources), workspace
        workspace_by_resource = {entry['resource_id']: entry for entry in workspace}
        assert set(workspace_by_resource) == {entry['id'] for entry in resources}, workspace
        for entry in workspace:
            assert entry['branch'].startswith('agentflow/task-'), entry
            if resource_mode == 'multi_github':
                assert all(path.startswith(f"repo-{entry['resource_id']}/")
                           for path in entry['changed_files']), entry
            else:
                assert entry['changed_files'] in (['README'], ['README.md']), entry
        worktree_pattern = 'local-task-*' if resource_mode == 'local_directory' else 'task-*'
        assert not list(workroot.glob(worktree_pattern)), list(workroot.glob(worktree_pattern))
        branch = workspace[0]['branch']
        changed_files = [path for entry in workspace for path in entry['changed_files']]
        if resource_mode == 'local_directory':
            assert workspace[0].get('source_commit'), workspace[0]
            assert (local_checkout / 'README').read_text(encoding='utf-8') == (
                'AgentFlow local directory acceptance\nUser uncommitted baseline\n')
            assert subprocess.run(['git', '-C', str(local_checkout), 'status', '--porcelain'],
                                  capture_output=True, text=True, check=True).stdout == source_status
            assert subprocess.run(['git', '-C', str(local_checkout), 'branch', '--show-current'],
                                  capture_output=True, text=True, check=True).stdout.strip() == 'main'
            durable_commit = subprocess.run(
                ['git', '-C', str(local_checkout), 'rev-parse', f"refs/heads/{branch}"],
                capture_output=True, text=True, check=True).stdout.strip()
            assert durable_commit == workspace[0]['commit'], (durable_commit, workspace[0])
    peer_client = httpx.Client(base_url=base, timeout=30)
    peer_login = peer_client.post('/api/auth/login', json={'user_id': peer, 'password': peer_password})
    assert peer_login.status_code == 200, peer_login.text
    peer_client.headers['X-Workspace-ID'] = str(workspace_id)
    assert peer_client.get(f'/api/tasks/{task_id}/runs/{run_pk}/diff.patch').status_code == 404
    peer_client.close()
    if resource_mode in ('github_repo', 'multi_github'):
        for entry in workspace:
            project_resource = next(row for row in resources if row['id'] == entry['resource_id'])
            bare_repo = workroot / '.repos' / (hashlib.sha256(project_resource['url'].encode()).hexdigest() + '.git')
            durable_commit = subprocess.run(
                ['git', '--git-dir', str(bare_repo), 'rev-parse', f"refs/heads/{entry['branch']}"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            assert durable_commit == entry['commit'], (durable_commit, entry)
    print(json.dumps({
        'passed': True, 'runtime': runtime_mode,
        'model': agent['model_name'] or 'runtime-default', 'resource': resource_mode,
        'execution_mode': execution_mode if resource_mode == 'local_directory' else None,
        'executor_ready': runtime['task_execution_ready'],
        'task_run_status': runs[0]['status'], 'branch': branch,
        'changed_files': changed_files, 'patch_bytes': patch_bytes,
        'remote_repo_unchanged': resource_mode in ('github_repo', 'multi_github'),
        'local_checkout_unchanged': resource_mode == 'local_directory' and execution_mode == 'worktree',
        'checks': ['real_daemon_discovery_and_registration', 'daemon_queue_poll_and_claim',
                   f'{resource_mode}_resource_bound_to_executor', f'{runtime_mode}_workspace_write',
                   'cross_user_patch_denied', 'workspace_or_lock_cleanup'],
        'artifacts': str(area),
    }, ensure_ascii=False))
    client.close()
finally:
    if daemon is not None and daemon.poll() is None:
        daemon.terminate()
        try:
            daemon.wait(timeout=15)
        except subprocess.TimeoutExpired:
            daemon.kill()
            daemon.wait()
    server.terminate()
    try:
        server.wait(timeout=15)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()
    server_log.close()
    daemon_log.close()
