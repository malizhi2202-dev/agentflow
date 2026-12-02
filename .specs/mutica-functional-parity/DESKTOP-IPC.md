# Mutica Desktop IPC 入口映射

固定版本：`757732a205239357e8893ffbf20b8cb465bc1a83`。生成器扫描 `apps/desktop/src` 下所有 TypeScript/TSX（排除声明文件），按 IPC channel 对齐 main 注册、preload bridge 和 renderer API 使用。该索引是静态入口覆盖证据，不证明功能行为、ACL 或运行结果等价。

扫描文件：145。Main 注册：39（27 handle，12 on）。Preload ipcRenderer 调用：53。Main 到 Renderer 可见事件发送：14。

## Renderer → Main 请求/命令

| Channel | Main 注册 | Preload bridge / mode | Renderer API 使用 | 静态状态 |
|---|---|---|---|---|
| `app:get-info` | `on` apps/desktop/src/main/index.ts:695 | `<preload bootstrap>.fetchAppInfo` / `sendSync` apps/desktop/src/preload/index.ts:41 | — | bridge 有定义，未找到 Renderer 调用 |
| `auth:session-state` | `on` apps/desktop/src/main/index.ts:751 | `desktopAPI.reportAuthSession` / `send` apps/desktop/src/preload/index.ts:143 | apps/desktop/src/renderer/src/App.tsx:364<br>apps/desktop/src/renderer/src/platform/auth-session-bridge.tsx:27 | 三段入口相连 |
| `badge:set` | `on` apps/desktop/src/main/index.ts:828 | `desktopAPI.setUnreadBadge` / `send` apps/desktop/src/preload/index.ts:181 | — | bridge 有定义，未找到 Renderer 调用 |
| `daemon:auto-start` | `handle` apps/desktop/src/main/daemon-manager.ts:1430 | `daemonAPI.autoStart` / `invoke` apps/desktop/src/preload/index.ts:289 | — | bridge 有定义，未找到 Renderer 调用 |
| `daemon:clear-token` | `handle` apps/desktop/src/main/daemon-manager.ts:1393 | `daemonAPI.clearToken` / `invoke` apps/desktop/src/preload/index.ts:276 | apps/desktop/src/renderer/src/App.tsx:368 | 三段入口相连 |
| `daemon:get-host-name` | `handle` apps/desktop/src/main/daemon-manager.ts:1383 | `daemonAPI.getHostName` / `invoke` apps/desktop/src/preload/index.ts:265 | apps/desktop/src/renderer/src/components/desktop-agents-page.tsx:39<br>apps/desktop/src/renderer/src/components/use-desktop-runtime-context.ts:43 | 三段入口相连 |
| `daemon:get-prefs` | `handle` apps/desktop/src/main/daemon-manager.ts:1418 | `daemonAPI.getPrefs` / `invoke` apps/desktop/src/preload/index.ts:285 | apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:58 | 三段入口相连 |
| `daemon:get-status` | `handle` apps/desktop/src/main/daemon-manager.ts:1377 | `daemonAPI.getStatus` / `invoke` apps/desktop/src/preload/index.ts:261 | apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:69<br>apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:60<br>apps/desktop/src/renderer/src/components/desktop-agents-page.tsx:38<br>apps/desktop/src/renderer/src/components/use-desktop-runtime-context.ts:42<br>apps/desktop/src/renderer/src/platform/use-local-runtimes-pending.ts:35 | 三段入口相连 |
| `daemon:is-cli-installed` | `handle` apps/desktop/src/main/daemon-manager.ts:1406 | `daemonAPI.isCliInstalled` / `invoke` apps/desktop/src/preload/index.ts:283 | apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:59 | 三段入口相连 |
| `daemon:open-log-file` | `handle` apps/desktop/src/main/daemon-manager.ts:1463 | `daemonAPI.openLogFile` / `invoke` apps/desktop/src/preload/index.ts:300 | — | bridge 有定义，未找到 Renderer 调用 |
| `daemon:probe-runtimes` | `handle` apps/desktop/src/main/daemon-manager.ts:1378 | `daemonAPI.probeRuntimes` / `invoke` apps/desktop/src/preload/index.ts:263 | apps/desktop/src/renderer/src/platform/client-usage-reporter.tsx:41 | 三段入口相连 |
| `daemon:reauthenticate` | `handle` apps/desktop/src/main/daemon-manager.ts:1397 | `daemonAPI.reauthenticate` / `invoke` apps/desktop/src/preload/index.ts:281 | apps/desktop/src/renderer/src/platform/daemon-reauth.ts:34 | 三段入口相连 |
| `daemon:restart` | `handle` apps/desktop/src/main/daemon-manager.ts:1372 | `daemonAPI.restart` / `invoke` apps/desktop/src/preload/index.ts:259 | apps/desktop/src/renderer/src/App.tsx:313<br>apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:108<br>apps/desktop/src/renderer/src/components/window-overlay.tsx:56 | 三段入口相连 |
| `daemon:retry-install` | `handle` apps/desktop/src/main/daemon-manager.ts:1410 | `daemonAPI.retryInstall` / `invoke` apps/desktop/src/preload/index.ts:291 | apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:123 | 三段入口相连 |
| `daemon:set-prefs` | `handle` apps/desktop/src/main/daemon-manager.ts:1419 | `daemonAPI.setPrefs` / `invoke` apps/desktop/src/preload/index.ts:287 | apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:74 | 三段入口相连 |
| `daemon:set-target-api-url` | `handle` apps/desktop/src/main/daemon-manager.ts:1353 | `daemonAPI.setTargetApiUrl` / `invoke` apps/desktop/src/preload/index.ts:272 | apps/desktop/src/renderer/src/App.tsx:130<br>apps/desktop/src/renderer/src/platform/client-usage-reporter.tsx:39 | 三段入口相连 |
| `daemon:start` | `handle` apps/desktop/src/main/daemon-manager.ts:1363 | `daemonAPI.start` / `invoke` apps/desktop/src/preload/index.ts:255 | apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:79 | 三段入口相连 |
| `daemon:start-log-stream` | `on` apps/desktop/src/main/daemon-manager.ts:1451 | `daemonAPI.startLogStream` / `send` apps/desktop/src/preload/index.ts:292 | apps/desktop/src/renderer/src/components/daemon-panel.tsx:96 | 三段入口相连 |
| `daemon:stop` | `handle` apps/desktop/src/main/daemon-manager.ts:1368 | `daemonAPI.stop` / `invoke` apps/desktop/src/preload/index.ts:257 | apps/desktop/src/renderer/src/App.tsx:369<br>apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:90 | 三段入口相连 |
| `daemon:stop-log-stream` | `on` apps/desktop/src/main/daemon-manager.ts:1456 | `daemonAPI.stopLogStream` / `send` apps/desktop/src/preload/index.ts:293 | apps/desktop/src/renderer/src/components/daemon-panel.tsx:110 | 三段入口相连 |
| `daemon:sync-token` | `handle` apps/desktop/src/main/daemon-manager.ts:1384 | `daemonAPI.syncToken` / `invoke` apps/desktop/src/preload/index.ts:274 | — | bridge 有定义，未找到 Renderer 调用 |
| `file:download-url` | `handle` apps/desktop/src/main/index.ts:682 | `desktopAPI.downloadURL` / `invoke` apps/desktop/src/preload/index.ts:156 | — | bridge 有定义，未找到 Renderer 调用 |
| `freeze:ack` | `on` apps/desktop/src/main/index.ts:712 | `desktopAPI.ackFreeze` / `send` apps/desktop/src/preload/index.ts:139 | apps/desktop/src/renderer/src/App.tsx:405 | 三段入口相连 |
| `freeze:get-last` | `on` apps/desktop/src/main/index.ts:705 | `desktopAPI.getLastFreeze` / `sendSync` apps/desktop/src/preload/index.ts:132 | apps/desktop/src/renderer/src/App.tsx:404 | 三段入口相连 |
| `local-directory:pick` | `handle` apps/desktop/src/main/local-directory.ts:97 | `desktopAPI.pickDirectory` / `invoke` apps/desktop/src/preload/index.ts:210 | — | bridge 有定义，未找到 Renderer 调用 |
| `local-directory:validate` | `handle` apps/desktop/src/main/local-directory.ts:123 | `desktopAPI.validateLocalDirectory` / `invoke` apps/desktop/src/preload/index.ts:213 | — | bridge 有定义，未找到 Renderer 调用 |
| `main-renderer:channel-state` | `on` apps/desktop/src/main/index.ts:735 | `<preload bootstrap>.subscribeToMainRendererChannel` / `send` apps/desktop/src/preload/index.ts:90<br>`<preload bootstrap>.subscribeToMainRendererChannel` / `send` apps/desktop/src/preload/index.ts:96 | apps/desktop/src/renderer/src/App.tsx:443<br>apps/desktop/src/renderer/src/App.tsx:148<br>apps/desktop/src/renderer/src/App.tsx:139<br>apps/desktop/src/renderer/src/components/desktop-layout.tsx:174<br>apps/desktop/src/renderer/src/components/desktop-layout.tsx:54<br>apps/desktop/src/renderer/src/App.tsx:64<br>apps/desktop/src/renderer/src/hooks/use-open-settings-shortcut.ts:42<br>apps/desktop/src/renderer/src/hooks/use-tab-selection-shortcut.ts:42 | 内部监听注册协议（8 个事件订阅入口） |
| `notification:show` | `on` apps/desktop/src/main/index.ts:782 | `desktopAPI.showNotification` / `send` apps/desktop/src/preload/index.ts:175 | — | bridge 有定义，未找到 Renderer 调用 |
| `renderer:route-context` | `on` apps/desktop/src/main/index.ts:725 | `desktopAPI.setRendererRouteContext` / `send` apps/desktop/src/preload/index.ts:207 | apps/desktop/src/renderer/src/platform/diagnostic-route-reporter.tsx:72<br>apps/desktop/src/renderer/src/platform/issue-window-navigation.tsx:87 | 三段入口相连 |
| `runtime-config:get` | `on` apps/desktop/src/main/index.ts:721 | `<preload bootstrap>.fetchRuntimeConfig` / `sendSync` apps/desktop/src/preload/index.ts:57 | — | bridge 有定义，未找到 Renderer 调用 |
| `shell:openExternal` | `handle` apps/desktop/src/main/index.ts:660 | `desktopAPI.openExternal` / `invoke` apps/desktop/src/preload/index.ts:151 | apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:176<br>apps/desktop/src/renderer/src/components/update-notification.tsx:53<br>apps/desktop/src/renderer/src/pages/login.tsx:20<br>apps/desktop/src/renderer/src/platform/issue-window-navigation.tsx:54 | 三段入口相连 |
| `updater:check` | `handle` apps/desktop/src/main/updater.ts:244 | `updater.checkForUpdates` / `invoke` apps/desktop/src/preload/index.ts:329 | apps/desktop/src/renderer/src/components/updates-settings-tab.tsx:64 | 三段入口相连 |
| `updater:download` | `handle` apps/desktop/src/main/updater.ts:200 | `updater.downloadUpdate` / `invoke` apps/desktop/src/preload/index.ts:322 | — | bridge 有定义，未找到 Renderer 调用 |
| `updater:get-preferences` | `handle` apps/desktop/src/main/updater.ts:208 | `updater.getPreferences` / `invoke` apps/desktop/src/preload/index.ts:325 | apps/desktop/src/renderer/src/components/updates-settings-tab.tsx:26 | 三段入口相连 |
| `updater:install` | `handle` apps/desktop/src/main/updater.ts:204 | `updater.installUpdate` / `invoke` apps/desktop/src/preload/index.ts:323 | apps/desktop/src/renderer/src/components/update-notification.tsx:61 | 三段入口相连 |
| `updater:set-automatic-updates` | `handle` apps/desktop/src/main/updater.ts:216 | `updater.setAutomaticUpdates` / `invoke` apps/desktop/src/preload/index.ts:327 | apps/desktop/src/renderer/src/components/updates-settings-tab.tsx:48 | 三段入口相连 |
| `window:close` | `on` apps/desktop/src/main/index.ts:666 | `desktopAPI.closeWindow` / `send` apps/desktop/src/preload/index.ts:242 | apps/desktop/src/renderer/src/App.tsx:66<br>apps/desktop/src/renderer/src/App.tsx:73<br>apps/desktop/src/renderer/src/App.tsx:79<br>apps/desktop/src/renderer/src/components/issue-window.tsx:85<br>apps/desktop/src/renderer/src/components/issue-window.tsx:118<br>apps/desktop/src/renderer/src/components/issue-window.tsx:150 | 三段入口相连 |
| `window:open-issue` | `handle` apps/desktop/src/main/index.ts:670 | `desktopAPI.openIssueWindow` / `invoke` apps/desktop/src/preload/index.ts:245 | apps/desktop/src/renderer/src/components/tab-bar.tsx:270<br>apps/desktop/src/renderer/src/platform/issue-window-navigation.tsx:44<br>apps/desktop/src/renderer/src/platform/issue-window-navigation.tsx:110 | 三段入口相连 |
| `window:setImmersive` | `handle` apps/desktop/src/main/index.ts:772 | `desktopAPI.setImmersiveMode` / `invoke` apps/desktop/src/preload/index.ts:159 | — | bridge 有定义，未找到 Renderer 调用 |

