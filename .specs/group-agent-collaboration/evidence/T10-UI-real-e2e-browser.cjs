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
  let dropNextCreateResponse = false;
  const vite = await createServer({ configFile: false, root: cfg.frontend, plugins: [react()],
    server: { host: '127.0.0.1', port: cfg.frontendPort, strictPort: true, proxy: { '/api': {
      target: cfg.backendUrl,
      configure(proxy) {
        proxy.on('proxyRes', (upstream, request, response) => {
          if (dropNextCreateResponse && request.method === 'POST' && /\/decisions$/.test(request.url) && upstream.statusCode === 201) { dropNextCreateResponse = false; response.destroy(); return; }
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
    const file = `T10-UI-real-e2e-${name}.png`;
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
    const title='真实群决定验收';await alice.page.getByRole('button',{name:'创建群',exact:true}).click();await alice.page.getByRole('textbox',{name:'群名称'}).fill(title);await alice.page.getByRole('button',{name:'确认创建'}).click();await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();
    const group=(await api(alice,'/api/chat/groups')).body.find(g=>g.title===title);const url=`/api/chat/groups/${group.id}`;
    assert.equal((await api(alice,url+'/members','POST',{member_kind:'user',user_id:'bob'})).status,201);
    const source=(await api(bob,url+'/messages','POST',{content:'周五安排验收，Alice负责组织。',client_message_id:'decision-source',mentions:[]})).body.message;await alice.page.getByText(source.content,{exact:true}).waitFor();
    await alice.page.getByRole('button',{name:'资料',exact:true}).click();await alice.page.getByRole('button',{name:'确认群决定',exact:true}).click();await alice.page.getByLabel('决定来源消息',{exact:true}).selectOption(String(source.id));await alice.page.getByLabel('决定正文',{exact:true}).fill('确定周五验收，由 Alice 组织。');
    dropNextCreateResponse=true;await alice.page.getByRole('button',{name:'确认保存决定',exact:true}).click();await alice.page.getByRole('button',{name:'重试同一决定操作',exact:true}).waitFor();
    const initialPost=result.requests.find(r=>r.uid==='alice'&&r.method==='POST'&&r.path===url+'/decisions');assert.ok(initialPost.body.operation_id);assert.equal((await api(alice,url+'/decisions?include_inactive=true')).body.items.length,1);
    await alice.page.reload();await alice.page.getByRole('button',{name:/对话中心/}).click();await alice.page.getByRole('button',{name:title,exact:true}).click();await alice.page.getByRole('button',{name:'资料',exact:true}).click();const replay=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/decisions'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'重试同一决定操作',exact:true}).evaluate(button=>{button.click();button.click();});assert.equal((await replay).status(),200);
    const first=(await api(alice,url+'/decisions?include_inactive=true')).body.items[0];assert.equal((await api(alice,url+'/decisions?include_inactive=true')).body.items.length,1);const creates=result.requests.filter(r=>r.uid==='alice'&&r.method==='POST'&&r.path===url+'/decisions');assert.equal(creates.length,2);assert.equal(creates[0].body.operation_id,creates[1].body.operation_id);check('committed-response-drop-refresh-and-same-key-replay-one-decision',{});
    const card=(page,id)=>page.getByText('决定 #'+id,{exact:true}).locator('..').locator('..');await card(alice.page,first.id).getByText(first.content,{exact:true}).waitFor();
    await bob.page.getByRole('button',{name:title,exact:true}).click({timeout:15000});await bob.page.getByRole('button',{name:'资料',exact:true}).click();await card(bob.page,first.id).waitFor();assert.equal(await bob.page.getByRole('button',{name:'确认群决定',exact:true}).count(),0);assert.equal(await bob.page.getByRole('button',{name:'编辑决定',exact:true}).count(),0);expectedDeniedPaths.add('bob'+url+'/decisions');assert.equal((await api(bob,url+'/decisions','POST',{source_message_id:source.id,content:'越权创建',operation_id:'bob-denied'})).status,403);check('member-readonly-and-real-backend-management-denial',{});
    await card(alice.page,first.id).getByRole('button',{name:'编辑决定',exact:true}).click();await alice.page.getByLabel('决定正文',{exact:true}).fill('旧窗口的修改');assert.equal((await api(alice,url+'/decisions/'+first.id,'PATCH',{revision:first.revision,operation_id:'other-window-edit',content:'另一窗口决定周六验收'})).status,200);expectedDeniedPaths.add('alice'+url+'/decisions/'+first.id);
    const stale=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/decisions/'+first.id&&r.request().method()==='PATCH');await alice.page.getByRole('button',{name:'确认保存决定',exact:true}).click();assert.equal((await stale).status(),409);await alice.page.getByText('决定已变化，请查看最新记录后重新编辑或确认',{exact:true}).waitFor();await card(alice.page,first.id).getByText('另一窗口决定周六验收',{exact:true}).waitFor();check('stale-editor-cas-refreshes-current-decision',{});
    await card(alice.page,first.id).getByRole('button',{name:'编辑决定',exact:true}).click();await alice.page.getByLabel('决定正文',{exact:true}).fill('最终确认周六上午验收');const edited=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/decisions/'+first.id&&r.request().method()==='PATCH');await alice.page.getByRole('button',{name:'确认保存决定',exact:true}).click();const editResponse=await edited;assert.equal(editResponse.status(),200);assert.equal((await api(alice,url+'/decisions/'+first.id,'PATCH',editResponse.request().postDataJSON())).status,200);check('real-edit-and-idempotent-operation-replay',{});
    await alice.page.getByRole('button',{name:'群聊',exact:true}).click();await alice.page.getByLabel('选择群附件',{exact:true}).setInputFiles({name:'验收依据.md',mimeType:'text/markdown',buffer:Buffer.from('# 验收依据\n完成两个用户的消息互通。')});await alice.page.getByText('已上传 · 待发送',{exact:true}).waitFor();const sent=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/messages'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'发送群消息',exact:true}).click();const attachmentMessage=(await (await sent).json()).message;const attachment=attachmentMessage.attachments[0];
    await alice.page.getByRole('button',{name:'资料',exact:true}).click();await alice.page.getByRole('button',{name:'确认群决定',exact:true}).click();await alice.page.getByLabel('决定来源消息',{exact:true}).selectOption(String(attachmentMessage.id));await alice.page.getByLabel('决定正文',{exact:true}).fill('以该附件作为本次验收依据');assert.equal(await alice.page.getByRole('button',{name:'确认保存决定',exact:true}).isDisabled(),true);await alice.page.getByLabel('决定来源附件',{exact:true}).selectOption(attachment.id);const created=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/decisions'&&r.request().method()==='POST');await alice.page.getByRole('button',{name:'确认保存决定',exact:true}).click();const fileDecision=await (await created).json();assert.equal(fileDecision.source_attachment_id,attachment.id);await card(alice.page,fileDecision.id).getByRole('link',{name:'下载 验收依据.md',exact:true}).waitFor();check('exact-bound-attachment-source-and-authorized-download',{});
    await shot(alice.page,'decisions-desktop');await alice.page.setViewportSize({width:390,height:844});await card(alice.page,fileDecision.id).scrollIntoViewIfNeeded();assert.equal(await alice.page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot(alice.page,'decisions-mobile');
    assert.equal((await api(alice,url+'/attachments/'+attachment.id,'DELETE')).status,204);await card(alice.page,fileDecision.id).getByText('来源或确认资格已失效',{exact:true}).waitFor();assert.equal(await card(alice.page,fileDecision.id).getByRole('link',{name:/下载/}).count(),0);assert.equal((await api(alice,url+'/decisions/'+fileDecision.id)).body.status,'invalidated');await card(alice.page,fileDecision.id).scrollIntoViewIfNeeded();await shot(alice.page,'invalidated-mobile');check('attachment-delete-invalidates-decision-and-removes-download',{});
    await card(alice.page,first.id).getByRole('button',{name:'撤销决定',exact:true}).click();await card(alice.page,first.id).getByRole('button',{name:'确认撤销决定',exact:true}).click();await card(alice.page,first.id).getByText('已撤销 · 历史记录',{exact:true}).waitFor();assert.equal((await api(alice,url+'/decisions/'+first.id)).body.status,'revoked');check('revoke-preserves-auditable-decision-history',{});
    await card(alice.page,fileDecision.id).getByRole('button',{name:'查看来源消息',exact:true}).click();await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();await alice.page.locator('#group-message-'+attachmentMessage.id).waitFor();check('decision-source-navigation-back-to-group-chat',{});
    assert.deepEqual(result.page_errors,[]);assert.deepEqual(result.unexpected_http_errors,[]);result.passed=true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T10-UI-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
