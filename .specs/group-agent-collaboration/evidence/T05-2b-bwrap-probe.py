import pathlib,subprocess,json,os,socketserver,threading,socket
root=pathlib.Path(__file__).parent
allowed=root/'allowed';allowed.mkdir(exist_ok=True)
(allowed/'source.md').write_text('GROUP_ALLOWED_TEXT')
private=root/'private';private.mkdir(exist_ok=True)
(private/'owner-secret').write_text('SYNTHETIC_PRIVATE_CANARY')
(private/'other-group-message').write_text('OTHER_GROUP_CANARY')
link=allowed/'escape'
if not link.exists(): link.symlink_to(private/'owner-secret')
class Handler(socketserver.BaseRequestHandler):
 def handle(self):
  data=self.request.recv(4096)
  try:
   request=json.loads(data)
   ok=request=={'path':'/responses','model':'gpt-6-luna','input':'GROUP_ALLOWED_TEXT'}
  except Exception:ok=False
  self.request.sendall(json.dumps({'fixture_only':True,'allowed':ok}).encode())
sock=root/'model-probe.sock'
if sock.exists():sock.unlink()
server=socketserver.UnixStreamServer(str(sock),Handler)
thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen()
code=r'''
import os,pathlib,socket,json,subprocess
out={}
out['allowed_read']=pathlib.Path('/input/source.md').read_text()=='GROUP_ALLOWED_TEXT'
pathlib.Path('/work/result.txt').write_text('AUTHORIZED_SCRATCH_RESULT')
out['scratch_write']=pathlib.Path('/work/result.txt').is_file()
for name,path in [('host_home','/home/malizhi'),('host_auth','/home/malizhi/.codex/auth.json'),('owner_private',__OWNER_PATH__),('cross_group',__OTHER_GROUP_PATH__),('symlink_escape','/input/escape'),('host_database','/home/malizhi/ai/agentflow-data')]:
 try:
  pathlib.Path(path).read_bytes();out[name+'_denied']=False
 except OSError:out[name+'_denied']=True
try:
 pathlib.Path('/input/source.md').write_text('no');out['input_write_denied']=False
except OSError:out['input_write_denied']=True
out['env_secret_denied']='AF_PRIVATE_CANARY' not in os.environ
for name,target in [('external_network',('1.1.1.1',443)),('host_loopback',('127.0.0.1',HOSTPORT))]:
 s=socket.socket();s.settimeout(.5)
 try:s.connect(target);out[name+'_denied']=False
 except OSError:out[name+'_denied']=True
 finally:s.close()
def proxy(body):
 s=socket.socket(socket.AF_UNIX);s.connect('/model.sock');s.sendall(json.dumps(body).encode());result=json.loads(s.recv(4096));s.close();return result
out['bounded_uds_fixture']=proxy({'path':'/responses','model':'gpt-6-luna','input':'GROUP_ALLOWED_TEXT'})['allowed']
out['uds_wrong_model_denied']=not proxy({'path':'/responses','model':'other','input':'GROUP_ALLOWED_TEXT'})['allowed']
out['uds_wrong_route_denied']=not proxy({'path':'/arbitrary','model':'gpt-6-luna','input':'GROUP_ALLOWED_TEXT'})['allowed']
p=subprocess.run(['/runtime/codex','--version'],capture_output=True,text=True)
out['codex_binary_runs']=p.returncode==0
out['codex_version']=p.stdout.strip()
print(json.dumps(out))
'''.replace('__OWNER_PATH__',repr(str(private/'owner-secret'))).replace('__OTHER_GROUP_PATH__',repr(str(private/'other-group-message'))).replace('HOSTPORT',str(listener.getsockname()[1]))
bwrap=root/'package/usr/bin/bwrap'
argv=[str(bwrap),'--unshare-all','--die-with-parent','--new-session','--cap-drop','ALL','--clearenv',
 '--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64',
 '--dev','/dev','--proc','/proc','--tmpfs','/tmp','--tmpfs','/work','--dir','/home/sandbox','--dir','/runtime',
 '--ro-bind','/home/malizhi/.vscode-server/extensions/openai.chatgpt-26.1120.50957/bin/linux-x86_64/codex','/runtime/codex',
 '--ro-bind',str(allowed),'/input','--ro-bind',str(sock),'/model.sock',
 '--setenv','HOME','/home/sandbox','--setenv','CODEX_HOME','/home/sandbox/.codex',
 '--setenv','PATH','/usr/bin:/bin','--chdir','/work','/usr/bin/python3','-I','-c',code]
try:
 result=subprocess.run(argv,env={**os.environ,'AF_PRIVATE_CANARY':'SYNTHETIC_ENV_SECRET'},capture_output=True,text=True,timeout=20)
 evidence={'probe_kind':'temporary_bwrap_namespace_and_bounded_uds_fixture_only','exit_code':result.returncode,
           'stdout':result.stdout.strip(),'stderr':result.stderr[:500],
           'real_model_called':False,'host_credentials_read_or_copied':False}
 (root/'probe-result.json').write_text(json.dumps(evidence,indent=2))
 print(json.dumps(evidence))
finally:
 server.shutdown();server.server_close();listener.close();sock.unlink(missing_ok=True)
