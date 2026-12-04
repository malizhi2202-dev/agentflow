const path = require('node:path');
const fs = require('node:fs');
const { spawn, spawnSync } = require('node:child_process');
const { pathToFileURL } = require('node:url');

async function main() {
  const cfg = JSON.parse(process.env.BROWSER_ACCEPTANCE_CONFIG);
  const viteUrl = pathToFileURL(path.join(cfg.frontend, 'node_modules/vite/dist/node/index.js')).href;
  const reactUrl = pathToFileURL(path.join(cfg.frontend, 'node_modules/@vitejs/plugin-react/dist/index.js')).href;
  const playwrightPath = require.resolve('playwright', { paths: [cfg.frontend, cfg.playwrightRoot] });
  const [viteModule, reactModule, playwrightModule] = await Promise.all([
    import(viteUrl), import(reactUrl), import(playwrightPath),
  ]);
  const createServer = viteModule.createServer || viteModule.default?.createServer;
  const chromium = playwrightModule.chromium || playwrightModule.default?.chromium;
  const vite = await createServer({
    configFile: false,
    root: cfg.frontend,
    plugins: [reactModule.default()],
    server: { host: '127.0.0.1', port: cfg.frontendPort, strictPort: true,
      proxy: { '/api': cfg.backendUrl } },
  });
  await vite.listen();
  let browser;
  try {
    browser = await chromium.launch({
      headless: true,
      ...(cfg.chrome ? { executablePath: cfg.chrome } : {}),
    });
    const page = cfg.sessionRefreshOnly
      ? await (await browser.newContext({ viewport: { width: 1440, height: 960 } })).newPage()
      : await browser.newPage({ viewport: { width: 1440, height: 960 } });
    const errors = [];
    const expectedRevisionConflictPaths = new Set();
    let expectedRevisionConflictConsoleCount = 0;
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', async m => {
      if (expectedRevisionConflictConsoleCount > 0 && /status of 409 \(Conflict\)/.test(m.text())) {
        expectedRevisionConflictConsoleCount -= 1;
        return;
      }
      if (m.type() === 'error' && !/server responded with a status of 401 \(Unauthorized\)/.test(m.text())) {
        errors.push(`${m.text()} [page=${page.url()} source=${JSON.stringify(m.location())}]`);
      }
    });
    page.on('response', async r => {
      const pathname = new URL(r.url()).pathname;
      if (r.status() === 409 && expectedRevisionConflictPaths.has(pathname)) {
        expectedRevisionConflictPaths.delete(pathname);
        return;
      }
      if (r.status() >= 400 && !(r.status() === 401 && pathname === '/api/auth/me')) {
        const body = r.status() === 404 && pathname === '/api/tasks/facets'
          ? ` ${String(await r.text().catch(() => '')).slice(0, 240)}` : '';
        errors.push(`HTTP ${r.status()} ${r.url()}${body}`);
      }
    });
    const taskMoveRequests = [];
    const quickActionRequests = [];
    page.on('request', request => {
      const pathname = new URL(request.url()).pathname;
      if (/\/api\/tasks\/\d+\/move/.test(pathname)) taskMoveRequests.push(request);
      if (pathname.includes('/quick-actions/')) quickActionRequests.push(`${request.method()} ${pathname}`);
    });
    const shots = [];
    const base = `http://127.0.0.1:${cfg.frontendPort}`;
    await page.goto(base, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { name: 'AgentFlow' }).waitFor({ timeout: 15000 });
    await page.getByRole('button', { name: new RegExp(`${cfg.loginUser || 'alice'}.*${cfg.loginUser || 'alice'}`) }).click();
    await page.getByPlaceholder('密码').fill(cfg.password);
    await page.getByRole('button', { name: '登录' }).click();
    if (cfg.webNavSmokeOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      if (await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false)) {
        page.once('dialog', dialog => dialog.accept('Web 23 页导航验收空间'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const labels = [
        '工作台', '对话中心', '收件箱', '审批', '团队',
        '项目', '任务', '任务状态', 'Agent', '工具库', '知识库', '记忆中心',
        '场景', '自动化', 'Agent 管控', '运行时',
        '决策模型目录', '微调工厂', '监控', '告警中心', '用户管理', '审计日志', '安全策略',
      ];
      const nav = page.locator('nav .app-nav-link');
      if (await nav.count() !== labels.length) {
        throw new Error(`Expected ${labels.length} visible navigation pages, got ${await nav.count()}`);
      }
      const actual = await nav.evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label')));
      if (JSON.stringify(actual) !== JSON.stringify(labels)) {
        throw new Error(`Navigation order differs from frozen v1.1: ${JSON.stringify(actual)}`);
      }
      const visited = [];
      for (const label of labels) {
        await page.locator(`nav .app-nav-link[aria-label="${label}"]`).click();
        await page.locator(`nav .app-nav-link[aria-label="${label}"][aria-current="page"]`).waitFor();
        await page.getByText('正在加载页面…', { exact: true }).waitFor({ state: 'hidden', timeout: 15000 });
        await page.waitForTimeout(500);
        if (await page.getByRole('heading', { name: '页面渲染出错' }).count()) {
          throw new Error(`${label} rendered the error boundary`);
        }
        const content = await page.locator('main.app-workspace > div:last-child').innerText();
        if (!content.trim()) throw new Error(`${label} rendered an empty workspace`);
        visited.push(label);
      }
      if (errors.length) throw new Error(`Navigation browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, visited, errors,
        checks: ['frozen-23-navigation-order', 'all-pages-active-and-rendered', 'no-browser-errors'] }));
      return;
    }
    if (cfg.onboardingOnly) {
      await page.getByRole('heading', { name: '欢迎，onboard' }).waitFor({ timeout: 15000 });
      await page.getByPlaceholder('例如：开发者、项目负责人').fill('开发者');
      await page.getByPlaceholder('例如：任务编排、协作开发').fill('任务编排');
      await page.getByRole('button', { name: '保存进度' }).click();
      await page.getByRole('status', { name: '' }).getByText('已保存').waitFor({ timeout: 10000 });
      await page.reload();
      await page.getByRole('heading', { name: '欢迎，onboard' }).waitFor({ timeout: 15000 });
      if (await page.getByPlaceholder('例如：开发者、项目负责人').inputValue() !== '开发者') {
        throw new Error('onboarding draft was not restored after reload');
      }
      await page.getByRole('textbox', { name: '工作区名称' }).fill('首登验收空间');
      await page.getByRole('button', { name: '创建工作区' }).click();
      await page.getByText('已加入').waitFor({ timeout: 15000 });
      const completedResponse = page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/me/onboarding/complete' && response.request().method() === 'POST');
      await page.getByRole('button', { name: '稍后连接，进入工作台' }).click();
      const completion = await completedResponse;
      if (completion.status() !== 200) throw new Error(`onboarding complete returned ${completion.status()}`);
      await page.getByRole('heading', { name: '欢迎，onboard' }).waitFor({ state: 'hidden', timeout: 15000 });
      const me = await page.evaluate(async () => (await (await fetch('/api/auth/me')).json()).user);
      if (!me.onboarded_at) throw new Error('onboarding completion was not persisted');
      await page.screenshot({ path: `/tmp/agentflow-onboarding-${cfg.mode}.png`, fullPage: true });
      if (errors.length) throw new Error(`Onboarding browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, checks: [
        'new-user-wizard', 'questionnaire-reload', 'workspace-create', 'runtime-skip-completion',
      ], errors }));
      return;
    }
    if (cfg.a1UnassignedUiOnly) {
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const unassignedId = 900001;
      const unassignedTitle = 'A1 无 Agent 历史会话';
      await page.route('**/api/chat/conversations', async route => {
        if (route.request().method() !== 'GET') return route.continue();
        const response = await route.fetch();
        if (!response.ok()) throw new Error(`Conversation list returned ${response.status()}`);
        const rows = await response.json();
        if (!Array.isArray(rows)) throw new Error('Conversation list response was not an array');
        const workspaceId = Number(rows[0]?.workspace_id || 1);
        const now = new Date().toISOString();
        const compatibilityConversation = {
          id: unassignedId, agent_id: null, owner_id: cfg.loginUser || 'alice',
          workspace_id: workspaceId, project_id: null, decision_model_enabled: false,
          channel_type: 'web', title: unassignedTitle, archived_at: null,
          pinned_at: null, pinned: false, last_read_at: now, created_at: now, updated_at: now,
        };
        await route.fulfill({ response, json: [...rows, compatibilityConversation] });
      });

      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      const unassignedGroup = page.getByRole('group', { name: '会话分组：未分组' });
      await unassignedGroup.waitFor({ timeout: 15000 });
      const unassignedRow = unassignedGroup.getByRole('button', {
        name: `打开会话 ${unassignedTitle}`, exact: true,
      });
      await unassignedRow.waitFor({ timeout: 10000 });
      if (await page.getByRole('button', {
        name: `打开会话 ${unassignedTitle}`, exact: true,
      }).count() !== 1) {
        throw new Error('An Agent-less conversation appeared more than once in the conversation list');
      }
      if (await page.getByRole('group', { name: /会话分组：历史样例验收 Agent/ })
          .getByRole('button', { name: `打开会话 ${unassignedTitle}`, exact: true }).count()) {
        throw new Error('A conversation without an Agent appeared in an Agent group');
      }
      const screenshot = '/tmp/agentflow-a1-unassigned-offline.png';
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`A1 unassigned browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, screenshot,
        checks: ['agentless-history-rendered-in-unassigned-group'] }));
      return;
    }
    if (cfg.a1ChatIsolationOnly) {
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const chatNavigation = page.getByRole('button', { name: '对话中心', exact: true });
      await chatNavigation.waitFor({ timeout: 15000 });
      await chatNavigation.click();
      const listedConversations = await page.evaluate(async () => {
        const response = await fetch('/api/chat/conversations');
        if (!response.ok) throw new Error(`Conversation list returned ${response.status}`);
        return response.json();
      });
      const fixture = listedConversations.find(item => item.id === cfg.historyConversationId);
      if (!fixture || fixture.title !== 'A1 归档 Agent 历史验收') {
        throw new Error(`Owner could not list the archived Agent conversation: ${JSON.stringify(listedConversations)}`);
      }
      await page.getByRole('button', { name: `打开会话 ${fixture.title}`, exact: true }).click();
      const conversationPane = page.locator('.conversation-pane');
      await conversationPane.getByText('A1_HISTORY_USER_CANARY', { exact: true }).waitFor({ timeout: 15000 });
      await conversationPane.getByText('A1_HISTORY_AGENT_CANARY', { exact: true }).waitFor({ timeout: 15000 });
      const editor = page.getByRole('textbox', { name: '消息输入' });
      if (!await editor.isDisabled()
          || !(await editor.getAttribute('placeholder') || '').includes('Agent 不可运行')) {
        throw new Error('Archived Agent history did not become a read-only conversation in the UI');
      }

      const playwrightRequest = playwrightModule.request || playwrightModule.default?.request;
      if (!playwrightRequest) throw new Error('Playwright API request context is unavailable');
      const cookie = (await page.context().cookies(base)).map(row => `${row.name}=${row.value}`).join('; ');
      const ownerApi = await playwrightRequest.newContext({ baseURL: cfg.backendUrl,
        extraHTTPHeaders: { Cookie: cookie, 'X-Workspace-ID': String(fixture.workspace_id) } });
      try {
        const before = await ownerApi.get(`/api/chat/${fixture.id}/messages`);
        if (!before.ok()) throw new Error(`Owner history read returned ${before.status()}`);
        const beforeMessages = await before.json();
        if (!Array.isArray(beforeMessages) || beforeMessages.length !== 2
            || !beforeMessages.some(message => message.content === 'A1_HISTORY_USER_CANARY')
            || !beforeMessages.some(message => message.content === 'A1_HISTORY_AGENT_CANARY')) {
          throw new Error(`Owner history API omitted archived Agent messages: ${JSON.stringify(beforeMessages)}`);
        }
        const blockedSend = await ownerApi.post(`/api/agents/${fixture.agent_id}/chat`, {
          data: { content: 'A1_ARCHIVED_SEND_MUST_BE_REJECTED', conversation_id: fixture.id, async: true },
        });
        if (blockedSend.status() !== 409
            || !(await blockedSend.text()).includes('Agent 当前不可运行')) {
          throw new Error(`Archived Agent send was not rejected with 409: ${blockedSend.status()}`);
        }
        const after = await ownerApi.get(`/api/chat/${fixture.id}/messages`);
        const afterMessages = await after.json();
        if (!after.ok() || afterMessages.length !== beforeMessages.length
            || afterMessages.some((message, index) => message.id !== beforeMessages[index].id)) {
          throw new Error('Rejected archived-Agent send changed the existing conversation history');
        }

        const workspaceCreated = await page.evaluate(async () => {
          const response = await fetch('/api/workspaces', { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: 'A1 会话隔离验收工作区' }) });
          const body = await response.json();
          const workspaceId = Number(body.workspace?.id || body.id);
          if (response.status !== 201 || !Number.isInteger(workspaceId) || workspaceId <= 0) {
            throw new Error(`Could not create the second workspace: ${response.status} ${JSON.stringify(body)}`);
          }
          return workspaceId;
        });
        await page.reload({ waitUntil: 'domcontentloaded' });
        await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
        const workspaceSwitcher = page.locator('#workspace-switcher');
        await page.waitForFunction(workspaceId => {
          const selector = document.querySelector('#workspace-switcher');
          return selector instanceof HTMLSelectElement
            && Array.from(selector.options).some(option => Number(option.value) === workspaceId);
        }, workspaceCreated, { timeout: 10000 });
        const workspaceNavigation = page.waitForNavigation({ waitUntil: 'domcontentloaded' });
        await workspaceSwitcher.selectOption(String(workspaceCreated));
        await workspaceNavigation;
        await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
        await page.getByRole('button', { name: '对话中心', exact: true }).click();
        const privateConversationButton = page.getByRole('button', {
          name: `打开会话 ${fixture.title}`, exact: true,
        });
        if (await privateConversationButton.count() !== 0) {
          throw new Error('Conversation from the previous workspace remained visible after workspace switch');
        }

        const otherWorkspaceApi = await playwrightRequest.newContext({ baseURL: cfg.backendUrl,
          extraHTTPHeaders: { Cookie: cookie, 'X-Workspace-ID': String(workspaceCreated) } });
        try {
          const [workspaceResponse, listResponse, historyResponse] = await Promise.all([
            otherWorkspaceApi.get(`/api/workspaces/${workspaceCreated}`),
            otherWorkspaceApi.get('/api/chat/conversations'),
            otherWorkspaceApi.get(`/api/chat/${fixture.id}/messages`),
          ]);
          const otherWorkspaceConversations = await listResponse.json();
          if (workspaceResponse.status() !== 200 || listResponse.status() !== 200
              || otherWorkspaceConversations.some(item => item.id === fixture.id)
              || historyResponse.status() !== 404) {
            throw new Error(`Cross-workspace chat isolation failed: ${JSON.stringify({
              workspace: workspaceResponse.status(), list: listResponse.status(),
              listedIds: otherWorkspaceConversations.map(item => item.id), history: historyResponse.status(),
            })}`);
          }
        } finally { await otherWorkspaceApi.dispose(); }
        await page.screenshot({ path: `/tmp/agentflow-a1-chat-isolation-${cfg.mode}.png`, fullPage: false });
      } finally { await ownerApi.dispose(); }
      if (errors.length) throw new Error(`A1 chat isolation browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        conversationId: fixture.id, agentId: fixture.agent_id,
        checks: ['archived-agent-history-readable-and-send-blocked',
          'same-account-cross-workspace-chat-isolation'] }));
      return;
    }
    if (cfg.chatSuggestionsOnly) {
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      const conversationList = await page.evaluate(async () => {
        const response = await fetch('/api/chat/conversations');
        if (!response.ok) throw new Error(`Conversation list returned ${response.status}`);
        return response.json();
      });
      const fixture = conversationList.find(item => Number(item.id) === Number(cfg.historyConversationId));
      if (!fixture || Number(fixture.agent_id) !== Number(cfg.agentId)
          || fixture.title !== 'A1 归档 Agent 历史验收') {
        throw new Error(`Chat suggestion history fixture mismatch: ${JSON.stringify(fixture)}`);
      }
      await page.getByRole('button', { name: `打开会话 ${fixture.title}`, exact: true }).click();
      const chatMessages = page.locator('.chat-messages');
      await chatMessages.getByText('已完成。', { exact: true }).waitFor({ timeout: 15000 });
      const refreshResponsePromise = page.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/chat/conversations/${fixture.id}/suggestions/regenerate`);
      await page.getByRole('button', { name: '为最新回复生成后续建议' }).click();
      const refreshResponse = await refreshResponsePromise;
      const refreshBody = await refreshResponse.json();
      if (refreshResponse.status() !== 200 || Number(refreshBody.message_id) < 1
          || !refreshBody.suggestions?.some(action => action.label === '继续比较风险')) {
        throw new Error(`Suggestion refresh failed: ${refreshResponse.status()} ${JSON.stringify(refreshBody)}`);
      }

      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      const historyResponsePromise = page.waitForResponse(response =>
        response.request().method() === 'GET'
        && new URL(response.url()).pathname === `/api/chat/${fixture.id}/messages`);
      await page.getByRole('button', { name: `打开会话 ${fixture.title}`, exact: true }).click();
      const historyResponse = await historyResponsePromise;
      const history = await historyResponse.json();
      const persistedMessage = Array.isArray(history)
        ? history.find(message => Number(message.id) === Number(refreshBody.message_id)) : null;
      if (historyResponse.status() !== 200
          || !persistedMessage?.quick_actions?.some(action => action.label === '继续比较风险')) {
        throw new Error(`Suggestion was not returned with reloaded history: ${JSON.stringify(persistedMessage)}`);
      }

      const followUpSuggestion = page.getByRole('button', { name: '继续比较风险' });
      await followUpSuggestion.waitFor({ timeout: 10000 });
      const screenshot = `/tmp/agentflow-chat-suggestions-persisted-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      let sentPayload = null;
      await page.route('**/api/agents/*/chat', async route => {
        const body = route.request().postDataJSON() || {};
        if (body.content !== '请进一步比较这个方案的主要风险。') return route.continue();
        sentPayload = body;
        const timestamp = new Date().toISOString();
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
          ok: true, conversation_id: body.conversation_id,
          user_message: { id: 900001, conversation_id: body.conversation_id, role: 'user',
            content: body.content, status: 'done', created_at: timestamp },
          agent_message: { id: 900002, conversation_id: body.conversation_id, role: 'agent',
            content: '', status: 'pending', created_at: timestamp },
        }) });
      });
      await followUpSuggestion.click();
      await chatMessages.getByText('请进一步比较这个方案的主要风险。', { exact: true })
        .waitFor({ timeout: 10000 });
      if (sentPayload?.content !== '请进一步比较这个方案的主要风险。'
          || Number(sentPayload.conversation_id) !== Number(fixture.id) || sentPayload.async !== true) {
        throw new Error(`Persisted suggestion did not send in the same conversation: ${JSON.stringify(sentPayload)}`);
      }
      if (errors.length) throw new Error(`Chat suggestion browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, screenshot,
        conversationId: fixture.id, messageId: refreshBody.message_id,
        checks: ['suggestion-refresh-written-to-assistant-message',
          'history-returns-suggestion-after-reload', 'persisted-suggestion-sends-in-same-conversation'] }));
      return;
    }
    if (cfg.chatAgentHandoffUiOnly) {
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      const conversationList = await page.evaluate(async () => {
        const response = await fetch('/api/chat/conversations');
        if (!response.ok) throw new Error(`Conversation list returned ${response.status}`);
        return response.json();
      });
      const fixture = conversationList.find(item => Number(item.id) === Number(cfg.historyConversationId));
      if (!fixture || Number(fixture.agent_id) !== Number(cfg.agentId)
          || fixture.title !== 'A1 归档 Agent 历史验收') {
        throw new Error(`CHAT-03 history fixture mismatch: ${JSON.stringify(fixture)}`);
      }
      await page.getByRole('button', { name: `打开会话 ${fixture.title}`, exact: true }).click();
      const messages = page.locator('.chat-messages');
      await messages.getByText('请帮我处理需求，联系邮箱 alice@example.com', { exact: true }).waitFor();
      await messages.getByText('已完成。', { exact: true }).waitFor();
      const agentSelector = page.getByRole('combobox', { name: '选择本轮对话 Agent' });
      if (await agentSelector.inputValue() !== String(cfg.agentId)) {
        throw new Error('Existing conversation did not open with its persisted Agent');
      }

      await agentSelector.selectOption(String(cfg.handoffAgentId));
      const defaultResponsePromise = page.waitForResponse(response =>
        response.request().method() === 'PUT'
        && new URL(response.url()).pathname === `/api/chat/conversations/${fixture.id}/default-agent`);
      await page.getByRole('button', { name: '设为会话默认' }).click();
      const defaultResponse = await defaultResponsePromise;
      const defaultBody = await defaultResponse.json();
      if (defaultResponse.status() !== 200 || Number(defaultBody.agent_id) !== Number(cfg.handoffAgentId)) {
        throw new Error(`Could not persist selected conversation Agent: ${defaultResponse.status()} ${JSON.stringify(defaultBody)}`);
      }

      const sendContent = '继续当前会话的 CHAT-03 浏览器验收消息';
      const sendResponsePromise = page.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/agents/${cfg.handoffAgentId}/chat`);
      const input = page.getByRole('textbox', { name: '消息输入' });
      await input.fill(sendContent);
      await page.getByRole('button', { name: '发送' }).click();
      const sendResponse = await sendResponsePromise;
      const sentBody = sendResponse.request().postDataJSON() || {};
      const sendResult = await sendResponse.json();
      if (sendResponse.status() !== 200 || Number(sentBody.conversation_id) !== Number(fixture.id)
          || sentBody.content !== sendContent || sentBody.async !== true
          || Number(sendResult.conversation_id) !== Number(fixture.id)
          || Number(sendResult.agent_message?.agent_id) !== Number(cfg.handoffAgentId)
          || sendResult.agent_message?.status !== 'pending') {
        throw new Error(`Selected Agent did not receive a durable same-conversation turn: ${JSON.stringify({
          status: sendResponse.status(), sentBody, sendResult,
        })}`);
      }
      await messages.getByText(sendContent, { exact: true }).waitFor({ timeout: 10000 });

      const persistedState = await page.evaluate(async (conversationId) => {
        const [listResponse, messageResponse] = await Promise.all([
          fetch('/api/chat/conversations'), fetch(`/api/chat/${conversationId}/messages`),
        ]);
        if (!listResponse.ok || !messageResponse.ok) {
          throw new Error(`Conversation readback failed: ${listResponse.status}/${messageResponse.status}`);
        }
        const [rows, history] = await Promise.all([listResponse.json(), messageResponse.json()]);
        return { conversation: rows.find(item => Number(item.id) === Number(conversationId)), history };
      }, fixture.id);
      if (Number(persistedState.conversation?.agent_id) !== Number(cfg.handoffAgentId)
          || !persistedState.history.some(message => message.content === sendContent)
          || !persistedState.history.some(message => Number(message.agent_id) === Number(cfg.handoffAgentId)
            && message.status === 'pending')) {
        throw new Error(`CHAT-03 backend readback did not retain Agent ownership and turn: ${JSON.stringify(persistedState)}`);
      }

      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      await page.getByRole('button', { name: `打开会话 ${fixture.title}`, exact: true }).click();
      await page.getByRole('combobox', { name: '选择本轮对话 Agent' }).waitFor();
      if (await page.getByRole('combobox', { name: '选择本轮对话 Agent' }).inputValue()
          !== String(cfg.handoffAgentId)) {
        throw new Error('Saved conversation Agent did not survive page reload');
      }
      await page.locator('.chat-messages').getByText(sendContent, { exact: true }).waitFor();
      const screenshot = '/tmp/agentflow-chat-agent-handoff-offline.png';
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`CHAT-03 browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, screenshot,
        conversationId: fixture.id, previousAgentId: cfg.agentId,
        selectedAgentId: cfg.handoffAgentId, queuedMessageId: sendResult.user_message?.id,
        checks: ['existing-chat-history-visible', 'default-agent-change-persisted',
          'next-message-uses-selected-agent-and-same-conversation',
          'server-history-and-agent-attribution-persist', 'default-agent-survives-reload'] }));
      return;
    }
    if (cfg.taskFilterDateRunningOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('日期运行任务筛选验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const workspaceData = await page.evaluate(async () => {
        const response = await fetch('/api/workspaces');
        return { status: response.status, body: await response.json() };
      });
      const selectedWorkspace = (workspaceData.body.workspaces || []).find(row => row.slug === 'default');
      if (workspaceData.status !== 200
          || Number(selectedWorkspace?.id) !== Number(cfg.taskFilterDateRunningIds.workspace_id)
          || Number(workspaceData.body.current_workspace_id) !== Number(cfg.taskFilterDateRunningIds.workspace_id)) {
        throw new Error(`Date/running fixture workspace mismatch: ${JSON.stringify({
          expected: cfg.taskFilterDateRunningIds.workspace_id,
          current: workspaceData.body.current_workspace_id,
          workspaces: workspaceData.body.workspaces,
        })}`);
      }
      await page.locator('.app-nav-link[aria-label="任务"]').click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '列表', exact: true }).click();
      const today = await page.evaluate(() => {
        const date = new Date();
        return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
      });
      await page.getByLabel('按日期筛选').click();
      await page.getByLabel('开始日期').fill(today);
      const dateResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.get('date_field') === 'created_at'
          && Boolean(url.searchParams.get('date_start')) && Boolean(url.searchParams.get('date_end'))
          && url.searchParams.get('running_only') !== 'true';
      });
      await page.getByLabel('结束日期').fill(today);
      const dateResponse = await dateResponsePromise;
      if (!dateResponse.ok()) throw new Error(`Date-filter task list returned ${dateResponse.status()}`);
      const dateData = await dateResponse.json();
      const dateUrl = new URL(dateResponse.url());
      const actualDateBounds = {
        start: dateUrl.searchParams.get('date_start'),
        end: dateUrl.searchParams.get('date_end'),
      };
      const expectedDateBounds = await page.evaluate(dateValue => {
        const [year, month, day] = dateValue.split('-').map(Number);
        return {
          start: new Date(year, month - 1, day).toISOString(),
          end: new Date(year, month - 1, day + 1).toISOString(),
        };
      }, today);
      if (JSON.stringify(actualDateBounds) !== JSON.stringify(expectedDateBounds)) {
        throw new Error(`Date query UTC interval mismatch: ${JSON.stringify({ actualDateBounds, expectedDateBounds })}`);
      }
      const fixtureCreatedAt = cfg.taskFilterDateRunningIds.created_at;
      const intervalStart = Date.parse(actualDateBounds.start);
      const intervalEnd = Date.parse(actualDateBounds.end);
      if (!(Date.parse(fixtureCreatedAt.today_running) >= intervalStart
          && Date.parse(fixtureCreatedAt.today_running) < intervalEnd
          && Date.parse(fixtureCreatedAt.today_idle) >= intervalStart
          && Date.parse(fixtureCreatedAt.today_idle) < intervalEnd
          && Date.parse(fixtureCreatedAt.old_running) < intervalStart)) {
        throw new Error(`Date fixture timestamps do not match query interval: ${JSON.stringify({
          actualDateBounds, fixtureCreatedAt,
        })}`);
      }
      const dateIds = (dateData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      const expectedDateIds = [cfg.taskFilterDateRunningIds.today_running,
        cfg.taskFilterDateRunningIds.today_idle].sort((a, b) => a - b);
      if (dateData.total !== 2 || JSON.stringify(dateIds) !== JSON.stringify(expectedDateIds)) {
        throw new Error(`Inclusive created-date filter mismatch: ${JSON.stringify({ expectedDateIds, dateData })}`);
      }

      const runningResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.get('date_field') === 'created_at'
          && Boolean(url.searchParams.get('date_start')) && Boolean(url.searchParams.get('date_end'))
          && url.searchParams.get('running_only') === 'true';
      });
      await page.getByLabel('只看 Agent 正在运行的任务').check();
      const runningResponse = await runningResponsePromise;
      if (!runningResponse.ok()) throw new Error(`Running-only task list returned ${runningResponse.status()}`);
      const runningData = await runningResponse.json();
      const runningIds = (runningData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      const expectedRunningIds = [cfg.taskFilterDateRunningIds.today_running];
      if (runningData.total !== 1 || JSON.stringify(runningIds) !== JSON.stringify(expectedRunningIds)) {
        throw new Error(`Running-only filter mismatch: ${JSON.stringify({ expectedRunningIds, runningData })}`);
      }
      const taskList = page.getByRole('region', { name: '任务列表' });
      await taskList.locator('.task-result-row').first().waitFor({ timeout: 15000 });
      if (await taskList.locator('.task-result-row').count() !== 1
          || !await taskList.getByRole('button', { name: '查看任务详情：筛选日期今天运行任务' }).count()
          || await taskList.getByRole('button', { name: '查看任务详情：筛选日期今天未运行任务' }).count()
          || await taskList.getByRole('button', { name: '查看任务详情：筛选日期旧运行任务' }).count()) {
        throw new Error('Date + running UI did not render only the matching task');
      }
      const paginationText = await page.locator('.task-list-pagination').innerText();
      if (!/共\s*1\s*条/.test(paginationText)) throw new Error(`Date/running pagination mismatch: ${paginationText}`);
      await page.locator('details.task-date-filter').evaluate(element => { element.open = false; });
      const screenshot = `/tmp/agentflow-task-filter-date-running-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Task date/running browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, fixtureIds: cfg.taskFilterDateRunningIds,
        selectedWorkspace: { id: selectedWorkspace.id, slug: selectedWorkspace.slug },
        actualDateBounds, expectedDateBounds, fixtureCreatedAt,
        dateIds, expectedDateIds, runningIds, expectedRunningIds, dateTotal: dateData.total,
        runningTotal: runningData.total, paginationText, screenshot, errors,
        checks: ['inclusive-created-date-range', 'running-only', 'date-and-running-intersection',
          'exact-api-and-rendered-results', 'pagination-total'] }));
      return;
    }
    if (cfg.taskFilterUpdatedEmptyOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('更新时间筛选验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const workspaceData = await page.evaluate(async () => {
        const response = await fetch('/api/workspaces');
        return { status: response.status, body: await response.json() };
      });
      const selectedWorkspace = (workspaceData.body.workspaces || []).find(row => row.slug === 'default');
      if (workspaceData.status !== 200
          || Number(selectedWorkspace?.id) !== Number(cfg.taskFilterDateRunningIds.workspace_id)
          || Number(workspaceData.body.current_workspace_id) !== Number(cfg.taskFilterDateRunningIds.workspace_id)) {
        throw new Error(`Updated-date fixture workspace mismatch: ${JSON.stringify({
          expected: cfg.taskFilterDateRunningIds.workspace_id,
          current: workspaceData.body.current_workspace_id,
          workspaces: workspaceData.body.workspaces,
        })}`);
      }
      await page.locator('.app-nav-link[aria-label="任务"]').click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '列表', exact: true }).click();
      const localDates = await page.evaluate(() => {
        const todayDate = new Date();
        const format = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
        const yesterdayDate = new Date(todayDate.getFullYear(), todayDate.getMonth(), todayDate.getDate() - 1);
        return { today: format(todayDate), yesterday: format(yesterdayDate) };
      });
      await page.getByLabel('按日期筛选').click();
      await page.getByLabel('日期字段').selectOption('updated_at');
      await page.getByLabel('开始日期').fill(localDates.today);
      const updatedTodayResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.get('date_field') === 'updated_at'
          && Boolean(url.searchParams.get('date_start')) && Boolean(url.searchParams.get('date_end'))
          && url.searchParams.get('running_only') !== 'true';
      });
      await page.getByLabel('结束日期').fill(localDates.today);
      const updatedTodayResponse = await updatedTodayResponsePromise;
      if (!updatedTodayResponse.ok()) throw new Error(`Updated-date task list returned ${updatedTodayResponse.status()}`);
      const updatedTodayData = await updatedTodayResponse.json();
      const updatedTodayIds = (updatedTodayData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      const expectedUpdatedTodayIds = [cfg.taskFilterDateRunningIds.today_running,
        cfg.taskFilterDateRunningIds.today_idle, cfg.taskFilterDateRunningIds.old_running].sort((a, b) => a - b);
      const localDateBounds = dateValue => {
        const [year, month, day] = dateValue.split('-').map(Number);
        return {
          start: new Date(year, month - 1, day).toISOString(),
          end: new Date(year, month - 1, day + 1).toISOString(),
        };
      };
      const todayBounds = localDateBounds(localDates.today);
      const updatedTodayUrl = new URL(updatedTodayResponse.url());
      const updatedTodayBounds = {
        start: updatedTodayUrl.searchParams.get('date_start'),
        end: updatedTodayUrl.searchParams.get('date_end'),
      };
      const fixtureUpdatedAt = cfg.taskFilterDateRunningIds.updated_at;
      if (updatedTodayData.total !== 3 || JSON.stringify(updatedTodayIds) !== JSON.stringify(expectedUpdatedTodayIds)
          || JSON.stringify(updatedTodayBounds) !== JSON.stringify(todayBounds)
          || Date.parse(fixtureUpdatedAt.old_running) < Date.parse(updatedTodayBounds.start)
          || Date.parse(fixtureUpdatedAt.old_idle) >= Date.parse(updatedTodayBounds.start)) {
        throw new Error(`Updated-today filter mismatch: ${JSON.stringify({
          expectedUpdatedTodayIds, updatedTodayIds, total: updatedTodayData.total,
          updatedTodayBounds, todayBounds, fixtureUpdatedAt,
        })}`);
      }

      await page.getByLabel('结束日期').fill(localDates.yesterday);
      const updatedYesterdayResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.get('date_field') === 'updated_at'
          && Boolean(url.searchParams.get('date_start')) && Boolean(url.searchParams.get('date_end'))
          && url.searchParams.get('running_only') !== 'true';
      });
      await page.getByLabel('开始日期').fill(localDates.yesterday);
      const updatedYesterdayResponse = await updatedYesterdayResponsePromise;
      if (!updatedYesterdayResponse.ok()) throw new Error(`Updated-yesterday task list returned ${updatedYesterdayResponse.status()}`);
      const updatedYesterdayData = await updatedYesterdayResponse.json();
      const updatedYesterdayIds = (updatedYesterdayData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      const expectedUpdatedYesterdayIds = [cfg.taskFilterDateRunningIds.old_idle];
      const updatedYesterdayUrl = new URL(updatedYesterdayResponse.url());
      const updatedYesterdayBounds = {
        start: updatedYesterdayUrl.searchParams.get('date_start'),
        end: updatedYesterdayUrl.searchParams.get('date_end'),
      };
      const expectedYesterdayBounds = localDateBounds(localDates.yesterday);
      if (updatedYesterdayData.total !== 1
          || JSON.stringify(updatedYesterdayIds) !== JSON.stringify(expectedUpdatedYesterdayIds)
          || JSON.stringify(updatedYesterdayBounds) !== JSON.stringify(expectedYesterdayBounds)) {
        throw new Error(`Updated-yesterday filter mismatch: ${JSON.stringify({
          expectedUpdatedYesterdayIds, updatedYesterdayIds, updatedYesterdayData,
          updatedYesterdayBounds, expectedYesterdayBounds,
        })}`);
      }

      const emptyRunningResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.get('date_field') === 'updated_at'
          && Boolean(url.searchParams.get('date_start')) && Boolean(url.searchParams.get('date_end'))
          && url.searchParams.get('running_only') === 'true';
      });
      await page.getByLabel('只看 Agent 正在运行的任务').check();
      const emptyRunningResponse = await emptyRunningResponsePromise;
      if (!emptyRunningResponse.ok()) throw new Error(`Empty running-only task list returned ${emptyRunningResponse.status()}`);
      const emptyRunningData = await emptyRunningResponse.json();
      if (emptyRunningData.total !== 0 || (emptyRunningData.tasks || []).length !== 0) {
        throw new Error(`Expected empty running-only result: ${JSON.stringify(emptyRunningData)}`);
      }
      await page.getByRole('button', { name: '查看任务详情：筛选日期旧创建昨天更新空运行任务' })
        .waitFor({ state: 'detached', timeout: 15000 });
      if (await page.locator('.task-result-row').count() !== 0) {
        throw new Error('Empty running-only UI retained a task row');
      }
      const paginationText = await page.locator('.task-list-pagination').innerText();
      if (!/共\s*0\s*条/.test(paginationText)) throw new Error(`Empty running pagination mismatch: ${paginationText}`);
      await page.locator('details.task-date-filter').evaluate(element => { element.open = false; });
      const screenshot = `/tmp/agentflow-task-filter-updated-empty-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Updated-date/empty-running browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, fixtureIds: cfg.taskFilterDateRunningIds,
        selectedWorkspace: { id: selectedWorkspace.id, slug: selectedWorkspace.slug }, localDates,
        todayBounds, updatedTodayBounds, updatedTodayIds, expectedUpdatedTodayIds,
        updatedYesterdayBounds, updatedYesterdayIds, expectedUpdatedYesterdayIds,
        emptyRunningIds: (emptyRunningData.tasks || []).map(task => task.id),
        emptyRunningTotal: emptyRunningData.total, paginationText, screenshot, errors,
        checks: ['updated-date-field-selection', 'updated-date-distinguishes-old-created-row',
          'empty-running-result', 'exact-api-and-rendered-results', 'pagination-total'] }));
      return;
    }
    if (cfg.taskFilterNullOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('空值任务筛选验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });

      const titles = {
        target: '空值筛选目标任务', assigned: '空值筛选已指派任务', project: '空值筛选项目任务',
      };
      const fixtures = await page.evaluate(async titles => {
        const projectResponse = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: '空值筛选验收项目', description: '任务筛选 UI 验收' }) });
        const projectBody = await projectResponse.json();
        const projectId = Number(projectBody.id || projectBody.project?.id);
        if (!projectResponse.ok || !Number.isInteger(projectId) || projectId <= 0) {
          throw new Error(`Could not seed null-filter project: ${projectResponse.status}`);
        }
        const specs = [
          { title: titles.target },
          { title: titles.assigned, assignee_kind: 'member', assignee_id: 'alice' },
          { title: titles.project, project_id: projectId },
        ];
        const created = [];
        for (const spec of specs) {
          const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ...spec, status: 'todo', triage_state: 'triaged', priority_level: 'high' }) });
          const data = await response.json();
          if (!response.ok || !data.task?.id) {
            throw new Error(`Could not seed null-filter task: ${response.status}`);
          }
          created.push(data.task);
        }
        return { projectId, tasks: created };
      }, titles);
      if (fixtures.tasks.length !== 3) throw new Error(`Expected three null-filter fixtures, got ${fixtures.tasks.length}`);

      await page.locator('.app-nav-link[aria-label="任务"]').click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '列表', exact: true }).click();
      await page.getByLabel('按状态筛选').click();
      await page.getByRole('checkbox', { name: '筛选状态 待做' }).check();
      await page.getByLabel('按优先级筛选').click();
      await page.getByRole('checkbox', { name: '筛选优先级 高' }).check();

      const filteredResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && url.searchParams.getAll('statuses').includes('todo')
          && url.searchParams.getAll('priorities').includes('high')
          && url.searchParams.get('include_no_assignee') === 'true'
          && url.searchParams.get('include_no_project') === 'true';
      });
      await page.getByLabel('按负责人筛选').click();
      await page.getByRole('checkbox', { name: '筛选未指派' }).check();
      await page.getByLabel('按项目筛选').click();
      await page.getByRole('checkbox', { name: '筛选无项目' }).check();
      const filteredResponse = await filteredResponsePromise;
      if (!filteredResponse.ok()) throw new Error(`Null-filter task list returned ${filteredResponse.status()}`);
      const filteredData = await filteredResponse.json();
      const expectedIds = [fixtures.tasks[0].id];
      const returnedIds = (filteredData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      if (filteredData.total !== 1 || JSON.stringify(returnedIds) !== JSON.stringify(expectedIds)) {
        throw new Error(`Explicit null filters did not intersect correctly: ${JSON.stringify({ expectedIds, filteredData })}`);
      }
      const taskList = page.getByRole('region', { name: '任务列表' });
      await taskList.locator('.task-result-row').first().waitFor({ timeout: 15000 });
      if (await taskList.locator('.task-result-row').count() !== 1
          || !await taskList.getByRole('button', { name: `查看任务详情：${titles.target}` }).count()
          || await taskList.getByRole('button', { name: `查看任务详情：${titles.assigned}` }).count()
          || await taskList.getByRole('button', { name: `查看任务详情：${titles.project}` }).count()) {
        throw new Error('Task list UI did not show only the unassigned, projectless task');
      }
      const paginationText = await page.locator('.task-list-pagination').innerText();
      if (!/共\s*1\s*条/.test(paginationText)) throw new Error(`Null-filter pagination mismatch: ${paginationText}`);
      const screenshot = `/tmp/agentflow-task-filter-null-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Task null-filter browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, projectId: fixtures.projectId,
        fixtureIds: fixtures.tasks.map(task => task.id), expectedIds, returnedIds, total: filteredData.total,
        paginationText, screenshot, errors,
        checks: ['status-priority-frozen-facet-intersection', 'explicit-unassigned',
          'explicit-no-project', 'exact-api-and-rendered-results', 'pagination-total'] }));
      return;
    }
    if (cfg.taskFilterOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('任务筛选验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });

      const titles = {
        todoHigh: '筛选验收 Todo 高优先级',
        todoLow: '筛选验收 Todo 低优先级',
        progressHigh: '筛选验收进行中 高优先级',
        blockedHigh: '筛选验收阻塞 高优先级',
      };
      const fixtures = await page.evaluate(async titles => {
        const specs = [
          [titles.todoHigh, 'todo', 'high'], [titles.todoLow, 'todo', 'low'],
          [titles.progressHigh, 'in_progress', 'high'], [titles.blockedHigh, 'blocked', 'high'],
        ];
        const created = [];
        for (const [title, status, priority_level] of specs) {
          const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title, status, triage_state: 'triaged', priority_level }) });
          const data = await response.json();
          if (response.status !== 200 && response.status !== 201 || !data.task?.id) {
            throw new Error(`Could not seed task filter fixture: ${response.status} ${JSON.stringify(data)}`);
          }
          created.push(data.task);
        }
        return created;
      }, titles);
      if (fixtures.length !== 4) throw new Error(`Expected four filter fixtures, got ${fixtures.length}`);

      await page.locator('.app-nav-link[aria-label="任务"]').click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      await page.getByRole('button', { name: '列表', exact: true }).click();
      await page.getByLabel('按状态筛选').click();
      await page.getByRole('checkbox', { name: '筛选状态 待做' }).check();
      await page.getByRole('checkbox', { name: '筛选状态 进行中' }).check();
      const filteredResponsePromise = page.waitForResponse(response => {
        const url = new URL(response.url());
        const statuses = url.searchParams.getAll('statuses').sort();
        return response.request().method() === 'GET' && url.pathname === '/api/tasks'
          && statuses.length === 2 && statuses[0] === 'in_progress' && statuses[1] === 'todo'
          && url.searchParams.getAll('priorities').includes('high');
      });
      await page.getByLabel('按优先级筛选').click();
      await page.getByRole('checkbox', { name: '筛选优先级 高' }).check();
      const filteredResponse = await filteredResponsePromise;
      if (!filteredResponse.ok()) throw new Error(`Filtered task list returned ${filteredResponse.status()}`);
      const filteredData = await filteredResponse.json();
      const expectedIds = fixtures.filter(task => task.priority_level === 'high'
        && ['todo', 'in_progress'].includes(task.status)).map(task => task.id).sort((a, b) => a - b);
      const returnedIds = (filteredData.tasks || []).map(task => task.id).sort((a, b) => a - b);
      if (filteredData.total !== 2 || JSON.stringify(returnedIds) !== JSON.stringify(expectedIds)) {
        throw new Error(`Task list API result did not apply facet OR/AND semantics: ${JSON.stringify({ expectedIds, filteredData })}`);
      }
      const taskList = page.getByRole('region', { name: '任务列表' });
      await taskList.locator('.task-result-row').nth(1).waitFor({ timeout: 15000 });
      if (await taskList.locator('.task-result-row').count() !== 2
          || !await taskList.getByRole('button', { name: `查看任务详情：${titles.todoHigh}` }).count()
          || !await taskList.getByRole('button', { name: `查看任务详情：${titles.progressHigh}` }).count()
          || await taskList.getByRole('button', { name: `查看任务详情：${titles.todoLow}` }).count()
          || await taskList.getByRole('button', { name: `查看任务详情：${titles.blockedHigh}` }).count()) {
        throw new Error('Task list UI did not render exactly the two matching OR-within / AND-across results');
      }
      const pagination = page.locator('.task-list-pagination');
      await pagination.waitFor({ state: 'visible', timeout: 10000 });
      const paginationText = await pagination.innerText();
      if (!/共\s*2\s*条/.test(paginationText)) {
        throw new Error(`Task list pagination did not reflect two matching rows: ${paginationText}`);
      }
      const screenshot = `/tmp/agentflow-task-filter-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Task filter browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, fixtureIds: fixtures.map(task => task.id),
        expectedIds, returnedIds, total: filteredData.total, paginationText, screenshot, errors,
        checks: ['multi-status-or', 'status-and-priority-across-facets', 'query-contract', 'exact-rendered-rows'] }));
      return;
    }
    if (cfg.taskCommentChildOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('任务评论子任务验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });

      const projectName = `评论子任务验收项目 ${cfg.mode}`;
      const parentTitle = `评论子任务验收父任务 ${cfg.mode}`;
      const commentBody = `任务主路径评论验收 ${cfg.mode}`;
      const childTitle = `评论子任务验收子任务 ${cfg.mode}`;
      await page.locator('.app-nav-link[aria-label="项目"]').click();
      await page.getByRole('button', { name: '创建项目', exact: true }).click();
      const projectDialog = page.getByRole('dialog', { name: '创建项目' });
      await projectDialog.getByLabel('项目名称').fill(projectName);
      await projectDialog.getByLabel('项目目标').fill('验证任务评论、父子任务和项目归属');
      const projectCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/projects');
      await projectDialog.getByRole('button', { name: '创建项目', exact: true }).click();
      const projectCreate = await projectCreatePromise;
      const projectBody = await projectCreate.json();
      const projectId = Number(projectBody.id || projectBody.project?.id);
      if (projectCreate.status() !== 200 || !Number.isInteger(projectId) || projectId < 1) {
        throw new Error(`Project create failed: ${projectCreate.status()} ${JSON.stringify(projectBody)}`);
      }
      await page.getByRole('button', { name: projectName, exact: true }).click();
      await page.getByRole('heading', { name: projectName }).waitFor();
      await page.getByRole('tab', { name: '任务' }).click();
      await page.getByRole('button', { name: '新建任务' }).click();
      await page.getByLabel('任务标题').fill(parentTitle);
      await page.getByLabel('任务说明').fill('通过任务详情追加评论并拆分阶段子任务');
      const parentCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/tasks');
      await page.getByRole('button', { name: '创建任务', exact: true }).click();
      const parentCreate = await parentCreatePromise;
      const parentBody = await parentCreate.json();
      const parentId = Number(parentBody.task?.id);
      if (!parentCreate.ok() || !Number.isInteger(parentId) || Number(parentBody.task?.project_id) !== projectId) {
        throw new Error(`Project parent task create failed: ${parentCreate.status()} ${JSON.stringify(parentBody)}`);
      }
      const parentRow = page.locator('.project-task-open').filter({ hasText: parentTitle });
      await parentRow.waitFor({ timeout: 15000 });
      await parentRow.click();
      await page.getByRole('heading', { name: parentTitle }).waitFor({ timeout: 15000 });

      await page.getByLabel('追加评论').fill(commentBody);
      const commentResponsePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${parentId}/comment`);
      await page.getByRole('button', { name: '发表评论' }).click();
      const commentResponse = await commentResponsePromise;
      const commentResult = await commentResponse.json();
      if (!commentResponse.ok() || commentResult.comment?.body !== commentBody) {
        throw new Error(`Task comment failed: ${commentResponse.status()} ${JSON.stringify(commentResult)}`);
      }
      const commentCard = page.locator('.task-comment-card').filter({ hasText: commentBody });
      await commentCard.waitFor({ timeout: 15000 });
      const parentTimeline = page.locator('[aria-label="执行日志"] .task-timeline');
      await parentTimeline.locator('.task-timeline-item.is-comment').filter({ hasText: commentBody })
        .waitFor({ timeout: 15000 });

      await page.getByRole('button', { name: '添加子任务' }).click();
      await page.getByLabel('子任务标题').fill(childTitle);
      await page.getByLabel('子任务阶段（可选）').fill('1');
      const childSubmit = page.locator('.task-child-create button[type="submit"]');
      const childCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/tasks').catch(() => null);
      await childSubmit.click({ timeout: 5000 });
      const childCreate = await childCreatePromise;
      if (!childCreate) throw new Error('Child task submit produced no /api/tasks response');
      const childBody = await childCreate.json();
      const childId = Number(childBody.task?.id);
      if (!childCreate.ok() || !Number.isInteger(childId) || Number(childBody.task?.parent_id) !== parentId
          || Number(childBody.task?.project_id) !== projectId || Number(childBody.task?.stage) !== 1) {
        throw new Error(`Child task create lost parent/project/stage: ${childCreate.status()} ${JSON.stringify(childBody)}`);
      }
      const childRow = page.locator('.task-child-open').filter({ hasText: childTitle });
      await childRow.waitFor({ timeout: 15000 });
      await childRow.click();
      await page.getByRole('heading', { name: childTitle }).waitFor({ timeout: 15000 });
      const parentLink = page.locator('.task-parent-link');
      await parentLink.getByText(parentTitle, { exact: true }).waitFor({ timeout: 10000 });
      await parentLink.scrollIntoViewIfNeeded();
      const childReadback = await page.evaluate(async id => {
        const response = await fetch(`/api/tasks/${id}`);
        const data = await response.json();
        return { status: response.status, task: data.task };
      }, childId);
      if (childReadback.status !== 200 || Number(childReadback.task?.parent_id) !== parentId
          || Number(childReadback.task?.project_id) !== projectId || Number(childReadback.task?.stage) !== 1) {
        throw new Error(`Child task relationship readback mismatch: ${JSON.stringify(childReadback)}`);
      }
      const screenshot = `/tmp/agentflow-task-comment-child-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Task comment/child browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, projectId, parentId, childId,
        commentId: commentResult.comment.id, stage: childReadback.task.stage, screenshot, errors,
        checks: ['project-parent-task-create', 'ordinary-comment-persist-and-render',
          'comment-in-task-timeline', 'staged-child-project-and-parent-link', 'open-child-parent-backlink'] }));
      return;
    }
    if (cfg.projectTaskAssignOnly || cfg.projectTaskAssignTeamOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept(`项目任务指派验收空间 ${cfg.mode}`));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });

      const projectName = `任务指派验收项目 ${cfg.mode}`;
      const taskTitle = `项目内指派验收任务 ${cfg.mode}`;
      await page.locator('.app-nav-link[aria-label="项目"]').click();
      await page.getByRole('button', { name: '创建项目', exact: true }).click();
      const projectDialog = page.getByRole('dialog', { name: '创建项目' });
      await projectDialog.getByLabel('项目名称').fill(projectName);
      await projectDialog.getByLabel('项目目标').fill('验证项目任务创建、详情和负责人指派');
      const projectCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/projects');
      await projectDialog.getByRole('button', { name: '创建项目', exact: true }).click();
      const projectCreate = await projectCreatePromise;
      const projectCreateBody = await projectCreate.json();
      const projectId = Number(projectCreateBody.id || projectCreateBody.project?.id);
      if (projectCreate.status() !== 200 || !Number.isInteger(projectId) || projectId <= 0) {
        throw new Error(`Project creation failed: ${projectCreate.status()} ${JSON.stringify(projectCreateBody)}`);
      }
      const projectButton = page.getByRole('button', { name: projectName, exact: true });
      await projectButton.waitFor({ timeout: 15000 });
      await projectButton.click();
      await page.getByRole('heading', { name: projectName }).waitFor();
      await page.getByRole('tab', { name: '任务' }).click();
      await page.getByRole('button', { name: '新建任务' }).click();
      await page.getByLabel('任务标题').fill(taskTitle);
      await page.getByLabel('任务说明').fill('项目页面创建后直接进入详情并修改负责人');
      const taskCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/tasks');
      await page.getByRole('button', { name: '创建任务', exact: true }).click();
      const taskCreate = await taskCreatePromise;
      const taskCreateBody = await taskCreate.json();
      const taskId = Number(taskCreateBody.task?.id);
      if (taskCreate.status() !== 200 && taskCreate.status() !== 201 || !Number.isInteger(taskId) || taskId <= 0
          || Number(taskCreateBody.task?.project_id) !== projectId) {
        throw new Error(`Project task creation mismatch: ${taskCreate.status()} ${JSON.stringify(taskCreateBody)}`);
      }
      const projectTask = page.locator('.project-task-open').filter({ hasText: taskTitle });
      await projectTask.waitFor({ timeout: 15000 });
      await projectTask.click();
      await page.getByRole('heading', { name: taskTitle }).waitFor({ timeout: 15000 });
      const detailProject = page.locator('.task-properties-list > div').filter({ hasText: '所属项目' });
      await detailProject.getByRole('button', { name: projectName, exact: false }).waitFor({ timeout: 10000 });

      const statusRow = page.locator('.task-properties-list > div').filter({ hasText: '状态' });
      await statusRow.getByRole('button').click();
      const statusEditor = page.getByRole('combobox', { name: '更新状态' });
      const statusOptions = await statusEditor.locator('option').allTextContents();
      if (statusOptions.length !== 7) throw new Error(`Task detail exposed ${statusOptions.length} status choices: ${JSON.stringify(statusOptions)}`);
      await statusEditor.press('Escape');

      const assigneeRow = page.locator('.task-properties-list > div').filter({ hasText: '负责人' });
      await assigneeRow.getByRole('button').click();
      const assigneeEditor = page.getByRole('combobox', { name: '指派负责人' });
      const assignment = cfg.projectTaskAssignTeamOnly ? `team:${cfg.assignmentTeamId}`
        : cfg.mode === 'online' ? `agent:${cfg.agentId}` : `member:${cfg.loginUser || 'alice'}`;
      if (!await assigneeEditor.locator(`option[value="${assignment}"]`).count()) {
        throw new Error(`Expected assignee ${assignment} was not offered by task detail: ${await assigneeEditor.locator('option').allTextContents()}`);
      }
      const assignPromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${taskId}/assign`);
      await assigneeEditor.selectOption(assignment);
      const assigned = await assignPromise;
      const assignBody = await assigned.json();
      if (!assigned.ok()) throw new Error(`Task assignment failed: ${assigned.status()} ${JSON.stringify(assignBody)}`);
      await page.getByRole('heading', { name: taskTitle }).waitFor();

      const persisted = await page.evaluate(async id => {
        const [taskResponse, runsResponse] = await Promise.all([
          fetch(`/api/tasks/${id}`), fetch(`/api/tasks/${id}/runs`),
        ]);
        const task = await taskResponse.json();
        const runs = await runsResponse.json();
        return { taskStatus: taskResponse.status, runsStatus: runsResponse.status,
          task: task.task, runs: runs.runs || [], total: runs.total };
      }, taskId);
      if (persisted.taskStatus !== 200 || persisted.runsStatus !== 200
          || Number(persisted.task?.project_id) !== projectId) {
        throw new Error(`Task detail readback lost project scope: ${JSON.stringify(persisted)}`);
      }
      let teamLeaderRunCount = null;
      if (cfg.mode === 'offline') {
        if (persisted.task?.assignee_kind !== 'member' || persisted.task?.assignee_id !== (cfg.loginUser || 'alice')
            || persisted.runs.length !== 0) {
          throw new Error(`Human assignment must persist without creating an Agent run: ${JSON.stringify(persisted)}`);
        }
      } else if (cfg.projectTaskAssignTeamOnly) {
        const children = await page.evaluate(async id => {
          const response = await fetch(`/api/tasks/${id}/children?limit=100&offset=0`);
          const data = await response.json();
          return { status: response.status, tasks: data.tasks || [], total: data.total };
        }, taskId);
        const leaderChildren = children.tasks.filter(child => child.is_leader_task
          && child.assignee_kind === 'agent' && Number(child.assignee_id) === Number(cfg.agentId));
        if (persisted.task?.assignee_kind !== 'team'
            || Number(persisted.task?.assignee_id) !== Number(cfg.assignmentTeamId)
            || assigned.status() !== 200
            || assignBody.run?.status !== 'queued'
            || Number(assignBody.run?.agent_id) !== Number(cfg.agentId)
            || children.status !== 200 || leaderChildren.length !== 1
            || Number(leaderChildren[0]?.project_id) !== projectId) {
          throw new Error(`Expected one Project-scoped Team Leader task and queued run: ${JSON.stringify({ persisted, assignment: assignBody, children })}`);
        }
        const leaderTaskId = Number(leaderChildren[0].id);
        const leaderRuns = await page.evaluate(async id => {
          const response = await fetch(`/api/tasks/${id}/runs`);
          const data = await response.json();
          return { status: response.status, runs: data.runs || [], total: data.total };
        }, leaderTaskId);
        if (leaderRuns.status !== 200 || leaderRuns.total !== 1 || leaderRuns.runs.length !== 1
            || Number(leaderRuns.runs[0]?.agent_id) !== Number(cfg.agentId)) {
          throw new Error(`Expected exactly one Leader run: ${JSON.stringify(leaderRuns)}`);
        }
        teamLeaderRunCount = leaderRuns.runs.length;
        const childButton = page.locator('.task-child-open').filter({ hasText: leaderChildren[0].title });
        await childButton.waitFor({ timeout: 10000 });
        await childButton.click();
        await page.getByRole('heading', { name: leaderChildren[0].title }).waitFor({ timeout: 10000 });
        const executionLog = page.locator('[aria-label="执行日志"]');
        const logToggle = executionLog.getByRole('button', { name: /执行日志/ });
        if (await logToggle.getAttribute('aria-expanded') !== 'true') await logToggle.click();
        const timeline = executionLog.locator('.task-timeline');
        await timeline.waitFor({ timeout: 10000 });
        if (await timeline.locator('.task-timeline-item.is-run').count() !== 1) {
          throw new Error(`Leader task timeline did not show exactly one run: ${await timeline.innerText()}`);
        }
      } else {
        if (persisted.task?.assignee_kind !== 'agent' || Number(persisted.task?.assignee_id) !== Number(cfg.agentId)
            || persisted.runs.length !== 1 || persisted.total !== 1
            || Number(persisted.runs[0]?.agent_id) !== Number(cfg.agentId)
            || assignBody.run?.status !== 'queued'
            || Number(assignBody.run?.agent_id) !== Number(cfg.agentId)) {
          throw new Error(`Expected one queued run for the selected Agent: ${JSON.stringify({ persisted, assignment: assignBody })}`);
        }
        const executionLog = page.locator('[aria-label="执行日志"]');
        const logToggle = executionLog.getByRole('button', { name: /执行日志/ });
        if (await logToggle.getAttribute('aria-expanded') !== 'true') await logToggle.click();
        const timeline = executionLog.locator('.task-timeline');
        await timeline.waitFor({ timeout: 10000 });
        if (await timeline.locator('.task-timeline-item.is-run').count() !== 1) {
          throw new Error(`Execution timeline did not show exactly one Agent run: ${await timeline.innerText()}`);
        }
      }
      const screenshot = `/tmp/agentflow-project-task-assign-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Project task assignment browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, projectId, taskId,
        assigneeKind: persisted.task.assignee_kind, assigneeId: persisted.task.assignee_id,
        runCount: persisted.runs.length, teamLeaderRunCount, screenshot, errors,
        checks: ['project-create-ui', 'project-task-create-ui', 'open-project-task-detail',
          'project-relationship-readback', 'seven-task-status-options',
          cfg.projectTaskAssignTeamOnly ? 'team-assignment-leader-child-project-run-and-log'
            : cfg.mode === 'online' ? 'agent-assignment-one-run-and-log' : 'human-assignment-without-agent-run'] }));
      return;
    }
    if (cfg.taskAttachmentsOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('附件浏览器验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const seeded = await page.evaluate(async mode => {
        const workspacesResponse = await fetch('/api/workspaces');
        const workspacesData = await workspacesResponse.json();
        if (!workspacesResponse.ok) throw new Error(`Workspace list failed: ${JSON.stringify(workspacesData)}`);
        const workspace = (workspacesData.workspaces || []).find(row => row.role === 'owner' || row.role === 'admin');
        if (!workspace) throw new Error(`No manageable workspace in browser fixture: ${JSON.stringify(workspacesData)}`);
        const response = await fetch('/api/tasks', { method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Workspace-ID': String(workspace.id) },
          body: JSON.stringify({ title: `附件浏览器验收任务 ${mode}`, status: 'todo', triage_state: 'triaged' }) });
        const data = await response.json();
        if (!response.ok) throw new Error(`Task create failed ${response.status}: ${JSON.stringify(data)}`);
        return { workspaceId: workspace.id, taskId: data.task.id, title: data.task.title };
      }, cfg.mode);
      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      const listView = page.getByRole('group', { name: '任务视图' }).getByRole('button', { name: '列表' });
      if (await listView.count()) await listView.click();
      await page.getByRole('button', { name: `查看任务详情：${seeded.title}` }).click();
      await page.getByRole('heading', { name: seeded.title }).waitFor();
      const attachments = page.getByRole('region', { name: '任务附件' });
      await attachments.getByText('还没有附件', { exact: true }).waitFor();
      const filename = `attachment-${cfg.mode}.txt`;
      const payload = `TASK_ATTACHMENT_BROWSER_${cfg.mode}_${Date.now()}`;
      const uploadResponse = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${seeded.taskId}/attachments`);
      await attachments.getByLabel('选择任务附件').setInputFiles({ name: filename,
        mimeType: 'text/plain', buffer: Buffer.from(payload, 'utf8') });
      const uploaded = await uploadResponse;
      if (uploaded.status() !== 201) throw new Error(`Attachment upload failed ${uploaded.status()}: ${await uploaded.text()}`);
      const uploadedData = await uploaded.json();
      if (uploadedData.filename !== filename || uploadedData.size_bytes !== Buffer.byteLength(payload)) {
        throw new Error(`Upload metadata mismatch: ${JSON.stringify(uploadedData)}`);
      }
      const downloadLink = attachments.getByRole('link', { name: filename });
      await downloadLink.waitFor({ timeout: 10000 });
      const download = await page.evaluate(async url => {
        const response = await fetch(url);
        return { status: response.status, body: await response.text(),
          cacheControl: response.headers.get('cache-control'),
          contentTypeOptions: response.headers.get('x-content-type-options') };
      }, await downloadLink.getAttribute('href'));
      if (download.status !== 200 || download.body !== payload
          || download.contentTypeOptions !== 'nosniff' || download.cacheControl !== 'no-store') {
        throw new Error(`Attachment download contract mismatch: ${JSON.stringify(download)}`);
      }
      page.once('dialog', dialog => dialog.accept());
      const deleteResponse = page.waitForResponse(response => response.request().method() === 'DELETE'
        && new URL(response.url()).pathname === `/api/tasks/${seeded.taskId}/attachments/${uploadedData.id}`);
      await attachments.getByRole('button', { name: `删除附件 ${filename}` }).click();
      const deleted = await deleteResponse;
      if (deleted.status() !== 204) throw new Error(`Attachment delete returned ${deleted.status()}`);
      await attachments.getByText('还没有附件', { exact: true }).waitFor({ timeout: 10000 });
      await page.screenshot({ path: `/tmp/agentflow-task-attachments-${cfg.mode}.png`, fullPage: false });
      if (errors.length) throw new Error(`Task attachment browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, workspaceId: seeded.workspaceId,
        taskId: seeded.taskId, checks: ['task-detail-empty-state', 'upload-and-metadata',
          'authenticated-download-bytes-and-headers', 'delete-and-empty-state'],
        screenshot: `/tmp/agentflow-task-attachments-${cfg.mode}.png` }));
      return;
    }
    if (cfg.sourceContextOnly) {
      const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
      const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
        .then(() => true).catch(() => false);
      if (needsWorkspace) {
        page.once('dialog', dialog => dialog.accept('来源上下文浏览器验收工作区'));
        await page.getByRole('button', { name: '创建工作区' }).click();
      }
      await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const source = await page.evaluate(async mode => {
        const listed = await fetch('/api/workspaces');
        const data = await listed.json();
        if (!listed.ok) throw new Error(`Workspace list failed: ${JSON.stringify(data)}`);
        const workspace = (data.workspaces || []).find(row => row.role === 'owner' || row.role === 'admin');
        if (!workspace) throw new Error(`No manageable workspace: ${JSON.stringify(data.workspaces)}`);
        const title = `来源快照浏览器验收任务 ${mode}`;
        const created = await fetch('/api/tasks', { method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Workspace-ID': String(workspace.id) },
          body: JSON.stringify({ title, description: `来源任务说明 ${mode}`, status: 'todo', triage_state: 'triaged' }) });
        const taskData = await created.json();
        if (!created.ok) throw new Error(`Source task create failed ${created.status}: ${JSON.stringify(taskData)}`);
        return { workspaceId: workspace.id, taskId: taskData.task.id, title };
      }, cfg.mode);

      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      const listView = page.getByRole('group', { name: '任务视图' }).getByRole('button', { name: '列表' });
      if (await listView.count()) await listView.click();
      await page.getByRole('button', { name: `查看任务详情：${source.title}` }).click();
      await page.getByRole('heading', { name: source.title }).waitFor();

      const sourceTaskFilename = `source-task-${cfg.mode}.txt`;
      const sourceTaskBytes = `SOURCE_TASK_COPY_${cfg.mode}_${Date.now()}`;
      const taskUploadPromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${source.taskId}/attachments`);
      await page.getByRole('region', { name: '任务附件' }).getByLabel('选择任务附件').setInputFiles({
        name: sourceTaskFilename, mimeType: 'text/plain', buffer: Buffer.from(sourceTaskBytes),
      });
      const taskUpload = await taskUploadPromise;
      if (taskUpload.status() !== 201) throw new Error(`Source task attachment upload failed ${taskUpload.status()}`);

      const commentFilename = `source-comment-${cfg.mode}.txt`;
      const commentBytes = `SOURCE_COMMENT_COPY_${cfg.mode}_${Date.now()}`;
      const commentUploadPromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${source.taskId}/comment-attachments`);
      await page.getByLabel('添加评论附件').setInputFiles({
        name: commentFilename, mimeType: 'text/plain', buffer: Buffer.from(commentBytes),
      });
      const commentUpload = await commentUploadPromise;
      if (commentUpload.status() !== 201) throw new Error(`Comment attachment upload failed ${commentUpload.status()}`);
      const commentCanary = `来源评论冻结验收 ${cfg.mode}`;
      await page.getByLabel('追加评论').fill(commentCanary);
      const commentPostPromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${source.taskId}/comment`);
      await page.getByRole('button', { name: '发表评论' }).click();
      const posted = await commentPostPromise;
      if (posted.status() !== 200) throw new Error(`Source comment post failed ${posted.status()}: ${await posted.text()}`);
      const commentId = (await posted.json()).comment.id;
      const commentCard = page.locator('.task-comment-card').filter({ hasText: commentCanary });
      await commentCard.getByRole('button', { name: '从此评论创建子任务' }).waitFor({ timeout: 10000 });
      await commentCard.getByRole('button', { name: '从此评论创建子任务' }).click();
      const dialog = page.getByRole('dialog', { name: '从评论创建子任务' });
      await dialog.getByText(commentCanary, { exact: true }).waitFor();
      await dialog.getByText(sourceTaskFilename, { exact: true }).waitFor();
      await dialog.getByText(commentFilename, { exact: true }).waitFor();
      const childTitle = `来源子任务冻结验收 ${cfg.mode}`;
      await dialog.getByLabel('子任务标题').fill(childTitle);
      await dialog.getByLabel('子任务说明（可选）').fill(`引用 ${commentCanary}`);
      const childCreatePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${source.taskId}/comments/${commentId}/subtasks`);
      await dialog.getByRole('button', { name: '创建子任务并保存来源' }).click();
      const childCreated = await childCreatePromise;
      if (childCreated.status() !== 201) throw new Error(`Source child creation failed ${childCreated.status()}: ${await childCreated.text()}`);
      const childId = (await childCreated.json()).task.id;
      await page.getByRole('heading', { name: childTitle }).waitFor({ timeout: 15000 });
      const sourceContext = page.getByRole('region', { name: '来源上下文' });
      await sourceContext.getByText('来源未变化', { exact: true }).waitFor();

      const deleted = await page.evaluate(async taskId => {
        const response = await fetch(`/api/tasks/${taskId}`, { method: 'DELETE' });
        return { status: response.status, body: await response.text() };
      }, source.taskId);
      if (deleted.status !== 204) throw new Error(`Source task delete failed: ${JSON.stringify(deleted)}`);
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      const refreshedListView = page.getByRole('group', { name: '任务视图' }).getByRole('button', { name: '列表' });
      if (await refreshedListView.count()) await refreshedListView.click();
      await page.getByRole('button', { name: `查看任务详情：${childTitle}` }).click();
      await page.getByRole('heading', { name: childTitle }).waitFor();
      const deletedSourceContext = page.getByRole('region', { name: '来源上下文' });
      await deletedSourceContext.getByText('来源已删除', { exact: true }).waitFor();
      if (await deletedSourceContext.getByRole('button', { name: source.title }).count()) {
        throw new Error('Deleted source remained an interactive link');
      }
      await deletedSourceContext.getByText(/查看冻结内容/).click();
      await deletedSourceContext.getByText(`来源任务说明 ${cfg.mode}`, { exact: true }).waitFor();
      await deletedSourceContext.getByText(commentCanary, { exact: true }).waitFor();
      const taskCopyLink = deletedSourceContext.getByRole('link', { name: sourceTaskFilename });
      const commentCopyLink = deletedSourceContext.getByRole('link', { name: commentFilename });
      const [taskCopyHref, commentCopyHref] = await Promise.all([
        taskCopyLink.getAttribute('href'), commentCopyLink.getAttribute('href'),
      ]);
      if (!taskCopyHref?.startsWith(`/api/tasks/${childId}/attachments/`)
          || !commentCopyHref?.startsWith(`/api/tasks/${childId}/attachments/`)) {
        throw new Error(`Frozen attachments do not point to child-owned copies: ${JSON.stringify({ taskCopyHref, commentCopyHref })}`);
      }
      const downloads = await page.evaluate(async urls => Promise.all(urls.map(async url => {
        const response = await fetch(url);
        return { status: response.status, body: await response.text() };
      })), [taskCopyHref, commentCopyHref]);
      if (downloads[0].status !== 200 || downloads[0].body !== sourceTaskBytes
          || downloads[1].status !== 200 || downloads[1].body !== commentBytes) {
        throw new Error(`Frozen attachment downloads changed after source deletion: ${JSON.stringify(downloads)}`);
      }
      const screenshot = `/tmp/agentflow-source-context-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (errors.length) throw new Error(`Source-context browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        workspaceId: source.workspaceId, sourceTaskId: source.taskId, childTaskId: childId,
        checks: ['real-backend-source-comment-and-attachments', 'preview-and-create-from-comment',
          'immutable-source-content-after-source-delete', 'deleted-source-is-not-clickable',
          'child-owned-task-and-comment-attachment-downloads'], screenshot }));
      return;
    }
    if (cfg.cliLoginOnly) {
      await page.getByRole('heading', { name: '先创建或加入一个工作区' }).waitFor({ timeout: 15000 });
      let grantRequests = 0;
      page.on('request', request => {
        if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/auth/cli-grants') {
          grantRequests += 1;
        }
      });
      const cli = spawn(cfg.python, [cfg.cliScriptPath, 'auth', 'login', '--no-browser',
        '--api-url', cfg.backendUrl, '--app-url', base,
        ...(cfg.cliCallbackHost ? ['--callback-host', cfg.cliCallbackHost] : [])], {
        env: { ...process.env, AGENTFLOW_CLI_CONFIG: cfg.cliConfigPath },
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      let cliStderr = '';
      let cliStdout = '';
      cli.stderr.on('data', chunk => { cliStderr += chunk.toString(); });
      cli.stdout.on('data', chunk => { cliStdout += chunk.toString(); });
      try {
        const loginUrl = await new Promise((resolve, reject) => {
          const deadline = setTimeout(() => reject(new Error(`CLI login URL timeout: ${cliStderr}`)), 20000);
          const inspect = () => {
            const match = cliStderr.match(/在浏览器确认 CLI 授权：(http:\/\/[^\s]+)/);
            if (match) { clearTimeout(deadline); resolve(match[1]); }
          };
          cli.stderr.on('data', inspect);
          cli.once('exit', code => { clearTimeout(deadline); reject(new Error(`CLI exited early: ${code} ${cliStderr}`)); });
          inspect();
        });
        await page.goto(loginUrl, { waitUntil: 'domcontentloaded' });
        await page.getByRole('heading', { name: '授权 AgentFlow CLI' }).waitFor({ timeout: 10000 })
          .catch(async error => { throw new Error(`${error.message}; url=${page.url()}; body=${(await page.locator('body').innerText()).slice(0, 700)}; errors=${JSON.stringify(errors)}`); });
        if (!await page.getByText('alice', { exact: true }).isVisible().catch(() => false)) {
          throw new Error('CLI authorization did not show the signed-in user');
        }
        await page.getByRole('button', { name: '取消' }).click();
        await page.waitForURL(base + '/', { timeout: 10000 });
        if (grantRequests !== 0) throw new Error('Cancelling CLI authorization issued a grant');
        await page.goto(loginUrl, { waitUntil: 'domcontentloaded' });
        await page.getByRole('heading', { name: '授权 AgentFlow CLI' }).waitFor();
        await page.getByRole('button', { name: '确认授权' }).click();
        await page.waitForURL(/\/callback\?code=/, { timeout: 15000 });
        const exitCode = cli.exitCode !== null ? cli.exitCode : await new Promise((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error(`CLI completion timeout: ${cliStderr}`)), 20000);
          cli.once('exit', code => { clearTimeout(timer); resolve(code); });
        });
        if (exitCode !== 0 || !cliStdout.includes('已登录为 alice')) {
          throw new Error(`CLI login failed: code=${exitCode} stdout=${cliStdout} stderr=${cliStderr}`);
        }
        const stored = JSON.parse(fs.readFileSync(cfg.cliConfigPath, 'utf8'));
        if (stored.user_id !== 'alice' || !stored.token?.startsWith('af_pat_')) {
          throw new Error('CLI profile was not saved for alice');
        }
        const tokenResponse = await (playwrightModule.request || playwrightModule.default.request)
          .newContext({ baseURL: cfg.backendUrl, extraHTTPHeaders: { Authorization: `Bearer ${stored.token}` } });
        try {
          const me = await tokenResponse.get('/api/auth/me');
          if (me.status() !== 200 || (await me.json()).user.id !== 'alice') {
            throw new Error('Saved CLI PAT did not authenticate as alice');
          }
          const runtimes = await tokenResponse.get('/api/runtimes');
          const runtimeId = (await runtimes.json()).runtimes?.[0]?.id;
          if (runtimes.status() !== 200 || !runtimeId) throw new Error('CLI PAT cannot list own runtime');
          const activity = spawnSync(cfg.python, [cfg.cliScriptPath, 'runtime', 'activity', String(runtimeId),
            '--output', 'json'], {
            env: { ...process.env, AGENTFLOW_CLI_CONFIG: cfg.cliConfigPath,
              AGENTFLOW_API_URL: '', AGENTFLOW_API_TOKEN: '' }, encoding: 'utf8', timeout: 15000,
          });
          if (activity.status !== 0 || !Array.isArray(JSON.parse(activity.stdout))) {
            throw new Error(`Saved CLI PAT could not read runtime activity: ${activity.stderr}`);
          }
        } finally { await tokenResponse.dispose(); }
        if (grantRequests !== 1) throw new Error(`Expected one approved CLI grant, saw ${grantRequests}`);
        if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
        console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
          checks: ['browser-cli-consent', 'browser-cancel-no-grant', 'single-use-grant', 'local-callback-state',
            'pat-profile-save', 'pat-auth', 'saved-pat-runtime-command'] }));
        return;
      } finally {
        if (cli.exitCode === null) cli.kill();
      }
    }
    // The harness keeps users in the legacy JSON store, so migration 121 has
    // no app_users rows from which to seed default-workspace memberships.
    // Exercise the real first-login onboarding before the rest of the UI flow.
    const workspaceOnboarding = page.getByRole('heading', { name: '先创建或加入一个工作区' });
    const needsWorkspace = await workspaceOnboarding.waitFor({ state: 'visible', timeout: 15000 })
      .then(() => true).catch(() => false);
    if (needsWorkspace) {
      page.once('dialog', dialog => dialog.accept('浏览器验收工作区'));
      await page.getByRole('button', { name: '创建工作区' }).click();
    }
    await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
    if (cfg.runtimeModelOnly) {
      const setup = await page.evaluate(async () => {
        const created = await fetch('/api/runtimes/executors', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: '浏览器模型发现执行器' }),
        });
        if (!created.ok) throw new Error(`Create executor ${created.status}`);
        const { executor, token } = await created.json();
        const reported = await fetch('/api/executor/report', {
          method: 'POST', headers: { 'Content-Type': 'application/json',
            'X-Executor-ID': executor.id, 'X-Executor-Token': token },
          body: JSON.stringify({ runtimes: [{ cli: 'codex', protocol_family: 'exec',
            models: ['passive'], capabilities: ['model_list'] }] }),
        });
        if (!reported.ok) throw new Error(`Report runtime ${reported.status}`);
        const listed = await fetch('/api/runtimes');
        const rows = (await listed.json()).runtimes || [];
        const runtime = rows.find(row => row.cli === 'codex' && row.executor_id === executor.id);
        if (!runtime) throw new Error('Registered runtime missing');
        return { runtimeId: runtime.id };
      });
      const modelRequests = [];
      await page.route(`**/api/runtimes/${setup.runtimeId}/models*`, async route => {
        if (route.request().method() !== 'POST') return route.continue();
        modelRequests.push(route.request().url());
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
          id: 'browser-model-request', runtime_id: setup.runtimeId, status: 'completed',
          supported: true, models: [{ id: 'provider/live', label: 'Live', default: true,
            thinking: { supported: ['low', 'high', 'ultra'], default: 'low' },
            service_tiers: ['priority'] }],
          unavailable_models: [{ id: 'provider/future', label: 'Future', reason: '升级 CLI' }],
        }) });
      });
      await page.getByRole('button', { name: 'Agent', exact: true }).click();
      await page.getByRole('button', { name: '创建 Agent' }).click();
      await page.getByRole('button', { name: '设置', exact: true }).click();
      const runtimeSelect = page.locator('select#agent-runtime');
      await runtimeSelect.waitFor({ timeout: 10000 });
      await runtimeSelect.selectOption('codex');
      const modelSelect = page.locator('select#agent-model');
      await modelSelect.locator('option[value="provider/live"]').waitFor({ state: 'attached', timeout: 10000 });
      await modelSelect.selectOption('provider/live');
      if (!await page.locator('#agent-thinking option[value="ultra"]').count()
          || await page.locator('#agent-thinking option[value="medium"]').count()
          || !await page.locator('#agent-tier option[value="priority"]').count()
          || await page.locator('#agent-tier option[value="normal"]').count()) {
        throw new Error('Model-specific thinking/service tiers were not rendered from discovery');
      }
      if (await modelSelect.locator('option[value="provider/future"]').count()) {
        throw new Error('Unavailable model entered selectable options');
      }
      await page.getByText(/Future 暂不可选：升级 CLI/).waitFor();
      const forced = page.waitForRequest(request => request.method() === 'POST'
        && request.url().includes(`/api/runtimes/${setup.runtimeId}/models?force=true`));
      await page.getByRole('button', { name: /刷新模型列表/ }).click();
      await forced;
      if (!modelRequests.some(url => url.includes('force=true'))) {
        throw new Error(`Force refresh missing: ${JSON.stringify(modelRequests)}`);
      }
      await page.locator('#sec4').evaluate(element => element.scrollIntoView({ block: 'start' }));
      const screenshot = `/tmp/agentflow-rt04-model-picker-${cfg.mode}.png`;
      await page.screenshot({ path: screenshot, fullPage: false });
      if (!(await page.title()).includes('AgentFlow') || !await page.locator('body').innerText()) {
        throw new Error('Model picker page identity or content missing');
      }
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        checks: ['model-picker-rendered', 'exact-runtime-request', 'unavailable-not-selectable',
          'model-specific-options', 'force-refresh'], screenshot }));
      return;
    }
    if (cfg.swarmOnly) {
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      await page.getByRole('button', { name: '新对话' }).first().click();
      const created = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/chat/conversations');
      await page.getByRole('button', { name: '历史样例验收 Agent', exact: true }).click();
      const conversationResponse = await created;
      if (!conversationResponse.ok()) throw new Error(`Swarm conversation create: ${conversationResponse.status()}`);
      const conversationId = (await conversationResponse.json()).id;
      await page.locator('summary').filter({ hasText: '多 Agent 讨论 · 1 位成员' }).click();
      await page.getByRole('checkbox', { name: '蜂群成员 浏览器接力验收 Agent' }).check();
      await page.getByText('多 Agent 讨论 · 2 位成员').waitFor();
      const prompt = `浏览器蜂群验收 ${cfg.mode}：请给出最终汇总。`;
      await page.getByRole('textbox', { name: '消息输入' }).fill(prompt);
      const sent = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/agents/${cfg.agentId}/chat`);
      await page.getByRole('button', { name: '发送' }).click();
      const sentResponse = await sent;
      if (sentResponse.status() !== 200) throw new Error(`Swarm send: ${sentResponse.status()} ${await sentResponse.text()}`);
      const sentBody = sentResponse.request().postDataJSON();
      if (JSON.stringify(sentBody.swarm_agent_ids) !== JSON.stringify([cfg.agentId, cfg.handoffAgentId])) {
        throw new Error(`Swarm participant IDs lost: ${JSON.stringify(sentBody)}`);
      }
      const region = page.getByRole('region', { name: '蜂群讨论进度' });
      await region.waitFor({ timeout: 15000 });
      const run = region.locator('details').first();
      if (cfg.mode === 'online') {
        await page.waitForFunction(() => {
          const node = document.querySelector('section[aria-label="蜂群讨论进度"] details');
          return node?.textContent?.includes('汇总结果') && node?.textContent?.includes('已完成');
        }, null, { timeout: 90000 });
      } else {
        await run.getByText('排队中').waitFor({ timeout: 15000 });
      }
      await run.locator('summary').click();
      await run.getByText('历史样例验收 Agent', { exact: true }).waitFor();
      await run.getByText('浏览器接力验收 Agent', { exact: true }).waitFor();
      const beforeReload = await run.innerText();
      if (cfg.mode === 'online' && !beforeReload.includes('PROJECT_SCENE_ONLINE_RESULT')) {
        throw new Error(`Swarm result missing fixture output: ${beforeReload}`);
      }
      await page.screenshot({ path: `/tmp/agentflow-swarm-${cfg.mode}.png`, fullPage: false });
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      await page.getByRole('button', { name: `打开会话 ${prompt}`, exact: true }).click();
      await page.getByRole('region', { name: '蜂群讨论进度' }).waitFor({ timeout: 15000 });
      const restoredRun = page.getByRole('region', { name: '蜂群讨论进度' }).locator('details').first();
      if (!(await restoredRun.getAttribute('open'))) await restoredRun.locator('summary').click();
      const afterReload = await restoredRun.innerText();
      if (!afterReload.includes('历史样例验收 Agent') || !afterReload.includes('浏览器接力验收 Agent')) {
        throw new Error(`Swarm members missing after reload: ${afterReload}`);
      }
      if (cfg.mode === 'online' && (!afterReload.includes('汇总结果')
          || !afterReload.includes('PROJECT_SCENE_ONLINE_RESULT'))) {
        throw new Error(`Swarm summary missing after reload: ${afterReload}`);
      }
      if (cfg.mode === 'offline' && !afterReload.includes('排队中')) {
        throw new Error(`Offline swarm queue state missing after reload: ${afterReload}`);
      }
      const sharedWorkspaceId = await page.evaluate(async () => {
        const listed = await fetch('/api/workspaces');
        if (!listed.ok) throw new Error(`Alice workspace list: ${listed.status}`);
        const workspaceId = (await listed.json()).workspaces?.[0]?.id;
        if (!workspaceId) throw new Error('Alice has no acceptance workspace');
        const added = await fetch(`/api/workspaces/${workspaceId}/members`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: 'bob' }),
        });
        if (added.status !== 201) throw new Error(`Adding Bob to Alice workspace: ${added.status}`);
        return workspaceId;
      });
      const bobContext = await browser.newContext({ viewport: { width: 1440, height: 960 } });
      try {
        const bobPage = await bobContext.newPage();
        await bobPage.goto(base, { waitUntil: 'domcontentloaded' });
        await bobPage.getByRole('heading', { name: 'AgentFlow' }).waitFor({ timeout: 15000 });
        await bobPage.getByRole('button', { name: /bob.*bob/ }).click();
        await bobPage.getByPlaceholder('密码').fill(cfg.password);
        await bobPage.getByRole('button', { name: '登录' }).click();
        const bobOnboarding = bobPage.getByRole('heading', { name: '先创建或加入一个工作区' });
        if (await bobOnboarding.waitFor({ state: 'visible', timeout: 15000 }).then(() => true).catch(() => false)) {
          bobPage.once('dialog', dialog => dialog.accept('Bob 浏览器验收工作区'));
          await bobPage.getByRole('button', { name: '创建工作区' }).click();
        }
        await bobPage.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
        const isolation = await bobPage.evaluate(async ({ id, workspaceId }) => {
          const options = { headers: { 'X-Workspace-ID': String(workspaceId) } };
          const [workspace, list, swarm, messages] = await Promise.all([
            fetch(`/api/workspaces/${workspaceId}`, options),
            fetch('/api/chat/conversations', options),
            fetch(`/api/chat/conversations/${id}/swarms`, options),
            fetch(`/api/chat/${id}/messages`, options),
          ]);
          return { workspaceStatus: workspace.status, listStatus: list.status,
            conversations: await list.json(),
            swarmStatus: swarm.status, messageStatus: messages.status };
        }, { id: conversationId, workspaceId: sharedWorkspaceId });
        if (isolation.workspaceStatus !== 200 || isolation.listStatus !== 200
            || isolation.conversations.some(item => item.id === conversationId)
            || isolation.swarmStatus !== 404 || isolation.messageStatus !== 404) {
          throw new Error(`Bob could access Alice's swarm: ${JSON.stringify(isolation)}`);
        }
      } finally { await bobContext.close(); }
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, conversationId,
        checks: ['swarm-ui-participant-selection', 'swarm-send-payload', 'swarm-member-progress',
          cfg.mode === 'online' ? 'swarm-summary-completion' : 'swarm-offline-queued',
          'swarm-reload-persistence', 'swarm-cross-user-isolation'] }));
      return;
    }
    if (cfg.runtimeRenameOnly) {
      await page.getByRole('button', { name: '运行时', exact: true }).click();
      await page.getByRole('button', { name: '重命名Browser acceptance offline dsh' }).click();
      await page.getByLabel('运行时新名称').fill(`浏览器运行时_${cfg.mode}`);
      await page.getByRole('button', { name: '保存名称' }).click();
      await page.getByText(`浏览器运行时_${cfg.mode}`, { exact: true }).waitFor();
      await page.reload();
      await page.getByRole('heading', { name: '工作台' }).last().waitFor();
      await page.getByRole('button', { name: '运行时', exact: true }).click();
      await page.getByText(`浏览器运行时_${cfg.mode}`, { exact: true }).waitFor();
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        checks: ['runtime-owner-rename', 'runtime-rename-refresh-readback'] }));
      return;
    }
    if (cfg.runtimeUsageOnly) {
      await page.getByRole('button', { name: '运行时', exact: true }).click();
      const openUsage = page.getByRole('button', { name: '查看Browser acceptance offline dsh用量' });
      await openUsage.waitFor({ timeout: 15000 });
      await openUsage.click();
      const detail = page.getByRole('region', { name: '运行时用量详情' });
      await detail.getByRole('table', { name: '运行时用量表格' }).waitFor();
      if (!(await detail.getByText('42', { exact: true }).count())) {
        throw new Error('Runtime usage input tokens were not rendered');
      }
      await detail.getByRole('tab', { name: '按 Agent' }).click();
      await detail.getByText(`Agent #${cfg.agentId}`).waitFor();
      await detail.getByRole('tab', { name: '按小时' }).click();
      await detail.getByRole('table', { name: '运行时用量表格' }).waitFor();
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        checks: ['runtime-usage-daily', 'runtime-usage-by-agent', 'runtime-usage-by-hour'] }));
      return;
    }
    if (cfg.viewPrefOnly) {
      const preferenceRequests = [];
      page.on('request', request => {
        if (new URL(request.url()).pathname === '/api/tasks/view-preference') {
          preferenceRequests.push(`${request.method()} ${request.url()}`);
        }
      });
      const preferenceResponse = () => page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/tasks/view-preference'
        && response.request().method() === 'GET');
      let prefLoaded = preferenceResponse();
      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      if (!(await prefLoaded).ok()) throw new Error('Initial view-bar preference load failed');
      const viewName = `浏览器偏好_${cfg.mode}`;
      await page.getByLabel('保存视图名称').fill(viewName);
      await page.getByRole('button', { name: '保存当前视图' }).click();
      const bar = page.getByLabel('任务视图栏');
      await bar.getByRole('button', { name: viewName }).waitFor({ timeout: 15000 })
        .catch(async error => { throw new Error(`${error.message}; screen=${(await page.locator('body').innerText()).slice(-1400)}; errors=${JSON.stringify(errors)}`); });
      await bar.getByText('管理视图栏').click();
      const hiddenSaved = page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/tasks/view-preference'
        && response.request().method() === 'PUT');
      await bar.getByLabel(`显示${viewName}`).uncheck();
      if (!(await hiddenSaved).ok()) throw new Error('View-bar hide preference was not saved');
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('heading', { name: '工作台' }).last().waitFor();
      prefLoaded = preferenceResponse();
      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor();
      if (!(await prefLoaded).ok()) throw new Error('View-bar preference reload failed');
      const restored = page.getByLabel('任务视图栏');
      if (await restored.getByRole('button', { name: viewName }).count()) {
        throw new Error('Hidden saved view reappeared after reload');
      }
      await restored.getByText('管理视图栏').click();
      await page.waitForFunction(label => {
        const input = document.querySelector(`input[aria-label="${label}"]`);
        return input && !input.checked && !input.disabled;
      }, `显示${viewName}`);
      const shownSaved = page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/tasks/view-preference'
        && response.request().method() === 'PUT', { timeout: 10000 }).catch(error => error);
      await restored.getByLabel(`显示${viewName}`).check();
      const shownResponse = await shownSaved;
      if (shownResponse instanceof Error) {
        const checked = await restored.getByLabel(`显示${viewName}`).isChecked();
        const disabled = await restored.getByLabel(`显示${viewName}`).isDisabled();
        throw new Error(`${shownResponse.message}; checked=${checked} disabled=${disabled} requests=${JSON.stringify(preferenceRequests)} screen=${(await page.locator('body').innerText()).slice(-900)} errors=${JSON.stringify(errors)}`);
      }
      if (!shownResponse.ok()) throw new Error('View-bar show preference was not saved');
      await restored.getByRole('button', { name: `${viewName}上移` }).waitFor({ state: 'visible' });
      const movedSaved = page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/tasks/view-preference'
        && response.request().method() === 'PUT');
      await restored.getByRole('button', { name: `${viewName}上移` }).click();
      if (!(await movedSaved).ok()) throw new Error('View-bar order preference was not saved');
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.getByRole('heading', { name: '工作台' }).last().waitFor();
      prefLoaded = preferenceResponse();
      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor();
      if (!(await prefLoaded).ok()) throw new Error('Final view-bar preference reload failed');
      await page.getByLabel('任务视图栏').getByRole('button', { name: viewName }).waitFor();
      const order = await page.getByLabel('任务视图栏').locator(':scope > button').allTextContents();
      if (order[0] !== viewName || order[1] !== '全部任务') {
        throw new Error(`View-bar order did not survive reload: ${JSON.stringify(order)}`);
      }
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        checks: ['saved-view-created', 'view-bar-hidden-reloaded', 'view-bar-order-reloaded'] }));
      return;
    }
    if (cfg.sessionRefreshOnly) {
      const secondTab = await page.context().newPage();
      secondTab.on('pageerror', error => errors.push(`second tab: ${error.message}`));
      await secondTab.goto(base, { waitUntil: 'domcontentloaded' });
      await secondTab.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
      const oldCookie = (await page.context().cookies(base))
        .find(cookie => cookie.name === 'af_session' || cookie.name === '__Host-session');
      if (!oldCookie?.httpOnly) throw new Error('Interactive session cookie is missing or readable by JavaScript');
      const sessionResponse = await page.evaluate(async () => {
        const response = await fetch('/api/auth/sessions');
        return { status: response.status, body: await response.json() };
      });
      const sessionId = sessionResponse.body.sessions?.find(row => row.current)?.id;
      if (sessionResponse.status !== 200 || !sessionId) throw new Error('Current session is not listed');
      const expiryScript = 'import datetime, os\n'
        + 'from sqlalchemy import create_engine, text\n'
        + 'engine = create_engine(os.environ["DATABASE_URL"])\n'
        + 'deadline = datetime.datetime.utcnow() + datetime.timedelta(minutes=10)\n'
        + 'with engine.begin() as connection:\n'
        + '    changed = connection.execute(text("UPDATE sessions SET absolute_expires_at=:deadline WHERE id=:id AND user_id=:user"), {"deadline": deadline, "id": int(os.environ["AF_REFRESH_SESSION_ID"]), "user": "alice"})\n'
        + '    assert changed.rowcount == 1\n';
      const moveDeadline = spawnSync(cfg.python, ['-c', expiryScript], {
        env: { ...process.env, AF_REFRESH_SESSION_ID: String(sessionId) },
        encoding: 'utf8', timeout: 10000,
      });
      if (moveDeadline.status !== 0) {
        throw new Error(`Could not move isolated session into renewal window: ${moveDeadline.stderr}`);
      }
      const renewedPromise = page.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/auth/refresh', { timeout: 15000 });
      await page.evaluate(() => window.dispatchEvent(new Event('focus')));
      const renewedResponse = await renewedPromise;
      const renewedBody = await renewedResponse.json();
      if (renewedResponse.status() !== 200 || renewedBody.renewed !== true || 'token' in renewedBody) {
        throw new Error(`Browser session did not renew safely: ${renewedResponse.status()} ${JSON.stringify(renewedBody)}`);
      }
      const newCookie = (await page.context().cookies(base))
        .find(cookie => cookie.name === oldCookie.name);
      if (!newCookie?.httpOnly || newCookie.value === oldCookie.value) {
        throw new Error('Browser did not receive a fresh HttpOnly session cookie');
      }
      const leakedToJs = await page.evaluate(() => document.cookie.includes('af_session=')
        || document.cookie.includes('__Host-session='));
      if (leakedToJs) throw new Error('Session cookie became readable to JavaScript');
      const playwrightRequest = playwrightModule.request || playwrightModule.default?.request;
      const replay = await playwrightRequest.newContext({ baseURL: cfg.backendUrl,
        extraHTTPHeaders: { Cookie: `${oldCookie.name}=${oldCookie.value}` } });
      try {
        const oldMe = await replay.get('/api/auth/me');
        if (oldMe.status() !== 401) throw new Error(`Old cookie replay returned ${oldMe.status()}`);
      } finally { await replay.dispose(); }
      const secondRefreshPromise = secondTab.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/auth/refresh', { timeout: 15000 });
      await secondTab.evaluate(() => window.dispatchEvent(new Event('focus')));
      const secondRefresh = await secondRefreshPromise;
      if (secondRefresh.status() !== 200 || (await secondRefresh.json()).renewed !== false) {
        throw new Error('Second tab did not continue with the shared renewed cookie');
      }
      const secondSessionResponse = await page.evaluate(async () => {
        const response = await fetch('/api/auth/sessions');
        return { status: response.status, body: await response.json() };
      });
      const secondSessionId = secondSessionResponse.body.sessions?.find(row => row.current)?.id;
      if (secondSessionResponse.status !== 200 || !secondSessionId) {
        throw new Error('Renewed session was not listed as current');
      }
      const moveAgain = spawnSync(cfg.python, ['-c', expiryScript], {
        env: { ...process.env, AF_REFRESH_SESSION_ID: String(secondSessionId) },
        encoding: 'utf8', timeout: 10000,
      });
      if (moveAgain.status !== 0) throw new Error(`Could not stage second refresh: ${moveAgain.stderr}`);
      let releaseStaleRequest;
      let staleRequestArrived;
      const staleRequest = new Promise(resolve => { staleRequestArrived = resolve; });
      const staleCookie = (await page.context().cookies(base)).find(cookie => cookie.name === oldCookie.name);
      await secondTab.route('**/api/auth/me', async route => {
        staleRequestArrived();
        await new Promise(resolve => { releaseStaleRequest = resolve; });
        await route.continue({ headers: { ...route.request().headers(),
          cookie: `${staleCookie.name}=${staleCookie.value}` } });
      }, { times: 1 });
      const recoveredRefreshPromise = secondTab.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/auth/refresh', { timeout: 15000 });
      await secondTab.evaluate(() => window.dispatchEvent(new Event('focus')));
      await staleRequest;
      const rotatingResponsePromise = page.waitForResponse(response =>
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/auth/refresh', { timeout: 15000 });
      await page.evaluate(() => window.dispatchEvent(new Event('focus')));
      if ((await rotatingResponsePromise).status() !== 200) throw new Error('First tab could not rotate');
      releaseStaleRequest();
      const recoveredRefresh = await recoveredRefreshPromise;
      if (recoveredRefresh.status() !== 200 || (await recoveredRefresh.json()).renewed !== false) {
        throw new Error('Second tab failed to recover from stale identity 401');
      }
      await secondTab.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 5000 });
      const secondBody = await secondTab.locator('body').innerText();
      if (!secondTab.url().startsWith(base) || await secondTab.title() !== 'AgentFlow'
          || !secondBody.includes('工作台')
          || await secondTab.locator('vite-error-overlay').count()) {
        throw new Error('Second tab lost the rendered application after renewal');
      }
      const screenshotPath = `/tmp/agentflow-auth-refresh-${cfg.mode}-${process.pid}.png`;
      await secondTab.screenshot({ path: screenshotPath });
      if (errors.length) throw new Error(`Browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors, screenshotPath,
        checks: ['two-tabs-loaded', 'focus-renewed-cookie', 'old-cookie-401',
          'http-only-no-token-body', 'second-tab-shared-cookie', 'stale-identity-request-recovered'] }));
      await secondTab.close();
      return;
    }
    if (cfg.decisionOptInOnly) {
      const chatBodies = [];
      page.on('request', request => {
        if (request.method() === 'POST' && /\/api\/agents\/\d+\/chat$/.test(new URL(request.url()).pathname)) {
          try { chatBodies.push(JSON.parse(request.postData() || '{}')); } catch { chatBodies.push({ invalid: true }); }
        }
      });
      const openSeededConversation = async () => {
        await page.getByRole('button', { name: '对话中心' }).click();
        const conversations = await page.evaluate(async () => {
          const response = await fetch('/api/chat/conversations');
          if (!response.ok) throw new Error(`Conversation list returned ${response.status}`);
          return response.json();
        });
        const seeded = conversations.find(item => item.agent_id === cfg.agentId);
        if (!seeded) {
          await page.getByRole('complementary', { name: '会话列表' })
            .getByRole('button', { name: '新对话' }).click();
          await page.getByPlaceholder('搜索 Agent...').fill('历史样例验收 Agent');
          await page.getByRole('button', { name: '历史样例验收 Agent', exact: true }).click();
          await page.getByPlaceholder(/给 .* 发送消息/).waitFor({ timeout: 10000 });
          return;
        }
        const conversation = page.getByRole('button', { name: `打开会话 ${seeded.title}` });
        await conversation.waitFor({ timeout: 10000 });
        await conversation.click();
      };
      await openSeededConversation();
      const sessionPreference = page.getByLabel('默认在此会话使用决策模型');
      const preferenceResponse = page.waitForResponse(response =>
        new URL(response.url()).pathname.endsWith('/decision-model-preference')
        && response.request().method() === 'PUT');
      await sessionPreference.click();
      if ((await preferenceResponse).status() !== 200) throw new Error('Session preference update failed');
      await page.reload({ waitUntil: 'domcontentloaded' });
      await openSeededConversation();
      await page.getByLabel('默认在此会话使用决策模型').waitFor();
      if (!(await page.getByLabel('默认在此会话使用决策模型').isChecked())) {
        throw new Error('Conversation decision-model preference did not survive reload');
      }

      const editor = page.getByPlaceholder(/给 .* 发送消息/);
      editor.fill(cfg.decisionDefaultCanary);
      const firstResponse = page.waitForResponse(response =>
        new URL(response.url()).pathname.match(/\/api\/agents\/\d+\/chat$/)
        && response.request().method() === 'POST');
      await page.getByLabel('发送').click();
      if ((await (await firstResponse).json()).ok !== true) throw new Error('Default-on chat send failed');
      await page.reload({ waitUntil: 'domcontentloaded' });
      await openSeededConversation();

      const perTurn = page.getByLabel('本轮使用决策模型');
      await perTurn.uncheck();
      editor.fill(cfg.decisionOverrideCanary);
      const secondResponse = page.waitForResponse(response =>
        new URL(response.url()).pathname.match(/\/api\/agents\/\d+\/chat$/)
        && response.request().method() === 'POST');
      await page.getByLabel('发送').click();
      if ((await (await secondResponse).json()).ok !== true) throw new Error('Turn override chat send failed');
      if (chatBodies.length !== 2 || Object.hasOwn(chatBodies[0], 'use_decision_model')
          || chatBodies[1].use_decision_model !== false) {
        throw new Error(`Composer did not send the expected inherit/override values: ${JSON.stringify(chatBodies)}`);
      }
      await page.screenshot({ path: `/tmp/agentflow-decision-opt-in-${cfg.mode}.png`, fullPage: true });
      if (errors.length) throw new Error(`Decision model browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, checks: [
        'session-default-enabled-and-read-back-after-reload',
        'default-on-turn-inherits-session-preference', 'one-turn-off-override',
      ], errors }));
      await browser.close();
      browser = null;
      await vite.close();
      return;
    }
    if (cfg.feedbackOnly) {
      const workspaceId = Number(await page.locator('#workspace-switcher').inputValue());
      if (!Number.isInteger(workspaceId) || workspaceId <= 0) {
        throw new Error('The feedback flow has no active workspace');
      }
      // Query strings can contain sensitive one-time values; the form must only
      // submit the pathname. Navigate with a canary query to pin that contract.
      await page.goto(`${base}/?feedback-query-canary=must-not-be-submitted`, { waitUntil: 'domcontentloaded' });
      await page.getByRole('button', { name: '提交产品反馈' }).click();
      const dialog = page.getByRole('dialog', { name: '产品反馈' });
      await dialog.waitFor({ timeout: 10000 });
      await dialog.getByRole('combobox', { name: '反馈类型' }).selectOption('bug');
      await dialog.getByRole('textbox', { name: '反馈内容' }).fill(cfg.feedbackCanary);
      const feedbackResponse = page.waitForResponse(response =>
        new URL(response.url()).pathname === '/api/feedback' && response.request().method() === 'POST');
      await dialog.getByRole('button', { name: '提交反馈' }).click();
      const submitted = await feedbackResponse;
      if (submitted.status() !== 201) {
        throw new Error(`Feedback submission failed: ${submitted.status()} ${await submitted.text()}`);
      }
      const body = JSON.parse(submitted.request().postData() || '{}');
      if (body.message !== cfg.feedbackCanary || body.kind !== 'bug'
          || String(body.workspace_id) !== String(workspaceId)
          || body.url !== new URL(base).origin + '/')
        throw new Error(`Feedback request payload violated the contract: ${JSON.stringify(body)}`);
      await dialog.getByRole('status').getByText('已收到反馈').waitFor({ timeout: 5000 });

      const anonymousResponse = await fetch(`${cfg.backendUrl}/api/feedback`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: 'anonymous feedback must be rejected' }),
      });
      if (anonymousResponse.status !== 401) {
        throw new Error(`Anonymous feedback returned ${anonymousResponse.status}, expected 401`);
      }
      await page.screenshot({ path: `/tmp/agentflow-feedback-${cfg.mode}.png`, fullPage: true });
      if (errors.length) throw new Error(`Feedback browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, checks: [
        'login-and-topbar-feedback-entry', 'feedback-form-submit-and-receipt',
        'workspace-and-page-path-payload-without-query-string', 'anonymous-submit-rejected',
      ], errors }));
      return;
    }
    if (cfg.quickActionsOnly) {
      const seeded = await page.evaluate(async () => {
        const workspacesResponse = await fetch('/api/workspaces');
        const workspacesData = await workspacesResponse.json();
        if (!workspacesResponse.ok) throw new Error(`Workspace list failed: ${JSON.stringify(workspacesData)}`);
        const workspace = (workspacesData.workspaces || []).find(row => row.role === 'owner' || row.role === 'admin');
        if (!workspace) throw new Error(`No manageable workspace in browser fixture: ${JSON.stringify(workspacesData)}`);
        const headers = { 'Content-Type': 'application/json', 'X-Workspace-ID': String(workspace.id) };
        const agentResponse = await fetch('/api/agents', { method: 'POST', headers, body: JSON.stringify({
          name: '快捷操作浏览器 Agent', runtime: 'dsh', model_name: 'browser-qact', workspace_id: workspace.id,
          system_prompt: '真实浏览器快捷操作验收 Agent',
        }) });
        const agent = await agentResponse.json();
        if (!agentResponse.ok) throw new Error(`Agent create failed ${agentResponse.status}: ${JSON.stringify(agent)}`);
        const taskResponse = await fetch('/api/tasks', { method: 'POST', headers, body: JSON.stringify({
          title: '快捷操作浏览器验收任务', status: 'todo', triage_state: 'triaged',
        }) });
        const task = await taskResponse.json();
        if (!taskResponse.ok) throw new Error(`Task create failed ${taskResponse.status}: ${JSON.stringify(task)}`);
        return { workspaceId: workspace.id, agentId: agent.id, agentName: agent.name, taskId: task.task.id };
      });

      await page.getByRole('button', { name: '工作区设置' }).click();
      const settings = page.getByRole('dialog', { name: '工作区设置' });
      await settings.waitFor({ timeout: 10000 });
      const actionName = `浏览器快捷操作 ${cfg.mode}`;
      const prompt = `请检查任务风险并返回浏览器验收标记 QACT_${cfg.mode}_PASS`;
      await settings.getByLabel('快捷操作名称').fill(actionName);
      await settings.getByLabel('快捷操作指令').fill(prompt);
      await settings.getByLabel('快捷操作目标 Agent').selectOption(String(seeded.agentId));
      await settings.getByLabel('快捷操作可见范围').selectOption('private');
      const createActionResponse = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/workspaces/${seeded.workspaceId}/quick-actions`);
      await settings.getByRole('button', { name: '添加快捷操作' }).click();
      const createdActionResponse = await createActionResponse;
      const action = await createdActionResponse.json();
      if (createdActionResponse.status() !== 201 || action.target_agent_id !== seeded.agentId
          || action.visibility !== 'private') {
        throw new Error(`Quick action create UI returned ${createdActionResponse.status()}: ${JSON.stringify(action)}`);
      }
      await settings.getByText(actionName, { exact: true }).waitFor();
      await settings.getByRole('button', { name: `归档快捷操作 ${actionName}` }).click();
      await settings.getByLabel('显示已归档操作').check();
      await settings.getByText(`${actionName}`, { exact: true }).waitFor();
      await settings.getByRole('button', { name: `恢复快捷操作 ${actionName}` }).click();
      await settings.getByRole('button', { name: '关闭工作区设置' }).click();

      await page.getByRole('button', { name: '任务', exact: true }).click();
      await page.getByText('任务看板', { exact: true }).waitFor({ timeout: 15000 });
      const listView = page.getByRole('group', { name: '任务视图' }).getByRole('button', { name: '列表' });
      if (await listView.count()) await listView.click();
      const taskOpen = page.getByRole('button', { name: `查看任务详情：快捷操作浏览器验收任务` });
      await taskOpen.waitFor({ timeout: 15000 });
      await taskOpen.click();
      await page.getByRole('heading', { name: '快捷操作浏览器验收任务' }).waitFor();
      const taskActionCatalog = await page.evaluate(async taskId => {
        const response = await fetch(`/api/tasks/${taskId}/quick-actions`);
        return { status: response.status, rows: await response.json() };
      }, seeded.taskId);
      if (taskActionCatalog.status !== 200 || !taskActionCatalog.rows.some(row => row.id === action.id)) {
        throw new Error(`Created action is not offered for task; catalog=${JSON.stringify(taskActionCatalog)} `
          + `workspace=${seeded.workspaceId} agent=${seeded.agentId} task=${seeded.taskId}`);
      }
      const renderResponsePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${seeded.taskId}/quick-actions/${action.id}/render`, { timeout: 10000 })
        .catch(() => null);
      await page.locator('[aria-label="任务快捷操作"]').getByRole('button', { name: actionName }).click({ timeout: 10000 });
      // The preview button starts render; wait for both the endpoint and visible preview.
      const renderResponse = await renderResponsePromise;
      if (!renderResponse) throw new Error(`Quick action preview UI sent no render request; observed=${JSON.stringify(quickActionRequests)} screen=${(await page.locator('body').innerText()).slice(-900)}`);
      const rendered = await renderResponse.json();
      if (!renderResponse.ok() || rendered.prompt !== prompt || rendered.target_agent.id !== seeded.agentId) {
        throw new Error(`Quick action render mismatch: ${JSON.stringify(rendered)}`);
      }
      await page.locator('[aria-label="快捷操作预览"]').getByText(prompt, { exact: true }).waitFor();
      const beforePreviewComments = await page.evaluate(async taskId => {
        const response = await fetch(`/api/tasks/${taskId}/comments?limit=100`);
        const data = await response.json();
        if (!response.ok) throw new Error(`Task comments read failed: ${JSON.stringify(data)}`);
        return data.total;
      }, seeded.taskId);
      if (beforePreviewComments !== 0) throw new Error(`Read-only render unexpectedly added ${beforePreviewComments} comments`);
      shots.push(`/tmp/agentflow-qact-${cfg.mode}-preview.png`);
      await page.screenshot({ path: shots.at(-1), fullPage: false });
      const runResponsePromise = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === `/api/tasks/${seeded.taskId}/quick-actions/${action.id}/run`);
      await page.getByRole('button', { name: '运行快捷操作' }).click();
      const runResponse = await runResponsePromise;
      const runResult = await runResponse.json();
      if (!runResponse.ok() || runResult.comment?.quick_action_id !== action.id
          || runResult.comment?.body !== prompt || runResult.run?.agent_id !== seeded.agentId) {
        throw new Error(`Quick action run attribution mismatch: ${JSON.stringify(runResult)}`);
      }
      const idempotencyKey = runResponse.request().postDataJSON().idempotency_key;
      if (typeof idempotencyKey !== 'string' || !idempotencyKey) throw new Error('UI run omitted idempotency_key');
      const replayResponse = await page.evaluate(async ({ taskId, actionId, key }) => {
        const response = await fetch(
        `/api/tasks/${taskId}/quick-actions/${actionId}/run`, { method: 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idempotency_key: key }) });
        return { status: response.status, body: await response.json() };
      },
      { taskId: seeded.taskId, actionId: action.id, key: idempotencyKey });
      if (replayResponse.status !== 200 || replayResponse.body.comment?.id !== runResult.comment.id
          || replayResponse.body.run?.id !== runResult.run.id) {
        throw new Error(`Quick action replay mismatch: ${JSON.stringify(replayResponse)}`);
      }
      await page.getByRole('region', { name: '活动时间线' }).getByText(prompt, { exact: false }).waitFor({ timeout: 15000 });
      const finalComments = await page.evaluate(async taskId => {
        const response = await fetch(`/api/tasks/${taskId}/comments?limit=100`);
        const data = await response.json();
        return data.comments || [];
      }, seeded.taskId);
      const attributed = finalComments.filter(comment => comment.quick_action_id === action.id);
      if (attributed.length !== 1) throw new Error(`Expected one attributed quick-action comment; got ${JSON.stringify(attributed)}`);
      shots.push(`/tmp/agentflow-qact-${cfg.mode}-run.png`);
      await page.screenshot({ path: shots.at(-1), fullPage: false });
      if (errors.length) throw new Error(`Browser console errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, url: await page.url(), shots, errors,
        checks: ['quick-action-library-create-private-archive-restore', 'quick-action-task-readonly-preview',
          'quick-action-run-comment-attribution-and-execution'], mode: cfg.mode, seeded,
        actionId: action.id, commentId: attributed[0].id }));
      return;
    }
    if (cfg.queueOnly) {
      const agent = { id: cfg.agentId };
      await page.getByRole('button', { name: '对话中心', exact: true }).click();
      await page.getByRole('button', { name: '新对话' }).first().click();
      await page.getByRole('button', { name: '历史样例验收 Agent', exact: true }).click();
      if (cfg.mode === 'offline') {
        const privateQueueCanary = '仅当前会话可见的队列正文验收标记';
        await page.getByRole('textbox', { name: '消息输入' }).fill(privateQueueCanary);
        await page.waitForFunction(() => {
          const button = document.querySelector('button[aria-label="发送"]');
          return button instanceof HTMLButtonElement && !button.disabled;
        }, null, { timeout: 15000 });
        const responsePromise = page.waitForResponse(response =>
          response.request().method() === 'POST'
          && new URL(response.url()).pathname === `/api/agents/${agent.id}/chat`);
        await page.getByRole('button', { name: '发送' }).click();
        const queuedResponse = await responsePromise;
        const queued = await queuedResponse.json();
        if (!queuedResponse.ok() || !queued.queued) {
          throw new Error(`Offline chat did not stay queued: ${JSON.stringify(queued)}`);
        }
        const sessionQueue = page.getByRole('region', { name: '当前会话队列' });
        await sessionQueue.getByText('等待运行时上线').waitFor({ timeout: 10000 });
        if (await sessionQueue.getByText(privateQueueCanary, { exact: false }).count()) {
          throw new Error('Session queue duplicated user text already visible in transcript');
        }
        await page.getByText('工作区待处理运行', { exact: true }).click();
        const pending = page.getByRole('region', { name: '待处理对话运行' });
        await pending.getByText(`会话 #${queued.conversation_id}`).waitFor({ timeout: 15000 });
        if (await pending.getByText(privateQueueCanary, { exact: false }).count()) {
          throw new Error('Workspace pending-run summary leaked private message content');
        }

        const followupCanary = '清空队列后必须删除的后续输入';
        await page.getByRole('textbox', { name: '消息输入' }).fill(followupCanary);
        await page.waitForFunction(() => {
          const button = document.querySelector('button[aria-label="发送"]');
          return button instanceof HTMLButtonElement && !button.disabled;
        }, null, { timeout: 15000 });
        const followupResponsePromise = page.waitForResponse(response =>
          response.request().method() === 'POST'
          && new URL(response.url()).pathname === `/api/agents/${agent.id}/chat`);
        await page.getByRole('button', { name: '发送' }).click();
        const followupResponse = await followupResponsePromise;
        const followup = await followupResponse.json();
        if (!followupResponse.ok() || !followup.queued) {
          throw new Error(`Offline follow-up did not stay queued: ${JSON.stringify(followup)}`);
        }
        page.once('dialog', dialog => dialog.accept());
        const clearResponsePromise = page.waitForResponse(response =>
          response.request().method() === 'DELETE'
          && new URL(response.url()).pathname === `/api/chat/conversations/${queued.conversation_id}/pending-runs`);
        await sessionQueue.getByRole('button', { name: '清空后续 (1)' }).click();
        const clearResponse = await clearResponsePromise;
        if (clearResponse.status() !== 204) {
          throw new Error(`Clear queued follow-up returned ${clearResponse.status()}`);
        }
        await sessionQueue.getByText('队首', { exact: false }).waitFor({ timeout: 10000 });
        const clearedState = await page.evaluate(async conversationId => {
          const [queueResponse, messagesResponse] = await Promise.all([
            fetch(`/api/chat/conversations/${conversationId}/pending-runs`),
            fetch(`/api/chat/${conversationId}/messages`),
          ]);
          return { queue: await queueResponse.json(), messages: await messagesResponse.json() };
        }, queued.conversation_id);
        if (clearedState.queue.total !== 1 || clearedState.queue.queued.length !== 0) {
          throw new Error(`Clear did not preserve only the head: ${JSON.stringify(clearedState.queue)}`);
        }
        if (clearedState.messages.some(message => message.content === followupCanary)) {
          throw new Error('Cleared follow-up input remained visible after reload-style API read');
        }
        await page.getByText('工作区待处理运行', { exact: true }).click();
      } else {
        await page.getByText('工作区待处理运行', { exact: true }).click();
        await page.getByRole('region', { name: '待处理对话运行' })
          .getByText('当前没有待处理的对话运行').waitFor({ timeout: 10000 });

        const draftCanary = '浏览器草稿恢复异步停止';
        for (const flag of [cfg.draftStartedPath, cfg.draftReleasePath, cfg.draftPromptPath]) {
          try { fs.rmSync(flag, { force: true }); } catch { /* isolated temp paths */ }
        }
        let keepDraftResponsesBlocked = true;
        let resolveCapturedDraft;
        const capturedDraft = new Promise(resolve => { resolveCapturedDraft = resolve; });
        await page.route(`**/api/chat/conversations/*/draft-restores`, async route => {
          if (route.request().method() !== 'GET') return route.continue();
          const response = await route.fetch();
          const body = await response.json();
          if (body.restores?.length) resolveCapturedDraft(body);
          if (keepDraftResponsesBlocked) {
            return route.fulfill({ status: 200, contentType: 'application/json',
              body: JSON.stringify({ restores: [] }) });
          }
          return route.fulfill({ response, json: body });
        });
        await page.getByRole('textbox', { name: '消息输入' }).fill(draftCanary);
        const draftSendResponse = page.waitForResponse(response =>
          response.request().method() === 'POST'
          && new URL(response.url()).pathname === `/api/agents/${agent.id}/chat`);
        await page.getByRole('button', { name: '发送' }).click();
        const draftSent = await draftSendResponse;
        const draftRun = await draftSent.json();
        if (!draftSent.ok() || !draftRun.agent_message?.id || !draftRun.conversation_id) {
          throw new Error(`Online draft-stop input did not start a persisted run: ${JSON.stringify(draftRun)}`);
        }
        const cliStartedDeadline = Date.now() + 15000;
        while (!fs.existsSync(cfg.draftStartedPath) && Date.now() < cliStartedDeadline) {
          await new Promise(resolve => setTimeout(resolve, 50));
        }
        if (!fs.existsSync(cfg.draftStartedPath)) {
          throw new Error('The isolated chat CLI did not enter the draft-stop fixture');
        }
        const prompt = fs.readFileSync(cfg.draftPromptPath, 'utf8');
        if (!prompt.includes(draftCanary)) throw new Error('The online CLI did not receive the draft canary');

        const stopResponsePromise = page.waitForResponse(response =>
          response.request().method() === 'POST'
          && new URL(response.url()).pathname === `/api/chat/runs/${draftRun.agent_message.id}/stop`);
        await page.getByRole('button', { name: `停止运行 ${draftRun.agent_message.id}` }).click();
        const stopResponse = await stopResponsePromise;
        if (!stopResponse.ok()) throw new Error(`Stopping online chat failed: ${stopResponse.status()}`);
        const restoreRecord = await Promise.race([
          capturedDraft,
          new Promise((_, reject) => setTimeout(() => reject(
            new Error('Durable draft record was not fetched after asynchronous stop')), 20000)),
        ]);
        if (restoreRecord.restores[0].content !== draftCanary) {
          throw new Error(`Wrong durable draft content: ${JSON.stringify(restoreRecord)}`);
        }
        const conversationResponse = await page.evaluate(async () => {
          const response = await fetch('/api/chat/conversations');
          return { ok: response.ok, rows: await response.json() };
        });
        const conversationRows = Array.isArray(conversationResponse.rows)
          ? conversationResponse.rows : conversationResponse.rows.conversations;
        const conversation = conversationRows?.find(row =>
          row.id === draftRun.conversation_id);
        if (!conversationResponse.ok || !conversation) {
          throw new Error(`Stopped conversation disappeared before refresh: ${JSON.stringify(conversationResponse)}`);
        }
        fs.writeFileSync(cfg.draftReleasePath, 'release');
        keepDraftResponsesBlocked = false;
        await page.reload({ waitUntil: 'domcontentloaded' });
        await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
        await page.getByRole('button', { name: '对话中心', exact: true }).click();
        await page.getByRole('button', { name: `打开会话 ${conversation.title}` }).click();
        await page.getByRole('textbox', { name: '消息输入' }).waitFor({ timeout: 15000 });
        await page.waitForFunction(expected => {
          const editor = document.querySelector('textarea[aria-label="消息输入"]');
          return editor instanceof HTMLTextAreaElement && editor.value === expected;
        }, draftCanary, { timeout: 15000 });
        await page.screenshot({ path: cfg.draftScreenshotPath, fullPage: false });
        const consumedRestores = await page.evaluate(async conversationId => {
          const response = await fetch(`/api/chat/conversations/${conversationId}/draft-restores`);
          return response.ok ? (await response.json()).restores : null;
        }, draftRun.conversation_id);
        if (!Array.isArray(consumedRestores) || consumedRestores.length !== 0) {
          throw new Error(`Restored draft was not consumed after applying: ${JSON.stringify(consumedRestores)}`);
        }
      }
      if (errors.length) throw new Error(`Queue UI browser errors: ${JSON.stringify(errors)}`);
      console.log(JSON.stringify({ passed: true, mode: cfg.mode, errors,
        checks: ['chat-session-queue-snapshot-and-redacted-workspace-pending-summary',
          ...(cfg.mode === 'offline' ? ['clear-followups-preserves-head-and-removes-input'] :
            ['online-user-stop-survives-page-reload-and-is-consumed-after-restore'])] }));
      return;
    }
    const controlPlaneRequests = [];
    const trackControlPlaneRequest = request => {
      const pathname = new URL(request.url()).pathname;
      if (/^\/api\/(control-plane\/(queue|cluster|reconcile)|domains)/.test(pathname) ||
          /^\/api\/rsi\//.test(pathname)) controlPlaneRequests.push(pathname);
    };
    page.on('request', trackControlPlaneRequest);
    await page.getByRole('button', { name: 'Agent 管控' }).click();
    await page.getByRole('tab', { name: /Agent 状态/ }).waitFor({ timeout: 10000 });
    for (const globalTab of ['调度队列', '隔离域', '调和记录', '调度配置', '改进开关', '金标集', '维护作业']) {
      if (await page.getByRole('tab', { name: new RegExp(globalTab) }).count()) {
        throw new Error(`Member can see global control-plane tab: ${globalTab}`);
      }
    }
    await page.waitForTimeout(300);
    if (controlPlaneRequests.length) {
      throw new Error(`Member control plane loaded global data: ${controlPlaneRequests.join(', ')}`);
    }
    page.off('request', trackControlPlaneRequest);
    await page.getByRole('button', { name: '工作台' }).click();
    shots.push('/tmp/agentflow-browser-workbench.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    // Build a real Alice←Bob task-comment notification in the workspace Alice
    // created during this browser run (the fixture database has no such workspace yet).
    const inboxFixture = await page.evaluate(async () => {
      const workspacesResponse = await fetch('/api/workspaces');
      const workspacesData = await workspacesResponse.json();
      const workspace = (workspacesData.workspaces || []).find(item => item.name === '浏览器验收工作区');
      if (!workspacesResponse.ok || !workspace) throw new Error('Could not resolve the onboarding workspace for Inbox acceptance');
      const memberResponse = await fetch(`/api/workspaces/${workspace.id}/members`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: 'bob' }),
      });
      const memberData = await memberResponse.json();
      if (memberResponse.status !== 201) throw new Error(`Could not add Bob for Inbox acceptance: ${JSON.stringify(memberData)}`);
      const taskResponse = await fetch('/api/tasks', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: '浏览器归档筛选验收通知', status: 'todo', triage_state: 'triaged',
          priority_level: 'high', assignee_kind: 'member', assignee_id: 'bob' }),
      });
      const taskData = await taskResponse.json();
      if (!taskResponse.ok) throw new Error(`Could not create Inbox acceptance task: ${JSON.stringify(taskData)}`);
      return { workspaceId: workspace.id, memberId: memberData.member.id, taskId: taskData.task.id };
    });
    const playwrightRequest = playwrightModule.request || playwrightModule.default?.request;
    const bobApi = await playwrightRequest.newContext({ baseURL: cfg.backendUrl,
      extraHTTPHeaders: { 'X-Workspace-ID': String(inboxFixture.workspaceId) } });
    try {
      const bobLogin = await bobApi.post('/api/auth/login', {
        data: { user_id: 'bob', password: cfg.password },
      });
      if (!bobLogin.ok()) throw new Error(`Could not authenticate Bob for Inbox acceptance: ${bobLogin.status()}`);
      const comment = await bobApi.post(`/api/tasks/${inboxFixture.taskId}/comment`, {
        data: { body: '浏览器验收：由 Bob 触发 Alice 的归档筛选通知' },
      });
      if (!comment.ok()) throw new Error(`Could not create Inbox acceptance comment: ${comment.status()} ${await comment.text()}`);
    } finally {
      await bobApi.dispose();
    }
    const archivedInboxItem = await page.evaluate(async (taskId) => {
      const response = await fetch('/api/inbox');
      const data = await response.json();
      if (!response.ok) throw new Error(`Could not load Inbox acceptance row: ${JSON.stringify(data)}`);
      const row = [...(data.action_required || []), ...(data.muted || [])]
        .find(item => item.work_item_id === taskId);
      if (!row) throw new Error('Bob comment did not create Alice Inbox row');
      const archived = await fetch(`/api/inbox/${row.id}/archive`, { method: 'POST' });
      if (!archived.ok) throw new Error(`Could not archive Inbox acceptance row: ${archived.status}`);
      return row.id;
    }, inboxFixture.taskId);
    if (!Number.isInteger(archivedInboxItem)) throw new Error('Could not archive the Inbox acceptance row');
    const removedBob = await page.evaluate(async ({ workspaceId, memberId }) => {
      const response = await fetch(`/api/workspaces/${workspaceId}/members/${memberId}`, { method: 'DELETE' });
      return { status: response.status, body: response.status === 204 ? null : await response.text() };
    }, inboxFixture);
    if (removedBob.status !== 204) throw new Error(`Could not restore non-member fixture state: ${removedBob.status} ${removedBob.body || ''}`);

    await page.getByRole('button', { name: '收件箱', exact: true }).click();
    await page.getByRole('heading', { name: /需我处理/ }).waitFor();
    await page.getByRole('button', { name: '已归档' }).click();
    await page.getByRole('heading', { name: /已归档通知/ }).waitFor();
    const archivedReadback = await page.evaluate(async taskId => {
      const response = await fetch('/api/inbox/archived/page?limit=20&offset=0');
      return { status: response.status, body: await response.json(), taskId };
    }, inboxFixture.taskId);
    if (archivedReadback.status !== 200 || !archivedReadback.body.items?.some(
      item => item.work_item_id === inboxFixture.taskId && item.archived)) {
      throw new Error(`Archived task notification missing from readback: ${JSON.stringify(archivedReadback)}`);
    }
    await page.getByText(`任务 #${inboxFixture.taskId}`, { exact: false }).waitFor();
    const statusFacet = page.getByLabel('归档状态 · 待做 · 1');
    await statusFacet.waitFor();
    const statusResponse = page.waitForResponse(response => response.url().includes('/api/inbox/archived/page')
      && response.url().includes('statuses=todo') && response.status() === 200);
    await statusFacet.check();
    await statusResponse;
    const priorityFacet = page.getByLabel('归档优先级 · 高 · 1');
    await priorityFacet.waitFor();
    const priorityResponse = page.waitForResponse(response => response.url().includes('/api/inbox/archived/page')
      && response.url().includes('priorities=high') && response.status() === 200);
    await priorityFacet.check();
    await priorityResponse;
    const actorFacet = page.getByLabel('归档触发者 · 成员 bob · 1');
    await actorFacet.waitFor();
    const actorResponse = page.waitForResponse(response => response.url().includes('/api/inbox/archived/page')
      && response.url().includes('actors=member%3Abob') && response.status() === 200);
    await actorFacet.check();
    await actorResponse;
    const unreadResponse = page.waitForResponse(response => response.url().includes('/api/inbox/archived/page')
      && response.url().includes('unread_only=true') && response.status() === 200);
    await page.getByLabel('仅显示未读归档通知').check();
    await unreadResponse;
    shots.push('/tmp/agentflow-browser-inbox-archived.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '返回收件箱' }).click();
    await page.getByRole('heading', { name: /需我处理/ }).waitFor();
    await page.getByRole('button', { name: '工作台', exact: true }).click();

    // Exercise workspace member lifecycle through the actual switcher dialog.
    // Alice owns the workspace created by onboarding; Bob is an active non-member.
    await page.getByRole('button', { name: '管理工作区成员' }).click();
    const memberDialog = page.getByRole('dialog', { name: '工作区成员' });
    await memberDialog.waitFor();
    await page.getByLabel('选择要添加的用户').selectOption('bob');
    await page.getByRole('button', { name: '添加成员' }).click();
    const bobRole = page.getByLabel('更改 bob 的角色');
    await bobRole.waitFor();
    await bobRole.selectOption('admin');
    await page.waitForFunction(() => document.querySelector('[aria-label="更改 bob 的角色"]')?.value === 'admin');
    await bobRole.selectOption('member');
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', { name: '移除 bob' }).click();
    await bobRole.waitFor({ state: 'detached' });
    await page.getByRole('button', { name: '关闭工作区管理' }).click();

    // Create a workspace link, then exercise anonymous preview → login → join
    // in a fresh browser context so no pre-existing session can mask the flow.
    await page.getByRole('button', { name: '管理工作区成员' }).click();
    await page.getByRole('dialog', { name: '工作区成员' }).waitFor();
    await page.getByRole('button', { name: '创建链接' }).click();
    const shareLinkInput = page.getByRole('textbox', { name: '工作区分享链接' });
    await shareLinkInput.waitFor({ timeout: 15000 });
    const shareUrl = await shareLinkInput.inputValue();
    if (!shareUrl.includes('/join?code=')) throw new Error(`Unexpected share URL: ${shareUrl}`);
    shots.push('/tmp/agentflow-browser-workspace-share-link.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '关闭工作区管理' }).click();

    const guest = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    guest.on('pageerror', e => errors.push(`guest: ${e.message}`));
    guest.on('console', message => {
      if (message.type() === 'error' && !/server responded with a status of 401 \(Unauthorized\)/.test(message.text())) {
        errors.push(`guest: ${message.text()} [page=${guest.url()} source=${JSON.stringify(message.location())}]`);
      }
    });
    await guest.goto(shareUrl, { waitUntil: 'domcontentloaded' });
    await guest.getByRole('heading', { name: '加入浏览器验收工作区' }).waitFor({ timeout: 15000 });
    await guest.getByRole('button', { name: '登录后加入' }).click();
    await guest.getByRole('heading', { name: 'AgentFlow' }).waitFor({ timeout: 15000 });
    await guest.getByRole('button', { name: /admin.*admin/ }).click();
    await guest.getByPlaceholder('密码').fill(cfg.password);
    await guest.getByRole('button', { name: '登录' }).click();
    await guest.getByRole('heading', { name: '加入浏览器验收工作区' }).waitFor({ timeout: 20000 });
    await guest.getByRole('button', { name: '加入工作区' }).click();
    await guest.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 20000 });
    const joinedWorkspaceList = await guest.evaluate(async () => {
      const response = await fetch('/api/workspaces');
      return response.ok ? response.json() : null;
    });
    if (!joinedWorkspaceList?.workspaces?.some(w => w.name === '浏览器验收工作区')) {
      throw new Error(`Joined workspace did not appear after login redirect: ${JSON.stringify(joinedWorkspaceList)}`);
    }
    shots.push('/tmp/agentflow-browser-workspace-share-joined.png');
    await guest.screenshot({ path: shots.at(-1), fullPage: false });
    await guest.close();

    await page.getByRole('button', { name: '运行时', exact: true }).click();
    await page.getByRole('heading', { name: '运行时', exact: true }).waitFor();
    if (!(await page.title()).includes('AgentFlow')) throw new Error(`Unexpected page title: ${await page.title()}`);
    await page.getByLabel('本机执行器凭据').waitFor();
    await page.getByLabel('执行器名称').fill('浏览器验收执行器');
    await page.getByRole('button', { name: '注册本机执行器' }).click();
    const firstCredential = page.locator('code').filter({ hasText: 'AF_EXECUTOR_TOKEN' });
    await firstCredential.waitFor({ timeout: 15000 });
    const firstCommand = await firstCredential.innerText();
    if (!firstCommand.includes('AF_EXECUTOR_ID') || !firstCommand.includes('AF_EXECUTOR_TOKEN')) {
      throw new Error('Executor registration did not reveal a complete one-time startup command');
    }
    const runtimeReadiness = await page.evaluate(async () => {
      const response = await fetch('/api/runtimes', { cache: 'no-store' });
      const data = await response.json();
      return { status: response.status, runtimes: data.runtimes || [] };
    });
    if (runtimeReadiness.status !== 200) {
      throw new Error(`Runtime registry readback failed: ${JSON.stringify(runtimeReadiness)}`);
    }
    const expectedReadiness = runtimeReadiness.runtimes.some(runtime => runtime.task_execution_ready)
      ? '远程任务执行已就绪' : '远程任务执行尚未就绪';
    if (!(await page.getByText(expectedReadiness).isVisible())) {
      throw new Error(`Executor readiness UI disagrees with registry: expected ${expectedReadiness}, registry=${JSON.stringify(runtimeReadiness.runtimes)}`);
    }
    shots.push('/tmp/agentflow-browser-runtime-executor.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '轮换凭据' }).click();
    await page.waitForFunction((before) => {
      const node = [...document.querySelectorAll('code')].find((code) => code.textContent.includes('AF_EXECUTOR_TOKEN'));
      return node && node.textContent !== before;
    }, firstCommand);
    await page.getByRole('button', { name: '撤销' }).click();
    await page.getByText('执行器凭据已撤销').waitFor();
    await page.getByText('已撤销', { exact: true }).waitFor();

    await page.getByRole('button', { name: '团队', exact: true }).click();
    await page.getByRole('heading', { name: '团队空间' }).waitFor();
    await page.getByRole('button', { name: '新建团队' }).click();
    await page.getByLabel('团队 slug').fill('browser-team');
    await page.getByLabel('团队名称').fill('浏览器验收团队');
    await page.getByLabel('团队描述').fill('实际 UI 验收的临时团队');
    await page.getByRole('button', { name: '创建团队' }).click();
    const teamCard = page.getByRole('button', { name: '打开团队 浏览器验收团队' });
    await teamCard.waitFor({ timeout: 15000 });
    await teamCard.click();
    await page.getByLabel('团队详情', { exact: true }).waitFor();
    await page.getByText('浏览器验收团队', { exact: true }).waitFor();
    await page.getByRole('button', { name: '任务执行' }).click();
    await page.getByLabel('团队职责与协作规约').fill('浏览器端更新的团队规约');
    await page.getByRole('button', { name: '保存执行配置' }).click();
    await page.getByRole('button', { name: '成员与 Agent' }).click();
    await page.getByRole('heading', { name: 'Agent 成员' }).waitFor();
    shots.push('/tmp/agentflow-browser-team.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    await page.locator('.app-nav-link[aria-label="项目"]').click();
    await page.getByRole('button', { name: '创建项目', exact: true }).click();
    const projectDialog = page.getByRole('dialog', { name: '创建项目' });
    await projectDialog.getByLabel('项目名称').fill('浏览器验收项目');
    await projectDialog.getByLabel('项目目标').fill('验证项目内创建和查看任务');
    await projectDialog.getByLabel('创建时关联代码资源').selectOption('github_repo');
    await projectDialog.getByLabel('创建项目仓库 URL').fill('https://github.com/example/browser-acceptance.git');
    const projectCreateResponse = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/projects' && response.request().method() === 'POST');
    await projectDialog.getByRole('button', { name: '创建项目', exact: true }).click();
    const projectCreated = await projectCreateResponse;
    if (!projectCreated.ok()) {
      throw new Error(`Project creation returned HTTP ${projectCreated.status()}: ${await projectCreated.text()}; dialog=${await projectDialog.innerText()}`);
    }
    const projectLink = page.getByRole('button', { name: '浏览器验收项目', exact: true });
    await projectLink.waitFor({ timeout: 15000 }).catch(async error => {
      const projects = await page.evaluate(async () => {
        const response = await fetch('/api/projects');
        return { status: response.status, body: await response.json() };
      });
      throw new Error(`Created project did not appear in list: ${error.message}; response=${await projectCreated.text()}; projects=${JSON.stringify(projects)}; screen=${(await page.locator('main.app-workspace').innerText()).slice(-1200)}`);
    });
    await page.evaluate(async () => {
      for (let index = 0; index < 21; index += 1) {
        const response = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: `browsersearchtest 项目 ${String(index).padStart(2, '0')}` }) });
        if (!response.ok) throw new Error(`Project search seed ${index} failed: ${await response.text()}`);
      }
    });
    const projectSearch = page.getByRole('textbox', { name: '搜索项目' });
    await projectSearch.fill('browsersearchtest');
    const projectSearchFirstPage = page.waitForResponse(response => response.url().includes('/api/projects/search?')
      && response.url().includes('offset=0') && response.status() === 200);
    await page.getByRole('button', { name: 'browsersearchtest 项目 20', exact: true }).waitFor({ timeout: 15000 });
    await projectSearchFirstPage;
    if (await page.locator('.project-resource-row').count() !== 20) {
      throw new Error('Project server search did not render exactly 20 results on the first page');
    }
    shots.push('/tmp/agentflow-browser-project-search-page-1.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    if (await page.getByRole('button', { name: 'browsersearchtest 项目 00', exact: true }).count()) {
      throw new Error('Project search lookahead row leaked into the first page');
    }
    const projectSearchSecondPage = page.waitForResponse(response => response.url().includes('/api/projects/search?')
      && response.url().includes('offset=20') && response.status() === 200);
    await page.getByRole('button', { name: '下一页', exact: true }).click();
    await page.getByRole('button', { name: 'browsersearchtest 项目 00', exact: true }).waitFor({ timeout: 15000 });
    await projectSearchSecondPage;
    if (await page.locator('.project-resource-row').count() !== 1) {
      throw new Error('Project server search second page should contain the remaining single result');
    }
    shots.push('/tmp/agentflow-browser-project-search-page-2.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await projectSearch.fill('');
    await projectSearch.fill('项目内创建和查看任务');
    const projectGoalSearchResponse = page.waitForResponse(response => response.url().includes('/api/projects/search?')
      && response.status() === 200);
    const projectGoalRow = page.locator('.project-resource-row').filter({ hasText: '浏览器验收项目' });
    await projectGoalRow.getByText('命中目标', { exact: true }).waitFor({ timeout: 15000 });
    await projectGoalSearchResponse;
    const projectGoalText = await projectGoalRow.innerText();
    if (!projectGoalText.includes('项目内创建和查看任务')) {
      throw new Error(`Project goal search omitted its matching snippet: ${projectGoalText}`);
    }
    shots.push('/tmp/agentflow-browser-project-goal-search.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await projectSearch.fill('');
    // Switch inside the project GET cache window and verify list, search and
    // detail remain scoped to the selected workspace after the app reloads.
    const workspaceIsolation = await page.evaluate(async () => {
      const current = await fetch('/api/projects').then(response => response.json());
      const project = (current.projects || []).find(row => row.name === '浏览器验收项目');
      if (!project) throw new Error('Workspace isolation seed Project is missing');
      const originalWorkspaceId = Number(document.querySelector('#workspace-switcher')?.value);
      const created = await fetch('/api/workspaces', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: '浏览器验收隔离工作区' }) });
      const body = await created.json();
      if (created.status !== 201 || !body.workspace?.id) {
        throw new Error(`Could not create workspace isolation fixture: ${JSON.stringify(body)}`);
      }
      return { projectId: project.id, originalWorkspaceId, workspaceId: body.workspace.id };
    });
    // The workspace picker is initialized at app mount; refresh its member
    // options after creating the second workspace through the API.
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
    const workspaceSwitcher = page.locator('#workspace-switcher');
    const switchToIsolatedWorkspace = page.waitForNavigation({ waitUntil: 'domcontentloaded' });
    await workspaceSwitcher.selectOption(String(workspaceIsolation.workspaceId));
    await switchToIsolatedWorkspace;
    await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
    const isolatedProjectReads = await page.evaluate(async (projectId) => {
      const listResponse = await fetch('/api/projects');
      const list = await listResponse.json();
      const searchResponse = await fetch(`/api/projects/search?q=${encodeURIComponent('浏览器验收项目')}`);
      const search = await searchResponse.json();
      return { listStatus: listResponse.status, listIds: (list.projects || []).map(row => row.id),
        searchStatus: searchResponse.status, searchIds: (search.projects || []).map(row => row.id) };
    }, workspaceIsolation.projectId);
    const browserCookies = await page.context().cookies(base);
    const projectDetailResponse = await fetch(`${cfg.backendUrl}/api/projects/${workspaceIsolation.projectId}`, {
      headers: { Cookie: browserCookies.map(cookie => `${cookie.name}=${cookie.value}`).join('; '),
        'X-Workspace-ID': String(workspaceIsolation.workspaceId) },
    });
    isolatedProjectReads.detailStatus = projectDetailResponse.status;
    if (isolatedProjectReads.listStatus !== 200 || isolatedProjectReads.searchStatus !== 200
        || isolatedProjectReads.detailStatus !== 404
        || isolatedProjectReads.listIds.includes(workspaceIsolation.projectId)
        || isolatedProjectReads.searchIds.includes(workspaceIsolation.projectId)) {
      throw new Error(`Project data crossed workspace switch: ${JSON.stringify(isolatedProjectReads)}`);
    }
    const switchBackToProjectWorkspace = page.waitForNavigation({ waitUntil: 'domcontentloaded' });
    await page.locator('#workspace-switcher').selectOption(String(workspaceIsolation.originalWorkspaceId));
    await switchBackToProjectWorkspace;
    await page.getByRole('heading', { name: '工作台' }).last().waitFor({ timeout: 15000 });
    if (Number(await page.locator('#workspace-switcher').inputValue()) !== workspaceIsolation.originalWorkspaceId) {
      throw new Error('Workspace switcher did not return to the original project workspace');
    }
    const restoredProjectList = await page.evaluate(async () => fetch('/api/projects').then(response => response.json()));
    if (!(restoredProjectList.projects || []).some(row => row.id === workspaceIsolation.projectId)) {
      throw new Error('Switching back did not reload the original workspace project list');
    }
    await page.locator('.app-nav-link[aria-label="项目"]').click();
    await page.getByRole('textbox', { name: '搜索项目' }).fill('浏览器验收项目');
    await projectLink.waitFor({ timeout: 15000 });
    await projectLink.click();
    await page.getByRole('heading', { name: '浏览器验收项目' }).waitFor();
    await page.getByRole('tab', { name: '代码资源' }).click();
    await page.getByRole('link', { name: 'https://github.com/example/browser-acceptance.git' }).waitFor();
    await page.getByRole('tab', { name: '概览' }).click();
    console.log('PROJECT_DETAIL_INITIAL', JSON.stringify(await page.locator('body').innerText()));
    await page.waitForTimeout(1200);
    console.log('PROJECT_DETAIL_SETTLED', JSON.stringify(await page.locator('body').innerText()));
    await page.getByRole('tab', { name: '记忆空间' }).click();
    await page.getByRole('region', { name: '挂载知识资料' }).waitFor();
    await page.getByLabel('选择要挂载的知识资料').selectOption(String(cfg.knowledgeSourceId));
    await page.getByRole('button', { name: '挂载知识资料' }).click();
    await page.getByText('实时引用 · 公开').waitFor({ timeout: 10000 });
    const mountedKnowledgeText = await page.locator('[aria-label="挂载知识资料"]').innerText();
    if (!mountedKnowledgeText.includes('浏览器验收公开手册')
      || mountedKnowledgeText.includes('must-never-appear')
      || mountedKnowledgeText.includes('/private/browser-acceptance/manual.md')) {
      throw new Error(`Knowledge mount UI did not show safe live-reference metadata: ${mountedKnowledgeText}`);
    }
    await page.getByRole('button', { name: '卸载 浏览器验收公开手册' }).click();
    await page.getByText('尚未挂载资料。挂载只引用已索引内容，不共享连接凭据；来源撤回公开后会立即停止读取。').waitFor();
    await page.locator('#project-tab-tasks').evaluate((element) => element.click());
    await page.getByRole('heading', { name: '项目任务' }).waitFor();
    await page.getByRole('button', { name: '新建任务' }).click();
    await page.getByLabel('任务标题').fill('浏览器验收项目任务');
    await page.getByLabel('任务说明').fill('通过项目详情创建的任务');
    await page.getByRole('button', { name: '创建任务', exact: true }).click();
    await page.getByText('浏览器验收项目任务', { exact: true }).waitFor({ timeout: 15000 });
    const projectCommentSearch = await page.evaluate(async () => {
      const response = await fetch(`/api/tasks?q=${encodeURIComponent('浏览器验收项目任务')}&limit=50`);
      const data = await response.json();
      const task = (data.tasks || []).find((row) => row.title === '浏览器验收项目任务');
      if (!response.ok || !task) throw new Error(`Could not resolve the project task for comment search: ${JSON.stringify(data)}`);
      const comment = await fetch(`/api/tasks/${task.id}/comment`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ body: '项目讨论验收：project-comment-only-canary 周三上线' }) });
      if (!comment.ok) throw new Error(`Could not seed project comment search: ${await comment.text()}`);
      return task.id;
    });
    await page.getByLabel('搜索项目任务').fill('project-comment-only-canary');
    const projectCommentResult = page.locator('.project-task-open').filter({ hasText: '浏览器验收项目任务' });
    await projectCommentResult.locator('.project-task-search-match').waitFor({ timeout: 15000 });
    const projectCommentSnippet = await projectCommentResult.locator('.project-task-search-match').innerText();
    if (!projectCommentSnippet.includes('命中讨论') || !projectCommentSnippet.includes('project-comment-only-canary')) {
      throw new Error(`Project task comment search omitted its source/snippet: ${projectCommentSnippet} task=${projectCommentSearch}`);
    }
    await page.getByLabel('搜索项目任务').fill('');
    await page.evaluate(async () => {
      const projectsResponse = await fetch('/api/projects');
      const projectsData = await projectsResponse.json();
      const project = (projectsData.projects || []).find((item) => item.name === '浏览器验收项目');
      if (!project) throw new Error('Could not resolve the temporary project for pagination acceptance');
      for (let index = 1; index <= 11; index += 1) {
        const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: `浏览器分页验收任务 ${index}`, project_id: project.id }) });
        if (!response.ok) throw new Error(`Pagination seed ${index} failed: ${await response.text()}`);
      }
    });
    await page.getByRole('button', { name: '刷新项目任务' }).click();
    await page.getByText('符合条件 12 项').waitFor({ timeout: 15000 });
    await page.getByRole('button', { name: '下一页' }).click();
    await page.getByText('2 / 2', { exact: true }).waitFor();
    await page.getByRole('button', { name: '打开任务 浏览器验收项目任务' }).waitFor();
    shots.push('/tmp/agentflow-browser-project-tasks.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    shots.push('/tmp/agentflow-browser-project-tasks-page-2.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.locator('.project-task-open').filter({ hasText: '浏览器验收项目任务' }).click();
    await page.getByRole('heading', { name: '浏览器验收项目任务' }).waitFor();
    await page.getByRole('button', { name: '执行日志' }).waitFor();
    await page.getByText('暂无执行日志。任务被派发后会在这里留下运行记录。').waitFor();
    await page.locator('.task-properties-list > div').filter({ hasText: '状态' })
      .locator('button.task-property-value').click();
    await page.getByLabel('更新状态').waitFor();
    const statusOptionCount = await page.getByLabel('更新状态').locator('option').count();
    if (statusOptionCount !== 7) throw new Error(`Task detail status options: expected 7, got ${statusOptionCount}`);
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: '添加子任务' }).click();
    await page.getByLabel('子任务标题').fill('浏览器验收子任务');
    await page.getByRole('button', { name: '创建子任务', exact: true }).click();
    const childRow = page.locator('.task-child-row').filter({ hasText: '浏览器验收子任务' });
    await childRow.waitFor({ timeout: 15000 });
    let taskId = null;
    const childDetailLoaded = page.waitForResponse(async (response) => {
      const pathname = new URL(response.url()).pathname;
      if (response.request().method() !== 'GET' || !/^\/api\/tasks\/\d+$/.test(pathname)) return false;
      const body = await response.json().catch(() => null);
      if (body?.task?.title !== '浏览器验收子任务') return false;
      taskId = Number(body.task.id);
      return true;
    });
    await childRow.locator('.task-child-open').click();
    await page.getByRole('heading', { name: '浏览器验收子任务' }).waitFor();
    await childDetailLoaded;
    if (!Number.isInteger(taskId)) throw new Error('Could not resolve the child task internal id from its API response');
    await page.getByRole('button', { name: '浏览器验收项目', exact: true }).waitFor();
    await page.locator('.task-parent-link').filter({ hasText: '浏览器验收项目任务' }).waitFor();
    await page.getByRole('button', { name: /执行日志/ }).waitFor();

    // Issue-level task reactions are distinct from comment reactions.
    const taskReactionGroup = page.getByLabel('任务回应');
    await taskReactionGroup.locator('summary[aria-label="添加任务回应"]').click();
    const addTaskReaction = page.waitForResponse((response) => response.request().method() === 'POST'
      && new URL(response.url()).pathname === `/api/tasks/${taskId}/reactions`);
    await taskReactionGroup.getByRole('button', { name: '添加任务回应 🚀' }).click();
    const addedTaskReaction = await addTaskReaction;
    if (addedTaskReaction.status() !== 201) {
      throw new Error(`Task-level reaction add returned ${addedTaskReaction.status()}: ${await addedTaskReaction.text()}`);
    }
    await taskReactionGroup.getByRole('button', { name: '🚀 1' }).waitFor({ timeout: 10000 });
    const removeTaskReaction = page.waitForResponse((response) => response.request().method() === 'DELETE'
      && new URL(response.url()).pathname === `/api/tasks/${taskId}/reactions`);
    await taskReactionGroup.getByRole('button', { name: '🚀 1' }).click();
    const removedTaskReaction = await removeTaskReaction;
    if (removedTaskReaction.status() !== 200) {
      throw new Error(`Task-level reaction remove returned ${removedTaskReaction.status()}: ${await removedTaskReaction.text()}`);
    }
    await taskReactionGroup.getByRole('button', { name: '🚀 1' }).waitFor({ state: 'detached', timeout: 10000 });

    // Simulate a competing writer after this detail view captured its revision.
    // The route commits that writer's update, then returns a stale-revision 409
    // for the edit made in this browser, matching the real race deterministically.
    const taskPath = `/api/tasks/${taskId}`;
    let competingWriteApplied = false;
    expectedRevisionConflictPaths.add(taskPath);
    await page.route(`**${taskPath}`, async (route) => {
      const request = route.request();
      if (request.method() !== 'PUT' || competingWriteApplied) return route.continue();
      competingWriteApplied = true;
      const staleWrite = JSON.parse(request.postData() || '{}');
      const winner = await route.fetch({ postData: JSON.stringify({
        title: '浏览器验收并发获胜版本', description: '', expected_revision: staleWrite.expected_revision,
      }) });
      if (!winner.ok()) throw new Error(`Competing revision writer failed: ${winner.status()} ${await winner.text()}`);
      expectedRevisionConflictConsoleCount += 1;
      await route.fulfill({ status: 409, contentType: 'application/json',
        body: JSON.stringify({ detail: '任务已被其他操作更新，请刷新后重试' }) });
    });
    await page.getByRole('button', { name: '编辑任务' }).click();
    await page.getByLabel('任务标题').fill('浏览器验收旧版本编辑');
    await page.getByRole('button', { name: '保存任务' }).click();
    await page.getByRole('alert').filter({ hasText: '已加载最新内容' }).waitFor({ timeout: 10000 });
    await page.getByRole('heading', { name: '浏览器验收并发获胜版本' }).waitFor();
    await page.getByRole('button', { name: '重新加载任务' }).click();
    await page.getByRole('heading', { name: '浏览器验收并发获胜版本' }).waitFor();
    await page.unroute(`**${taskPath}`);
    if (!competingWriteApplied) throw new Error('Stale revision route did not exercise a competing writer');
    shots.push('/tmp/agentflow-browser-task-revision-conflict.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    await page.getByRole('button', { name: '插入 @所有人' }).click();
    await page.getByText('@所有人已阻止隐式续跑，不会自动唤醒 Agent。').waitFor({ timeout: 10000 });
    if (await page.getByLabel('追加评论').inputValue() !== '[@所有人](mention://all/all) ') {
      throw new Error('Comment composer did not insert the Mutica-compatible @all marker');
    }
    await page.getByRole('button', { name: '发表评论' }).click();
    const activityTimeline = page.getByRole('region', { name: '活动时间线' });
    await activityTimeline.locator('.task-timeline-item.is-comment')
      .filter({ hasText: '@所有人' }).waitFor({ timeout: 10000 });
    if (!(await activityTimeline.locator('.task-timeline-item.is-comment').filter({ hasText: 'alice' }).count())) {
      throw new Error('Task activity timeline did not attribute the comment to its author');
    }
    const commentCard = page.locator('.task-comment-card').filter({ hasText: '@所有人' }).last();
    await commentCard.locator('summary[aria-label="添加评论回应"]').click();
    const addReaction = page.waitForResponse((response) => response.request().method() === 'POST'
      && /\/api\/tasks\/\d+\/comments\/\d+\/reactions$/.test(new URL(response.url()).pathname));
    await commentCard.getByRole('button', { name: '添加回应 👍' }).click();
    const addedReaction = await addReaction;
    if (addedReaction.status() !== 201) {
      throw new Error(`Task comment reaction add returned ${addedReaction.status()}: ${await addedReaction.text()}`);
    }
    await commentCard.getByRole('button', { name: '👍 1' }).waitFor({ timeout: 10000 });
    const removeReaction = page.waitForResponse((response) => response.request().method() === 'DELETE'
      && /\/api\/tasks\/\d+\/comments\/\d+\/reactions$/.test(new URL(response.url()).pathname));
    await commentCard.getByRole('button', { name: '👍 1' }).click();
    const removedReaction = await removeReaction;
    if (removedReaction.status() !== 200) {
      throw new Error(`Task comment reaction remove returned ${removedReaction.status()}: ${await removedReaction.text()}`);
    }
    await commentCard.getByRole('button', { name: '👍 1' }).waitFor({ state: 'detached', timeout: 10000 });
    shots.push('/tmp/agentflow-browser-task-activity-timeline.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '编辑评论' }).click();
    await page.getByLabel('编辑评论内容').fill('浏览器验收编辑后的评论');
    await page.getByRole('button', { name: '保存评论' }).click();
    const editedComment = page.locator('.task-comment-card').filter({ hasText: '浏览器验收编辑后的评论' });
    await editedComment.waitFor({ state: 'visible', timeout: 10000 });
    if ((await editedComment.innerText()).includes('浏览器验收原始评论')) {
      throw new Error(`Comment edit left stale body in the task card: ${await editedComment.innerText()}`);
    }
    shots.push('/tmp/agentflow-browser-task-comment-edit.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    page.once('dialog', (dialog) => dialog.accept());
    await page.getByRole('button', { name: '删除评论' }).click();
    await page.getByRole('region', { name: '活动时间线' })
      .getByText('评论已删除', { exact: true }).waitFor({ timeout: 10000 });
    shots.push('/tmp/agentflow-browser-task-detail.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    await page.getByRole('button', { name: '删除任务' }).click();
    const deleteDialog = page.getByRole('dialog', { name: '永久删除任务' });
    await deleteDialog.getByText('未完成的运行会请求停止').waitFor();
    const deleteResponse = page.waitForResponse((response) =>
      response.request().method() === 'DELETE' && /\/api\/tasks\/\d+$/.test(new URL(response.url()).pathname));
    await deleteDialog.getByRole('button', { name: '确定' }).click();
    const deleted = await deleteResponse;
    if (deleted.status() !== 204) throw new Error(`Task delete returned ${deleted.status()}`);
    await page.getByRole('heading', { name: '浏览器验收项目' }).waitFor({ timeout: 10000 });

    const agent = await page.evaluate(async () => {
      const response = await fetch('/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: '浏览器验收场景Agent', runtime: 'dsh', model_provider: 'cli',
          model_name: 'headless', system_prompt: '场景画布验证 Agent' }) });
      const data = await response.json();
      if (!response.ok) throw new Error(`Agent seed failed ${response.status}: ${JSON.stringify(data)}`);
      return data;
    });
    await page.evaluate(async (agentId) => {
      for (let index = 1; index <= 12; index += 1) {
        const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: `浏览器 Agent 工作验收 ${index}`, assignee_kind: 'agent', assignee_id: String(agentId) }) });
        if (!response.ok) throw new Error(`Agent task seed ${index} failed: ${await response.text()}`);
      }
    }, agent.id);
    await page.getByRole('button', { name: '任务', exact: true }).click();
    await page.getByText('任务看板', { exact: true }).waitFor();
    const swimlaneIds = await page.evaluate(async () => {
      const projectResponse = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: '浏览器验收泳道项目', description: '验证泳道 cell 独立服务端分页' }) });
      const project = await projectResponse.json();
      if (!projectResponse.ok || !project.id) {
        throw new Error(`Could not create the temporary swimlane project: ${JSON.stringify(project)}`);
      }
      for (let index = 1; index <= 15; index += 1) {
        const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: `泳道分页验收任务 ${index}`, project_id: project.id, status: 'todo' }) });
        if (!response.ok) throw new Error(`Swimlane todo seed ${index} failed: ${await response.text()}`);
      }
      for (let index = 1; index <= 2; index += 1) {
        const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: `泳道计数验收进行中 ${index}`, project_id: project.id, status: 'in_progress' }) });
        if (!response.ok) throw new Error(`Swimlane in-progress seed ${index} failed: ${await response.text()}`);
      }
      const secondProjectResponse = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: '浏览器验收泳道项目Z', description: '验证泳道可重排与折叠' }) });
      const secondProject = await secondProjectResponse.json();
      if (!secondProjectResponse.ok || !secondProject.id) {
        throw new Error(`Could not create the second temporary swimlane project: ${JSON.stringify(secondProject)}`);
      }
      const secondTask = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: '泳道排序验收任务', project_id: secondProject.id, status: 'todo' }) });
      if (!secondTask.ok) throw new Error(`Second swimlane task seed failed: ${await secondTask.text()}`);
      const secondTaskData = await secondTask.json();
      const secondTaskId = Number(secondTaskData.task?.id ?? secondTaskData.id);
      if (!Number.isInteger(secondTaskId) || secondTaskId < 1) throw new Error(`Second swimlane task response has no task id: ${JSON.stringify(secondTaskData)}`);
      return { projectId: project.id, secondProjectId: secondProject.id, secondTaskId };
    });
    // Reload after seeding so the task page's project directory includes both new lanes.
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '任务', exact: true }).click();
    await page.getByText('任务看板', { exact: true }).waitFor();
    const commentSearchFixture = await page.evaluate(async () => {
      const response = await fetch(`/api/tasks?q=${encodeURIComponent('浏览器验收项目任务')}&limit=50`);
      const data = await response.json();
      const task = (data.tasks || []).find((row) => row.title === '浏览器验收项目任务');
      if (!response.ok || !task) throw new Error(`Could not resolve task for comment search acceptance: ${JSON.stringify(data)}`);
      const comment = await fetch(`/api/tasks/${task.id}/comment`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ body: '浏览器验收讨论：comment-only-snippet-canary 本周三上线' }) });
      if (!comment.ok) throw new Error(`Could not seed searchable task comment: ${await comment.text()}`);
      return task.id;
    });
    await page.getByRole('button', { name: '列表', exact: true }).click();
    await page.getByLabel('搜索任务').fill('comment-only-snippet-canary');
    await page.getByText('命中讨论', { exact: true }).waitFor({ timeout: 15000 });
    await page.getByText('浏览器验收讨论：comment-only-snippet-canary 本周三上线', { exact: true }).waitFor();
    if (await page.getByRole('button', { name: `查看任务详情：浏览器验收项目任务` }).count() !== 1) {
      throw new Error(`Comment search did not return the expected task ${commentSearchFixture}`);
    }
    shots.push('/tmp/agentflow-browser-task-comment-search.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByLabel('搜索任务').fill('');
    await page.getByRole('button', { name: '看板', exact: true }).click();
    await page.getByRole('button', { name: '泳道', exact: true }).click();
    const swimlaneRequestTrace = [];
    page.on('request', (request) => {
      const url = new URL(request.url());
      if (url.pathname === '/api/tasks' && url.searchParams.has('group_by')) {
        swimlaneRequestTrace.push(`${request.method()} ${url.pathname}?${url.searchParams.toString()}`);
      }
    });
    await page.getByRole('button', { name: '泳道', exact: true }).click();
    await page.getByLabel('泳道分组', { exact: true }).selectOption('project');
    const projectSwimlane = page.getByRole('region', { name: '浏览器验收泳道项目泳道' });
    const todoCell = projectSwimlane.getByRole('region', { name: '待做任务' });
    await todoCell.getByRole('button', { name: '查看任务详情：泳道分页验收任务 15' }).waitFor({ timeout: 15000 });
    const todoCellPage = await page.evaluate(async (projectId) => {
      const params = new URLSearchParams({ group_by: 'project', group_key: String(projectId),
        status: 'todo', limit: '12', offset: '0' });
      const response = await fetch(`/api/tasks?${params}`);
      return { ok: response.ok, ...(await response.json()) };
    }, swimlaneIds.projectId);
    if (!todoCellPage.ok || todoCellPage.total < 15 || todoCellPage.tasks.length !== 12) {
      throw new Error(`Swimlane todo cell did not return its own first page/count: ${JSON.stringify(todoCellPage)}`);
    }
    if (!swimlaneRequestTrace.some((entry) => entry.includes(`group_key=${swimlaneIds.projectId}`) &&
        entry.includes('status=todo') && entry.includes('offset=0'))) {
      throw new Error(`Swimlane UI did not independently request the todo cell: ${JSON.stringify(swimlaneRequestTrace)}`);
    }
    await todoCell.getByRole('button', { name: '下一页 浏览器验收泳道项目 待做' }).click();
    await todoCell.getByRole('button', { name: '查看任务详情：泳道分页验收任务 3' }).waitFor({ timeout: 15000 });
    const todoCellNextPage = await page.evaluate(async (projectId) => {
      const params = new URLSearchParams({ group_by: 'project', group_key: String(projectId),
        status: 'todo', limit: '12', offset: '12' });
      const response = await fetch(`/api/tasks?${params}`);
      return { ok: response.ok, ...(await response.json()) };
    }, swimlaneIds.projectId);
    if (!todoCellNextPage.ok || todoCellNextPage.total !== todoCellPage.total ||
        todoCellNextPage.tasks.length !== todoCellNextPage.total - 12) {
      throw new Error(`Swimlane todo cell did not return its own second page/count: ${JSON.stringify(todoCellNextPage)}`);
    }
    if (!swimlaneRequestTrace.some((entry) => entry.includes(`group_key=${swimlaneIds.projectId}`) &&
        entry.includes('status=todo') && entry.includes('offset=12'))) {
      throw new Error(`Swimlane next-page click did not request only the todo cell page: ${JSON.stringify(swimlaneRequestTrace)}`);
    }
    const firstLane = page.getByRole('region', { name: '浏览器验收泳道项目泳道' });
    const secondLane = page.getByRole('region', { name: '浏览器验收泳道项目Z泳道' });
    const secondLaneHandle = page.getByRole('button', { name: '拖动泳道 浏览器验收泳道项目Z' });
    await secondLaneHandle.dragTo(firstLane, { steps: 8 });
    await page.waitForFunction(() => {
      const titles = Array.from(document.querySelectorAll('.task-swimlane-title strong'), (node) => node.textContent || '');
      return titles.indexOf('浏览器验收泳道项目Z') >= 0 &&
        titles.indexOf('浏览器验收泳道项目Z') < titles.indexOf('浏览器验收泳道项目');
    }, null, { timeout: 5000 });
    const laneOrderAfterDrop = await page.locator('.task-swimlane-title strong').allTextContents();
    if (laneOrderAfterDrop.indexOf('浏览器验收泳道项目Z') < 0 ||
        laneOrderAfterDrop.indexOf('浏览器验收泳道项目Z') > laneOrderAfterDrop.indexOf('浏览器验收泳道项目')) {
      throw new Error(`Swimlane drag did not persist the requested lane order: ${JSON.stringify(laneOrderAfterDrop)}`);
    }
    const collapseButton = secondLane.getByRole('button', { name: '折叠泳道 浏览器验收泳道项目Z' });
    await collapseButton.click();
    if (await secondLane.getByRole('button', { name: '展开泳道 浏览器验收泳道项目Z' }).getAttribute('aria-expanded') !== 'false' ||
        await secondLane.locator('.task-swimlane-scroll').isVisible()) {
      throw new Error('Swimlane collapse did not hide its contents and update the expanded state');
    }
    await page.waitForFunction((projectId) => {
      const value = JSON.parse(localStorage.getItem('agentflow:task-swimlane:v1:alice') || '{}');
      return value.orderByGrouping?.project?.includes(String(projectId)) &&
        value.collapsedByGrouping?.project?.includes(String(projectId));
    }, swimlaneIds.secondProjectId);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '任务', exact: true }).click();
    await page.getByText('任务看板', { exact: true }).waitFor();
    await page.getByRole('button', { name: '泳道', exact: true }).click();
    await page.getByLabel('泳道分组', { exact: true }).selectOption('project');
    await page.waitForFunction(() => {
      const titles = Array.from(document.querySelectorAll('.task-swimlane-title strong'), (node) => node.textContent || '');
      return titles.indexOf('浏览器验收泳道项目Z') >= 0 &&
        titles.indexOf('浏览器验收泳道项目Z') < titles.indexOf('浏览器验收泳道项目');
    });
    const restoredOrder = await page.locator('.task-swimlane-title strong').allTextContents();
    if (restoredOrder.indexOf('浏览器验收泳道项目Z') > restoredOrder.indexOf('浏览器验收泳道项目') ||
        await page.getByRole('region', { name: '浏览器验收泳道项目Z泳道' })
          .getByRole('button', { name: '展开泳道 浏览器验收泳道项目Z' }).getAttribute('aria-expanded') !== 'false') {
      throw new Error(`Swimlane order/collapse preferences did not survive view changes: ${JSON.stringify(restoredOrder)}`);
    }
    shots.push('/tmp/agentflow-browser-task-swimlane-order-collapse.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    shots.push('/tmp/agentflow-browser-task-swimlane-cell-pagination.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '看板', exact: true }).click();
    await page.getByLabel('按列分组', { exact: true }).selectOption('project');
    await page.waitForFunction(() => document.querySelectorAll('.task-board-column').length > 1);
    const sourceProjectLane = page.getByRole('region', { name: '浏览器验收泳道项目Z任务' });
    const targetProjectLane = page.getByRole('region', { name: '浏览器验收泳道项目任务' });
    const sourceProjectCard = sourceProjectLane.getByLabel('任务 泳道排序验收任务');
    const targetProjectCard = targetProjectLane.getByLabel('任务 泳道分页验收任务 15');
    await sourceProjectCard.waitFor();
    await targetProjectCard.waitFor();
    await targetProjectCard.scrollIntoViewIfNeeded();
    await page.waitForFunction(({ sourceTitle }) => {
      const source = document.querySelector(`[aria-label=\"任务 ${sourceTitle}\"]`);
      return source?.getAttribute('draggable') === 'true';
    }, { sourceTitle: '泳道排序验收任务' });
    const sourceBox = await sourceProjectCard.boundingBox();
    const targetBox = await targetProjectCard.boundingBox();
    if (!sourceBox || !targetBox) throw new Error('Project-group drag cards are not visible');
    const targetHit = await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.closest('[aria-label^="任务 "]')?.getAttribute('aria-label'), {
      x: targetBox.x + Math.min(targetBox.width / 2, 100), y: targetBox.y + 16,
    });
    if (targetHit !== '任务 泳道分页验收任务 15') {
      throw new Error(`Project-group drag target is not the hit-tested task card: ${targetHit}`);
    }
    await page.mouse.move(sourceBox.x + sourceBox.width / 2, sourceBox.y + sourceBox.height / 2);
    await page.mouse.down();
    await page.mouse.move(sourceBox.x + sourceBox.width / 2 + 12, sourceBox.y + sourceBox.height / 2 + 8, { steps: 3 });
    await page.mouse.move(targetBox.x + Math.min(targetBox.width / 2, 100), targetBox.y + 16, { steps: 12 });
    await page.mouse.up();
    let projectMoveRequest;
    for (let attempt = 0; attempt < 100 && !projectMoveRequest; attempt += 1) {
      projectMoveRequest = taskMoveRequests.find((request) =>
        request.method() === 'POST' && new URL(request.url()).pathname === `/api/tasks/${swimlaneIds.secondTaskId}/move`);
      if (!projectMoveRequest) await new Promise((resolve) => setTimeout(resolve, 20));
    }
    if (!projectMoveRequest) throw new Error(`Board cross-project move request was not observed: ${JSON.stringify(taskMoveRequests.map((request) => ({ method: request.method(), url: request.url() })))}`);
    if (projectMoveRequest.method() !== 'POST') throw new Error(`Board cross-project move used ${projectMoveRequest.method()} instead of POST`);
    const projectMove = await projectMoveRequest.response();
    if (!projectMove) throw new Error('Board cross-project move request finished without an HTTP response');
    if (!projectMove.ok()) throw new Error(`Board cross-project move failed: ${projectMove.status()} ${await projectMove.text()}`);
    const movedTaskId = Number(new URL(projectMoveRequest.url()).pathname.match(/\/api\/tasks\/(\d+)\/move$/)?.[1]);
    const movedProjectTask = await page.evaluate(async (taskId) => {
      const response = await fetch(`/api/tasks/${taskId}`);
      return { ok: response.ok, ...(await response.json()) };
    }, movedTaskId);
    if (!movedProjectTask.ok || Number(movedProjectTask.task?.project_id) !== Number(swimlaneIds.projectId)) {
      throw new Error(`Board cross-project move was not persisted: ${JSON.stringify(movedProjectTask)}`);
    }
    await page.getByLabel('按列分组', { exact: true }).selectOption('status');
    const filteredRequest = page.waitForResponse((response) =>
      response.request().method() === 'GET' && new URL(response.url()).pathname === '/api/tasks' &&
      new URL(response.url()).searchParams.get('assignee_kind') === 'agent');
    await page.getByRole('button', { name: '负责人含 Agent', exact: true }).click();
    await page.getByText('共 12 条', { exact: true }).waitFor({ timeout: 15000 });
    shots.push('/tmp/agentflow-browser-task-assignee-filter.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    const filteredResponse = await filteredRequest;
    if (!filteredResponse.ok()) throw new Error(`Filtered task list returned ${filteredResponse.status()}`);
    await page.getByRole('button', { name: '列表', exact: true }).click();
    await page.getByRole('button', { name: '负责人含 Agent', exact: true }).click();
    const scheduledTask = await page.evaluate(async () => {
      const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: '浏览器验收已排期任务', start_date: '2026-03-01' }) });
      const data = await response.json();
      if (!response.ok) throw new Error(`Scheduled task seed failed ${response.status}: ${JSON.stringify(data)}`);
      return data.task;
    });
    const scheduledRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return response.request().method() === 'GET' && url.pathname === '/api/tasks'
        && url.searchParams.get('scheduled') === 'true';
    });
    await page.getByLabel('只看已排期').check();
    const scheduledResponse = await scheduledRequest;
    if (!scheduledResponse.ok()) throw new Error(`Scheduled task list returned ${scheduledResponse.status()}`);
    await page.getByText('共 1 条', { exact: true }).waitFor({ timeout: 15000 });
    await page.getByLabel('排序字段').selectOption('start_date');
    const sortedRequest = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return response.request().method() === 'GET' && url.pathname === '/api/tasks'
        && url.searchParams.get('scheduled') === 'true'
        && url.searchParams.get('sort') === 'start_date'
        && url.searchParams.get('direction') === 'asc';
    });
    await page.getByLabel('排序方向').selectOption('asc');
    const sortedResponse = await sortedRequest;
    if (!sortedResponse.ok()) throw new Error(`Start-date sort returned ${sortedResponse.status()}`);
    const scheduledRow = page.locator('.task-result-row').filter({ hasText: '浏览器验收已排期任务' });
    await scheduledRow.getByText('开始 2026-03-01').waitFor();
    shots.push('/tmp/agentflow-browser-task-scheduled-start-date.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByLabel('只看已排期').uncheck();
    await page.getByRole('button', { name: '新建任务' }).click();
    await page.getByLabel('任务标题').fill('浏览器验收五档优先级');
    await page.getByLabel('任务优先级').selectOption('urgent');
    const priorityCreateResponse = page.waitForResponse((response) =>
      response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/tasks');
    await page.getByRole('button', { name: '创建', exact: true }).click();
    const priorityCreate = await priorityCreateResponse;
    const priorityTask = await priorityCreate.json();
    if (!priorityCreate.ok() || priorityTask.task?.priority_level !== 'urgent') {
      throw new Error(`Task create did not persist canonical priority: ${JSON.stringify(priorityTask)}`);
    }
    const tableHierarchy = await page.evaluate(async (tableProjectId) => {
      const createTask = async (payload) => {
        const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload) });
        const data = await response.json();
        if (!response.ok) throw new Error(`Task hierarchy seed failed ${response.status}: ${JSON.stringify(data)}`);
        return data.task;
      };
      const parent = await createTask({ title: '浏览器验收表格父任务' });
      const child = await createTask({ title: '浏览器验收表格子任务', parent_id: parent.id });
      const manualFirst = await createTask({ title: '浏览器验收表格手动排序首项', project_id: tableProjectId, status: 'todo' });
      const manualSecond = await createTask({ title: '浏览器验收表格手动排序次项', project_id: tableProjectId, status: 'todo' });
      return { parent, child, manualFirst, manualSecond };
    }, swimlaneIds.secondProjectId);
    await page.getByRole('button', { name: '列表', exact: true }).click();
    const priorityRow = page.locator('.task-result-row').filter({ hasText: '浏览器验收五档优先级' });
    await priorityRow.getByText('优先级 紧急').waitFor();
    await page.getByRole('button', { name: '新建任务' }).click();
    shots.push('/tmp/agentflow-browser-task-priority-level.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '表格', exact: true }).click();
    const tableSearchResponse = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return response.request().method() === 'GET' && url.pathname === '/api/tasks'
        && url.searchParams.get('q') === '浏览器验收表格父任务';
    });
    await page.getByPlaceholder('搜索标题、描述或负责人').fill('浏览器验收表格父任务');
    if (!(await tableSearchResponse).ok()) throw new Error('Table hierarchy search failed');
    const taskTable = page.getByRole('table', { name: '任务表格' });
    const hierarchyParentRow = taskTable.locator('tbody tr').filter({ hasText: '浏览器验收表格父任务' });
    await hierarchyParentRow.waitFor({ timeout: 15000 });
    if (await taskTable.locator('tbody tr').filter({ hasText: '浏览器验收表格子任务' }).count() !== 0) {
      throw new Error('A child task was visible as a flat row while its parent was collapsed');
    }
    await hierarchyParentRow.getByRole('button', { name: '展开子任务：浏览器验收表格父任务' }).click();
    const hierarchyChildRow = taskTable.locator('tbody tr[data-task-depth="1"]').filter({ hasText: '浏览器验收表格子任务' });
    await hierarchyChildRow.waitFor({ timeout: 15000 });
    const matchingChildRows = taskTable.locator('tbody tr').filter({ hasText: '浏览器验收表格子任务' });
    if (await matchingChildRows.count() !== 1) {
      throw new Error(`Expanded table child was duplicated (${await matchingChildRows.count()} rows)`);
    }
    shots.push('/tmp/agentflow-browser-task-table-hierarchy.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await hierarchyParentRow.getByRole('button', { name: '折叠子任务：浏览器验收表格父任务' }).click();
    await hierarchyChildRow.waitFor({ state: 'detached' });
    await page.getByPlaceholder('搜索标题、描述或负责人').fill('');
    await page.getByLabel('按列表分组').selectOption('project');
    const projectGroup = page.getByRole('region', { name: '浏览器验收项目任务' });
    await projectGroup.getByRole('button', { name: '查看任务详情：浏览器验收项目任务' }).waitFor({ timeout: 15000 });
    await projectGroup.getByRole('button', { name: '折叠分组：浏览器验收项目' }).click();
    await projectGroup.getByRole('button', { name: '展开分组：浏览器验收项目' }).waitFor();
    if (await projectGroup.getByRole('button', { name: '查看任务详情：浏览器验收项目任务' }).count() !== 0) {
      throw new Error('Collapsing a table group did not hide its task rows');
    }
    shots.push('/tmp/agentflow-browser-task-table-group-collapsed.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await projectGroup.getByRole('button', { name: '展开分组：浏览器验收项目' }).click();
    await projectGroup.getByRole('button', { name: '查看任务详情：浏览器验收项目任务' }).waitFor();
    shots.push('/tmp/agentflow-browser-task-table-group-expanded.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByText('表格列', { exact: true }).click();
    await page.getByRole('button', { name: '项目列上移' }).click();
    const projectTable = projectGroup.getByRole('table', { name: '浏览器验收项目任务表格' });
    const tableHeaders = await projectTable.locator('thead th').allTextContents();
    if (tableHeaders.indexOf('项目') !== tableHeaders.indexOf('负责人') - 1) {
      throw new Error(`Table column reordering failed: ${JSON.stringify(tableHeaders)}`);
    }
    await page.getByRole('spinbutton', { name: '项目列宽' }).fill('320');
    const projectHeaderWidth = await projectTable.getByRole('columnheader', { name: '项目' }).evaluate((element) => element.style.width);
    if (projectHeaderWidth !== '320px') throw new Error(`Table column width not applied: ${projectHeaderWidth}`);
    await page.getByLabel('保存视图名称').fill('浏览器验收表格视图');
    const tableViewSavedResponse = page.waitForResponse((response) =>
      response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/tasks/views');
    await page.getByRole('button', { name: '保存当前视图' }).click();
    const tableViewSaved = await tableViewSavedResponse;
    const tableViewData = await tableViewSaved.json();
    const tableColumns = tableViewData.view?.filters?.tableColumns || [];
    const tableColumnWidths = tableViewData.view?.filters?.tableColumnWidths || {};
    if (!tableViewSaved.ok() || tableColumns.indexOf('project') !== tableColumns.indexOf('assignee') - 1 ||
        tableColumnWidths.project !== 320) {
      throw new Error(`Table configuration did not persist: ${JSON.stringify(tableViewData)}`);
    }
    await page.getByRole('button', { name: '编辑状态：浏览器验收五档优先级' }).click();
    const inlineStatusResponse = page.waitForResponse((response) =>
      response.request().method() === 'PUT' && new URL(response.url()).pathname === `/api/tasks/${priorityTask.task.id}`);
    await page.getByRole('combobox', { name: '状态编辑：浏览器验收五档优先级' }).selectOption('in_progress');
    const inlineStatus = await inlineStatusResponse;
    const inlineStatusBody = JSON.parse(inlineStatus.request().postData() || '{}');
    if (!inlineStatus.ok() || inlineStatusBody.status !== 'in_progress' || !Number.isInteger(inlineStatusBody.expected_revision)) {
      throw new Error(`Table inline status edit did not preserve revision: ${JSON.stringify(inlineStatusBody)}`);
    }
    await page.getByLabel('按列表分组').selectOption('project');
    await page.getByLabel('排序字段').selectOption('position');
    const manualOrderProject = page.getByRole('region', { name: '浏览器验收泳道项目Z任务' });
    const manualOrderTable = manualOrderProject.getByRole('table', { name: '浏览器验收泳道项目Z任务表格' });
    const manualFirstRow = manualOrderTable.locator('tbody tr').filter({ hasText: '浏览器验收表格手动排序首项' });
    const manualSecondRow = manualOrderTable.locator('tbody tr').filter({ hasText: '浏览器验收表格手动排序次项' });
    await manualFirstRow.waitFor({ timeout: 15000 });
    await manualSecondRow.waitFor({ timeout: 15000 });
    const manualMoveResponse = page.waitForResponse((response) => response.request().method() === 'POST' &&
      new URL(response.url()).pathname === `/api/tasks/${tableHierarchy.manualFirst.id}/move`);
    await manualFirstRow.dragTo(manualSecondRow);
    const manualMove = await manualMoveResponse;
    if (!manualMove.ok()) throw new Error(`Table manual reorder failed: ${manualMove.status()} ${await manualMove.text()}`);
    const manualOrder = await page.evaluate(async (projectId) => {
      const params = new URLSearchParams({ project_id: String(projectId), status: 'todo', sort: 'position', limit: '100' });
      const response = await fetch(`/api/tasks?${params.toString()}`);
      const data = await response.json();
      return { ok: response.ok, titles: (data.tasks || []).map((task) => task.title) };
    }, swimlaneIds.secondProjectId);
    if (!manualOrder.ok || manualOrder.titles.indexOf('浏览器验收表格手动排序首项') >
        manualOrder.titles.indexOf('浏览器验收表格手动排序次项')) {
      throw new Error(`Table manual reorder did not persist: ${JSON.stringify(manualOrder)}`);
    }
    shots.push('/tmp/agentflow-browser-task-table-manual-sort.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByText('表格列', { exact: true }).click();
    shots.push('/tmp/agentflow-browser-task-table-view.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Agent', exact: true }).click();
    await page.getByRole('button', { name: '浏览器验收场景Agent', exact: true }).click();
    await page.getByRole('button', { name: '能力', exact: true }).click();
    await page.getByRole('button', { name: '技能', exact: true }).click();
    const skillPicker = page.getByLabel('选择要绑定的技能');
    await skillPicker.waitFor({ timeout: 15000 });
    const skillOptions = await skillPicker.locator('option').evaluateAll((options) =>
      options.map((option) => ({ value: option.value, label: option.textContent || '' })));
    if (!skillOptions.some((option) => option.value === String(cfg.publicSkillId)
      && option.label.includes('浏览器验收公开技能'))) {
      throw new Error(`Public skill is missing from the Agent picker: ${JSON.stringify(skillOptions)}`);
    }
    if (skillOptions.some((option) => option.value === String(cfg.disabledSkillId))) {
      throw new Error('Disabled skill appeared in the Agent picker');
    }
    const publicCatalog = await page.evaluate(async () => {
      const response = await fetch('/api/tools/catalog?type=skill');
      return { ok: response.ok, body: await response.text() };
    });
    if (!publicCatalog.ok || publicCatalog.body.includes('catalog-secret')) {
      throw new Error(`Public skill catalog leaked configuration or failed: ${publicCatalog.body}`);
    }
    const catalogRows = JSON.parse(publicCatalog.body).tools;
    const publicRow = catalogRows.find((row) => row.id === Number(cfg.publicSkillId));
    if (!publicRow || Object.keys(publicRow).sort().join(',') !== 'description,id,name,type') {
      throw new Error(`Public skill catalog did not return the safe picker shape: ${JSON.stringify(publicRow)}`);
    }
    await skillPicker.selectOption(String(cfg.publicSkillId));
    await page.getByRole('button', { name: '绑定', exact: true }).click();
    await page.getByRole('button', { name: '解绑 浏览器验收公开技能' }).waitFor({ timeout: 10000 });
    const skillToggle = page.getByRole('checkbox', { name: '启用 浏览器验收公开技能' });
    await skillToggle.waitFor({ timeout: 10000 });
    if (!(await skillToggle.isChecked())) throw new Error('New Agent skill binding was not enabled by default');
    const pauseResponse = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname === `/api/agents/${agent.id}/tools/${cfg.publicSkillId}/enabled`);
    await skillToggle.click();
    const paused = await pauseResponse;
    if (!paused.ok()) throw new Error(`Pausing Agent skill failed: ${paused.status()} ${await paused.text()}`);
    await page.waitForFunction(async ({ agentId, toolId }) => {
      const response = await fetch(`/api/agents/${agentId}/tools`);
      const data = await response.json();
      const binding = (data.tools || []).find((row) => row.id === toolId);
      return Boolean(binding && binding.enabled === false);
    }, { agentId: agent.id, toolId: cfg.publicSkillId });
    if (await skillToggle.isChecked()) throw new Error('Paused Agent skill still appears enabled');
    const resumeResponse = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname === `/api/agents/${agent.id}/tools/${cfg.publicSkillId}/enabled`);
    await skillToggle.click();
    const resumed = await resumeResponse;
    if (!resumed.ok()) throw new Error(`Resuming Agent skill failed: ${resumed.status()} ${await resumed.text()}`);
    await page.waitForFunction(async ({ agentId, toolId }) => {
      const response = await fetch(`/api/agents/${agentId}/tools`);
      const data = await response.json();
      const binding = (data.tools || []).find((row) => row.id === toolId);
      return Boolean(binding && binding.enabled === true);
    }, { agentId: agent.id, toolId: cfg.publicSkillId });
    const skillPaneText = await page.getByRole('region', { name: '能力技能' }).innerText();
    if (skillPaneText.includes('catalog-secret')) throw new Error('Agent skill UI exposed private skill configuration');
    shots.push('/tmp/agentflow-browser-agent-skills.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    const activeMcpWorkspaceId = Number(await page.locator('#workspace-switcher').inputValue());
    const workspaceMcpSeed = await page.evaluate(async (workspaceId) => {
      const response = await fetch(`/api/workspaces/${workspaceId}/mcp-servers`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'browser_workspace_mcp', config: {
          type: 'http', url: 'https://mcp.example.test',
          headers: { Authorization: 'Bearer browser-workspace-secret' },
        } }),
      });
      return { ok: response.ok, status: response.status, body: await response.text() };
    }, activeMcpWorkspaceId);
    if (!workspaceMcpSeed.ok || workspaceMcpSeed.body.includes('browser-workspace-secret')) {
      throw new Error(`Workspace MCP create failed or exposed credentials: ${workspaceMcpSeed.status}`);
    }
    await page.getByRole('button', { name: 'MCP', exact: true }).click();
    const workspaceMcpPicker = page.getByLabel('选择工作区 MCP 服务');
    await workspaceMcpPicker.waitFor({ timeout: 15000 });
    await workspaceMcpPicker.selectOption({ label: 'browser_workspace_mcp · http' });
    await page.getByRole('button', { name: '授权', exact: true }).click();
    const workspaceMcpToggle = page.getByRole('checkbox', { name: '启用工作区 MCP browser_workspace_mcp' });
    await workspaceMcpToggle.waitFor({ timeout: 10000 });
    if (!(await workspaceMcpToggle.isChecked())) throw new Error('Workspace MCP grant was not enabled by default');
    const pauseWorkspaceMcp = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname.endsWith('/mcp-servers/'
        + new URL(response.url()).pathname.split('/mcp-servers/').at(-1)?.split('/')[0] + '/enabled'));
    await workspaceMcpToggle.click();
    const pausedWorkspaceMcp = await pauseWorkspaceMcp;
    if (!pausedWorkspaceMcp.ok()) throw new Error(`Pausing workspace MCP grant failed: ${pausedWorkspaceMcp.status()}`);
    await page.waitForFunction(async ({ agentId, workspaceId }) => {
      const response = await fetch(`/api/agents/${agentId}/mcp-servers`, {
        headers: { 'X-Workspace-ID': String(workspaceId) },
      });
      const rows = await response.json();
      return rows.some(row => row.name === 'browser_workspace_mcp' && row.enabled === false);
    }, { agentId: agent.id, workspaceId: activeMcpWorkspaceId });
    const resumeWorkspaceMcp = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname.endsWith('/enabled'));
    await workspaceMcpToggle.click();
    if (!(await resumeWorkspaceMcp).ok()) throw new Error('Resuming workspace MCP grant failed');
    const workspaceMcpResponse = await page.evaluate(async ({ agentId, workspaceId }) => {
      const response = await fetch(`/api/agents/${agentId}/mcp-servers`, {
        headers: { 'X-Workspace-ID': String(workspaceId) },
      });
      return { ok: response.ok, body: await response.text() };
    }, { agentId: agent.id, workspaceId: activeMcpWorkspaceId });
    if (!workspaceMcpResponse.ok || workspaceMcpResponse.body.includes('browser-workspace-secret')
        || !workspaceMcpResponse.body.includes('browser_workspace_mcp')) {
      throw new Error('Workspace MCP grant failed safe list/readback');
    }
    await page.getByRole('button', { name: '撤销工作区 MCP browser_workspace_mcp' }).click();
    await page.getByText('当前工作区尚未授权 MCP 服务').waitFor({ timeout: 10000 });
    const mcpPicker = page.getByLabel('选择要绑定的 MCP 服务');
    await mcpPicker.waitFor({ timeout: 15000 });
    const mcpOptions = await mcpPicker.locator('option').evaluateAll((options) =>
      options.map((option) => ({ value: option.value, label: option.textContent || '' })));
    if (!mcpOptions.some((option) => option.value === String(cfg.publicMcpId)
      && option.label.includes('浏览器验收公开 MCP'))) {
      throw new Error(`Public MCP is missing from the Agent picker: ${JSON.stringify(mcpOptions)}`);
    }
    const publicMcpCatalog = await page.evaluate(async () => {
      const response = await fetch('/api/tools/catalog?type=mcp');
      return { ok: response.ok, body: await response.text() };
    });
    if (!publicMcpCatalog.ok || publicMcpCatalog.body.includes('mcp-catalog-secret')) {
      throw new Error(`Public MCP catalog leaked configuration or failed: ${publicMcpCatalog.body}`);
    }
    const mcpCatalogRows = JSON.parse(publicMcpCatalog.body).tools;
    const mcpCatalogRow = mcpCatalogRows.find((row) => row.id === Number(cfg.publicMcpId));
    if (!mcpCatalogRow || Object.keys(mcpCatalogRow).sort().join(',') !== 'description,id,name,type') {
      throw new Error(`Public MCP catalog did not return the safe picker shape: ${JSON.stringify(mcpCatalogRow)}`);
    }
    await mcpPicker.selectOption(String(cfg.publicMcpId));
    await page.getByRole('button', { name: '绑定', exact: true }).click();
    await page.getByRole('button', { name: '解绑 MCP 浏览器验收公开 MCP' }).waitFor({ timeout: 10000 });
    const mcpToggle = page.getByRole('checkbox', { name: '启用 MCP 浏览器验收公开 MCP' });
    await mcpToggle.waitFor({ timeout: 10000 });
    if (!(await mcpToggle.isChecked())) throw new Error('New Agent MCP binding was not enabled by default');
    const pauseMcpResponse = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname === `/api/agents/${agent.id}/tools/${cfg.publicMcpId}/enabled`);
    await mcpToggle.click();
    const pausedMcp = await pauseMcpResponse;
    if (!pausedMcp.ok()) throw new Error(`Pausing Agent MCP failed: ${pausedMcp.status()} ${await pausedMcp.text()}`);
    await page.waitForFunction(async ({ agentId, toolId }) => {
      const response = await fetch(`/api/agents/${agentId}/tools`);
      const data = await response.json();
      const binding = (data.tools || []).find((row) => row.id === toolId);
      return Boolean(binding && binding.enabled === false);
    }, { agentId: agent.id, toolId: cfg.publicMcpId });
    if (await mcpToggle.isChecked()) throw new Error('Paused Agent MCP still appears enabled');
    const resumeMcpResponse = page.waitForResponse((response) => response.request().method() === 'PUT'
      && new URL(response.url()).pathname === `/api/agents/${agent.id}/tools/${cfg.publicMcpId}/enabled`);
    await mcpToggle.click();
    const resumedMcp = await resumeMcpResponse;
    if (!resumedMcp.ok()) throw new Error(`Resuming Agent MCP failed: ${resumedMcp.status()} ${await resumedMcp.text()}`);
    await page.waitForFunction(async ({ agentId, toolId }) => {
      const response = await fetch(`/api/agents/${agentId}/tools`);
      const data = await response.json();
      const binding = (data.tools || []).find((row) => row.id === toolId);
      return Boolean(binding && binding.enabled === true);
    }, { agentId: agent.id, toolId: cfg.publicMcpId });
    const mcpPaneText = await page.getByRole('region', { name: 'MCP 工具库绑定' }).innerText();
    if (mcpPaneText.includes('mcp-catalog-secret')) throw new Error('Agent MCP UI exposed private MCP configuration');
    if (!(await page.getByRole('button', { name: '清空 JSON 配置（不解绑工具库）' }).isVisible())) {
      throw new Error('MCP inline JSON clear action does not explain that library mounts remain bound');
    }
    shots.push('/tmp/agentflow-browser-agent-mcp.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('button', { name: '工作', exact: true }).click();
    await page.getByText('12 条', { exact: true }).waitFor({ timeout: 15000 });
    await page.getByRole('button', { name: '下一页' }).click();
    await page.getByText('2 / 2', { exact: true }).waitFor();
    await page.getByText('浏览器 Agent 工作验收 1', { exact: true }).waitFor();
    shots.push('/tmp/agentflow-browser-agent-work-page-2.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    // Decision-model slash commands must complete as platform runs even when
    // the selected CLI Agent has no online runtime, and must not invoke an LLM.
    await page.getByRole('button', { name: '对话中心', exact: true }).click();
    await page.getByRole('button', { name: '新对话' }).first().click();
    await page.getByRole('button', { name: '浏览器验收场景Agent', exact: true }).click();
    const agentGroupLabel = 'Agent 浏览器验收场景Agent';
    const collapseAgentGroup = page.getByRole('button', { name: `折叠 ${agentGroupLabel}`, exact: true });
    await collapseAgentGroup.waitFor({ timeout: 10000 });
    await collapseAgentGroup.click();
    if (await page.getByRole('button', { name: '折叠 Agent 历史样例验收 Agent', exact: true }).count()) {
      throw new Error('Agent conversation group did not collapse');
    }
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '对话中心', exact: true }).click();
    const expandAgentGroup = page.getByRole('button', { name: `展开 ${agentGroupLabel}`, exact: true });
    await expandAgentGroup.waitFor({ timeout: 10000 });
    if (await expandAgentGroup.getAttribute('aria-expanded') !== 'false') {
      throw new Error('Collapsed Agent group preference did not survive reload');
    }
    await expandAgentGroup.click();
    await page.getByRole('button', { name: /打开会话 新对话/ }).waitFor({ timeout: 10000 });
    await page.getByRole('button', { name: '新对话' }).first().click();
    const pinAgentResponse = page.waitForResponse(response =>
      response.request().method() === 'PUT'
      && /\/api\/chat\/pinned-agents\/\d+$/.test(new URL(response.url()).pathname));
    await page.getByRole('button', { name: '固定 Agent 浏览器验收场景Agent' }).click();
    const pinResult = await pinAgentResponse;
    if (pinResult.status() !== 201) {
      throw new Error(`Pinning chat Agent returned ${pinResult.status()}: ${await pinResult.text()}`);
    }
    await page.getByRole('group', { name: '固定 Agent' })
      .getByRole('button', { name: '浏览器验收场景Agent', exact: true }).waitFor();
    await page.getByRole('button', { name: '取消固定 Agent 浏览器验收场景Agent' }).waitFor();
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '对话中心', exact: true }).click();
    await page.getByRole('button', { name: '新对话' }).first().waitFor();
    await page.getByRole('button', { name: '新对话' }).first().click();
    await page.getByRole('group', { name: '固定 Agent' })
      .getByRole('button', { name: '浏览器验收场景Agent', exact: true }).waitFor();
    await page.getByRole('button', { name: '浏览器验收场景Agent', exact: true }).click();
    const chatInput = page.getByRole('textbox', { name: '消息输入' });
    await chatInput.fill('/help');
    await page.getByRole('button', { name: '发送' }).click();
    const chatMessages = page.locator('.chat-messages');
    await chatMessages.getByText('/决策模型 推荐', { exact: false }).waitFor({ timeout: 15000 });
    await page.waitForFunction(() =>
      document.querySelector('.chat-messages')?.innerText.includes('输入 /help 查看本帮助。'),
      { timeout: 15000 });
    await chatMessages.getByText('已完成', { exact: true }).last().waitFor({ timeout: 15000 });
    if (await chatMessages.getByText('运行中', { exact: true }).count()) {
      throw new Error('Platform slash command remained in a running state');
    }
    let suggestionSendPayload = null;
    await page.route('**/api/agents/*/chat', async route => {
      const request = route.request();
      const body = request.postDataJSON();
      if (body?.content !== '请进一步比较这个方案的主要风险。') return route.continue();
      suggestionSendPayload = body;
      const timestamp = new Date().toISOString();
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        ok: true, conversation_id: body.conversation_id,
        user_message: { id: 900001, conversation_id: body.conversation_id, role: 'user',
          content: body.content, status: 'done', created_at: timestamp },
        agent_message: { id: 900002, conversation_id: body.conversation_id, role: 'agent',
          content: '', status: 'pending', created_at: timestamp },
      }) });
    });
    const suggestionRefresh = page.waitForResponse(response =>
      /\/api\/chat\/conversations\/\d+\/suggestions\/regenerate$/.test(new URL(response.url()).pathname));
    await page.getByRole('button', { name: '为最新回复生成后续建议' }).click();
    const suggestionRefreshResponse = await suggestionRefresh;
    if (suggestionRefreshResponse.status() !== 200) {
      throw new Error(`Suggestion refresh returned ${suggestionRefreshResponse.status()}: ${await suggestionRefreshResponse.text()}`);
    }
    const followUpSuggestion = page.getByRole('button', { name: '继续比较风险' });
    await followUpSuggestion.waitFor({ timeout: 10000 });
    await followUpSuggestion.click();
    await page.getByText('请进一步比较这个方案的主要风险。', { exact: true }).waitFor({ timeout: 10000 });
    if (suggestionSendPayload?.content !== '请进一步比较这个方案的主要风险。'
      || !suggestionSendPayload.conversation_id || suggestionSendPayload.async !== true) {
      throw new Error(`Suggestion did not send into the active chat run path: ${JSON.stringify(suggestionSendPayload)}`);
    }
    await page.unroute('**/api/agents/*/chat');
    const generatedChat = page.getByRole('button', { name: '打开会话 /help', exact: true });
    await generatedChat.waitFor({ timeout: 10000 });
    await page.getByRole('button', { name: '重命名会话 /help', exact: true }).click();
    const titleInput = page.getByLabel('会话标题', { exact: true });
    await titleInput.fill('浏览器手动会话标题');
    await titleInput.press('Enter');
    await page.getByRole('button', { name: '打开会话 浏览器手动会话标题', exact: true })
      .waitFor({ timeout: 10000 });
    // Reopen from the server-backed conversation list, then send a later turn.
    await page.getByRole('button', { name: '任务', exact: true }).click();
    await page.getByRole('button', { name: '对话中心', exact: true }).click();
    const renamedChat = page.getByRole('button', {
      name: '打开会话 浏览器手动会话标题', exact: true,
    });
    await renamedChat.waitFor({ timeout: 10000 });
    const helpReplyCount = await page.locator('.chat-messages')
      .getByText('/决策模型 推荐', { exact: false }).count();
    await chatInput.fill('/help');
    await page.getByRole('button', { name: '发送' }).click();
    await page.waitForFunction((previousCount) => {
      const container = document.querySelector('.chat-messages');
      return container && [...container.querySelectorAll('*')]
        .filter((node) => node.children.length === 0 && node.textContent?.includes('/决策模型 推荐')).length > previousCount;
    }, helpReplyCount, { timeout: 15000 });
    await page.getByRole('button', { name: '打开会话 浏览器手动会话标题', exact: true })
      .waitFor({ timeout: 10000 });
    shots.push('/tmp/agentflow-browser-conversation-title.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    shots.push('/tmp/agentflow-browser-decision-chat-command.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    // A3: switch the next turn to another Agent without changing the default,
    // explicitly save that default, then reload and check the persisted trace.
    await page.getByRole('button', { name: '新对话' }).first().click();
    const createdHandoffConversation = page.waitForResponse(response =>
      response.request().method() === 'POST'
      && new URL(response.url()).pathname === '/api/chat/conversations');
    await page.getByRole('button', { name: '历史样例验收 Agent', exact: true }).click();
    const createdHandoffResponse = await createdHandoffConversation;
    if (![200, 201].includes(createdHandoffResponse.status())) {
      throw new Error(`Could not create handoff conversation: ${createdHandoffResponse.status()}`);
    }
    const handoffConversation = await createdHandoffResponse.json();
    const handoffConversationId = handoffConversation.id;
    const firstHandoffAgentId = Number(handoffConversation.agent_id);
    if (!firstHandoffAgentId || firstHandoffAgentId === cfg.handoffAgentId) {
      throw new Error(`Handoff fixture Agents are not distinct: ${JSON.stringify(handoffConversation)}`);
    }
    const firstHandoffAgentName = await page.evaluate(async (id) => {
      const response = await fetch('/api/agents');
      const payload = await response.json();
      return (payload.agents || []).find(agent => agent.id === id)?.name || '';
    }, firstHandoffAgentId);
    const handoffHistory = [];
    await page.route('**/api/agents/*/chat', async route => {
      const body = route.request().postDataJSON() || {};
      const agentId = Number(new URL(route.request().url()).pathname.match(/\/api\/agents\/(\d+)\/chat$/)?.[1]);
      if (body.content === '跨 Agent 专属事实：琥珀海岸，请回复已记录。') {
        handoffHistory.push(
          { id: 910001, conversation_id: handoffConversationId, role: 'user', content: body.content,
            status: 'done', created_at: new Date().toISOString() },
          { id: 910002, conversation_id: handoffConversationId, agent_id: agentId, role: 'agent',
            content: '已记录：琥珀海岸', status: 'done', created_at: new Date().toISOString() },
        );
      } else if (body.content === '继续前轮，请复述那个专属事实。') {
        handoffHistory.push(
          { id: 910003, conversation_id: handoffConversationId, role: 'user', content: body.content,
            status: 'done', created_at: new Date().toISOString() },
          { id: 910004, conversation_id: handoffConversationId, agent_id: agentId, role: 'agent',
            content: '已接续：琥珀海岸', status: 'done', created_at: new Date().toISOString() },
        );
      } else return route.continue();
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        ok: true, conversation_id: handoffConversationId,
        user_message: handoffHistory.at(-2), agent_message: handoffHistory.at(-1),
      }) });
    });
    const handoffInput = page.getByRole('textbox', { name: '消息输入' });
    await handoffInput.fill('跨 Agent 专属事实：琥珀海岸，请回复已记录。');
    const firstHandoffResponse = page.waitForResponse(response =>
      new URL(response.url()).pathname === `/api/agents/${firstHandoffAgentId}/chat`, { timeout: 15000 });
    await page.getByRole('button', { name: '发送' }).click();
    const firstTurnResponse = await firstHandoffResponse;
    if (firstTurnResponse.status() !== 200) {
      throw new Error(`Initial handoff turn returned ${firstTurnResponse.status()}: ${await firstTurnResponse.text()}`);
    }
    const firstTurn = await firstTurnResponse.json();
    if (firstTurn.agent_message?.agent_id !== firstHandoffAgentId) {
      throw new Error(`Initial turn lost its Agent identity: ${JSON.stringify(firstTurn.agent_message)}`);
    }
    const handoffSelector = page.getByRole('combobox', { name: '选择本轮对话 Agent' });
    await handoffSelector.selectOption(String(cfg.handoffAgentId));
    const listBeforeDefault = await page.evaluate(async (conversationId) => {
      const response = await fetch('/api/chat/conversations');
      const conversations = await response.json();
      return conversations.find(item => item.id === conversationId)?.agent_id;
    }, handoffConversationId);
    if (listBeforeDefault !== firstHandoffAgentId) {
      throw new Error(`Temporary Agent selection changed conversation default: ${listBeforeDefault}`);
    }
    const defaultAgentResponse = page.waitForResponse(response =>
      response.request().method() === 'PUT'
      && /\/api\/chat\/conversations\/\d+\/default-agent$/.test(new URL(response.url()).pathname),
    { timeout: 10000 }).then(response => ({ response }));
    await page.getByRole('button', { name: '设为会话默认' }).click();
    const defaultAlert = page.getByRole('alert').first();
    const defaultOutcome = await Promise.race([
      defaultAgentResponse,
      defaultAlert.waitFor({ state: 'visible', timeout: 10000 })
        .then(async () => ({ error: await defaultAlert.innerText() }))
        .catch(() => ({ error: '' })),
    ]);
    if (defaultOutcome.error) throw new Error(`Saving default Agent failed in UI: ${defaultOutcome.error}`);
    const savedDefault = defaultOutcome.response;
    if (savedDefault.status() !== 200 || (await savedDefault.json()).agent_id !== cfg.handoffAgentId) {
      throw new Error(`Saving handoff default failed: ${savedDefault.status()}`);
    }
    await handoffInput.fill('继续前轮，请复述那个专属事实。');
    const secondHandoffResponse = page.waitForResponse(response =>
      new URL(response.url()).pathname === `/api/agents/${cfg.handoffAgentId}/chat`);
    await page.getByRole('button', { name: '发送' }).click();
    const secondTurnResponse = await secondHandoffResponse;
    if (secondTurnResponse.status() !== 200) {
      throw new Error(`Second handoff turn returned ${secondTurnResponse.status()}: ${await secondTurnResponse.text()}`);
    }
    const secondTurn = await secondTurnResponse.json();
    if (secondTurn.agent_message?.agent_id !== cfg.handoffAgentId) {
      throw new Error(`Switched turn lost its Agent identity: ${JSON.stringify(secondTurn.agent_message)}`);
    }
    await page.locator('.chat-messages').getByText('已接续：琥珀海岸', { exact: true }).waitFor({ timeout: 15000 });
    await page.unroute('**/api/agents/*/chat');
    const handoffRename = await page.evaluate(async ({ conversationId, title }) => {
      const response = await fetch(`/api/chat/conversations/${conversationId}/title`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }),
      });
      return { status: response.status, data: await response.json() };
    }, { conversationId: handoffConversationId, title: '浏览器 Agent 接力验收' });
    if (handoffRename.status !== 200) throw new Error(`Could not name handoff session: ${JSON.stringify(handoffRename)}`);
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.route(`**/api/chat/${handoffConversationId}/messages*`, route =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(handoffHistory) }));
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '对话中心', exact: true }).click();
    await page.getByRole('button', { name: '打开会话 浏览器 Agent 接力验收', exact: true }).click();
    await page.getByRole('combobox', { name: '选择本轮对话 Agent' }).waitFor();
    if (await page.getByRole('combobox', { name: '选择本轮对话 Agent' }).inputValue()
        !== String(cfg.handoffAgentId)) {
      throw new Error('Saved conversation default Agent did not survive page reload');
    }
    await page.locator('.chat-messages').getByText(firstHandoffAgentName, { exact: true }).waitFor();
    await page.locator('.chat-messages').getByText('浏览器接力验收 Agent', { exact: true }).waitFor();
    await page.locator('.chat-messages').getByText('已接续：琥珀海岸', { exact: true }).waitFor();
    shots.push('/tmp/agentflow-browser-chat-agent-handoff.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    await page.getByRole('button', { name: '微调工厂', exact: true }).click();
    await page.getByLabel('训练数据域').selectOption(String(cfg.evaluationDomainId));
    await page.getByRole('button', { name: '读取历史运行' }).click();
    const historyCard = page.locator('article').filter({ hasText: '请帮我处理需求' });
    await historyCard.waitFor({ timeout: 15000 });
    const redactedCandidate = await historyCard.innerText();
    if (!redactedCandidate.includes('[EMAIL]') || redactedCandidate.includes('alice@example.com')) {
      throw new Error(`History candidate was not safely redacted: ${redactedCandidate}`);
    }
    if (!redactedCandidate.includes('旧模型提示：工作区操作')) {
      throw new Error(`History candidate omitted the prior prediction hint: ${redactedCandidate}`);
    }
    await historyCard.getByRole('checkbox').check();
    const goldLabel = historyCard.locator('select');
    if (await goldLabel.inputValue()) throw new Error('Prior prediction was incorrectly preselected as gold label');
    await goldLabel.selectOption('direct_answer');
    await page.getByRole('button', { name: '将已标注样例加入 JSON 草稿' }).click();
    await page.getByLabel('评测集名称').fill('浏览器历史回放');
    await page.getByRole('button', { name: '创建并冻结' }).click();
    await page.getByText('浏览器历史回放', { exact: false }).waitFor({ timeout: 15000 });
    shots.push('/tmp/agentflow-browser-finetune-history.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    await page.getByRole('button', { name: '场景', exact: true }).click();
    await page.getByRole('link', { name: /添加场景/ }).click();
    await page.getByText('场景画布', { exact: true }).waitFor();
    await page.getByText('浏览器验收场景Agent', { exact: true }).waitFor({ timeout: 15000 });
    const poolCard = page.locator('[draggable="true"]')
      .filter({ hasText: '浏览器验收场景Agent' }).first();
    const canvas = page.locator('.react-flow').first();
    const poolCardBox = await poolCard.boundingBox();
    const sceneCanvasBox = await canvas.boundingBox();
    if (!poolCardBox || !sceneCanvasBox) throw new Error('Scene palette or canvas is not visible');
    await poolCard.dragTo(canvas, { targetPosition: { x: 300, y: 260 }, force: true });
    const agentNode = page.locator('.react-flow__node-orchestrationNode').filter({ hasText: '浏览器验收场景Agent' }).first();
    try {
      await agentNode.waitFor({ state: 'visible', timeout: 10000 });
    } catch (error) {
      const diagnostics = {
        paletteStillVisible: await page.locator('[draggable="true"]').filter({ hasText: '浏览器验收场景Agent' }).count(),
        canvasNodeCount: await page.locator('.react-flow__node').count(),
        canvasText: await canvas.innerText().catch(() => ''),
      };
      console.error('SCENE_DROP_DEBUG', JSON.stringify(diagnostics));
      await page.screenshot({ path: '/tmp/agentflow-browser-scene-drop-failure.png', fullPage: false });
      throw error;
    }
    // The editor has a debounced YAML→canvas parse on mount. Keep the dropped
    // node under observation past that debounce before trusting the save.
    await page.waitForTimeout(500);
    if (!(await agentNode.count())) {
      throw new Error('Dropped scene Agent node was overwritten after the YAML parse debounce');
    }
    const agentNodeBox = await agentNode.boundingBox();
    if (!sceneCanvasBox || !agentNodeBox || agentNodeBox.x < sceneCanvasBox.x || agentNodeBox.y < sceneCanvasBox.y ||
        agentNodeBox.x + agentNodeBox.width > sceneCanvasBox.x + sceneCanvasBox.width ||
        agentNodeBox.y + agentNodeBox.height > sceneCanvasBox.y + sceneCanvasBox.height) {
      throw new Error(`Scene agent node is outside visible canvas: ${JSON.stringify({ sceneCanvasBox, agentNodeBox })}`);
    }
    await page.getByPlaceholder('场景名称').fill('浏览器验收场景');
    let sceneApplyPayload;
    page.on('request', (request) => {
      if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/orchestration/apply') {
        try { sceneApplyPayload = JSON.parse(request.postData() || '{}'); } catch { /* report missing payload below */ }
      }
    });
    await page.getByRole('button', { name: '保存场景' }).click();
    try {
      await page.getByText(/场景已保存/).waitFor({ timeout: 20000 });
    } catch (error) {
      console.error('SCENE_SAVE_DEBUG', JSON.stringify({ url: await page.url(), body: await page.locator('body').innerText() }));
      await page.screenshot({ path: '/tmp/agentflow-browser-scene-save-failure.png', fullPage: false });
      throw error;
    }
    if (!sceneApplyPayload?.yaml_raw?.includes('浏览器验收场景Agent')) {
      throw new Error(`Scene canvas save omitted its visible Agent node: ${JSON.stringify(sceneApplyPayload)}`);
    }
    shots.push('/tmp/agentflow-browser-scene-canvas.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    await page.getByRole('link', { name: /场景列表/ }).click();
    await page.getByRole('link', { name: '添加场景' }).waitFor();

    // Project → Scene is an explicit, permission-scoped invocation path. The
    // isolated browser stack has no online scene runtime, so this verifies the
    // durable queued result and caller-visible run history.
    await page.getByRole('button', { name: '项目', exact: true }).click();
    await page.getByRole('textbox', { name: '搜索项目' }).fill('浏览器验收项目');
    await projectLink.waitFor({ timeout: 15000 });
    await projectLink.click();
    await page.getByRole('heading', { name: '浏览器验收项目' }).waitFor();
    await page.getByRole('tab', { name: '场景' }).click();
    const projectScenePicker = page.getByLabel('项目关联场景');
    await projectScenePicker.waitFor();
    await projectScenePicker.selectOption({ label: '浏览器验收场景' });
    await page.getByRole('button', { name: '保存场景关联' }).click();
    await page.getByRole('button', { name: '运行场景' }).waitFor();
    await page.getByLabel('场景输入 JSON').fill('{"request":"验证项目场景调用"}');
    const projectSceneRunResponse = page.waitForResponse((response) =>
      response.request().method() === 'POST' && /\/api\/projects\/\d+\/invoke-scene$/.test(new URL(response.url()).pathname));
    await page.getByRole('button', { name: '运行场景' }).click();
    const projectSceneRun = await projectSceneRunResponse;
    const projectSceneRunData = await projectSceneRun.json();
    if (projectSceneRun.status() !== 200 || !projectSceneRunData.run_id) {
      throw new Error(`Project scene call did not persist a queued run: ${JSON.stringify(projectSceneRunData)}`);
    }
    if (cfg.projectSceneOnline) {
      if (projectSceneRunData.status !== 'succeeded'
          || projectSceneRunData.output !== 'PROJECT_SCENE_ONLINE_RESULT') {
        throw new Error(`Online Project scene did not return its CLI output: ${JSON.stringify(projectSceneRunData)}`);
      }
      await page.getByText('PROJECT_SCENE_ONLINE_RESULT', { exact: true }).waitFor({ timeout: 15000 });
      await page.getByText('已完成', { exact: true }).first().waitFor({ timeout: 15000 });

      const projectId = await page.evaluate(async () => {
        const response = await fetch('/api/projects');
        const data = await response.json();
        const project = (data.projects || []).find((item) => item.name === '浏览器验收项目');
        if (!response.ok || !project) throw new Error('Could not resolve Project for live-revocation acceptance');
        return project.id;
      });
      const mountResponse = await page.evaluate(async ({ projectId, sourceId }) => {
        const response = await fetch(`/api/projects/${projectId}/knowledge-source-mounts`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ knowledge_source_id: sourceId }),
        });
        return { status: response.status, body: await response.json() };
      }, { projectId, sourceId: cfg.sharedKnowledgeSourceId });
      if (mountResponse.status !== 201) {
        throw new Error(`Could not mount KnowledgeSource for live-revocation acceptance: ${JSON.stringify(mountResponse)}`);
      }

      for (const flag of [cfg.cliStartedPath, cfg.cliReleasePath, cfg.cliPromptPath]) {
        try { fs.rmSync(flag, { force: true }); } catch { /* paths may not exist yet */ }
      }
      await page.getByLabel('场景输入 JSON').fill('{"request":"浏览器撤权在途检测"}');
      const revokedSceneResponse = page.waitForResponse((response) =>
        response.request().method() === 'POST'
        && /\/api\/projects\/\d+\/invoke-scene$/.test(new URL(response.url()).pathname))
        .then((response) => ({ response }), (error) => ({ error }));
      await page.getByRole('button', { name: '运行场景' }).click();
      const cliStartedDeadline = Date.now() + 15000;
      while (!fs.existsSync(cfg.cliStartedPath) && Date.now() < cliStartedDeadline) {
        await new Promise((resolve) => setTimeout(resolve, 50));
      }
      if (!fs.existsSync(cfg.cliStartedPath)) {
        throw new Error('The isolated CLI did not enter the blocking source-revocation fixture');
      }
      const livePrompt = fs.readFileSync(cfg.cliPromptPath, 'utf8');
      if (!livePrompt.includes('BROWSER_CROSS_OWNER_KNOWLEDGE_CANARY')) {
        throw new Error('The active Project→Scene prompt did not contain the other owner’s public KnowledgeSource excerpt');
      }
      const playwrightRequest = playwrightModule.request || playwrightModule.default?.request;
      if (!playwrightRequest) throw new Error('Playwright API request context is unavailable');
      const restoreKnowledgeOwnerMembership = await page.evaluate(async (workspaceId) => {
        const response = await fetch(`/api/workspaces/${workspaceId}/members`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: 'bob' }),
        });
        return { status: response.status, body: response.status === 201 ? null : await response.text() };
      }, workspaceIsolation.originalWorkspaceId);
      if (restoreKnowledgeOwnerMembership.status !== 201) {
        throw new Error(`Could not restore KnowledgeSource owner workspace access: ${restoreKnowledgeOwnerMembership.status} ${restoreKnowledgeOwnerMembership.body || ''}`);
      }
      const bobApi = await playwrightRequest.newContext({ baseURL: cfg.backendUrl,
        extraHTTPHeaders: { 'X-Workspace-ID': String(workspaceIsolation.originalWorkspaceId) } });
      try {
        const bobLogin = await bobApi.post('/api/auth/login', {
          data: { user_id: 'bob', password: cfg.password },
        });
        if (!bobLogin.ok()) {
          throw new Error(`Could not authenticate the KnowledgeSource owner: ${bobLogin.status()} ${await bobLogin.text()}`);
        }
        const revokeResponse = await bobApi.put(
          `/api/agents/${cfg.sharedSourceAgentId}/knowledge-sources/${cfg.sharedKnowledgeSourceId}`,
          { data: { visibility: 'private' } },
        );
        if (!revokeResponse.ok()) {
          throw new Error(`Could not revoke the live KnowledgeSource: ${revokeResponse.status()} ${await revokeResponse.text()}`);
        }
      } finally {
        await bobApi.dispose();
      }
      fs.writeFileSync(cfg.cliReleasePath, 'release');
      const responseCapture = await revokedSceneResponse;
      if (responseCapture.error) {
        throw new Error(`Project scene request ended before returning after revocation: ${responseCapture.error.message}`);
      }
      const revokedSceneResponseValue = responseCapture.response;
      const revokedSceneData = await revokedSceneResponseValue.json();
      if (revokedSceneResponseValue.status() !== 200
          || revokedSceneData.status !== 'cancelled'
          || String(revokedSceneData.output || '').includes('STALE_KNOWLEDGE_SCENE_OUTPUT')) {
        throw new Error(`Scene published output after KnowledgeSource revocation: ${JSON.stringify(revokedSceneData)}`);
      }
      if ((await page.locator('body').innerText()).includes('STALE_KNOWLEDGE_SCENE_OUTPUT')) {
        throw new Error('The UI displayed output from a scene whose KnowledgeSource access was revoked in flight');
      }
    } else {
      if (projectSceneRunData.status !== 'queued') {
        throw new Error(`Offline Project scene was not queued: ${JSON.stringify(projectSceneRunData)}`);
      }
      await page.getByText(`运行 #${projectSceneRunData.run_id}`, { exact: true }).waitFor({ timeout: 15000 });
      await page.getByText('运行已加入队列，关联的运行时上线后会继续处理。', { exact: true }).waitFor();
    }
    await page.getByText('最近运行记录', { exact: true }).waitFor();
    shots.push(cfg.projectSceneOnline
      ? '/tmp/agentflow-browser-project-scene-online.png'
      : '/tmp/agentflow-browser-project-scene.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });

    if (!agent.id) throw new Error('Agent creation response did not include an id');

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForFunction(() => document.querySelector('.app-sidebar')?.getBoundingClientRect().width <= 64);
    await page.waitForTimeout(250);
    shots.push('/tmp/agentflow-browser-scene-mobile.png');
    await page.screenshot({ path: shots.at(-1), fullPage: false });
    const mobileLayout = await page.evaluate(() => {
      const sidebar = document.querySelector('.app-sidebar');
      const main = document.querySelector('.app-workspace');
      const sceneCard = document.querySelector('[role="link"]');
      const sceneTitle = sceneCard?.querySelector('div[style*="flex: 1"]');
      return {
        viewport: window.innerWidth,
        document: document.documentElement.scrollWidth,
        sidebar: sidebar?.getBoundingClientRect().width,
        main: main?.getBoundingClientRect().width,
        sceneCard: sceneCard?.getBoundingClientRect().width,
        sceneTitle: sceneTitle?.getBoundingClientRect().width,
      };
    });
    if (mobileLayout.document > mobileLayout.viewport || mobileLayout.main < 300 || mobileLayout.sceneTitle < 160) {
      throw new Error(`Mobile layout is clipped or compressed: ${JSON.stringify(mobileLayout)}`);
    }

    // Exercise the owner-only destructive path against the empty workspace
    // created for the isolation check. The original workspace and its project
    // remain as a positive control after the active workspace is removed.
    await page.setViewportSize({ width: 1440, height: 960 });
    await page.waitForTimeout(150);
    const collapsedWorkspaceToggle = page.locator('.app-sidebar button[title*="工作区"]');
    if (!(await page.locator('#workspace-switcher').count())) {
      await collapsedWorkspaceToggle.first().click();
      await page.locator('#workspace-switcher').waitFor({ timeout: 5000 });
    }
    const workspacePicker = page.locator('#workspace-switcher');
    if (Number(await workspacePicker.inputValue()) !== workspaceIsolation.workspaceId) {
      const deleteWorkspaceLoaded = page.waitForResponse(response =>
        response.request().method() === 'GET'
        && new URL(response.url()).pathname === '/api/workspaces'
        && response.status() === 200);
      await workspacePicker.selectOption(String(workspaceIsolation.workspaceId));
      await deleteWorkspaceLoaded;
    }
    await page.waitForFunction(workspaceId =>
      Number(document.querySelector('#workspace-switcher')?.value) === workspaceId,
    workspaceIsolation.workspaceId);
    await page.getByRole('button', { name: '工作区设置' }).click();
    const workspaceSettings = page.getByRole('dialog', { name: '工作区设置' });
    await workspaceSettings.waitFor({ timeout: 10000 });
    page.removeAllListeners('dialog');
    let deleteConfirmationMessage = '';
    page.once('dialog', async dialog => {
      deleteConfirmationMessage = dialog.message();
      await dialog.accept();
    });
    const workspaceListAfterDelete = page.waitForResponse(response =>
      response.request().method() === 'GET'
      && new URL(response.url()).pathname === '/api/workspaces'
      && response.status() === 200, { timeout: 15000 }).catch(() => null);
    const workspaceDeleteResponse = page.waitForResponse(response =>
      response.request().method() === 'DELETE'
      && response.url().endsWith(`/api/workspaces/${workspaceIsolation.workspaceId}`),
    { timeout: 10000 }).catch(() => null);
    const workspaceDeleteRequest = page.waitForRequest(request =>
      request.method() === 'DELETE'
      && new URL(request.url()).pathname === `/api/workspaces/${workspaceIsolation.workspaceId}`,
    { timeout: 10000 }).catch(() => null);
    await workspaceSettings.getByRole('button', { name: '删除工作区' }).click();
    if (!deleteConfirmationMessage.includes('浏览器验收隔离工作区')) {
      throw new Error(`Workspace deletion confirmation names the wrong workspace: ${deleteConfirmationMessage}`);
    }
    if (!(await workspaceDeleteRequest)) {
      throw new Error(`Confirmation accepted but no DELETE request was sent for workspace ${workspaceIsolation.workspaceId}`);
    }
    const deletedWorkspaceResponse = await workspaceDeleteResponse;
    if (!deletedWorkspaceResponse) {
      throw new Error(`DELETE request for workspace ${workspaceIsolation.workspaceId} did not return a response`);
    }
    if (deletedWorkspaceResponse.status() !== 204) {
      const body = await deletedWorkspaceResponse.text().catch(() => '');
      throw new Error(`Workspace delete returned HTTP ${deletedWorkspaceResponse.status()}: ${body}`);
    }
    if (!(await workspaceListAfterDelete)) {
      throw new Error('Workspace DELETE returned 204 but the app did not reload its workspace list');
    }
    await page.waitForFunction(({ workspaceId, originalWorkspaceId }) => {
      const selector = document.querySelector('#workspace-switcher');
      return selector instanceof HTMLSelectElement
        && !Array.from(selector.options).some(option => Number(option.value) === workspaceId)
        && Number(selector.value) === originalWorkspaceId;
    }, { workspaceId: workspaceIsolation.workspaceId,
      originalWorkspaceId: workspaceIsolation.originalWorkspaceId });
    const remainingWorkspaces = await page.evaluate(async () => {
      const response = await fetch('/api/workspaces');
      return { status: response.status, ...(await response.json()) };
    });
    if (remainingWorkspaces.status !== 200
        || remainingWorkspaces.workspaces.some(row => row.id === workspaceIsolation.workspaceId)
        || !remainingWorkspaces.workspaces.some(row => row.id === workspaceIsolation.originalWorkspaceId)
        || Number(await page.locator('#workspace-switcher').inputValue()) !== workspaceIsolation.originalWorkspaceId) {
      throw new Error(`Workspace deletion did not preserve/switch to the original workspace: ${JSON.stringify(remainingWorkspaces)}`);
    }

    if (errors.length) throw new Error(`Browser console errors: ${JSON.stringify(errors)}`);
    console.log(JSON.stringify({ passed: true, url: await page.url(), shots, errors,
      checks: ['login', 'member-agent-control-plane-scope', 'team-create', 'team-detail-navigation', 'team-execution-save',
        'inbox-archive-view-status-actor-unread-facets-and-return',
        'executor-create-copy-once-rotate-revoke',
        'workspace-member-add-role-change-and-remove',
        'workspace-share-link-create-anonymous-preview-login-return-and-join',
        'workspace-switch-project-list-search-detail-isolation',
        'workspace-delete-owner-confirmation-and-post-delete-switch',
        'team-members-section', 'project-search-server-pagination', 'project-goal-search-source-and-snippet',
        'project-create-and-project-task', 'task-level-reaction-add-remove',
        'project-task-comment-search-hit-source-snippet', 'project-knowledge-source-live-mount-and-unmount', 'task-detail-parent-project-status-log',
        'task-activity-timeline-comment-author-and-reaction-add-remove', 'server-filtered-task-list-board-and-pagination',
        'task-comment-search-hit-source-and-snippet',
        'task-swimlane-status-cell-server-count-and-independent-pagination',
        'task-swimlane-per-user-order-and-collapse-persistence',
        'chat-session-queue-snapshot-and-redacted-pending-pagination',
        'task-board-project-group-cross-move',
        'task-scheduled-filter-and-start-date-sort',
        'task-create-and-list-five-level-priority',
        'task-table-view-columns-order-width-saved-view-and-revisioned-inline-status-edit',
        'task-table-lazy-parent-child-expand-collapse',
        'task-table-manual-position-drag',
        'task-group-collapse-preserving-current-group-page',
        'agent-public-skill-picker-safe-catalog-and-binding', 'agent-skill-pause-and-resume-without-unbinding',
        'workspace-mcp-library-safe-catalog-agent-grant-pause-resume-and-unbind',
        'agent-work-server-pagination', 'decision-chat-help-command-offline-agent',
        'chat-agent-pin-prioritized-picker-and-reload-persistence', 'conversation-agent-group-collapse-and-reload-persistence',
        'chat-follow-up-suggestion-refresh-and-send',
        'chat-agent-handoff-default-and-speaker-persistence',
        'conversation-title-auto-generate-and-manual-rename',
        'domain-scoped-redacted-history-evaluation-with-human-label', 'scene-canvas-save-and-list',
        cfg.projectSceneOnline
          ? 'project-scene-online-cli-completion-output-history-and-knowledge-revocation'
          : 'project-scene-reference-run-queue-and-history',
        'task-comment-all-mention-edit-delete', 'task-single-delete-confirm-and-return',
        'mobile-scene-card-readable'] }));
  } catch (error) {
    console.error(error.stack || error);
    process.exitCode = 1;
  } finally {
    const cleanupTimeout = setTimeout(() => {
      console.error('Browser acceptance cleanup timed out');
      process.exit(1);
    }, 15000);
    try {
      if (browser) await browser.close();
      vite.httpServer?.closeAllConnections();
      await vite.close();
    } finally {
      clearTimeout(cleanupTimeout);
    }
  }
}
main().catch(e => { console.error(e.stack || e); process.exitCode = 1; });
