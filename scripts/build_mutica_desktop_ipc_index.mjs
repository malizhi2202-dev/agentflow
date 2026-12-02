#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";

const args = process.argv.slice(2);
const valueAfter = (flag, fallback) => {
  const i = args.indexOf(flag);
  return i < 0 ? fallback : args[i + 1];
};
const muticaRoot = path.resolve(valueAfter("--mutica-root", "/home/malizhi/ai/multica"));
const output = path.resolve(valueAfter("--output", ".specs/mutica-functional-parity/DESKTOP-IPC.md"));
const write = args.includes("--write");
const requireFromMutica = createRequire(path.join(muticaRoot, "package.json"));
const ts = requireFromMutica("typescript");
const expectedSha = "757732a205239357e8893ffbf20b8cb465bc1a83";
const actualSha = execFileSync("git", ["-C", muticaRoot, "rev-parse", "HEAD"], { encoding: "utf8" }).trim();
if (actualSha !== expectedSha) throw new Error(`Mutica SHA mismatch: expected ${expectedSha}, got ${actualSha}`);
const dirty = execFileSync("git", ["-C", muticaRoot, "status", "--porcelain"], { encoding: "utf8" }).trim();
if (dirty) throw new Error("Mutica worktree must be clean before indexing IPC sources");

const desktopRoot = path.join(muticaRoot, "apps/desktop/src");
const files = [];
function walk(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full);
    else if (/\.tsx?$/.test(entry.name) && !/\.d\.ts$/.test(entry.name)) files.push(full);
  }
}
walk(desktopRoot);
files.sort();

const sources = files.map((file) => ({
  file,
  text: fs.readFileSync(file, "utf8"),
  ast: ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true),
}));
const constants = new Map();
for (const { ast } of sources) {
  const scan = (node) => {
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      const init = node.initializer;
      if (ts.isStringLiteral(init) || ts.isNoSubstitutionTemplateLiteral(init)) {
        constants.set(node.name.text, init.text);
      }
    }
    ts.forEachChild(node, scan);
  };
  scan(ast);
}
function channelOf(arg) {
  if (!arg) return "<missing>";
  if (ts.isStringLiteral(arg) || ts.isNoSubstitutionTemplateLiteral(arg)) return arg.text;
  if (ts.isIdentifier(arg)) return constants.get(arg.text) ?? `<dynamic:${arg.text}>`;
  return `<dynamic:${arg.getText()}>`;
}
function lineOf(ast, node) {
  return ast.getLineAndCharacterOfPosition(node.getStart(ast)).line + 1;
}
function relative(file) {
  return path.relative(muticaRoot, file).replaceAll(path.sep, "/");
}
function propName(node) {
  if (ts.isIdentifier(node) || ts.isStringLiteral(node)) return node.text;
  return node.getText();
}
function publicApiName(name) {
  return name === "updaterAPI" ? "updater" : name;
}

const mainChannels = [];
const outboundChannels = [];
const preloadChannels = [];
const apiUsage = new Map();
const preloadApiMethods = new Map();

