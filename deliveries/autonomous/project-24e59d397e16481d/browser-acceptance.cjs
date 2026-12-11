const { chromium } = require('C:/Users/malizhi/AppData/Local/npm-cache/_npx/31e32ef8478fbf80/node_modules/playwright');
const fs = require('fs');
const path = require('path');

const base = 'http://127.0.0.1:4205';
const userDataDir = path.join(__dirname, '.browser-test-profile');
fs.mkdirSync(userDataDir, { recursive: true });
const results = [];
function check(name, ok, detail='') {
  results.push({ assertion: name, passed: !!ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name}${detail ? ` | ${detail}` : ''}`);
  if (!ok) throw new Error(name);
}

(async () => {
  const context = await chromium.launchPersistentContext(userDataDir, {
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
    args: ['--no-first-run', '--no-default-browser-check'],
  });
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.route('**/*', route => {
      const u = new URL(route.request().url());
      if (u.hostname !== '127.0.0.1' || ![4205, 8205].includes(Number(u.port))) return route.abort();
      return route.continue();
    });
    const response = await page.goto(base, { waitUntil: 'domcontentloaded' });
    check('页面加载成功', response && response.status() === 200, `HTTP ${response?.status()}`);
    const input = page.locator('#question');
    const submit = page.getByRole('button', { name: /开始研讨/ });
    let askRequests = 0;
    page.on('request', req => { if (req.url().includes('/api/ask')) askRequests++; });
    check('空白输入按钮禁用', await submit.isDisabled());
    await input.fill('   ');
    check('纯空格输入仍禁用', await submit.isDisabled());
    check('空白输入未发送请求', askRequests === 0, `requests=${askRequests}`);

    await input.fill('请用简洁中文说明如何为小团队设计可持续的知识管理流程。');
    const responsePromise = page.waitForResponse(r => r.url().includes('/api/ask') && r.request().method() === 'POST', { timeout: 600000 });
    const busyPromise = page.getByText(/正在邀请顾问独立分析并整理结论/).waitFor({ state: 'visible', timeout: 10000 }).then(() => true);
    await submit.click();
    const [realResponse, busyVisible] = await Promise.all([responsePromise, busyPromise]);
    check('提交后显示处理中状态', busyVisible);
    const payload = await realResponse.json();
    check('真实 /api/ask 返回 2xx', realResponse.status() >= 200 && realResponse.status() < 300, `HTTP ${realResponse.status()}`);
    check('至少两个不同角色公开分析非空', Array.isArray(payload.agents) && payload.agents.length >= 2 && new Set(payload.agents.map(a => a.role)).size >= 2 && payload.agents.every(a => typeof a.analysis === 'string' && a.analysis.trim()), `roles=${payload.agents?.map(a => a.role).join(',')}`);
    check('页面展示至少两个角色分析', await page.locator('.agent').count() >= 2);
    check('页面展示非空最终汇总', (await page.locator('.answer').innerText()).trim().length > 0);

    let failOnce = true;
    await page.route('**/api/ask', async route => {
      if (failOnce) {
        failOnce = false;
        await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: '验收模拟服务错误，请重试。' }) });
      } else await route.continue();
    });
    await input.fill('模拟错误后验证恢复：请列出知识管理的第一步。');
    await page.getByRole('button', { name: /开始研讨/ }).click();
    await page.getByRole('alert').waitFor({ state: 'visible', timeout: 15000 });
    check('模拟服务错误呈现可读反馈', (await page.getByRole('alert').innerText()).includes('验收模拟服务错误，请重试。'));
    await page.getByRole('button', { name: /重试/ }).click();
    const recovered = await page.waitForResponse(r => r.url().includes('/api/ask') && r.request().method() === 'POST' && r.status() !== 503, { timeout: 600000 });
    check('错误后可再次提交且请求成功', recovered.status() >= 200 && recovered.status() < 300, `HTTP ${recovered.status()}`);
    await page.locator('.answer').waitFor({ state: 'visible', timeout: 600000 });
    check('恢复后页面重新显示非空最终答案', (await page.locator('.answer').innerText()).trim().length > 0);
  } finally {
    await context.close();
    fs.writeFileSync(path.join(__dirname, 'browser-acceptance-results.json'), JSON.stringify({ exitCode: results.every(x => x.passed) ? 0 : 1, assertions: results }, null, 2));
  }
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
