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
    const file = `T07-real-e2e-${name}.png`;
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
    const created = await api(alice, '/api/agents', 'POST', {name:'研究 Agent 联调',runtime:'codex',model_name:'',workspace_id:cfg.workspaceId});
    assert.equal(created.status,200,JSON.stringify(created.body)); const agentId=created.body.id;
    await alice.page.reload();await alice.page.getByRole('button',{name:/对话中心/}).click();
    const title='真实群设置验收';
    await alice.page.getByRole('button',{name:'创建群',exact:true}).click();
    await alice.page.getByRole('textbox',{name:'群名称'}).fill(title);await alice.page.getByRole('button',{name:'确认创建'}).click();
    await alice.page.getByRole('textbox',{name:'输入群消息'}).waitFor();
    const group=(await api(alice,'/api/chat/groups')).body.find(g=>g.title===title);assert.ok(group);const url=`/api/chat/groups/${group.id}`;
    await alice.page.getByRole('button',{name:'成员',exact:true}).click();
    await alice.page.getByRole('combobox',{name:'工作区成员'}).selectOption('bob');await alice.page.getByRole('button',{name:'邀请入群'}).click();await alice.page.getByRole('button',{name:'移除 bob',exact:true}).waitFor();
    await alice.page.getByRole('combobox',{name:'成员类型'}).selectOption('agent');await alice.page.getByRole('combobox',{name:'可用 Agent'}).selectOption(String(agentId));await alice.page.getByRole('button',{name:'邀请入群'}).click();
    await alice.page.getByRole('button',{name:'授权群调用',exact:true}).click();await alice.page.getByRole('button',{name:'确认操作'}).click();await alice.page.getByText('已授权群调用',{exact:true}).waitFor();
    const members=(await api(alice,url+'/members')).body;const agentMember=members.find(m=>m.agent_id===agentId),bobMember=members.find(m=>m.user_id==='bob');assert.ok(agentMember&&bobMember);
    check('real-create-agent-group-invite-chat-grant',{group_id:group.id,agent_id:agentId});
    await alice.page.getByRole('button',{name:'返回群聊'}).click();
    await alice.page.getByRole('button',{name:'成员',exact:true}).click();await alice.page.getByRole('button',{name:'打开群设置',exact:true}).click();await alice.page.getByText(/当前策略版本：/).waitFor();
    const modePicker=alice.page.getByRole('combobox',{name:/^群触发模式/});await modePicker.selectOption('suggest');await alice.page.getByRole('button',{name:'保存触发模式',exact:true}).click();await alice.page.getByText('触发模式已保存',{exact:true}).waitFor();assert.equal((await api(alice,url+'/policy')).body.mode,'suggest');
    await modePicker.selectOption('auto');await alice.page.getByRole('button',{name:'保存触发模式',exact:true}).click();await until(async()=>(await api(alice,url+'/policy')).body.mode==='auto','auto mode saved');
    check('real-versioned-mode-change',{mode:'auto'});
    const router=alice.page.getByRole('combobox',{name:/^路由 Agent/});assert.equal(await router.locator('option').count(),1);await alice.page.getByRole('button',{name:'保存路由配置',exact:true}).click();await alice.page.getByText('路由配置已保存',{exact:true}).waitFor();const config=(await api(alice,url+'/routing-config')).body;assert.equal(config.routing_agent_id,null);assert.equal(config.max_route_tokens,0);check('missing-model-grant-is-not-router-and-disable-contract-saves',{config});
    await alice.page.getByLabel('意图标识',{exact:true}).fill('summarize');await alice.page.getByLabel('文件类型（可选）',{exact:true}).fill('application/pdf');await alice.page.getByRole('combobox',{name:/^处理 Agent/}).selectOption(String(agentId));await alice.page.getByRole('button',{name:'创建规则',exact:true}).click();await alice.page.getByText('规则已创建',{exact:true}).waitFor();let rules=(await api(alice,url+'/routing-rules')).body.rules;assert.equal(rules.length,1);const ruleId=rules[0].id;check('real-rule-create',{rule_id:ruleId});
    await shot(alice.page,'desktop');await alice.page.setViewportSize({width:390,height:844});await alice.page.waitForTimeout(300);assert.equal(await alice.page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await shot(alice.page,'mobile');
    await alice.page.getByRole('button',{name:'编辑规则 summarize',exact:true}).click();await alice.page.getByLabel('优先级',{exact:true}).fill('80');await alice.page.getByRole('button',{name:'保存规则修改',exact:true}).click();await alice.page.getByText('规则已更新',{exact:true}).waitFor();rules=(await api(alice,url+'/routing-rules')).body.rules;assert.equal(rules[0].priority,80);assert.equal(rules[0].version,2);check('real-rule-versioned-edit-mobile',{});
    const latest=(await api(alice,url+'/policy')).body;await api(alice,url+'/policy','PUT',{mode:'suggest',revision:latest.revision});expectedDeniedPaths.add('alice'+url+'/policy');await alice.page.getByRole('button',{name:'保存触发模式',exact:true}).click();await alice.page.getByText('配置冲突或目标授权已变化，请刷新后重新确认。',{exact:true}).waitFor();assert.equal(await alice.page.getByRole('button',{name:'保存触发模式',exact:true}).isEnabled(),false);await alice.page.getByRole('button',{name:'刷新设置',exact:true}).click();await until(async()=>await alice.page.getByRole('button',{name:'保存触发模式',exact:true}).isEnabled(),'manual refresh unlocks');check('real-409-conflict-does-not-auto-overwrite',{});
    await bob.page.getByRole('button',{name:title,exact:true}).click({timeout:15000});await bob.page.getByRole('button',{name:'成员',exact:true}).click();await bob.page.getByRole('button',{name:'打开群设置',exact:true}).click();await bob.page.getByText('summarize',{exact:true}).waitFor();assert.equal(await bob.page.getByRole('button',{name:'保存触发模式',exact:true}).isEnabled(),false);assert.equal(await bob.page.getByRole('button',{name:'撤销规则 summarize',exact:true}).isEnabled(),false);check('real-ordinary-member-settings-read-only',{});
    const row=alice.page.locator('.group-member-row').filter({has:alice.page.getByText('研究 Agent 联调',{exact:true})});await row.getByRole('button',{name:'撤销授权',exact:true}).click();await alice.page.getByRole('button',{name:'确认操作',exact:true}).click();await alice.page.getByText('目标授权失效',{exact:true}).waitFor();check('revoked-chat-grant-invalidates-visible-rule',{});
    await alice.page.getByRole('button',{name:'撤销规则 summarize',exact:true}).click();await alice.page.getByRole('button',{name:'确认撤销规则',exact:true}).click();await alice.page.getByText('规则已撤销',{exact:true}).waitFor();assert.equal((await api(alice,url+'/routing-rules')).body.rules.length,0);check('real-rule-versioned-revoke',{});
    assert.deepEqual(result.page_errors,[]);assert.deepEqual(result.unexpected_http_errors,[]);result.passed=true;
  } catch (error) {
    result.error = error.stack;
    console.error(error.stack);
    process.kill(cfg.backendPid, 'SIGUSR1');
    if (alice) await shot(alice.page, 'failure-alice').catch(() => {});
    if (bob) await shot(bob.page, 'failure-bob').catch(() => {});
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(cfg.evidence, 'T07-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
