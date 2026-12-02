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
    const file = `T06-2-UI-real-e2e-${name}.png`;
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
    const created=await api(alice,'/api/agents','POST',{name:'研究 Agent',runtime:'codex',model_name:'',workspace_id:cfg.workspaceId});assert.equal(created.status,200);const agentId=created.body.id;
    await alice.page.reload();await alice.page.getByRole('button',{name:/对话中心/}).click();
    const title='真实工作确认验收';await alice.page.getByRole('button',{name:'创建群',exact:true}).click();await alice.page.getByRole('textbox',{name:'群名称'}).fill(title);await alice.page.getByRole('button',{name:'确认创建'}).click();await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();
    const group=(await api(alice,'/api/chat/groups')).body.find(g=>g.title===title);const url=`/api/chat/groups/${group.id}`;
    assert.equal((await api(alice,url+'/members','POST',{member_kind:'user',user_id:'bob'})).status,201);
    const member=(await api(alice,url+'/members','POST',{member_kind:'agent',agent_id:agentId})).body;assert.equal((await api(alice,url+'/agent-grants/'+agentId,'PUT',{})).status,200);
    const seed=(code)=>execFileSync('/home/malizhi/ai/agentflow-data/venv/bin/python',['-c',`from database import SessionLocal,engine
assert engine.url.database.startswith('af_test_')
${code}`],{env:process.env,encoding:'utf8'});
    seed(`from models.group_model_connection import GroupModelConnection,GroupAgentModelGrant
from models.agent_grant import ConversationAgentGrant
with SessionLocal() as db:
 c=GroupModelConnection(owner_id='alice',workspace_id=${cfg.workspaceId},credential_ciphertext='ISOLATED_FAKE_NOT_USABLE',status='catalog_verified')
 db.add(c);db.flush()
 chat=db.query(ConversationAgentGrant).filter_by(conversation_id=${group.id},agent_id=${agentId}).one()
 db.add(GroupAgentModelGrant(conversation_id=${group.id},agent_id=${agentId},connection_id=c.id,model_slug='isolated-no-execution',budget_tokens=512,chat_grant_version=chat.version,connection_version=c.version,grantor_id='alice'))
 db.commit()`);
    const policy=(await api(alice,url+'/policy')).body;assert.equal((await api(alice,url+'/policy','PUT',{mode:'suggest',revision:policy.revision})).status,200);
    const config=(await api(alice,url+'/routing-config')).body;assert.equal((await api(alice,url+'/routing-config','PUT',{policy_revision:config.revision,routing_agent_id:agentId,max_route_tokens:256})).status,200);
    const send=async(key,mentions)=>{const sent=await api(alice,url+'/messages','POST',{content:'请整理验收方案 '+key,client_message_id:key,mentions});assert.equal(sent.status,201,JSON.stringify(sent.body));return sent.body;};
    const first=(await send('confirm-first',[member.id])).request,cas=(await send('confirm-cas',[member.id])).request;assert.equal(first.status,'awaiting_confirmation');
    await alice.page.getByRole('button',{name:'工作',exact:true}).click();await bob.page.getByRole('button',{name:title,exact:true}).click({timeout:15000});await bob.page.getByRole('button',{name:'工作',exact:true}).click();
    const card=(page,id)=>page.getByText('工作 #'+id,{exact:true}).locator('..').locator('..');await card(alice.page,first.id).getByRole('button',{name:'确认交办',exact:true}).waitFor();await card(bob.page,first.id).waitFor();
    assert.equal(await bob.page.getByRole('button',{name:'确认交办',exact:true}).count(),0);assert.equal(await bob.page.getByRole('button',{name:'取消工作',exact:true}).count(),0);
    expectedDeniedPaths.add('bob'+url+'/requests/'+first.id+'/confirm');assert.equal((await api(bob,url+'/requests/'+first.id+'/confirm','POST',{revision:first.revision,operation_id:'bob-denied'})).status,403);check('real-author-only-controls-and-backend-denial',{});
    await shot(alice.page,'pending-desktop');await alice.page.setViewportSize({width:390,height:844});await alice.page.waitForTimeout(200);assert.equal(await alice.page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot(alice.page,'pending-mobile');
    const confirmed=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/requests/'+first.id+'/confirm'&&r.request().method()==='POST');await card(alice.page,first.id).getByRole('button',{name:'确认交办',exact:true}).evaluate(button=>{button.click();button.click();});const response=await confirmed;assert.equal(response.status(),200);const operation=response.request().postDataJSON();await card(alice.page,first.id).locator('.group-work-card-head').getByText('已接单 · 排队中',{exact:true}).waitFor();
    assert.equal(result.requests.filter(r=>r.uid==='alice'&&r.method==='POST'&&r.path===url+'/requests/'+first.id+'/confirm').length,1);
    assert.equal((await api(alice,url+'/requests/'+first.id+'/confirm','POST',operation)).status,200);check('double-click-single-post-and-idempotent-replay',{revision:operation.revision,operation_id:operation.operation_id});
    expectedDeniedPaths.add('alice'+url+'/requests/'+cas.id+'/confirm');
    assert.equal((await api(alice,url+'/requests/'+cas.id+'/cancel','POST',{revision:cas.revision,operation_id:'other-window-cancel'})).status,200);
    const conflict=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/requests/'+cas.id+'/confirm'&&r.request().method()==='POST');await card(alice.page,cas.id).getByRole('button',{name:'确认交办',exact:true}).click();assert.equal((await conflict).status(),409);await card(alice.page,cas.id).getByText('工作已变化，请查看最新状态后重新确认',{exact:true}).waitFor();await card(alice.page,cas.id).getByText('已取消发布，调用结果可能不明',{exact:true}).waitFor();check('stale-tab-cas-409-refreshes-without-auto-resubmit',{});
    const firstCard=card(alice.page,first.id);await firstCard.getByRole('button',{name:'取消工作',exact:true}).click();await firstCard.getByText(/已发出的模型调用可能仍计费/).waitFor();await firstCard.getByRole('button',{name:'确认取消发布',exact:true}).click();await firstCard.getByText('已取消发布，调用结果可能不明',{exact:true}).waitFor();check('inline-cancel-authoritative-status-and-cost-warning',{});
    const routed=await send('route-no-at',[]);const routeId=routed.route_job.id;assert.equal(routed.route_job.status,'queued');
    seed(`from models.group_route_job import GroupRouteJob
with SessionLocal() as db:
 job=db.query(GroupRouteJob).filter_by(id=${routeId},conversation_id=${group.id}).one()
 job.status='awaiting_confirmation';job.decision_json={'candidate_ids':[${agentId}],'intent':'task','reason_code':'suggested'}
 db.commit()`);
    await alice.page.reload();await alice.page.getByRole('button',{name:/对话中心/}).click();await alice.page.getByRole('button',{name:title,exact:true}).click();await alice.page.getByRole('button',{name:'工作',exact:true}).click();const routeCard=alice.page.getByText('建议 #'+routeId,{exact:true}).locator('..').locator('..');await routeCard.getByRole('button',{name:'确认建议',exact:true}).waitFor();await routeCard.getByText('研究 Agent',{exact:true}).waitFor();
    await shot(alice.page,'suggestion-mobile');check('no-at-suggestion-restored-after-browser-refresh',{route_job_id:routeId,fixture:'only route decision and fake model grant seeded; API real, worker disabled'});
    const routeConfirmed=alice.page.waitForResponse(r=>new URL(r.url()).pathname===url+'/routing-jobs/'+routeId+'/confirm'&&r.request().method()==='POST');await routeCard.getByRole('button',{name:'确认建议',exact:true}).click();const routeResponse=await routeConfirmed;assert.equal(routeResponse.status(),200);const routeOperation=routeResponse.request().postDataJSON();assert.ok(Number.isInteger(routeOperation.policy_revision));await routeCard.getByText('已交办',{exact:true}).waitFor();assert.equal((await api(alice,url+'/routing-jobs/'+routeId+'/confirm','POST',routeOperation)).status,200);
    const work=(await api(alice,url+'/requests')).body.items.filter(r=>r.source_message_id===routed.message.id);assert.equal(work.length,1);check('real-route-confirm-cas-and-replay-create-one-work',{});
    assert.equal((await api(alice,url+'/messages')).body.messages.filter(m=>m.role==='agent').length,0);check('no-model-execution-or-fabricated-agent-reply',{});
    assert.deepEqual(result.page_errors,[]);assert.deepEqual(result.unexpected_http_errors,[]);result.passed=true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T06-2-UI-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
