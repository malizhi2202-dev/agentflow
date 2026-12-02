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
    const file = `T09-ui-e2e-${name}.png`;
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
      {name:'验收说明.md',mimeType:'text/markdown',buffer:Buffer.from('# 群文件协作\n这是经真实页面上传的验收文件。\n')},
      {name:'群图片.png',mimeType:'image/png',buffer:png},
      {name:'示例.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF')},
    ]);
    await until(async()=>await alice.page.getByText('已上传 · 待发送',{exact:true}).count()===3,'three actual uploads ready');
    await shot(alice.page,'uploaded');
    const post=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/messages'&&r.request().method()==='POST');
    await alice.page.getByRole('button',{name:'发送群消息'}).click();
    const response=await post;assert.equal(response.status(),201);
    const message=(await response.json()).message;
    assert.equal(message.content,'');assert.equal(message.attachments.length,3);
    assert.equal(message.sender_user_id,'alice');
    check('real-file-picker-three-uploads-and-attachment-only-message',{message_id:message.id,files:message.attachments.map(a=>({id:a.id,filename:a.filename,content_type:a.content_type}))});
    await bob.page.getByRole('button',{name:title,exact:true}).click();
    await bob.page.getByRole('link',{name:'下载 验收说明.md'}).waitFor();
    const preview=bob.page.getByRole('img',{name:'图片预览：群图片.png'});
    await until(async()=>await preview.evaluate(img=>img.complete&&img.naturalWidth>0),'actual authorized PNG preview');
    const download=await Promise.all([
      bob.page.waitForEvent('download'),
      bob.page.getByRole('link',{name:'下载 验收说明.md'}).click(),
    ]);
    assert.equal(download[0].suggestedFilename(),'验收说明.md');
    const downloadPath=await download[0].path();
    assert.ok(fs.readFileSync(downloadPath,'utf8').includes('这是经真实页面上传的验收文件'));
    check('other-member-real-image-preview-and-browser-file-download',{natural_width:await preview.evaluate(img=>img.naturalWidth),filename:download[0].suggestedFilename()});
    await shot(bob.page,'desktop');
    await bob.page.setViewportSize({width:390,height:844});
    await until(async()=>(await bob.page.locator('.app-sidebar').boundingBox()).width<=50,'mobile navigation stable');
    await shot(bob.page,'mobile');
    assert.ok(await bob.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await bob.page.reload();
    await bob.page.getByRole('button',{name:/对话中心/}).click();
    await bob.page.getByRole('button',{name:title,exact:true}).click();
    await bob.page.getByRole('link',{name:'下载 验收说明.md'}).waitFor();
    const restored=await api(bob,url+'/messages');
    assert.equal(restored.body.messages.length,1);assert.equal(restored.body.messages[0].attachments.length,3);
    check('browser-refresh-restores-file-message-without-duplicate',{});
    revoking=true;
    await alice.page.getByRole('button',{name:'成员',exact:true}).click();
    await alice.page.getByRole('button',{name:'移除 bob',exact:true}).click();
    await alice.page.getByRole('button',{name:'确认操作'}).click();
    await alice.page.getByRole('button',{name:'移除 bob',exact:true}).waitFor({state:'hidden'});
    for(const attachment of message.attachments){
      const rejected=await api(bob,url+'/attachments/'+attachment.id);assert.equal(rejected.status,404);
    }
    check('revoked-member-three-file-downloads-denied',{status:404});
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
    fs.writeFileSync(path.join(cfg.evidence, 'T09-ui-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
