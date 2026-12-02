/* Real App, HTTP cookies, FastAPI, MySQL and Redis. No browser routes/mocks. */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');

async function main() {
  const cfg = JSON.parse(process.env.GROUP_REAL_E2E_CONFIG);
  const { createServer } = await import(pathToFileURL(path.join(cfg.frontend, 'node_modules/vite/dist/node/index.js')).href);
  const { default: react } = await import(pathToFileURL(path.join(cfg.frontend, 'node_modules/@vitejs/plugin-react/dist/index.js')).href);
  const { chromium } = require(require.resolve('playwright', { paths: [cfg.playwrightRoot] }));
  const eventConnections = new Set();
  const vite = await createServer({ configFile: false, root: cfg.frontend, plugins: [react()],
    server: { host: '127.0.0.1', port: cfg.frontendPort, strictPort: true, proxy: { '/api': {
      target: cfg.backendUrl,
      configure(proxy) {
        proxy.on('proxyRes', (upstream, request, response) => {
          if (!/\/api\/chat\/groups\/\d+\/events\?/.test(request.url)) return;
          // Observe real transport only; no request/response data is changed.
          const connection = { upstream, response, cookie: request.headers.cookie || '' };
          eventConnections.add(connection);
          upstream.on('close', () => eventConnections.delete(connection));
        });
      },
    } } } });
  await vite.listen();
  const result = { passed: false, fixture: false, checks: [], requests: [], sse_events: [], page_errors: [], unexpected_http_errors: [], screenshots: [] };
  let revoking = false;
  const expectedDeniedPaths = new Set();
  const browser = await chromium.launch({ headless: true, executablePath: cfg.chrome, args:['--use-fake-device-for-media-stream'] });
  const base = `http://127.0.0.1:${cfg.frontendPort}`;
  const shot = async (page, name) => {
    const file = `T09-VOICE-real-e2e-${name}.png`;
    await page.screenshot({ path: path.join(cfg.evidence, file), fullPage: true });
    result.screenshots.push(file);
  };
  const check = (name, detail) => { result.checks.push({ name, ...detail }); console.log('PASS ' + name); };
  const until = async (fn, label, timeout = 20000) => {
    const start = Date.now();
    while (Date.now() - start < timeout) { if (await fn()) return; await new Promise(r => setTimeout(r, 200)); }
    throw new Error(`Timed out: ${label}`);
  };
  let alice, bob;
  try {
    const actor = async uid => {
      const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
      const page = await context.newPage();
      const network = await context.newCDPSession(page);
      await network.send('Network.enable');
      network.on('Network.eventSourceMessageReceived', event => result.sse_events.push({ uid,
        event: event.eventName, id: event.eventId, data: JSON.parse(event.data) }));
      page.on('pageerror', error => result.page_errors.push({ uid, error: error.message }));
      page.on('request', request => {
        const u = new URL(request.url());
        if (u.pathname.startsWith('/api/chat/groups')) result.requests.push({ uid, method: request.method(),
          path: u.pathname + u.search, body: (request.headers()['content-type'] || '').includes('multipart/')
            ? 'multipart file; bytes omitted' : request.postDataJSON(), at: Date.now() });
      });
      page.on('response', response => {
        const u = new URL(response.url());
        if (u.pathname.startsWith('/api/chat/groups')) result.requests.push({ uid, response: response.status(), path: u.pathname + u.search });
        if (!revoking && !expectedDeniedPaths.has(uid + u.pathname) && u.pathname.startsWith('/api/chat/groups') && response.status() >= 400)
          result.unexpected_http_errors.push({ uid, status: response.status(), path: u.pathname });
      });
      await page.goto(base);
      await page.getByRole('heading', { name: 'AgentFlow', exact: true }).waitFor();
      const userButton = page.getByRole('button', { name: new RegExp(`${uid}.*${uid}`) });
      if (await userButton.count()) await userButton.click();
      else {
        await page.getByPlaceholder('用户 ID（如 admin）').fill(uid);
        await page.getByRole('button', { name: '继续', exact: true }).click();
      }
      await page.getByPlaceholder('密码', { exact: true }).fill(cfg.password);
      await page.getByRole('button', { name: '登录', exact: true }).click();
      await page.getByRole('button', { name: /对话中心/ }).click({ timeout: 30000 });
      return { page, context };
    };
    alice = await actor('alice'); bob = await actor('bob');
    const api = async (who, endpoint, method = 'GET', body) => who.page.evaluate(async ({ endpoint, method, body, ws }) => {
      const response = await fetch(endpoint, { method, signal: AbortSignal.timeout(10000), headers: { 'Content-Type': 'application/json', 'X-Workspace-ID': String(ws) },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
      return { status: response.status, body: await response.json().catch(() => null) };
    }, { endpoint, method, body, ws: cfg.workspaceId });
    const title='真实群录音验收';
    await alice.page.getByRole('button',{name:'创建群',exact:true}).click();await alice.page.getByRole('textbox',{name:'群名称'}).fill(title);await alice.page.getByRole('button',{name:'确认创建'}).click();await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();
    const group=(await api(alice,'/api/chat/groups')).body.find(g=>g.title===title);const url=`/api/chat/groups/${group.id}`;
    await api(alice,url+'/members','POST',{member_kind:'user',user_id:'bob'});
    await alice.page.evaluate(()=>{window.__voiceTracks=[];const original=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);navigator.mediaDevices.getUserMedia=async constraints=>{const stream=await original(constraints);window.__voiceTracks.push(...stream.getTracks());return stream;};});
    await alice.context.grantPermissions([],{origin:base});
    await alice.page.getByRole('button',{name:'开始录音',exact:true}).click();await alice.page.getByText('未获得麦克风权限，请在浏览器中允许后重试',{exact:true}).waitFor();
    check('real-browser-microphone-permission-denied-can-retry',{});
    await alice.context.grantPermissions(['microphone'],{origin:base});
    const record=async()=>{await alice.page.getByRole('button',{name:'开始录音',exact:true}).click();await alice.page.getByRole('button',{name:'停止录音',exact:true}).waitFor();await alice.page.waitForTimeout(1100);};
    const ended=()=>alice.page.evaluate(()=>window.__voiceTracks.every(track=>track.readyState==='ended'));
    await record();await alice.page.getByRole('button',{name:'取消录音',exact:true}).click();await until(ended,'cancel releases microphone');
    assert.ok(!result.requests.some(r=>r.method==='POST'&&r.path===url+'/attachments'));check('cancel-recording-releases-device-without-upload',{});
    await record();await alice.page.getByRole('button',{name:'工作',exact:true}).click();await until(ended,'work tab releases microphone');await alice.page.getByRole('button',{name:'群聊',exact:true}).click();await alice.page.getByRole('button',{name:'开始录音',exact:true}).waitFor();check('switch-to-work-releases-microphone-and-allows-new-recording',{});
    await record();await alice.page.getByRole('button',{name:'停止录音',exact:true}).click();await until(ended,'stop releases microphone');
    const audio=alice.page.getByLabel('录音试听');await audio.waitFor();await audio.evaluate(async element=>{await element.play();});await alice.page.waitForTimeout(200);assert.ok(await audio.evaluate(element=>element.readyState>=2));await audio.evaluate(element=>element.pause());
    await shot(alice.page,'preview-desktop');await alice.page.setViewportSize({width:390,height:844});await alice.page.waitForTimeout(200);assert.equal(await alice.page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot(alice.page,'preview-mobile');check('real-mediarecorder-audio-decodes-and-previews-after-device-released',{});
    const uploaded=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/attachments'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'添加到群消息',exact:true}).click();const uploadResponse=await uploaded;assert.equal(uploadResponse.status(),201);const attachment=await uploadResponse.json();assert.equal(attachment.content_type,'audio/webm');assert.ok(attachment.size_bytes>0);
    await alice.page.getByText('已上传 · 待发送',{exact:true}).waitFor();const posted=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/messages'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'发送群消息',exact:true}).click();const response=await posted;assert.equal(response.status(),201);const message=(await response.json()).message;assert.deepEqual(message.attachments.map(a=>a.id),[attachment.id]);assert.equal(message.content,'');await alice.page.getByText('音频未转写',{exact:true}).waitFor();await shot(alice.page,'sent-mobile');
    const downloaded=await api(bob,url+'/attachments/'+attachment.id+'?workspace_id='+cfg.workspaceId);assert.equal(downloaded.status,200);
    assert.equal(result.requests.filter(r=>r.method==='POST'&&r.path===url+'/attachments').length,1);assert.equal(result.requests.filter(r=>r.method==='POST'&&r.path===url+'/messages').length,1);
    check('recorded-audio-upload-bind-send-and-member-download',{attachment_id:attachment.id,message_id:message.id,bytes:attachment.size_bytes,content_type:attachment.content_type});
    assert.deepEqual(result.page_errors,[]);assert.deepEqual(result.unexpected_http_errors,[]);result.passed=true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T09-VOICE-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
