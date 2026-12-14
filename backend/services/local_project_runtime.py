"""Opt-in cohost workspaces and app hosting. Never authors application files."""
from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.request
import urllib.error
from uuid import uuid4

_hosts: dict[int, dict] = {}
_lock = threading.RLock()


def task_tool_budget(run):
    sources = json.loads(run.prompt_sources_json or '[]')
    for source in sources:
        if source.get('source_type') == 'tool_budget':
            value=source.get('source_id')
            return (value if type(value) is int and 3<=value<=128 else 12), True
    if sources:
        return 12, False
    value=int(os.environ.get(f'AF_TASK_{getattr(run,"work_item_id",0)}_TOOL_BUDGET','24'))
    if not 3<=value<=128:
        raise ValueError('任务单轮工具配额必须为3至128的整数')
    return value, True


def _intent_file():
    return Path(__file__).resolve().parents[1] / 'data/local-project-hosts.json'


def load_intents():
    file = _intent_file()
    if not file.exists():
        return {}
    data = json.loads(file.read_text(encoding='utf-8'))
    return {key: value for key, value in data.items() if str(key).isdigit()
            and isinstance(value, str)
            and re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*', value)}


def remember_intent(project_id, module):
    if not os.environ.get('AF_LOCAL_PROJECT_ROOT') or not os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID'):
        return
    with _lock:
        data = load_intents()
        if module is None:
            data.pop(str(project_id), None)
        else:
            data[str(project_id)] = module
        file = _intent_file()
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix('.tmp')
        temporary.write_text(json.dumps(data), encoding='utf-8')
        temporary.replace(file)


def restore_hosts():
    """Replay Agent-authorized hosting, with current ownership/path validation."""
    if not os.environ.get('AF_LOCAL_PROJECT_ROOT') or not os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID'):
        return
    from database import SessionLocal
    from models.project import Project
    from models.user import AppUser
    from models.execution_event import ExecutionEvent
    intents = load_intents()
    with SessionLocal() as db:
        if not _intent_file().exists():
            # One-time migration of successful, durable Agent tool receipts.
            seen = set()
            for event in db.query(ExecutionEvent).filter_by(event_type='tool_result').order_by(ExecutionEvent.id.desc()):
                try:
                    payload = json.loads(event.payload_json or '{}')
                    output = json.loads(payload.get('output') or '{}')
                except (ValueError, TypeError):
                    continue
                if payload.get('name') != 'project_runtime' or payload.get('is_error'):
                    continue
                key = str(output.get('project_id', ''))
                if key.isdigit() and key not in seen and 'services' in output:
                    seen.add(key)
                    if not output.get('services'):
                        continue
                    # Status alone cannot authorize replay of a start.
                    if not output.get('backend_url'):
                        seen.remove(key)
                        continue
                    intents[key] = 'backend.main:app'
        for key, module in intents.items():
            try:
                project = db.get(Project, int(key))
                owner = db.get(AppUser, project.owner_id) if project else None
                if not owner or not owner.active:
                    continue
                user = {'id': owner.id, 'workspace_id': project.workspace_id}
                start(project_info(db, user, project.id), module)
            except Exception as exc:
                print(f'[local-project] restore {key}: {type(exc).__name__}')


def _root() -> Path:
    value = os.environ.get('AF_LOCAL_PROJECT_ROOT', '')
    if not value or not os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID'):
        raise ValueError('本机项目托管尚未配置')
    return Path(value).resolve()


def _python() -> str:
    if os.name != 'nt':
        return sys.executable
    # Provision a reusable platform toolchain, not a project scaffold. Store
    # aliases cannot start inside the task sandbox; real copied binaries can.
    root = Path(__file__).resolve().parents[1] / 'data/toolchains/python'
    with _lock:
        if not (root / 'python313._pth').exists():
            root.mkdir(parents=True, exist_ok=True)
            base = Path(sys.base_prefix)
            for name in ('python.exe', 'python313.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt'):
                if (base / name).is_file():
                    shutil.copy2(base / name, root / name)
            shutil.copytree(base / 'DLLs', root / 'DLLs', dirs_exist_ok=True)
            site = Path(__file__).resolve().parents[1] / '.venv/Lib/site-packages'
            (root / 'python313._pth').write_text('\n'.join((str(base / 'Lib'), 'DLLs', str(site), 'import site')), encoding='utf-8')
    return str(root / 'python.exe')


def allocate_workspace(db, user: dict, agent) -> dict:
    from models.runtime_registry import RuntimeRegistry
    from services.runtime_registry import _task_execution_ready
    runtime = db.get(RuntimeRegistry, agent.runtime_registry_id) if agent.runtime_registry_id else None
    if (not runtime or runtime.owner_id != user['id'] or agent.owner_id != user['id']
            or runtime.executor_id != os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID')
            or not _task_execution_ready(db, runtime)):
        raise ValueError('需选择本人已配置的在线同机执行器')
    root = _root()
    root.mkdir(parents=True, exist_ok=True)
    directory = root / ('project-' + uuid4().hex[:16])
    directory.mkdir()  # Never reuse a directory or copy an older project.
    return {'type': 'local_directory', 'executor_id': runtime.executor_id,
            'local_path': str(directory), 'execution_mode': 'in_place'}


def browser_executable():
    # Toolchain metadata only; never read or reuse a person's browser profile.
    for variable in ('ProgramFiles', 'ProgramFiles(x86)'):
        base = os.environ.get(variable)
        if base:
            for relative in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
                candidate = Path(base) / relative
                if candidate.is_file():
                    return str(candidate)
    return next((path for name in ('chromium', 'chromium-browser', 'google-chrome')
                 if (path := shutil.which(name))), None)


def android_target(project) -> bool:
    return bool(project and re.search(r'(?i)(?<![a-z])android(?![a-z])|安卓',
                                      f'{project.name} {project.requirement_raw or ""}'))


ANDROID_UI_REVIEW = (
    '移动端可用性验收（仅涉及界面交付时适用）：按用户目标组织导航，'
    '不能把多个独立流程、编辑表单和全部历史堆在一张长滚动页。'
    '列表中主操作应易辨认，次要操作按需展开，删除等破坏性操作须可确认或撤销。'
    '在授权模拟器上核对实际应用前台包名和当前构建，图库、桌面及旧截图不能证明当前版本可用。'
    '核查多条记录、键盘弹出和返回时能否找到并完成主要操作，检查遮挡、误触、输入丢失和操作反馈。'
    '留下对应版本的页面截图、操作前后状态及结果。复核须说明核对了哪些证据。'
    '流程混杂、关键操作不可达或误删风险未解决时不通过；缺少证据时明确列出缺口。'
    '只读复核或仅测试的任务不得因此扩大修改权限。'
)


def project_info(db, user: dict, project_id: int) -> dict:
    from models.project import Project
    from models.project_resource import ProjectResource
    project = db.get(Project, project_id)
    if not project or project.owner_id != user['id'] or project.workspace_id != user.get('workspace_id'):
        raise ValueError('项目不存在或无权托管')
    resource = db.query(ProjectResource).filter_by(project_id=project_id, type='local_directory',
        executor_id=os.environ.get('AF_LOCAL_PROJECT_EXECUTOR_ID')).first()
    if not resource:
        raise ValueError('项目未绑定同机托管目录')
    directory = Path(resource.url).resolve()
    if not directory.is_relative_to(_root()) or directory == _root():
        raise ValueError('目录不在已配置的自主项目根目录内')
    if os.name == 'nt':
        from services.workspace_inheritance import refresh_inheritance
        refresh_inheritance(directory, _root())
    # Ports are platform allocations, not arbitrary network destinations.
    if project_id > 900:
        raise ValueError('本机项目端口分配已满')
    return {'project_id': project_id, 'directory': str(directory), 'python': _python(),
            'android_target': android_target(project),
            'browser_executable': browser_executable(),
            'backend_port': 8200 + project_id, 'frontend_port': 4200 + project_id,
            'inference_url': f'http://127.0.0.1:8000/api/local-project-inference/{project_id}'}


def execution_contract(info: dict) -> str:
    if info.get('android_target'):
        return ('\n\n自主交付执行契约：以项目原始需求和平台工作项为准。'
                '按实际阶段应用规约。新开发和改源码遵守实施门禁；已有安装包的黑盒验证属于测试阶段，'
                '不以开发阶段的 .specs、TASK.md、auto、设计文档或开发投票为前置。仅限原任务已授权的设备和测试数据。'
                '不得伪造评审、测试或修改原有验收条件。'
                'Android 客户端不要求网页托管。以真实安装包、构建记录、设备和测试证据为准。'
                '只允许使用任务授权的模拟器，禁止操作个人设备。'
                '实现或自测任务：先定位上次未通过或缺证据的第一项，在本轮实际执行新的验证。'
                '已有产物和历史报告只代表起点，环境检查、重复构建、列出待测项均不能代替执行。'
                '异步操作按最终可观察结果验收，操作受理或任务登记不能代替实际结果。'
                '操作失败应查看实际设备状态，查明原因，在权限和门禁允许范围内修复再回归。'
                '仍能继续时不要停下交接；确实受阻时记录本轮尝试、实际错误及解除条件。'
                '仅复核任务保持只读，不代替实现者修改。'
                '团队自行协调实现、测试、修复与复核，未通过不得报告完成。'
                f'{ANDROID_UI_REVIEW}可用 Python：{info["python"]}。\n')
    return ('\n\n自主交付执行契约（用户明确要求各Agent自行协作完成）：\n'
        '平台工作项是本次正式任务依据。缺少TASK、DESIGN、UI-DESIGN、STATE等材料时，'
        '由负责人或当前角色先自行分析并在本项目生成必要材料，再实现；不得要求用户代补或伪造专家投票。'
        'auto字段必须来自已挂载任务技能要求的实际门禁评审；缺项由原总控补齐，不能用用户目标授权替代评审或伪造通过。'
        '业务范围以原始用户目标为准，平台的托管能力示例不构成额外业务需求；若旧材料误把示例当目标，由原负责人核对来源后自行纠正。不要读取、复制旧项目。发现代码或依赖错误自行修复，'
        '超出当前角色时用create_task execute=true明确交给有权调用的其他角色；只有实际验证后才能宣称可用。'
        '负责人先完成规划并实际派发后端、前端、测试任务，测试角色发现问题需修复或派发修复，不能只报告阻断。\n'
        '托管页面交付入口使用localhost，与当前127.0.0.1平台入口分开；服务仍仅监听loopback。'
        '项目会话Cookie须使用项目唯一名称，不复用平台af_session，避免同一浏览器中覆盖平台或其他项目登录。\n'
        '全新系统的初始化、首个管理员及测试账号准备属于项目交付工作：由内部负责人使用项目自身初始化入口生成随机凭据，'
        '验证实际登录并向用户交付；不得等待用户提供全新系统尚不存在的账号。'
        '不要覆盖已有用户或使用其他项目账号，不把密码写入公开文档、源码或监控；需要初始化功能时由项目Agent实现并测试。'
        '平台不替项目创建账号；启动工具也不会自动把平台环境变量当成项目bootstrap配置。\n'
        f'可用Python：{info["python"]}；后端端口 {info["backend_port"]}，前端端口 {info["frontend_port"]}。'
        f'已安装的Chromium兼容浏览器可执行文件：{info.get("browser_executable") or "未发现"}。'
        '浏览器验收由你们编写并运行项目内自动化测试。已安装浏览器可传给Playwright的executablePath，'
        '不要因bundled Chromium下载失败就停止；使用项目目录内的独立临时浏览器配置，仅访问本项目loopback端口。'
        '不要读取、复用用户现有Chrome配置、登录信息或控制桌面浏览器。'
        '长时浏览器测试的外层命令超时须覆盖内部等待及清理；真实模型问答如需等待600秒，外层应至少660秒；'
        '若终端返回运行会话ID，持续轮询至取得真实退出码，不能把暂时无输出当失败或主动终止仍活动的测试。'
        '脚本应输出阶段进度；等待点或断言失败要自行定位、修正测试并重新执行，不能以尚未通过结束交付。'
        '前端工具版本由Agent结合本机Node兼容性与实际安全审计自主选择；历史示例版本不是锁定约束。遇依赖漏洞应自主评估兼容更新或必要迁移、构建并复测，不能仅因示例版本而等待外部批准。npm缓存设为本项目.npm-cache。\n'
        '全新项目没有旧Git基线或历史审查票据是正常情况，不得伪造历史diff、修复提交或评审票据。由团队自行记录当前真实文件清单/审查基线，直接审查当前代码并保留实际测试证据；没有发生的历史事项明确记为不适用，不以缺少旧材料要求外部代补。已有真实风险仍须处理并复测。\n'
        '前后端代码和所有项目文档必须由你们实际编写。后端采用FastAPI，前端React/Vite。'
        '可选推理能力：仅当项目原始需求包含模型问答或多角色分析时，才实现并验收相应功能。'
        '这类真实模型调用可使用平台inference端点：运行时环境AF_PROJECT_INFERENCE_URL，'
        'Authorization: Bearer 加环境AF_PROJECT_INFERENCE_TOKEN，POST JSON {"prompt":"角色指令及问题"}，'
        '返回 {"answer":"真实模型回答"}；原需求明确要求逐角色分析和汇总时，分别真实调用。'
        '禁止mock或预置答案；不要在任务沙箱内寻找或复制CLI凭据，托管后平台会注入仅本项目推理凭据。\n'
        '构建成功后调用project_runtime(action=start,project_id=当前项目,backend_module="backend.main:app")，'
        '托管探测要求后端提供GET /api/health或GET /health，成功返回200且不泄露敏感配置；业务接口验收另行按原始目标执行。'
        '平台托管独立于任务生命周期，不能用临时后台进程代替持久服务。'
        '前端/api代理到上述后端端口；host工具仅启动已写好的后端模块和已构建Vite预览。'
        '调用project_runtime(action=probe)检查前端和健康，再按原始业务验收标准验证实际接口与页面。'
        '仅当原需求包含多角色问答时，可向项目实际问答接口提交真实问题并检查各角色分析及最终答案；不能给账号、权限等其他项目强加/api/ask。'
        '若失败继续改代码、build、start重启和probe，直到原目标要求的功能与验收通过。'
        '若旧Agent文件出现EPERM且不可改写，调用project_runtime(action=repair_permissions)恢复同目录既有权限继承；'
        '平台仅逐文件校验字节一致并保留原件，之后仍由你们重新build、start及原业务验收。'
        '测试通过后评审其他角色任务并更新状态，不得让用户或外部助手验收代替你们完成修复。\n')


def repair_permissions(info: dict):
    from services.workspace_inheritance import rehome_workspace
    with _lock:
        stop(info['project_id'], forget=False)
        return rehome_workspace(Path(info['directory']), _root())


def validate_module(root: Path, module: str) -> str:
    if not isinstance(module, str) or not re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*', module):
        raise ValueError('后端模块格式无效')
    file = (root / (module.split(':')[0].replace('.', '/') + '.py')).resolve()
    if not file.is_relative_to(root.resolve()) or not file.is_file():
        raise ValueError('后端模块必须是项目内已有文件')
    return module


def inference_authorized(project_id: int, token: str) -> bool:
    with _lock:
        host = _hosts.get(project_id)
        return bool(host and token and hmac.compare_digest(host['token'], token))


def public_status(project_id: int) -> dict:
    with _lock:
        host = _hosts.get(project_id)
        if not host:
            return {'project_id': project_id, 'services': {}, 'running': False}
        return {'project_id': project_id, 'services': {name: {
            'running': process.poll() is None, 'pid': process.pid}
            for name, process in host['services'].items()}}


def _spawn(argv, directory, env, log):
    options = {'cwd': directory, 'env': env, 'stdin': subprocess.DEVNULL,
               'stdout': log, 'stderr': subprocess.STDOUT}
    if os.name == 'nt':
        helper = Path(__file__).resolve().parents[2] / 'scripts/windows_runtime_process.py'
        spec = importlib.util.spec_from_file_location('local_project_job', helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.spawn(argv, options)
    return subprocess.Popen(argv, start_new_session=True, **options)


def stop(project_id: int, *, forget=True):
    with _lock:
        if forget:
            remember_intent(project_id, None)
        host = _hosts.pop(project_id, None)
        if host:
            for process in host['services'].values():
                if hasattr(process, 'stop_scope'):
                    process.stop_scope()
                elif process.poll() is None:
                    import signal
                    os.killpg(process.pid, signal.SIGTERM)
            for log in host.get('logs', []):
                log.close()


def start(info: dict, backend_module: str) -> dict:
    root = Path(info['directory']).resolve()
    backend_module = validate_module(root, backend_module)
    frontend = next((path for path in (root, root / 'frontend')
        if (path / 'dist/index.html').is_file() and (path / 'node_modules/vite/bin/vite.js').is_file()), None)
    if frontend is None or not frontend.resolve().is_relative_to(root):
        raise ValueError('请先安装前端依赖并成功执行生产构建')
    vite = frontend / 'node_modules/vite/bin/vite.js'
    if not vite.resolve().is_relative_to(root):
        raise ValueError('前端执行文件必须位于项目内')
    from services.cli_environment import build_cli_child_env
    env = {key: value for key, value in build_cli_child_env().items()
           if not key.upper().startswith(('AF_', 'AGENTFLOW_', 'CODEX_'))}
    token = secrets.token_urlsafe(36)
    env.update(PYTHONIOENCODING='utf-8', PYTHONUTF8='1',
               AF_PROJECT_INFERENCE_URL=info['inference_url'], AF_PROJECT_INFERENCE_TOKEN=token)
    project_id = info['project_id']
    with _lock:
        stop(project_id, forget=False)
        host = {'token': token, 'project_id': project_id, 'services': {}, 'logs': []}
        _hosts[project_id] = host
        try:
            for name, argv, cwd in (
                ('backend', [info['python'], '-m', 'uvicorn', backend_module, '--app-dir', str(root),
                             '--host', '127.0.0.1', '--port', str(info['backend_port'])], root),
                ('frontend', [shutil.which('node') or 'node', str(vite), 'preview', '--host', '127.0.0.1',
                              '--port', str(info['frontend_port']), '--strictPort'], frontend)):
                log = (root / f'.platform-{name}.log').open('ab')
                host['logs'].append(log)
                host['services'][name] = _spawn(argv, str(cwd), env, log)
            remember_intent(project_id, backend_module)
        except Exception:
            stop(project_id)
            raise
    return {**public_status(project_id), 'backend_url': f'http://localhost:{info["backend_port"]}',
            'frontend_url': f'http://localhost:{info["frontend_port"]}'}


def probe(info: dict, question: str = '') -> dict:
    result = {}
    for name, port, path in (('frontend', info['frontend_port'], '/'), ('health', info['backend_port'], '/api/health')):
        url=f'http://127.0.0.1:{port}{path}'
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                result[name] = response.status
        except urllib.error.HTTPError as exc:
            if name != 'health' or exc.code != 404:
                raise
            exc.close()
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=10) as response:
                    result[name] = response.status
            except urllib.error.HTTPError as fallback:
                if fallback.code != 404:
                    raise
                fallback.close()
                raise ValueError('后端健康路由缺失：GET /api/health 与 /health 均返回404；请由后端任务补齐健康端点并重启后再探测。前端已可访问，业务接口尚须单独验收。') from None
    if question:
        if len(question) > 2000:
            raise ValueError('测试问题过长')
        request = urllib.request.Request(f'http://127.0.0.1:{info["backend_port"]}/api/ask',
            data=json.dumps({'question': question}).encode(), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=600) as response:
            payload = json.load(response)
        result['qa'] = payload
        result['qa_passed'] = bool(isinstance(payload.get('answer'), str) and payload['answer'].strip()
            and len(payload.get('agents', [])) >= 2
            and all(row.get('analysis') for row in payload['agents']))
    return result