## Main → Renderer 事件

| Channel | Main 发送位置 | Preload listener | Renderer API 使用 |
|---|---|---|---|
| `auth:token` | apps/desktop/src/main/index.ts:196 | `desktopAPI.onAuthToken` apps/desktop/src/preload/index.ts:146 | apps/desktop/src/renderer/src/App.tsx:148 |
| `daemon:log-line` | apps/desktop/src/main/daemon-manager.ts:1273<br>apps/desktop/src/main/daemon-manager.ts:1311 | `daemonAPI.onLogLine` apps/desktop/src/preload/index.ts:296 | apps/desktop/src/renderer/src/components/daemon-panel.tsx:97 |
| `daemon:status` | apps/desktop/src/main/daemon-manager.ts:168 | `daemonAPI.onStatusChange` apps/desktop/src/preload/index.ts:268 | apps/desktop/src/renderer/src/components/daemon-runtime-card.tsx:70<br>apps/desktop/src/renderer/src/components/daemon-settings-tab.tsx:61<br>apps/desktop/src/renderer/src/components/desktop-agents-page.tsx:40<br>apps/desktop/src/renderer/src/components/use-desktop-runtime-context.ts:44<br>apps/desktop/src/renderer/src/platform/client-usage-reporter.tsx:81<br>apps/desktop/src/renderer/src/platform/daemon-ipc-bridge.ts:75<br>apps/desktop/src/renderer/src/platform/daemon-ipc-bridge.ts:77<br>apps/desktop/src/renderer/src/platform/use-local-runtimes-pending.ts:45 |
| `inbox:open` | apps/desktop/src/main/index.ts:814 | `desktopAPI.onInboxOpen` apps/desktop/src/preload/index.ts:194 | apps/desktop/src/renderer/src/components/desktop-layout.tsx:174 |
| `invite:open` | apps/desktop/src/main/index.ts:206 | `desktopAPI.onInviteOpen` apps/desktop/src/preload/index.ts:149 | apps/desktop/src/renderer/src/App.tsx:139 |
| `locale:system-changed` | apps/desktop/src/main/index.ts:256 | `desktopAPI.onSystemLocaleChanged` apps/desktop/src/preload/index.ts:116 | apps/desktop/src/renderer/src/App.tsx:443 |
| `navigation:gesture` | apps/desktop/src/main/navigation-gestures.ts:16 | `desktopAPI.onNavigationGesture` apps/desktop/src/preload/index.ts:200 | apps/desktop/src/renderer/src/components/desktop-layout.tsx:54 |
| `settings:open` | apps/desktop/src/main/index.ts:274 | `desktopAPI.onOpenSettings` apps/desktop/src/preload/index.ts:228 | apps/desktop/src/renderer/src/hooks/use-open-settings-shortcut.ts:42 |
| `tab:close-active` | apps/desktop/src/main/index.ts:267 | `desktopAPI.onCloseActiveTab` apps/desktop/src/preload/index.ts:219 | apps/desktop/src/renderer/src/App.tsx:64 |
| `tab:select-by-shortcut` | apps/desktop/src/main/index.ts:279 | `desktopAPI.onSelectTabShortcut` apps/desktop/src/preload/index.ts:234 | apps/desktop/src/renderer/src/hooks/use-tab-selection-shortcut.ts:42 |
| `updater:download-progress` | apps/desktop/src/main/updater.ts:182 | `updater.onDownloadProgress` apps/desktop/src/preload/index.ts:311 | — |
| `updater:update-available` | apps/desktop/src/main/updater.ts:175 | `updater.onUpdateAvailable` apps/desktop/src/preload/index.ts:306 | — |
| `updater:update-downloaded` | apps/desktop/src/main/updater.ts:188 | `updater.onUpdateDownloaded` apps/desktop/src/preload/index.ts:319 | apps/desktop/src/renderer/src/components/update-notification.tsx:20 |

## 同步快照与非 channel bridge

`desktopAPI.appInfo`, `systemLocale`, `runtimeConfig`, `windowContext` 在 preload 初始化时同步/本地化提供，没有 renderer→main 异步 bridge；`electron` 是 Electron Toolkit preload API，另按外部依赖记录。Renderer 字段读取和所有 API 函数引用见上表的使用列；当前生成器只按 API 属性名搜集调用位置，不推导业务语义。

## 签核边界

- 三段入口静态连接不表示该功能在 AgentFlow Web 中需要复制；需映射到 80 个冻结叶项或记录自托管 Web 的有意差异。
- 请求 channel 的未匹配、单向 send、同步 sendSync、Main→Renderer 事件都需人工判定用途及生命周期，不要仅凭 `ipcMain.handle` 数量推算功能数。
- 当前仍未核验每个入口的输入验证、安全敏感度、失败行为、身份/权限边界和真实运行行为。

重新生成：`node scripts/build_mutica_desktop_ipc_index.mjs --mutica-root /home/malizhi/ai/multica --write`。
