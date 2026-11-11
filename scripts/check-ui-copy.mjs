#!/usr/bin/env node
/**
 * 界面文案门禁：用户可见文案里不得出现实现契约（API 方法+路径、白名单、落库、端点、to_dict…）。
 *
 * 为什么需要：原型 / 设计档里的「实现注」曾被逐句搬进页面，用户看到的是
 * 「一次提交把…PUT 到 /api/agents/{id}」「白名单未收录这三项」这类给开发看的句子。
 * 规则：实现注记只留在 .specs 与代码注释；界面用用户语言（"暂不支持" 而不是讲后端列）。
 *
 * 用法：node scripts/check-ui-copy.mjs [--update-baseline]
 * 基线：scripts/ui-copy-baseline.json（按文件计数）。超出基线 = 新增泄漏 → 非零退出；
 *       低于基线 = 正在清理，不阻塞（可用 --update-baseline 刷新）。
 */
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(import.meta.dirname, '..');
const SRC = path.join(ROOT, 'frontend/src');
const BASELINE = path.join(ROOT, 'scripts/ui-copy-baseline.json');
const PATTERNS = [
  /\b(?:GET|PUT|POST|PATCH|DELETE)\s+\/api/i,
  /白名单/, /只读回显/, /落库/, /幂等/, /后端未接入/, /后端无该列/, /to_dict/, /setattr/, /端点/,
];

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' || entry.name === 'node_modules' ? [] : walk(full);
    return full.endsWith('.tsx') ? [full] : [];
  });
}

/** 去掉注释后再扫，避免把实现说明的注释误判成界面文案。 */
function stripComments(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

const counts = {};
const hits = [];
for (const file of walk(SRC)) {
  const lines = stripComments(fs.readFileSync(file, 'utf8')).split('\n');
  const rel = path.relative(ROOT, file);
  lines.forEach((line, index) => {
    for (const pattern of PATTERNS) {
      if (pattern.test(line)) {
        counts[rel] = (counts[rel] || 0) + 1;
        hits.push(`${rel}:${index + 1}  ${line.trim().slice(0, 120)}`);
        break;
      }
    }
  });
}

const baseline = fs.existsSync(BASELINE) ? JSON.parse(fs.readFileSync(BASELINE, 'utf8')) : {};
if (process.argv.includes('--update-baseline')) {
  fs.writeFileSync(BASELINE, JSON.stringify(Object.fromEntries(Object.entries(counts).sort()), null, 2) + '\n');
  console.log(`ui-copy baseline 已更新：${hits.length} 处 / ${Object.keys(counts).length} 个文件`);
  process.exit(0);
}

const regressions = [];
for (const [file, count] of Object.entries(counts)) {
  const allowed = baseline[file] ?? 0;
  if (count > allowed) regressions.push(`${file}: ${count}（基线 ${allowed}）`);
}

const total = hits.length;
const baselineTotal = Object.values(baseline).reduce((a, b) => a + b, 0);
if (regressions.length) {
  console.error(`✖ 界面文案出现新的实现契约（基线 ${baselineTotal} → 现在 ${total}）：`);
  for (const row of regressions) console.error('  - ' + row);
  console.error('\n规则：实现注记留在 .specs/代码注释；界面写用户语言（例：「暂不支持修改」）。');
  process.exit(1);
}
console.log(`✓ 界面文案门通过：实现契约 ${total} 处（基线 ${baselineTotal}，无新增）`);
