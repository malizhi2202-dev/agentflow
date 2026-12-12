import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { installWorkspaceFetchContext } from './lib/workspaceContext';
import './styles/tokens.css';
import './styles/ui.css';
import './styles/prototype.css';
import './styles/visual-refresh.css';
import './styles/tri-platform-shell.css';
import './styles/teams.css';
import './styles/project-tasks.css';
import './styles/workspace-member-dialog.css';
import './styles/approved-design.css';
import './styles/flow.css';
import './styles/workspace.css';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/600.css';

// P0-1：身份由服务端签发、随 HttpOnly cookie 自动携带（同源 fetch 默认带 cookie）。
// 原来的「全局注入 X-User-Id」拦截器已删除——它让前端自己声明自己是谁。
installWorkspaceFetchContext();

// 当重新构建产生新 chunk hash 时，若旧标签页触发动态加载失败，自动刷新一次获取最新 index.html
// 使用时间戳防死循环（10 秒内只自动刷新一次），避免同标签页经历多次构建后永久失效。
window.addEventListener('vite:preloadError', (event) => {
  const key = 'agentflow:preload-reloaded-at';
  const last = Number(sessionStorage.getItem(key) || '0');
  const now = Date.now();
  if (!last || now - last > 10_000) {
    event.preventDefault();
    sessionStorage.setItem(key, String(now));
    window.location.reload();
  }
});

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><App /></React.StrictMode>
);