for (const { file, ast } of sources) {
  const sourcePath = relative(file);
  const inMain = sourcePath.includes("/main/");
  const inPreload = sourcePath.startsWith("apps/desktop/src/preload/");
  const inRenderer = sourcePath.startsWith("apps/desktop/src/renderer/") && !/\.test\.[jt]sx?$/.test(sourcePath);
  const visit = (node) => {
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const callName = node.expression.name.text;
      const owner = node.expression.expression.getText(ast);
      if (inMain && owner === "ipcMain" && ["handle", "on"].includes(callName)) {
        mainChannels.push({
          channel: channelOf(node.arguments[0]),
          mode: callName,
          sourcePath,
          line: lineOf(ast, node),
        });
      }
      if (inMain && ["send", "sendTo", "sendToAll"].includes(callName) && /webContents|event\.sender/.test(owner)) {
        const channel = channelOf(node.arguments[0]);
        if (!channel.startsWith("<dynamic:")) outboundChannels.push({ channel, sourcePath, line: lineOf(ast, node) });
      }
      if (inPreload && owner === "ipcRenderer" && ["invoke", "send", "sendSync", "on"].includes(callName)) {
        let parent = node.parent;
        while (parent && !ts.isPropertyAssignment(parent)) parent = parent.parent;
        let method = parent ? propName(parent.name) : "<preload bootstrap>";
        let apiName = "<unmapped object>";
        let decl = parent?.parent?.parent;
        if (decl && ts.isVariableDeclaration(decl) && ts.isIdentifier(decl.name)) apiName = decl.name.text;
        if (!parent) {
          let fn = node.parent;
          while (fn && !(ts.isFunctionDeclaration(fn) && fn.name)) fn = fn.parent;
          apiName = "<preload bootstrap>";
          if (fn?.name && ts.isIdentifier(fn.name)) method = fn.name.text;
        }
        apiName = publicApiName(apiName);
        const record = { channel: channelOf(node.arguments[0]), mode: callName, apiName, method, sourcePath, line: lineOf(ast, node) };
        if (!record.channel.startsWith("<dynamic:")) preloadChannels.push(record);
        if (apiName !== "<unmapped object>") {
          const key = `${apiName}.${method}`;
          const list = preloadApiMethods.get(key) ?? [];
          if (!record.channel.startsWith("<dynamic:")) list.push(record);
          preloadApiMethods.set(key, list);
        }
      }
    }
    if (inPreload && ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "subscribeToMainRendererChannel") {
      let parent = node.parent;
      while (parent && !ts.isPropertyAssignment(parent)) parent = parent.parent;
      const method = parent ? propName(parent.name) : "<unmapped property>";
      const decl = parent?.parent?.parent;
        const apiName = decl && ts.isVariableDeclaration(decl) && ts.isIdentifier(decl.name)
          ? publicApiName(decl.name.text) : "<unmapped object>";
      const record = { channel: channelOf(node.arguments[0]), mode: "on", apiName, method, sourcePath, line: lineOf(ast, node) };
      if (!record.channel.startsWith("<dynamic:")) {
        preloadChannels.push(record);
        if (apiName !== "<unmapped object>") {
          const key = `${apiName}.${method}`;
          const list = preloadApiMethods.get(key) ?? [];
          list.push(record);
          preloadApiMethods.set(key, list);
        }
      }
    }
    if (inMain && ts.isCallExpression(node)) {
      const calleeName = ts.isIdentifier(node.expression) ? node.expression.text
        : ts.isPropertyAccessExpression(node.expression) ? node.expression.name.text : "";
      const argIndex = calleeName === "dispatchToMainRenderer" ? 0
        : calleeName === "sendToLiveRenderer" ? 1 : -1;
      if (argIndex >= 0) {
        const channel = channelOf(node.arguments[argIndex]);
        if (!channel.startsWith("<dynamic:")) outboundChannels.push({ channel, sourcePath, line: lineOf(ast, node) });
      }
    }
    if (inRenderer && ts.isPropertyAccessExpression(node)) {
      const exprText = node.expression.getText(ast);
      const api = /(?:window\.)?(desktopAPI|daemonAPI|updater)$/.exec(exprText)?.[1];
      if (api) {
        const method = node.name.text;
        const key = `${api}.${method}`;
        const list = apiUsage.get(key) ?? [];
        list.push({ sourcePath, line: lineOf(ast, node), call: ts.isCallExpression(node.parent) && node.parent.expression === node });
        apiUsage.set(key, list);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(ast);
}

mainChannels.sort((a, b) => a.channel.localeCompare(b.channel) || a.sourcePath.localeCompare(b.sourcePath) || a.line - b.line);
preloadChannels.sort((a, b) => a.channel.localeCompare(b.channel) || a.sourcePath.localeCompare(b.sourcePath) || a.line - b.line);
outboundChannels.sort((a, b) => a.channel.localeCompare(b.channel) || a.sourcePath.localeCompare(b.sourcePath));

const mainByChannel = new Map();
for (const row of mainChannels) {
  const list = mainByChannel.get(row.channel) ?? [];
  list.push(row);
  mainByChannel.set(row.channel, list);
}
const preloadByChannel = new Map();
for (const row of preloadChannels) {
  const list = preloadByChannel.get(row.channel) ?? [];
  list.push(row);
  preloadByChannel.set(row.channel, list);
}
const rendererBridgeChannels = new Set();
for (const [method, rows] of preloadApiMethods) {
  if (apiUsage.has(method)) for (const row of rows) rendererBridgeChannels.add(row.channel);
}

const lines = [
  "# Mutica Desktop IPC 入口映射",
  "",
  `固定版本：\`${actualSha}\`。生成器扫描 \`${relative(desktopRoot)}\` 下所有 TypeScript/TSX（排除声明文件），按 IPC channel 对齐 main 注册、preload bridge 和 renderer API 使用。该索引是静态入口覆盖证据，不证明功能行为、ACL 或运行结果等价。`,
  "",
  `扫描文件：${sources.length}。Main 注册：${mainChannels.length}（${mainChannels.filter((r) => r.mode === "handle").length} handle，${mainChannels.filter((r) => r.mode === "on").length} on）。Preload ipcRenderer 调用：${preloadChannels.length}。Main 到 Renderer 可见事件发送：${outboundChannels.length}。`,
  "",
  "## Renderer → Main 请求/命令",
  "",
  "| Channel | Main 注册 | Preload bridge / mode | Renderer API 使用 | 静态状态 |",
  "|---|---|---|---|---|",
];
for (const channel of [...new Set([...mainByChannel.keys(), ...preloadChannels.filter((r) => r.mode !== "on").map((r) => r.channel)])].sort()) {
  const mainRows = mainByChannel.get(channel) ?? [];
  const requestRows = (preloadByChannel.get(channel) ?? []).filter((r) => r.mode !== "on");
  const rendererRows = requestRows.flatMap((r) => apiUsage.get(`${r.apiName}.${r.method}`) ?? []);
  const helperSubscriptions = channel === "main-renderer:channel-state"
    ? [...preloadApiMethods.keys()].filter((key) => key.startsWith("desktopAPI.on") && (preloadApiMethods.get(key) ?? []).some((r) => r.mode === "on"))
    : [];
  const status = channel === "main-renderer:channel-state" ? `内部监听注册协议（${helperSubscriptions.length} 个事件订阅入口）`
    : mainRows.length === 0 ? "无 Main handler（需判定是否仅单向消息/别名）"
    : requestRows.length === 0 ? "无 Preload 请求 bridge"
    : rendererRows.length === 0 ? "bridge 有定义，未找到 Renderer 调用"
    : "三段入口相连";
  const mainText = mainRows.map((r) => `\`${r.mode}\` ${r.sourcePath}:${r.line}`).join("<br>") || "—";
  const preloadText = requestRows.map((r) => `\`${r.apiName}.${r.method}\` / \`${r.mode}\` ${r.sourcePath}:${r.line}`).join("<br>") || "—";
  const rendererRefs = channel === "main-renderer:channel-state"
    ? helperSubscriptions.flatMap((key) => apiUsage.get(key) ?? []) : rendererRows;
  const rendererText = [...new Set(rendererRefs.map((r) => `${r.sourcePath}:${r.line}`))].join("<br>") || "—";
  lines.push(`| \`${channel}\` | ${mainText} | ${preloadText} | ${rendererText} | ${status} |`);
}
lines.push("", "## Main → Renderer 事件", "", "| Channel | Main 发送位置 | Preload listener | Renderer API 使用 |", "|---|---|---|---|");
for (const channel of [...new Set([...outboundChannels.map((r) => r.channel), ...preloadChannels.filter((r) => r.mode === "on").map((r) => r.channel)])].sort()) {
  const sent = outboundChannels.filter((r) => r.channel === channel);
  const listened = preloadChannels.filter((r) => r.mode === "on" && r.channel === channel);
  const uses = listened.flatMap((r) => apiUsage.get(`${r.apiName}.${r.method}`) ?? []);
  lines.push(`| \`${channel}\` | ${sent.map((r) => `${r.sourcePath}:${r.line}`).join("<br>") || "—"} | ${listened.map((r) => `\`${r.apiName}.${r.method}\` ${r.sourcePath}:${r.line}`).join("<br>") || "—"} | ${[...new Set(uses.map((r) => `${r.sourcePath}:${r.line}`))].join("<br>") || "—"} |`);
}
lines.push(
  "",
  "## 同步快照与非 channel bridge",
  "",
  "`desktopAPI.appInfo`, `systemLocale`, `runtimeConfig`, `windowContext` 在 preload 初始化时同步/本地化提供，没有 renderer→main 异步 bridge；`electron` 是 Electron Toolkit preload API，另按外部依赖记录。Renderer 字段读取和所有 API 函数引用见上表的使用列；当前生成器只按 API 属性名搜集调用位置，不推导业务语义。",
  "",
  "## 签核边界",
  "",
  "- 三段入口静态连接不表示该功能在 AgentFlow Web 中需要复制；需映射到 80 个冻结叶项或记录自托管 Web 的有意差异。",
  "- 请求 channel 的未匹配、单向 send、同步 sendSync、Main→Renderer 事件都需人工判定用途及生命周期，不要仅凭 `ipcMain.handle` 数量推算功能数。",
  "- 当前仍未核验每个入口的输入验证、安全敏感度、失败行为、身份/权限边界和真实运行行为。",
  "",
  `重新生成：\`node scripts/build_mutica_desktop_ipc_index.mjs --mutica-root /home/malizhi/ai/multica --write\`。`
);
const content = `${lines.join("\n")}\n`;
if (write) {
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, content);
  console.log(`Wrote ${output}`);
} else {
  const current = fs.existsSync(output) ? fs.readFileSync(output, "utf8") : "";
  if (current !== content) {
    console.error(`Desktop IPC index is stale or missing: ${output}`);
    process.exit(1);
  }
  console.log(`Desktop IPC index: PASS (${mainChannels.length} main registrations; ${preloadChannels.length} preload calls)`);
}

const unresolved = mainChannels.filter((row) => !preloadByChannel.has(row.channel));
console.log(`Unbridged main channel registrations: ${unresolved.length}`);
for (const row of unresolved) console.log(`  ${row.channel} ${row.mode} ${row.sourcePath}:${row.line}`);
