import { chromium } from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';

const base = 'http://127.0.0.1:4206';
const browserPath = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const evidence = path.resolve('evidence/browser-acceptance');
const profile = path.resolve('.tmp-browser-profile');
await fs.mkdir(evidence, { recursive: true });
await fs.mkdir(profile, { recursive: true });
const context = await chromium.launchPersistentContext(profile, {
  executablePath: browserPath,
  headless: true,
  viewport: { width: 1440, height: 1000 },
});
const page = context.pages()[0] || await context.newPage();
const report = { command: 'node browser-acceptance.mjs', target: base, checks: [], requests: [], screenshots: [] };
const stage = name => { report.stage = name; console.log(`[stage] ${name}`); };
page.on('request', req => { if (req.url() === `${base}/api/ask`) report.requests.push({ method: req.method(), url: req.url() }); });
try {
  stage('launch isolated Chrome');
  await page.goto(base, { waitUntil: 'networkidle' });
  stage('page loaded');
  const input = page.getByLabel('你想弄清楚什么？');
  const submit = page.getByRole('button', { name: /开始分析/ });
  await input.fill('请用一句话说明团队如何评估一项新技术的收益与风险。');
  // Briefly hold the real request at the browser boundary so the processing state can be observed.
  await page.route(`${base}/api/ask`, async route => { await new Promise(resolve => setTimeout(resolve, 500)); await route.continue(); });
  const responsePromise = page.waitForResponse(r => r.url() === `${base}/api/ask` && r.request().method() === 'POST', { timeout: 600000 });
  await submit.click();
  stage('submitted; observing processing and real API response');
  const progress = page.getByText('团队正在分析');
  await progress.waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
  const processingVisible = await progress.isVisible().catch(() => false) || await page.getByRole('button', { name: /正在思考/ }).isVisible().catch(() => false);
  report.checks.push({ name: '提交后显示处理中', passed: processingVisible, visibleText: processingVisible ? '团队正在分析 / 正在思考' : '处理中状态未捕获' });
  const response = await responsePromise;
  stage(`API response received: ${response.status()}`);
  report.requests.at(-1).status = response.status();
  report.requests.at(-1).ok = response.ok();
  const payload = await response.json();
  if (!response.ok()) throw new Error(`实际问答 HTTP ${response.status()}: ${JSON.stringify(payload)}`);
  for (const [i, agent] of payload.agents.entries()) {
    const card = page.locator('.agent-card').nth(i);
    await card.waitFor({ state: 'visible' });
    const visible = (await card.innerText()).trim();
    const passed = Boolean(agent.role?.trim() && agent.analysis?.trim() && visible.includes(agent.role) && visible.includes(agent.analysis));
    report.checks.push({ name: `角色${i + 1}分析非空且页面可见`, role: agent.role, analysisLength: agent.analysis?.length || 0, passed });
  }
  const answer = page.locator('.answer-text');
  await answer.waitFor({ state: 'visible' });
  const visibleAnswer = (await answer.innerText()).trim();
  report.checks.push({ name: '最终汇总非空且页面可见', answerLength: visibleAnswer.length, passed: visibleAnswer.length > 0 });
  if (payload.agents.length < 2 || report.checks.some(c => !c.passed)) throw new Error('成功问答页面断言失败');
  await page.screenshot({ path: path.join(evidence, 'success.png'), fullPage: true });
  stage('success screenshot captured');
  report.screenshots.push('evidence/browser-acceptance/success.png');

  const beforeBlank = report.requests.length;
  await input.fill('   ');
  const disabled = await submit.isDisabled();
  await submit.click({ force: true });
  await page.waitForTimeout(400);
  const noBlankRequest = report.requests.length === beforeBlank;
  report.checks.push({ name: '空白输入被拦截且没有问答请求', buttonDisabled: disabled, noRequest: noBlankRequest, passed: disabled && noBlankRequest });
  await page.screenshot({ path: path.join(evidence, 'blank-input.png'), fullPage: true });
  stage('blank-input assertions complete');
  report.screenshots.push('evidence/browser-acceptance/blank-input.png');

  await page.route(`${base}/api/ask`, route => route.abort('failed'));
  await input.fill('验证服务失败时的页面反馈');
  await page.getByRole('button', { name: /开始分析/ }).click();
  await page.getByText('团队正在分析').waitFor({ state: 'visible' });
  await page.getByText('这次没有完成').waitFor({ state: 'visible', timeout: 15000 });
  const errorText = (await page.locator('.error-box').innerText()).trim();
  report.checks.push({ name: '浏览器请求被主动拦截后显示失败反馈', trigger: "Playwright page.route('/api/ask') -> route.abort('failed')", visibleText: errorText, passed: errorText.includes('这次没有完成') && errorText.length > 10 });
  await page.screenshot({ path: path.join(evidence, 'request-failure.png'), fullPage: true });
  stage('request-failure assertions complete');
  report.screenshots.push('evidence/browser-acceptance/request-failure.png');
  if (report.checks.some(c => !c.passed)) throw new Error('存在失败断言');
} catch (error) {
  report.error = String(error?.stack || error);
  console.error('[failure]', report.error);
  process.exitCode = 1;
} finally {
  report.exitCode = process.exitCode || 0;
  await fs.writeFile(path.join(evidence, 'result.json'), JSON.stringify(report, null, 2), 'utf8');
  await context.close();
  console.log(JSON.stringify(report, null, 2));
}
