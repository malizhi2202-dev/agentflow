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
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/600.css';

// P0-1：身份由服务端签发、随 HttpOnly cookie 自动携带（同源 fetch 默认带 cookie）。
// 原来的「全局注入 X-User-Id」拦截器已删除——它让前端自己声明自己是谁。
installWorkspaceFetchContext();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><App /></React.StrictMode>
);
