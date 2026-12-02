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
    const file = `T09-PLAYBACK-real-e2e-${name}.png`;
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
    const title='真实音视频回放验收';
    await alice.page.getByRole('button',{name:'创建群',exact:true}).click();await alice.page.getByRole('textbox',{name:'群名称'}).fill(title);await alice.page.getByRole('button',{name:'确认创建'}).click();await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();
    const group=(await api(alice,'/api/chat/groups')).body.find(g=>g.title===title);const url=`/api/chat/groups/${group.id}`;
    const added=await api(alice,url+'/members','POST',{member_kind:'user',user_id:'bob'});assert.equal(added.status,201);const bobMember=added.body;
    await alice.page.getByLabel('选择群附件',{exact:true}).setInputFiles([{name:'T09-PLAYBACK-audio.webm',mimeType:'audio/webm',buffer:fs.readFileSync(path.join(cfg.evidence,'T09-PLAYBACK-audio.webm'))},{name:'T09-PLAYBACK-video.webm',mimeType:'video/webm',buffer:fs.readFileSync(path.join(cfg.evidence,'T09-PLAYBACK-video.webm'))}]);
    await until(async()=>await alice.page.getByText('已上传 · 待发送',{exact:true}).count()===2,'audio/video upload complete');
    const posted=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/messages'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'发送群消息',exact:true}).click();const response=await posted;assert.equal(response.status(),201);const message=(await response.json()).message;
    const audio=message.attachments.find(a=>a.content_type==='audio/webm'),video=message.attachments.find(a=>a.content_type==='video/webm');assert.ok(audio&&video);check('real-audio-video-upload-and-message-binding',{audio:{id:audio.id,bytes:audio.size_bytes},video:{id:video.id,bytes:video.size_bytes}});
    await bob.page.getByRole('button',{name:title,exact:true}).click({timeout:15000});const audioPlayer=bob.page.getByLabel('音频播放：T09-PLAYBACK-audio.webm',{exact:true}),videoPlayer=bob.page.getByLabel('视频播放：T09-PLAYBACK-video.webm',{exact:true});await audioPlayer.waitFor();await videoPlayer.waitFor();
    await until(async()=>await audioPlayer.evaluate(el=>el.readyState>=1)&&await videoPlayer.evaluate(el=>el.readyState>=1),'metadata loaded from authorized API');
    for(const player of [audioPlayer,videoPlayer]){assert.equal(await player.getAttribute('preload'),'metadata');assert.equal(await player.getAttribute('autoplay'),null);assert.equal(await player.evaluate(el=>el.paused),true);}
    check('authorized-players-preload-metadata-and-do-not-autoplay',{});
    await audioPlayer.evaluate(async el=>{window.__audio=el;el.loop=true;await el.play();});await videoPlayer.evaluate(async el=>{window.__video=el;el.loop=true;await el.play();});await until(async()=>await audioPlayer.evaluate(el=>el.currentTime>.2)&&await videoPlayer.evaluate(el=>el.currentTime>.2&&el.videoWidth===320),'actual audio/video decode and playback');
    await bob.page.getByText('音频未转写',{exact:true}).waitFor();await bob.page.getByText('视频未分析',{exact:true}).waitFor();assert.equal(await bob.page.getByRole('link',{name:/下载 T09-PLAYBACK/}).count(),2);await shot(bob.page,'playing-desktop');await bob.page.setViewportSize({width:390,height:844});await bob.page.waitForTimeout(200);assert.equal(await bob.page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot(bob.page,'playing-mobile');check('webm-audio-video-really-play-desktop-and-mobile',{});
    assert.equal((await api(alice,url+'/attachments/'+audio.id,'DELETE')).status,204);await until(async()=>await bob.page.getByLabel('音频播放：T09-PLAYBACK-audio.webm',{exact:true}).count()===0,'deleted audio player removed');
    assert.equal(await bob.page.evaluate(()=>window.__audio.paused&&!window.__audio.isConnected&&!window.__audio.getAttribute('src')),true);check('live-attachment-delete-stops-and-unloads-playing-audio',{});
    assert.equal(await videoPlayer.evaluate(el=>el.paused),false);revoking=true;assert.equal((await api(alice,url+'/members/'+bobMember.id,'DELETE')).status,204);await until(async()=>await bob.page.getByLabel('视频播放：T09-PLAYBACK-video.webm',{exact:true}).count()===0,'membership revocation removes playing video');
    assert.equal(await bob.page.evaluate(()=>window.__video.paused&&!window.__video.isConnected&&!window.__video.getAttribute('src')),true);const denied=await api(bob,url+'/attachments/'+video.id+'?workspace_id='+cfg.workspaceId);assert.ok([403,404].includes(denied.status));check('revocation-stops-unloads-video-and-denies-fresh-download',{status:denied.status});
    assert.deepEqual(result.page_errors,[]);assert.deepEqual(result.unexpected_http_errors,[]);result.passed=true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T09-PLAYBACK-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
