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
    const file = `T04-2-real-e2e-${name}.png`;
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
    const first = await send(alice, 'Alice：请 Bob 帮我评审这个方案。');
    assert.equal(first.sender_user_id, 'alice');
    await until(async () => (await api(bob, url + '/unread')).body.unread_count === 1, 'Bob unread one');
    const aliceUnread = (await api(alice, url + '/unread')).body;
    assert.equal(aliceUnread.unread_count, 0);
    check('per-person-unread-before-bob-opens', { alice: aliceUnread, bob: (await api(bob, url + '/unread')).body });
    await bob.page.getByRole('button', { name: title, exact: true }).click({ timeout: 15000 });
    await bob.page.getByText(first.content, { exact: true }).waitFor();
    await until(async () => (await api(bob, url + '/unread')).body.unread_count === 0, 'Bob viewed unread zero');
    check('bob-open-marks-own-read', { bob: (await api(bob, url + '/unread')).body });
    await bob.page.getByRole('button', { name: `回复消息 ${first.id}`, exact: true }).click();
    await bob.page.getByRole('button', { name: '提及成员' }).click();
    await bob.page.getByRole('combobox', { name: '搜索提及成员' }).fill('alice');
    await bob.page.getByRole('option', { name: /@alice/ }).click();
    const reply = await send(bob, 'Bob：收到，我引用原消息并 @Alice 返回评审意见。');
    const aliceMember = members.find(m => m.user_id === 'alice');
    assert.equal(reply.sender_user_id, 'bob'); assert.equal(reply.reply_to_message_id, first.id);
    assert.deepEqual(reply.mentions, [aliceMember.id]);
    await alice.page.getByText(reply.content, { exact: true }).waitFor();
    check('real-bidirectional-authors-structured-mention-reply', { first, reply });
    await alice.page.reload();
    await alice.page.getByRole('button', { name: /对话中心/ }).click();
    await alice.page.getByRole('button', { name: title, exact: true }).click();
    await alice.page.getByText(reply.content, { exact: true }).waitFor();
    assert.equal(await alice.page.locator('.group-message-content').count(), 2);
    assert.equal((await api(alice, url + '/messages')).body.messages.length, 2);
    check('real-browser-refresh-restores-authors-reply-and-messages-without-duplicate', {});
    const attachmentText = '# 真实群附件验收\nAlice 和 Bob 的合成 Markdown 文件。\n';
    const upload = async (who, content) => who.page.evaluate(async ({ url, content }) => {
      const form = new FormData(); form.append('file', new Blob([content], { type: 'text/markdown' }), 'group-e2e.md');
      const response = await fetch(url + '/attachments', { method: 'POST', body: form, signal: AbortSignal.timeout(10000) });
      return { status: response.status, body: await response.json() };
    }, { url, content });
    const uploaded = await upload(alice, attachmentText);
    assert.equal(uploaded.status, 201);
    const attachmentId = uploaded.body.id; assert.ok(attachmentId);
    assert.equal(uploaded.body.message_id, null);
    const listed = await api(alice, url + '/attachments'); assert.equal(listed.status, 200);
    assert.ok(listed.body.attachments.some(a => a.id === attachmentId));
    const download = await alice.page.evaluate(async path => {
      const response = await fetch(path); return { status: response.status, text: await response.text(), mime: response.headers.get('content-type') };
    }, url + '/attachments/' + attachmentId);
    assert.equal(download.status, 200); assert.equal(download.text, attachmentText);
    const otherList = await api(bob, url + '/attachments');
    assert.ok(!otherList.body.attachments.some(a => a.id === attachmentId));
    expectedDeniedPaths.add('bob' + url + '/attachments/' + attachmentId);
    assert.equal((await api(bob, url + '/attachments/' + attachmentId)).status, 404);
    const bobUpload = await upload(bob, '# Bob 的待发送附件\n用于验证撤销成员资格后的下载拒绝。\n');
    assert.equal(bobUpload.status, 201);
    const bobAttachmentId = bobUpload.body.id;
    assert.equal((await bob.page.evaluate(async path => (await fetch(path)).status, url + '/attachments/' + bobAttachmentId)), 200);
    check('real-multipart-pending-markdown-owner-download-and-other-member-isolation-api', {
      attachment_id: attachmentId, bob_attachment_id: bobAttachmentId, upload_status: uploaded.status,
      download_status: download.status, mime: download.mime, pending_other_member_status: 404 });
    await shot(alice.page, 'desktop');
    await alice.page.setViewportSize({ width: 390, height: 844 });
    await until(async () => (await alice.page.locator('.app-sidebar').boundingBox()).width <= 50, 'mobile navigation finishes collapsing');
    await shot(alice.page, 'mobile');
    assert.ok(await alice.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    check('real-app-mobile-navigation-collapses', { sidebar_width: (await alice.page.locator('.app-sidebar').boundingBox()).width, viewport_width: 390 });
    await alice.page.setViewportSize({ width: 1440, height: 960 });
    const redis = (...args) => execFileSync('redis-cli', ['-h', '127.0.0.1', '-p', String(cfg.redisPort), ...args], { encoding: 'utf8' }).trim();
    for (let i = 0; i < 3; i++) { assert.equal((await api(alice, url + '/messages')).status, 200); await api(bob, url + '/unread'); }
    const keys = redis('--scan', '--pattern', 'agentflow:group:v1:*').split('\n').filter(Boolean);
    assert.ok(keys.length > 0, 'real Redis group cache populated');
    const info = redis('INFO', 'stats'); const hits = Number(info.match(/keyspace_hits:(\d+)/)?.[1]); assert.ok(hits > 0);
    check('real-redis-enabled', { cache_keys: keys, keyspace_hits: hits });
    const eventCount = () => result.requests.filter(r => r.uid === 'alice' && r.method === 'GET' && r.path.includes('/events?')).length;
    await until(() => eventCount() > 0, 'initial real SSE request');
    const originalConnections = eventCount();
    await alice.context.setOffline(true);
    const aliceCookie = (await alice.context.cookies(base)).find(cookie => cookie.name === 'af_session');
    assert.ok(aliceCookie);
    let disconnected = 0;
    for (const connection of [...eventConnections]) {
      if (connection.cookie.includes(`af_session=${aliceCookie.value}`)) {
        connection.response.destroy(); connection.upstream.destroy(); disconnected += 1;
      }
    }
    assert.ok(disconnected > 0, 'actually close the Alice SSE TCP transport');
    await new Promise(r => setTimeout(r, 1500));
    const missed = await send(bob, 'Bob：这是 Alice 断网期间提交的消息，重连后必须补齐。');
    await alice.context.setOffline(false);
    await alice.page.getByText(missed.content, { exact: true }).waitFor({ timeout: 30000 });
    await until(() => eventCount() > originalConnections, 'SSE reconnect real request');
    await until(() => result.sse_events.some(e => e.uid === 'alice' && e.event === 'message.created' && e.data.message_id === missed.id), 'real replay SSE frame');
    assert.equal(await alice.page.locator('.group-message-content').filter({ hasText: missed.content }).count(), 1);
    check('real-sse-offline-reconnect-catchup-no-duplicate', { message_id: missed.id, closed_real_transports: disconnected,
      connections_before: originalConnections, connections_after: eventCount() });
    // Terminate only the Redis process this runner owns, then exercise real SQL fallback.
    process.kill(cfg.redisPid, 'SIGTERM');
    await new Promise(r => setTimeout(r, 600));
    const afterRedis = await send(bob, 'Bob：Redis 已停止，这条消息仍经 MySQL 保存并广播补查。');
    await alice.page.getByText(afterRedis.content, { exact: true }).waitFor({ timeout: 20000 });
    const fallback = await api(alice, url + '/messages'); assert.equal(fallback.status, 200);
    assert.ok(fallback.body.messages.some(m => m.id === afterRedis.id));
    assert.equal((await api(bob, url + '/unread')).status, 200);
    await until(() => result.sse_events.some(e => e.uid === 'alice' && e.event === 'message.created' && e.data.message_id === afterRedis.id), 'SSE frame via SQL while Redis stopped');
    check('redis-stopped-sql-fallback-and-sse-sql-catchup', { message_id: afterRedis.id, messages_status: fallback.status });
    await shot(alice.page, 'redis-fallback');
    revoking = true;
    await alice.page.getByRole('button', { name: '成员', exact: true }).click();
    await alice.page.getByRole('button', { name: '移除 bob', exact: true }).click();
    await alice.page.getByRole('button', { name: '确认操作' }).click();
    await alice.page.getByRole('button', { name: '移除 bob', exact: true }).waitFor({ state: 'hidden' });
    const forbidden = {};
    for (const endpoint of ['/messages', '/unread', '/members', '/attachments', '/attachments/' + bobAttachmentId, `/events?workspace_id=${cfg.workspaceId}`]) {
      const res = await api(bob, url + endpoint); forbidden[endpoint] = res.status; assert.ok([403, 404].includes(res.status));
    }
    const rejected = await api(bob, url + '/messages', 'POST', { content: 'revoked must reject', client_message_id: 'revoked-real-e2e', mentions: [] });
    assert.ok([403, 404].includes(rejected.status)); forbidden.POST = rejected.status;
    await alice.page.getByRole('button', { name: '返回群聊' }).click();
    const privateAfterRemoval = await send(alice, 'Alice：Bob 已被移出，这条群消息不能再流向 Bob。');
    await new Promise(resolve => setTimeout(resolve, 1200));
    assert.ok(!result.sse_events.some(e => e.uid === 'bob' && e.data.message_id === privateAfterRemoval.id));
    assert.equal(await bob.page.getByText(privateAfterRemoval.content, { exact: true }).count(), 0);
    await shot(alice.page, 'revoked');
    check('member-revocation-rest-post-sse-denied', { statuses: forbidden, withheld_message_id: privateAfterRemoval.id });
    assert.ok(result.sse_events.filter(e => e.event === 'read.updated').every(e => e.data.user_id === e.uid));
    check('sse-read-updates-recipient-isolation', {});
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
    fs.writeFileSync(path.join(cfg.evidence, 'T04-2-real-e2e-result.json'), JSON.stringify(result, null, 2));
    await browser.close(); await vite.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
