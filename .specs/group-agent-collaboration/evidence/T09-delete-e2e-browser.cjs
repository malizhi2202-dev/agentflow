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
  const browser = await chromium.launch({ headless: true, executablePath: cfg.chrome });
  const base = `http://127.0.0.1:${cfg.frontendPort}`;
  const shot = async (page, name) => {
    const file = `T09-delete-e2e-${name}.png`;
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
    const title = '真实联调 · Alice 与 Bob';
    await alice.page.getByRole('button', { name: '创建群', exact: true }).click();
    await alice.page.getByRole('textbox', { name: '群名称' }).fill(title);
    await alice.page.getByRole('button', { name: '确认创建' }).click();
    await alice.page.getByRole('textbox', { name: '输入群消息' }).waitFor();
    const groups = await api(alice, '/api/chat/groups'); assert.equal(groups.status, 200);
    const group = groups.body.find(g => g.title === title); assert.ok(group);
    const url = `/api/chat/groups/${group.id}`;
    await alice.page.getByRole('button', { name: '成员', exact: true }).click();
    await alice.page.getByRole('combobox', { name: '工作区成员' }).selectOption('bob');
    await alice.page.getByRole('button', { name: '邀请入群' }).click();
    await alice.page.getByRole('button', { name: '移除 bob', exact: true }).waitFor();
    const members = (await api(alice, url + '/members')).body;
    const bobMember = members.find(m => m.user_id === 'bob'); assert.ok(bobMember);
    await shot(alice.page, 'members');
    await alice.page.getByRole('button', { name: '返回群聊' }).click();
    check('real-login-create-invite', { group_id: group.id, bob_member_id: bobMember.id });
    const send = async (who, content) => {
      await who.page.getByRole('textbox', { name: '输入群消息' }).fill(content);
      const posted = who.page.waitForResponse(r => new URL(r.url()).pathname === url + '/messages' && r.request().method() === 'POST');
      await who.page.getByRole('button', { name: '发送群消息' }).click();
      const response = await posted; assert.equal(response.status(), 201);
      const body = await response.json(); return body.message;
    };


    const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j1ioAAAAASUVORK5CYII=','base64');
    await alice.page.getByLabel('选择群附件').setInputFiles([
      {name:'在线删除.png',mimeType:'image/png',buffer:png},
      {name:'离线删除.png',mimeType:'image/png',buffer:png},
      {name:'轮询删除.md',mimeType:'text/markdown',buffer:Buffer.from('# 轮询恢复验证\n')},
    ]);
    await until(async()=>await alice.page.getByText('已上传 · 待发送',{exact:true}).count()===3,'uploads ready');
    const post=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/messages'&&r.request().method()==='POST');
    await alice.page.getByRole('button',{name:'发送群消息'}).click();
    const response=await post;assert.equal(response.status(),201);const message=(await response.json()).message;
    for(let i=0;i<55;i++){
      const posted=await api(alice,url+'/messages','POST',{content:`历史分页验收消息 ${i}`,client_message_id:`deletion-history-${i}`});
      assert.equal(posted.status,201);
    }
    await bob.page.getByRole('button',{name:title,exact:true}).click();
    await bob.page.getByRole('button',{name:'加载更早消息'}).click();
    const oldMessage=bob.page.locator(`#group-message-${message.id}`);
    await oldMessage.waitFor();
    await oldMessage.scrollIntoViewIfNeeded();
    await until(async()=>await bob.page.getByRole('img',{name:'图片预览：在线删除.png'}).evaluate(img=>img.complete&&img.naturalWidth>0),'loaded old image');
    assert.equal(await bob.page.locator('.group-message').count(),56);
    await shot(bob.page,'before-delete');
    check('old-attachment-message-loaded-from-history-beyond-latest-50',{message_id:message.id,loaded_messages:56});
    const online=message.attachments.find(a=>a.filename==='在线删除.png');
    assert.equal((await api(alice,url+'/attachments/'+online.id,'DELETE')).status,204);
    await bob.page.getByRole('link',{name:'下载 在线删除.png'}).waitFor({state:'hidden'});
    assert.equal(await bob.page.getByRole('img',{name:'图片预览：在线删除.png'}).count(),0);
    await until(()=>result.sse_events.some(e=>e.uid==='bob'&&e.event==='attachment.deleted'&&e.data.attachment_id===online.id),'actual deletion SSE frame');
    check('live-delete-removes-old-preview-and-download',{attachment_id:online.id});
    const beforeConnections=result.requests.filter(r=>r.uid==='bob'&&r.method==='GET'&&r.path.includes('/events?')).length;
    await bob.context.setOffline(true);
    const cookie=(await bob.context.cookies(base)).find(c=>c.name==='af_session');let closed=0;
    for(const c of [...eventConnections])if(c.cookie.includes(`af_session=${cookie.value}`)){c.response.destroy();c.upstream.destroy();closed++;}
    assert.ok(closed>0);
    const offline=message.attachments.find(a=>a.filename==='离线删除.png');
    assert.equal((await api(alice,url+'/attachments/'+offline.id,'DELETE')).status,204);
    await bob.context.setOffline(false);
    await bob.page.getByRole('link',{name:'下载 离线删除.png'}).waitFor({state:'hidden',timeout:30000});
    assert.equal(await bob.page.getByRole('img',{name:'图片预览：离线删除.png'}).count(),0);
    await until(()=>result.requests.filter(r=>r.uid==='bob'&&r.method==='GET'&&r.path.includes('/events?')).length>beforeConnections,'reconnected SSE request');
    check('delete-during-disconnection-reconciles-old-message-on-reconnect',{attachment_id:offline.id,closed_transports:closed});
    await bob.page.addInitScript(()=>{Object.defineProperty(window,'EventSource',{value:undefined,configurable:true});});
    await bob.page.reload();
    await bob.page.getByRole('button',{name:/对话中心/}).click();
    await bob.page.getByRole('button',{name:title,exact:true}).click();
    await bob.page.getByRole('button',{name:'加载更早消息'}).click();
    await bob.page.getByRole('link',{name:'下载 轮询删除.md'}).waitFor();
    await bob.page.locator(`#group-message-${message.id}`).scrollIntoViewIfNeeded();
    const polling=message.attachments.find(a=>a.filename==='轮询删除.md');
    assert.equal((await api(alice,url+'/attachments/'+polling.id,'DELETE')).status,204);
    await bob.page.getByRole('link',{name:'下载 轮询删除.md'}).waitFor({state:'hidden',timeout:15000});
    assert.equal(await bob.page.locator(`#group-message-${message.id}`).getByText('已删除',{exact:true}).count(),3);
    check('pure-polling-detects-delete-on-loaded-history-page-without-SSE',{attachment_id:polling.id});
    await shot(bob.page,'desktop');
    await bob.page.setViewportSize({width:390,height:844});
    await until(async()=>(await bob.page.locator('.app-sidebar').boundingBox()).width<=50,'mobile navigation stable');
    await shot(bob.page,'mobile');
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.unexpected_http_errors, []);
    result.passed = true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T09-delete-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
