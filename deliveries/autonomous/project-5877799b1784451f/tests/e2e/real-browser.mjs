import { chromium } from '../../frontend/node_modules/playwright/index.mjs';
import { mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const baseURL = 'http://127.0.0.1:4207';
const profile = resolve(dirname(fileURLToPath(import.meta.url)), '..', '.browser-profile');
await mkdir(profile, { recursive: true });
const browser = await chromium.launchPersistentContext(profile, {
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: ['--no-first-run', '--no-default-browser-check'],
  viewport: { width: 1440, height: 1000 },
  timeout: 600_000,
});
const page = browser.pages()[0] ?? await browser.newPage();
page.setDefaultTimeout(600_000);
const failures = [];
page.on('pageerror', error => failures.push(error.message));
page.on('console', message => {
  if (message.type() === 'error' && !/responded with a status of (404|502)/.test(message.text())) failures.push(message.text());
});

try {
  console.log('[1/5] opening hosted frontend');
  await page.goto(baseURL, { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await page.getByRole('heading', { name: /让好问题/ }).waitFor();

  console.log('[2/5] submitting real browser question; awaiting real inference (up to 600s)');
  const question = '用三条具体建议说明如何让一次远程团队会议更高效。';
  await page.getByLabel('你想一起想清楚什么？').fill(question);
  const responsePromise = page.waitForResponse(response => response.url().endsWith('/api/ask') && response.request().method() === 'POST', { timeout: 600_000 });
  await page.getByRole('button', { name: /开始协作分析/ }).click();
  await page.getByRole('status').filter({ hasText: '角色正在独立分析并整理结论' }).waitFor({ state: 'visible', timeout: 15_000 });
  const response = await responsePromise;
  if (!response.ok()) throw new Error(`真实浏览器问答返回 HTTP ${response.status()}`);
  await page.getByText('角色分析', { exact: true }).waitFor({ state: 'visible', timeout: 600_000 });
  await page.locator('.analysis-card').nth(1).waitFor({ state: 'visible' });
  await page.locator('.final-card').getByText('综合回答').waitFor();
  const answerText = (await page.locator('.final-card p').innerText()).trim();
  if (!answerText) throw new Error('浏览器最终答案为空');
  const analyses = await page.locator('.analysis-card p').allInnerTexts();
  if (analyses.length < 2 || analyses.some(text => !text.trim())) throw new Error('浏览器角色分析少于两个或存在空分析');
  console.log(`[evidence] browser real answer: analyses=${analyses.length}, answer_chars=${answerText.length}`);

  console.log('[3/5] checking history selection');
  const historyItem = page.getByRole('button', { name: new RegExp('用三条具体建议') }).first();
  await historyItem.waitFor({ state: 'visible' });
  await historyItem.click();
  await page.locator('.final-card p').getByText(answerText.slice(0, 30), { exact: false }).waitFor();

  console.log('[4/5] checking visible failure feedback and retry affordance');
  await page.route('**/api/ask', async route => {
    await route.fulfill({ status: 502, contentType: 'application/json', body: JSON.stringify({ detail: '推理服务暂不可用或返回了空结果' }) });
  });
  await page.getByLabel('你想一起想清楚什么？').fill('失败反馈验证问题');
  await page.getByRole('button', { name: /开始协作分析/ }).click();
  await page.getByRole('alert').waitFor({ state: 'visible' });
  await page.getByRole('button', { name: '重试' }).waitFor({ state: 'visible' });
  await page.unroute('**/api/ask');

  console.log('[5/5] checking browser console and page errors');
  if (failures.length) throw new Error(`浏览器错误：${failures.join(' | ')}`);
  console.log('[result] PASS: live inference, pending state, 2 role analyses, final answer, history and failure feedback');
} finally {
  await browser.close();
}
