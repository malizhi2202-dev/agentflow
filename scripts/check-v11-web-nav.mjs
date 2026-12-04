#!/usr/bin/env node
/** Verify the Web navigation against the frozen v1.1 prototype's own NAV_GROUPS. */
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const prototype = fs.readFileSync(path.join(root, '.specs/ui-redesign-tri-platform/prototype/app.js'), 'utf8');
const app = fs.readFileSync(path.join(root, 'frontend/src/App.tsx'), 'utf8');
const acceptance = fs.readFileSync(path.join(root, '.specs/ui-redesign-tri-platform/WEB-ACCEPTANCE.md'), 'utf8');

function groups(source, endMarker) {
  const start = source.indexOf('const NAV_GROUPS');
  const end = source.indexOf(endMarker, start);
  if (start < 0 || end < 0) throw new Error('找不到 NAV_GROUPS 范围');
  const section = source.slice(start, end);
  const result = [...section.matchAll(/\{\s*key:\s*'[^']+',\s*title:\s*'([^']+)',\s*items:\s*\[([\s\S]*?)\]\s*,?\s*\}/g)]
    .map(([, title, items]) => ({
      title,
      items: [...items.matchAll(/\{\s*id:\s*'([^']+)',\s*label:\s*'([^']+)'/g)]
        .map(([, id, label]) => ({ id, label })),
    }));
  if (result.length !== 6 || result.reduce((n, group) => n + group.items.length, 0) !== 23) {
    throw new Error(`导航解析结果不是 6 组 23 页：${result.length} 组`);
  }
  return result;
}

const expected = groups(prototype, 'const ALL_PERMISSIONS');
const actual = groups(app, 'const PAGE_LABELS');
const errors = [];
if (JSON.stringify(actual) !== JSON.stringify(expected)) {
  errors.push(`导航与冻结原型不一致\n原型：${JSON.stringify(expected)}\nWeb：${JSON.stringify(actual)}`);
}
const routes = new Set([...app.matchAll(/case '([^']+)':\s*return|case '([^']+)':\s*\{/g)]
  .map((match) => match[1] || match[2]));
for (const item of expected.flatMap((group) => group.items)) {
  if (!routes.has(item.id)) errors.push(`页面没有渲染分支：${item.id}`);
  if (!acceptance.includes(`| ${item.label} /`)) errors.push(`验收清单没有页面：${item.label}`);
}
if (errors.length) {
  for (const error of errors) console.error(error);
  process.exit(1);
}
console.log('✓ 冻结 v1.1 Web 导航：6 组、23 页与原型一致，均有渲染分支和验收条目');
