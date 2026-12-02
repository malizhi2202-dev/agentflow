# Mutica 固定版本入口索引

基准 `757732a205239357e8893ffbf20b8cb465bc1a83`。HTTP 行来自 `server/cmd/server/router.go` 的静态注册，辅助注册函数按各挂载点展开，兼容别名保留为不同入口。条件分支保留在索引中。映射是初步归属，同一叶项可涵盖多个入口。本表的入口数用于核对盘点覆盖。

当前 HTTP 表列出 460 条方法/路径记录，另列 50 个 Web 页面或路由文件。HTTP 计数按方法列统计，包含 18 条来源列采用复合编号的插件 API/bridge 记录；只匹配单一纯数字源码行号的脚本会漏掉这 18 条。此处数字只代表索引行数，不证明源码入口覆盖完整；嵌套路由前缀、辅助注册函数、兼容别名、组件动作、权限与开关及其他进程入口仍须逐项复核。

## HTTP 注册

细化行为拆项见 [候选叶项清单](CANDIDATE-LEAVES.md)。候选 ID 仅表示入口归属线索，未完成双边对照和范围裁定前不计入冻结分母。

| 源码行 | 方法 | 路径 | 处理器 | 候选归属 |
|---|---|---|---|---|
| 1377 | GET | `/health` | `health.liveHandler` | 部署验收 |
| 1378 | GET | `/readyz` | `health.readyHandler` | 部署验收 |
| 1379 | GET | `/healthz` | `health.readyHandler` | 部署验收 |
| 1390 | GET | `/health/realtime` | `realtimeMetricsHandler(os.Getenv("REALTIME_METRICS_TOKEN"` | 部署验收 |
| 1402 | GET | `/ws` | `func(w http.ResponseWriter, r *http.Request) {` | RTIME-01 |
| 1413 | GET | `/uploads/*` | `ServeLocalUpload` | FILE-UPLOAD-01 / ISS-07 |
| 1425 | GET | `/api/attachments/{id}/signed-download` | `DownloadAttachmentWithCapability` | ISS-07 |
| 1434 | GET | `/api/avatars/{sig}/*` | `ServeAvatar` | USER-01 / WSP-03 |
| 1440 | GET | `/plugin-surfaces/{token}` | `ServePluginSurface` | PLG-SURFACE-01 |
| 1450 | POST | `/auth/send-code` | `SendCode` | AUTH-LOGIN-01 |
| 1451 | POST | `/auth/verify-code` | `VerifyCode` | AUTH-LOGIN-01 |
| 1452 | POST | `/auth/google` | `GoogleLogin` | AUTH-LOGIN-01 · `GOOGLE_CLIENT_ID/SECRET` 配置门禁 |
| 1453 | POST | `/auth/logout` | `Logout` | AUTH-SESSION-01 |
| 1456 | GET | `/api/config` | `GetConfig` | AUTH-SUPPORT-02 · 匿名安全配置/客户端能力发现；ANALYTICS-01 · 可选 PostHog client config |
| 1457 | POST | `/api/contact-sales` | `CreateContactSales` | SCOPE: excluded candidate · sales funnel |
| 1460 | GET | `/api/share-links/{code}` | `GetShareLinkInfo` | WSP-02 |
| 1465 | POST | `/api/webhooks/autopilots/{token}` | `HandleAutopilotWebhook` | AUTO-02 |
| 1468 | POST | `/api/webhooks/github` | `HandleGitHubWebhook` | SCM-01 |
| 1469 | GET | `/api/github/setup` | `GitHubSetupCallback` | SCM-01 |
| 1478 | POST | `/api/webhooks/vcs/{connectionId}` | `HandleVCSWebhook` | SCM-01 |
| 1483 | POST | `/api/webhooks/stripe` | `HandleCloudBillingStripeWebhook` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1495 | GET | `/api/integrations/composio/callback` | `ComposioCallback` | INT-COMPOSIO-01 |
| 1501 | POST | `/api/daemon/register` | `DaemonRegister` | DMN-01 |
| 1502 | POST | `/api/daemon/deregister` | `DaemonDeregister` | DMN-01 |
| 1503 | POST | `/api/daemon/heartbeat` | `DaemonHeartbeat` | DMN-01 |
| 1504 | GET | `/api/daemon/ws` | `DaemonWebSocket` | DMN-01 |
| 1505 | GET | `/api/daemon/workspaces` | `ListDaemonWorkspaces` | DMN-02 |
| 1506 | GET | `/api/daemon/workspaces/{workspaceId}/repos` | `GetDaemonWorkspaceRepos` | DMN-02 |
| 1507 | GET | `/api/daemon/workspaces/{workspaceId}/runtime-profiles` | `DaemonListRuntimeProfiles` | DMN-02 |
| 1512 | POST | `/api/daemon/tasks/{id}/plugin-hooks` | `InvokeAgentPluginHook` | PLG-HOOK-01 |
| 1515 | GET | `/api/daemon/tasks/{id}/plugin-mcp/{contributionId}/credential` | `ResolvePluginMCPCredential` | PLG-MCP-01 |
| 1517 | POST | `/api/daemon/runtimes/{runtimeId}/tasks/claim` | `ClaimTaskByRuntime` | DMN-03 |
| 1521 | POST | `/api/daemon/tasks/claim` | `ClaimTasksByRuntime` | DMN-03 |
| 1522 | POST | `/api/daemon/claim` | `ClaimTasksByRuntime` | DMN-03 |
| 1523 | POST | `/api/daemon/runtimes/{runtimeId}/tasks/{taskId}/prepare-lease` | `ExtendTaskPrepareLease` | ISS-04 |
| 1524 | POST | `/api/daemon/runtimes/{runtimeId}/tasks/{taskId}/skill-bundles/resolve` | `ResolveTaskSkillBundles` | AG-04 / SKL-01 |
| 1525 | GET | `/api/daemon/runtimes/{runtimeId}/tasks/pending` | `ListPendingTasksByRuntime` | ISS-04 |
| 1526 | POST | `/api/daemon/runtimes/{runtimeId}/update/{updateId}/result` | `ReportUpdateResult` | RT-03 |
| 1527 | POST | `/api/daemon/runtimes/{runtimeId}/models/{requestId}/result` | `ReportModelListResult` | RT-04 |
| 1528 | POST | `/api/daemon/runtimes/{runtimeId}/local-skills/{requestId}/result` | `ReportLocalSkillListResult` | AG-04 / SKL-01 |
| 1529 | POST | `/api/daemon/runtimes/{runtimeId}/local-skills/import/{requestId}/result` | `ReportLocalSkillImportResult` | AG-04 / SKL-01 |
| 1531 | GET | `/api/daemon/tasks/{taskId}/status` | `GetTaskStatus` | ISS-04 |
| 1532 | POST | `/api/daemon/tasks/{taskId}/start` | `StartTask` | ISS-04 |
| 1533 | POST | `/api/daemon/tasks/{taskId}/wait-local-directory` | `MarkTaskWaitingLocalDirectory` | ISS-04 |
| 1534 | POST | `/api/daemon/tasks/{taskId}/progress` | `ReportTaskProgress` | ISS-04 |
| 1535 | POST | `/api/daemon/tasks/{taskId}/complete` | `CompleteTask` | ISS-04 |
| 1536 | POST | `/api/daemon/tasks/{taskId}/fail` | `FailTask` | ISS-04 |
| 1537 | POST | `/api/daemon/tasks/{taskId}/usage` | `ReportTaskUsage` | DMN-04 / OBS-01 |
| 1538 | POST | `/api/daemon/tasks/{taskId}/messages` | `ReportTaskMessages` | DMN-04 / ISS-04 |
| 1539 | GET | `/api/daemon/tasks/{taskId}/messages` | `ListTaskMessages` | DMN-04 / ISS-04 |
| 1540 | POST | `/api/daemon/tasks/{taskId}/cancel-ack` | `AckTaskCancelled` | ISS-04 |
| 1541 | POST | `/api/daemon/tasks/{taskId}/steers/claim` | `ClaimCommentSteer` | DMN-04 / ISS-03 |
| 1542 | POST | `/api/daemon/tasks/{taskId}/steers/{commentId}/ack` | `AckCommentSteer` | DMN-04 / ISS-03 |
| 1544 | POST | `/api/daemon/workspaces/{workspaceId}/issues/gc-check` | `BatchIssueGCCheck` | DMN-05 |
| 1545 | GET | `/api/daemon/issues/{issueId}/gc-check` | `GetIssueGCCheck` | DMN-05 |
| 1546 | GET | `/api/daemon/chat-sessions/{sessionId}/gc-check` | `GetChatSessionGCCheck` | DMN-05 |
| 1547 | GET | `/api/daemon/autopilot-runs/{runId}/gc-check` | `GetAutopilotRunGCCheck` | DMN-05 |
| 1548 | GET | `/api/daemon/tasks/{taskId}/gc-check` | `GetTaskGCCheck` | DMN-05 |
| 1550 | POST | `/api/daemon/runtimes/{runtimeId}/recover-orphans` | `RecoverOrphanedTasks` | DMN-05 |
| 1551 | POST | `/api/daemon/tasks/{taskId}/session` | `PinTaskSession` | ISS-04 |
| 1562 / 104 | GET | `/v1/context` | `GetPluginContext` | PLG-ACTION-01 |
| 1562 / 105 | GET | `/v1/issues/{issue_ref}` | `GetPluginIssue` | PLG-ACTION-01 |
| 1562 / 106 | PATCH | `/v1/issues/{issue_ref}` | `PatchPluginIssue` | PLG-ACTION-01 |
| 1562 / 107 | GET | `/v1/issues/{issue_ref}/comments` | `ListPluginComments` | PLG-ACTION-01 |
| 1562 / 108 | POST | `/v1/issues/{issue_ref}/comments` | `CreatePluginComment` | PLG-ACTION-01 |
| 1562 / 109 | GET | `/v1/storage/{scope}` | `ListPluginStorage` | PLG-STORAGE-01 |
| 1562 / 110 | GET | `/v1/storage/{scope}/{key}` | `GetPluginStorage` | PLG-STORAGE-01 |
| 1562 / 111 | PUT | `/v1/storage/{scope}/{key}` | `PutPluginStorage` | PLG-STORAGE-01 |
| 1562 / 112 | DELETE | `/v1/storage/{scope}/{key}` | `DeletePluginStorage` | PLG-STORAGE-01 |
| 1575 / 104 | GET | `/api/plugin-bridge/v1/context` | `GetPluginContext` | PLG-ACTION-01 |
| 1575 / 105 | GET | `/api/plugin-bridge/v1/issues/{issue_ref}` | `GetPluginIssue` | PLG-ACTION-01 |
| 1575 / 106 | PATCH | `/api/plugin-bridge/v1/issues/{issue_ref}` | `PatchPluginIssue` | PLG-ACTION-01 |
| 1575 / 107 | GET | `/api/plugin-bridge/v1/issues/{issue_ref}/comments` | `ListPluginComments` | PLG-ACTION-01 |
| 1575 / 108 | POST | `/api/plugin-bridge/v1/issues/{issue_ref}/comments` | `CreatePluginComment` | PLG-ACTION-01 |
| 1575 / 109 | GET | `/api/plugin-bridge/v1/storage/{scope}` | `ListPluginStorage` | PLG-STORAGE-01 |
| 1575 / 110 | GET | `/api/plugin-bridge/v1/storage/{scope}/{key}` | `GetPluginStorage` | PLG-STORAGE-01 |
| 1575 / 111 | PUT | `/api/plugin-bridge/v1/storage/{scope}/{key}` | `PutPluginStorage` | PLG-STORAGE-01 |
| 1575 / 112 | DELETE | `/api/plugin-bridge/v1/storage/{scope}/{key}` | `DeletePluginStorage` | PLG-STORAGE-01 |
| 1578 | POST | `/api/plugin-bridge/v1/hooks/{key}` | `InvokePluginHook` | PLG-HOOK-01 |
| 1595 | GET | `/api/me` | `GetMe` | USER-01 |
| 1596 | PATCH | `/api/me` | `UpdateMe` | USER-01 |
| 1597 | PATCH | `/api/me/onboarding` | `PatchOnboarding` | ONB-01 |
| 1598 | POST | `/api/me/onboarding/complete` | `CompleteOnboarding` | ONB-01 |
| 1599 | POST | `/api/me/onboarding/cloud-waitlist` | `JoinCloudWaitlist` | SCOPE: excluded candidate · SaaS waitlist |
| 1606 | POST | `/api/me/onboarding/runtime-bootstrap` | `BootstrapOnboardingRuntime` | ONB-01 |
| 1607 | POST | `/api/me/onboarding/no-runtime-bootstrap` | `BootstrapOnboardingNoRuntime` | ONB-01 |
| 1608 | POST | `/api/cli-token` | `IssueCliToken` | AUTH-CLI-01 |
| 1612 | POST | `/api/auth/refresh` | `RefreshSession` | AUTH-SESSION-01 |
| 1613 | POST | `/api/upload-file` | `UploadFile` | FILE-UPLOAD-01 |
| 1614 | POST | `/api/feedback` | `CreateFeedback` | FEEDBACK-01 |
| 1615 | POST | `/api/client-usage` | `UpsertClientUsage` | TELEMETRY-01 |
| 1635 | GET | `/api/attachments/{id}/download` | `DownloadAttachment` | ISS-07 |
| 1638 | GET | `/api/workspaces/` | `ListWorkspaces` | WSP-01 |
| 1639 | POST | `/api/workspaces/` | `CreateWorkspace` | WSP-01 |
| 1644 | GET | `/api/workspaces/{id}/` | `GetWorkspace` | WSP-01 |
| 1645 | GET | `/api/workspaces/{id}/members` | `ListMembersWithUser` | WSP-01 |
| 1646 | POST | `/api/workspaces/{id}/leave` | `LeaveWorkspace` | WSP-01 |
| 1647 | GET | `/api/workspaces/{id}/invitations` | `ListWorkspaceInvitations` | WSP-05 |
| 1652 | GET | `/api/workspaces/{id}/github/installations` | `ListGitHubInstallations` | SCM-01 |
| 1656 | GET | `/api/workspaces/{id}/vcs/connections` | `ListVCSConnections` | SCM-01 |
| 1660 | GET | `/api/workspaces/{id}/runtime-profiles` | `ListRuntimeProfiles` | RTP-01 |
| 1661 | GET | `/api/workspaces/{id}/runtime-profiles/{profileId}` | `GetRuntimeProfile` | RTP-01 |
| 1666 | GET | `/api/workspaces/{id}/mcp-servers` | `ListWorkspaceMcpServers` | AG-04 |
| 1670 | GET | `/api/workspaces/{id}/plugins` | `ListPlugins` | PLG-INSTALL-01 |
| 1674 | GET | `/api/workspaces/{id}/plugins/{installationId}/surfaces/{surfaceKey}/launch` | `GetPluginSurfaceLaunch` | PLG-SURFACE-01 |
| 1679 | PUT | `/api/workspaces/{id}/` | `UpdateWorkspace` | WSP-03 |
| 1680 | PATCH | `/api/workspaces/{id}/` | `UpdateWorkspace` | WSP-03 |
| 1681 | POST | `/api/workspaces/{id}/members` | `CreateInvitation` | WSP-05 |
| 1683 | PATCH | `/api/workspaces/{id}/members/{memberId}/` | `UpdateMember` | WSP-01 |
| 1684 | DELETE | `/api/workspaces/{id}/members/{memberId}/` | `DeleteMember` | WSP-01 |
| 1686 | DELETE | `/api/workspaces/{id}/invitations/{invitationId}` | `RevokeInvitation` | WSP-05 |
| 1693 | GET | `/api/workspaces/{id}/local-dirs` | `ListWorkspaceLocalDirs` | DIR-01 / PRO-03 |
| 1697 | POST | `/api/workspaces/{id}/mcp-servers` | `CreateWorkspaceMcpServer` | AG-04 |
| 1698 | PUT | `/api/workspaces/{id}/mcp-servers/{serverId}` | `UpdateWorkspaceMcpServer` | AG-04 |
| 1699 | DELETE | `/api/workspaces/{id}/mcp-servers/{serverId}` | `DeleteWorkspaceMcpServer` | AG-04 |
| 1700 | POST | `/api/workspaces/{id}/share-links` | `CreateShareLink` | WSP-02 |
| 1701 | DELETE | `/api/workspaces/{id}/share-links/{linkId}` | `RevokeShareLink` | WSP-02 |
| 1702 | GET | `/api/workspaces/{id}/share-links` | `ListShareLinks` | WSP-02 |
| 1704 | POST | `/api/workspaces/{id}/runtime-profiles` | `CreateRuntimeProfile` | RTP-01 |
| 1705 | PATCH | `/api/workspaces/{id}/runtime-profiles/{profileId}` | `UpdateRuntimeProfile` | RTP-01 |
| 1706 | PUT | `/api/workspaces/{id}/runtime-profiles/{profileId}` | `UpdateRuntimeProfile` | RTP-01 |
| 1707 | DELETE | `/api/workspaces/{id}/runtime-profiles/{profileId}` | `DeleteRuntimeProfile` | RTP-01 |
| 1711 | GET | `/api/workspaces/{id}/plugins/packages` | `ListPluginPackages` | PLG-PKG-01 |
| 1712 | POST | `/api/workspaces/{id}/plugins/packages` | `PublishPluginPackage` | PLG-PKG-01 |
| 1713 | POST | `/api/workspaces/{id}/plugins/packages/local` | `PublishLocalPluginPackage` | PLG-PKG-01 |
| 1714 | DELETE | `/api/workspaces/{id}/plugins/packages/{packageId}` | `DeletePluginPackage` | PLG-PKG-01 |
| 1722 | POST | `/api/workspaces/{id}/plugins/preview` | `PreviewPlugin` | PLG-INSTALL-01 |
| 1723 | POST | `/api/workspaces/{id}/plugins` | `InstallPlugin` | PLG-INSTALL-01 |
| 1724 | GET | `/api/workspaces/{id}/plugins/{installationId}/invocations` | `ListPluginInvocations` | PLG-ACTION-01 |
| 1725 | POST | `/api/workspaces/{id}/plugins/{installationId}/token` | `RotatePluginToken` | PLG-TOKEN-01 |
| 1726 | DELETE | `/api/workspaces/{id}/plugins/{installationId}/token` | `RevokePluginToken` | PLG-TOKEN-01 |
| 1729 | GET | `/api/workspaces/{id}/plugins/{installationId}/mcp/{hookKey}/tools` | `ListPluginMCPTools` | PLG-MCP-01 |
| 1730 | PUT | `/api/workspaces/{id}/plugins/{installationId}/mcp/{hookKey}/tools` | `ApprovePluginMCPTools` | PLG-MCP-01 |
| 1731 | PUT | `/api/workspaces/{id}/plugins/{installationId}/config` | `ConfigurePlugin` | PLG-INSTALL-01 |
| 1732 | POST | `/api/workspaces/{id}/plugins/{installationId}/enable` | `EnablePlugin` | PLG-INSTALL-01 |
| 1733 | POST | `/api/workspaces/{id}/plugins/{installationId}/disable` | `DisablePlugin` | PLG-INSTALL-01 |
| 1734 | DELETE | `/api/workspaces/{id}/plugins/{installationId}` | `UninstallPlugin` | PLG-INSTALL-01 |
| 1737 | DELETE | `/api/workspaces/{id}/` | `DeleteWorkspace` | WSP-04 |
| 1744 | GET | `/api/workspaces/{id}/github/connect` | `GitHubConnect` | SCM-01 |
| 1745 | GET | `/api/workspaces/{id}/github/installations/{installationId}/repositories` | `ListGitHubInstallationRepositories` | SCM-01 |
| 1746 | DELETE | `/api/workspaces/{id}/github/installations/{installationId}` | `DeleteGitHubInstallation` | SCM-01 |
| 1748 | POST | `/api/workspaces/{id}/vcs/connections` | `ConnectVCS` | SCM-01 |
| 1749 | POST | `/api/workspaces/{id}/vcs/connections/{connectionId}/rotate-webhook` | `RotateVCSConnectionWebhook` | SCM-01 |
| 1750 | DELETE | `/api/workspaces/{id}/vcs/connections/{connectionId}` | `DeleteVCSConnection` | SCM-01 |
| 1770 | GET | `/api/workspaces/{id}/lark/installations` | `ListLarkInstallations` | CHAN-01 |
| 1771 | DELETE | `/api/workspaces/{id}/lark/installations/{installationId}` | `RevokeLarkInstallation` | CHAN-01 |
| 1777 | POST | `/api/workspaces/{id}/lark/install/begin` | `BeginLarkInstall` | CHAN-01 |
| 1778 | GET | `/api/workspaces/{id}/lark/install/{sessionId}/status` | `GetLarkInstallStatus` | CHAN-01 |
| 1788 | GET | `/api/workspaces/{id}/slack/installations` | `ListSlackInstallations` | CHAN-01 |
| 1789 | GET | `/api/workspaces/{id}/wecom/installations` | `ListWecomInstallations` | CHAN-01 |
| 1793 | DELETE | `/api/workspaces/{id}/slack/installations/{installationId}` | `RevokeSlackInstallation` | CHAN-01 |
| 1794 | POST | `/api/workspaces/{id}/slack/install/byo` | `RegisterSlackBYO` | CHAN-01 |
| 1795 | DELETE | `/api/workspaces/{id}/wecom/installations/{installationId}` | `RevokeWecomInstallation` | CHAN-01 |
| 1796 | POST | `/api/workspaces/{id}/wecom/install/byo` | `RegisterWecomBYO` | CHAN-01 |
| 1801 | GET | `/api/workspaces/{id}/dingtalk/installations` | `ListDingTalkInstallations` | CHAN-01 |
| 1802 | GET | `/api/workspaces/{id}/dingtalk/groups` | `ListDingTalkGroups` | CHAN-01 |
| 1803 | DELETE | `/api/workspaces/{id}/dingtalk/installations/{installationId}/groups/{conversationId}` | `ForgetDingTalkGroup` | CHAN-01 |
| 1804 | DELETE | `/api/workspaces/{id}/dingtalk/installations/{installationId}` | `RevokeDingTalkInstallation` | CHAN-01 |
| 1805 | POST | `/api/workspaces/{id}/dingtalk/install/byo` | `RegisterDingTalkBYO` | CHAN-01 |
| 1816 | GET | `/api/workspaces/{id}/tuitui/installations` | `ListTuituiInstallations` | CHAN-01 |
| 1817 | GET | `/api/workspaces/{id}/tuitui/groups` | `ListTuituiGroups` | CHAN-01 |
| 1818 | GET | `/api/workspaces/{id}/tuitui/rejections` | `ListTuituiRejections` | CHAN-01 |
| 1819 | DELETE | `/api/workspaces/{id}/tuitui/installations/{installationId}/groups/{conversationId}` | `ForgetTuituiGroup` | CHAN-01 |
| 1820 | DELETE | `/api/workspaces/{id}/tuitui/installations/{installationId}` | `RevokeTuituiInstallation` | CHAN-01 |
| 1821 | PUT | `/api/workspaces/{id}/tuitui/installations/{installationId}/allowlists` | `UpdateTuituiAllowlists` | CHAN-01 |
| 1822 | POST | `/api/workspaces/{id}/tuitui/install/byo` | `RegisterTuituiBYO` | CHAN-01 |
| 1829 | GET | `/api/workspaces/{id}/telegram/installations` | `ListTelegramInstallations` | CHAN-01 |
| 1833 | DELETE | `/api/workspaces/{id}/telegram/installations/{installationId}` | `RevokeTelegramInstallation` | CHAN-01 |
| 1834 | POST | `/api/workspaces/{id}/telegram/install` | `RegisterTelegramBot` | CHAN-01 |
| 1845 | POST | `/api/lark/binding/redeem` | `RedeemLarkBindingToken` | CHAN-01 |
| 1851 | POST | `/api/slack/binding/redeem` | `RedeemSlackBindingToken` | CHAN-01 |
| 1854 | POST | `/api/dingtalk/binding/redeem` | `RedeemDingTalkBindingToken` | CHAN-01 |
| 1859 | POST | `/api/tuitui/binding/redeem` | `RedeemTuituiBindingToken` | CHAN-01 |
| 1863 | POST | `/api/wecom/binding/redeem` | `RedeemWecomBindingToken` | CHAN-01 |
| 1867 | POST | `/api/telegram/binding/redeem` | `RedeemTelegramBindingToken` | CHAN-01 |
| 1875 | POST | `/api/integrations/composio/connect/init` | `ComposioConnectInit` | INT-COMPOSIO-01 |
| 1876 | GET | `/api/integrations/composio/toolkits` | `ListComposioToolkits` | INT-COMPOSIO-01 |
| 1877 | GET | `/api/integrations/composio/connections` | `ListComposioConnections` | INT-COMPOSIO-01 |
| 1878 | DELETE | `/api/integrations/composio/connections/{id}` | `DeleteComposioConnection` | INT-COMPOSIO-01 |
| 1882 | GET | `/api/invitations` | `ListMyInvitations` | WSP-05 |
| 1883 | GET | `/api/invitations/{id}` | `GetMyInvitation` | WSP-05 |
| 1884 | POST | `/api/invitations/{id}/accept` | `AcceptInvitation` | WSP-05 |
| 1885 | POST | `/api/invitations/{id}/decline` | `DeclineInvitation` | WSP-05 |
| 1886 | POST | `/api/share-links/join` | `JoinByShareLink` | WSP-02 |
| 1889 | GET | `/api/tokens/` | `ListPersonalAccessTokens` | USER-02 |
| 1890 | POST | `/api/tokens/` | `CreatePersonalAccessToken` | USER-02 |
| 1891 | POST | `/api/tokens/current/renew` | `RenewCurrentPersonalAccessToken` | USER-02 |
| 1892 | DELETE | `/api/tokens/{id}` | `RevokePersonalAccessToken` | USER-02 |
| 1922 | GET | `/api/cloud-billing/balance` | `GetCloudBillingBalance` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1923 | GET | `/api/cloud-billing/transactions` | `ListCloudBillingTransactions` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1924 | GET | `/api/cloud-billing/batches` | `ListCloudBillingBatches` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1925 | GET | `/api/cloud-billing/topups` | `ListCloudBillingTopups` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1926 | GET | `/api/cloud-billing/price-tiers` | `ListCloudBillingPriceTiers` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1927 | POST | `/api/cloud-billing/checkout-sessions` | `CreateCloudBillingCheckoutSession` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1928 | GET | `/api/cloud-billing/checkout-sessions/{sessionId}` | `GetCloudBillingCheckoutSession` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1929 | POST | `/api/cloud-billing/portal-sessions` | `CreateCloudBillingPortalSession` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1943 | GET | `/api/cloud-subscriptions/summary` | `GetCloudWorkspaceSubscriptionSummary` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1944 | GET | `/api/cloud-subscriptions/prices` | `GetCloudWorkspaceSubscriptionPrices` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1948 | POST | `/api/cloud-subscriptions/checkout-sessions` | `CreateCloudWorkspaceSubscriptionCheckout` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1949 | POST | `/api/cloud-subscriptions/seats/purchase-preview` | `PreviewCloudWorkspaceSubscriptionSeatPurchase` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1950 | POST | `/api/cloud-subscriptions/seats/purchases` | `PurchaseCloudWorkspaceSubscriptionSeats` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1951 | POST | `/api/cloud-subscriptions/seats/reconcile` | `ReconcileCloudWorkspaceSubscriptionSeats` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1952 | POST | `/api/cloud-subscriptions/portal-sessions` | `CreateCloudWorkspaceSubscriptionPortal` | BILL-01 · self-host proxy/flag disabled / SCOPE exclusion |
| 1961 | GET | `/api/assignee-frequency` | `GetAssigneeFrequency` | ISS-01 |
| 1965 | GET | `/api/issues/limit-usage` | `GetIssueLimitUsage` | ISS-01 |
| 1966 | POST | `/api/issues/table/groups` | `ListIssueTableGroups` | ISS-01 |
| 1967 | POST | `/api/issues/table/rows` | `ListIssueTableRows` | ISS-01 |
| 1968 | POST | `/api/issues/table/facets` | `ListIssueTableFacets` | ISS-01 |
| 1969 | GET | `/api/issues/search` | `SearchIssues` | SEARCH-01 |
| 1970 | GET | `/api/issues/child-progress` | `ChildIssueProgress` | ISS-02 |
| 1971 | GET | `/api/issues/children` | `ListChildrenByParents` | ISS-01 |
| 1972 | GET | `/api/issues/grouped` | `ListGroupedIssues` | ISS-01 |
| 1973 | GET | `/api/issues/` | `ListIssues` | ISS-01 |
| 1976 | POST | `/api/issues/query` | `QueryIssues` | ISS-02 |
| 1977 | POST | `/api/issues/` | `CreateIssue` | ISS-02 / PRO-04 |
| 1978 | POST | `/api/issues/quick-create` | `QuickCreateIssue` | ISS-02 |
| 1979 | POST | `/api/issues/preview-trigger` | `PreviewIssueTrigger` | ISS-02 |
| 1980 | POST | `/api/issues/batch-update` | `BatchUpdateIssues` | ISS-02 |
| 1981 | POST | `/api/issues/batch-delete` | `BatchDeleteIssues` | ISS-02 |
| 1983 | GET | `/api/issues/{id}/` | `GetIssue` | ISS-01 |
| 1984 | PUT | `/api/issues/{id}/` | `UpdateIssue` | ISS-02 / PRO-04 |
| 1985 | POST | `/api/issues/{id}/move` | `MoveIssue` | ISS-02 |
| 1986 | DELETE | `/api/issues/{id}/` | `DeleteIssue` | ISS-02 |
| 1987 | POST | `/api/issues/{id}/comments/trigger-preview` | `PreviewCommentTriggers` | ISS-03 |
| 1988 | POST | `/api/issues/{id}/comments` | `CreateComment` | ISS-03 / HITL-01 |
| 1989 | GET | `/api/issues/{id}/comments` | `ListComments` | ISS-03 |
| 1990 | GET | `/api/issues/{id}/timeline` | `ListTimeline` | ISS-01 |
| 1991 | GET | `/api/issues/{id}/subscribers` | `ListIssueSubscribers` | ISS-07 |
| 1992 | POST | `/api/issues/{id}/subscribe` | `SubscribeToIssue` | ISS-07 |
| 1993 | POST | `/api/issues/{id}/unsubscribe` | `UnsubscribeFromIssue` | ISS-07 |
| 1994 | POST | `/api/issues/{id}/unsubscribe/subtree` | `UnsubscribeFromIssueSubtree` | ISS-07 |
| 1995 | GET | `/api/issues/{id}/active-task` | `GetActiveTaskForIssue` | ISS-02 |
| 1996 | POST | `/api/issues/{id}/tasks/{taskId}/cancel` | `CancelTask` | ISS-04 |
| 1997 | POST | `/api/issues/{id}/rerun` | `RerunIssue` | ISS-04 |
| 1998 | POST | `/api/issues/{id}/quick-actions/{quickActionId}/run` | `RunQuickAction` | QACT-02 |
| 1999 | POST | `/api/issues/{id}/quick-actions/{quickActionId}/render` | `RenderQuickAction` | QACT-02 |
| 2000 | GET | `/api/issues/{id}/task-runs` | `ListTasksByIssue` | ISS-04 |
| 2001 | GET | `/api/issues/{id}/usage` | `GetIssueUsage` | ISS-01 |
| 2002 | POST | `/api/issues/{id}/reactions` | `AddIssueReaction` | ISS-07 |
| 2003 | DELETE | `/api/issues/{id}/reactions` | `RemoveIssueReaction` | ISS-07 |
| 2004 | GET | `/api/issues/{id}/attachments` | `ListAttachments` | ISS-07 |
| 2005 | GET | `/api/issues/{id}/children` | `ListChildIssues` | ISS-01 |
| 2006 | GET | `/api/issues/{id}/labels` | `ListLabelsForIssue` | ISS-01 |
| 2007 | POST | `/api/issues/{id}/labels` | `AttachLabel` | ISS-02 |
| 2008 | DELETE | `/api/issues/{id}/labels/{labelId}` | `DetachLabel` | ISS-02 |
| 2009 | GET | `/api/issues/{id}/metadata` | `ListIssueMetadata` | ISS-01 |
| 2010 | PUT | `/api/issues/{id}/metadata/{key}` | `SetIssueMetadataKey` | ISS-02 |
| 2011 | DELETE | `/api/issues/{id}/metadata/{key}` | `DeleteIssueMetadataKey` | ISS-02 |
| 2012 | PUT | `/api/issues/{id}/properties/{propertyId}` | `SetIssueProperty` | ISS-02 |
| 2013 | DELETE | `/api/issues/{id}/properties/{propertyId}` | `DeleteIssueProperty` | ISS-02 |
| 2014 | GET | `/api/issues/{id}/pull-requests` | `ListPullRequestsForIssue` | SCM-01 |
| 2019 | GET | `/api/tasks/{taskId}/messages` | `ListTaskMessagesByUser` | ISS-04 |
| 2020 | POST | `/api/tasks/{taskId}/retry-source-context` | `RetrySourceContextQuickCreate` | SCX-01 · 真人发起者重试与来源快照转移 |
| 2025 | GET | `/api/quick-actions/` | `ListQuickActions` | QACT-01 |
| 2026 | POST | `/api/quick-actions/` | `CreateQuickAction` | QACT-01 |
| 2028 | PATCH | `/api/quick-actions/{id}/` | `UpdateQuickAction` | QACT-01 |
| 2029 | DELETE | `/api/quick-actions/{id}/` | `DeleteQuickAction` | QACT-01 |
| 2035 | GET | `/api/properties/` | `ListProperties` | ISS-05 |
| 2036 | POST | `/api/properties/` | `CreateProperty` | ISS-05 |
| 2038 | GET | `/api/properties/{id}/` | `GetProperty` | ISS-05 |
| 2039 | PATCH | `/api/properties/{id}/` | `UpdateProperty` | ISS-05 |
| 2045 | GET | `/api/labels/` | `ListLabels` | ISS-05 |
| 2046 | POST | `/api/labels/` | `CreateLabel` | ISS-05 |
| 2048 | GET | `/api/labels/{id}/` | `GetLabel` | ISS-05 |
| 2049 | PUT | `/api/labels/{id}/` | `UpdateLabel` | ISS-05 |
| 2050 | DELETE | `/api/labels/{id}/` | `DeleteLabel` | ISS-05 |
| 2058 | GET | `/api/issue-statuses/` | `ListIssueStatuses` | ISS-06 |
| 2059 | POST | `/api/issue-statuses/` | `CreateIssueStatus` | ISS-06 |
| 2060 | PATCH | `/api/issue-statuses/reorder` | `ReorderIssueStatuses` | ISS-06 |
| 2062 | PATCH | `/api/issue-statuses/{id}/` | `UpdateIssueStatus` | ISS-06 |
| 2063 | DELETE | `/api/issue-statuses/{id}/` | `ArchiveIssueStatus` | ISS-06 |
| 2069 | GET | `/api/projects/search` | `SearchProjects` | SEARCH-01 / PRO-02 |
| 2070 | GET | `/api/projects/` | `ListProjects` | PRO-01 / PRO-02 |
| 2071 | POST | `/api/projects/` | `CreateProject` | PRO-01 / PRO-02 |
| 2073 | GET | `/api/projects/{id}/` | `GetProject` | PRO-01 / PRO-02 |
| 2074 | PUT | `/api/projects/{id}/` | `UpdateProject` | PRO-01 / PRO-02 |
| 2075 | DELETE | `/api/projects/{id}/` | `DeleteProject` | PRO-01 / PRO-02 |
| 2076 | GET | `/api/projects/{id}/resources` | `ListProjectResources` | PRO-02 / PRO-03 |
| 2077 | POST | `/api/projects/{id}/resources` | `CreateProjectResource` | PRO-02 / PRO-03 |
| 2078 | PUT | `/api/projects/{id}/resources/{resourceId}` | `UpdateProjectResource` | PRO-02 / PRO-03 |
| 2079 | DELETE | `/api/projects/{id}/resources/{resourceId}` | `DeleteProjectResource` | PRO-02 / PRO-03 |
| 2085 | GET | `/api/squads/` | `ListSquads` | TEAM-01 |
| 2086 | POST | `/api/squads/` | `CreateSquad` | TEAM-01 |
| 2088 | GET | `/api/squads/{id}/` | `GetSquad` | TEAM-01 |
| 2089 | PUT | `/api/squads/{id}/` | `UpdateSquad` | TEAM-01 |
| 2090 | DELETE | `/api/squads/{id}/` | `DeleteSquad` | TEAM-04 |
| 2091 | GET | `/api/squads/{id}/members` | `ListSquadMembers` | TEAM-02 |
| 2092 | GET | `/api/squads/{id}/members/status` | `ListSquadMemberStatus` | TEAM-03 |
| 2093 | POST | `/api/squads/{id}/members` | `AddSquadMember` | TEAM-02 |
| 2094 | DELETE | `/api/squads/{id}/members` | `RemoveSquadMember` | TEAM-02 |
| 2095 | PATCH | `/api/squads/{id}/members/role` | `UpdateSquadMemberRole` | TEAM-02 |
| 2100 | POST | `/api/issues/{id}/squad-evaluated` | `RecordSquadLeaderEvaluation` | ISS-02 |
| 2104 | GET | `/api/autopilots/` | `ListAutopilots` | AUTO-01 / AUTO-03 / PRO-04 |
| 2105 | POST | `/api/autopilots/` | `CreateAutopilot` | AUTO-01 / AUTO-03 / PRO-04 |
| 2106 | GET | `/api/autopilots/cron-preview` | `CronPreview` | AUTO-01 |
| 2107 | GET | `/api/autopilots/usage` | `GetAutopilotQuotaUsage` | AUTO-01 |
| 2109 | GET | `/api/autopilots/{id}/` | `GetAutopilot` | AUTO-01 / AUTO-03 / PRO-04 |
| 2110 | PATCH | `/api/autopilots/{id}/` | `UpdateAutopilot` | AUTO-01 / AUTO-03 / PRO-04 |
| 2111 | DELETE | `/api/autopilots/{id}/` | `DeleteAutopilot` | AUTO-01 |
| 2112 | POST | `/api/autopilots/{id}/trigger` | `TriggerAutopilot` | AUTO-02 / AUTO-03 / PRO-04 |
| 2113 | GET | `/api/autopilots/{id}/runs` | `ListAutopilotRuns` | AUTO-04 |
| 2114 | GET | `/api/autopilots/{id}/runs/{runId}` | `GetAutopilotRun` | AUTO-04 |
| 2115 | GET | `/api/autopilots/{id}/deliveries` | `ListAutopilotDeliveries` | AUTO-04 |
| 2116 | GET | `/api/autopilots/{id}/deliveries/{deliveryId}` | `GetAutopilotDelivery` | AUTO-04 |
| 2117 | POST | `/api/autopilots/{id}/deliveries/{deliveryId}/replay` | `ReplayAutopilotDelivery` | AUTO-04 |
| 2118 | POST | `/api/autopilots/{id}/triggers` | `CreateAutopilotTrigger` | AUTO-02 |
| 2120 | PATCH | `/api/autopilots/{id}/triggers/{triggerId}/` | `UpdateAutopilotTrigger` | AUTO-02 |
| 2121 | DELETE | `/api/autopilots/{id}/triggers/{triggerId}/` | `DeleteAutopilotTrigger` | AUTO-02 |
| 2122 | POST | `/api/autopilots/{id}/triggers/{triggerId}/rotate-webhook-token` | `RotateAutopilotTriggerWebhookToken` | AUTO-02 |
| 2123 | PUT | `/api/autopilots/{id}/triggers/{triggerId}/signing-secret` | `SetAutopilotTriggerSigningSecret` | AUTO-02 |
| 2125 | POST | `/api/autopilots/{id}/collaborators` | `AddAutopilotCollaborator` | AUTO-01 |
| 2126 | DELETE | `/api/autopilots/{id}/collaborators/{userId}` | `RemoveAutopilotCollaborator` | AUTO-01 |
| 2132 | GET | `/api/pins/` | `ListPins` | VIEW-01 |
| 2133 | POST | `/api/pins/` | `CreatePin` | VIEW-01 |
| 2134 | PUT | `/api/pins/reorder` | `ReorderPins` | VIEW-01 |
| 2135 | DELETE | `/api/pins/{itemType}/{itemId}` | `DeletePin` | VIEW-01 |
| 2139 | GET | `/api/issue-view-preferences` | `GetIssueViewPreference` | VIEW-PREF-01 |
| 2140 | PUT | `/api/issue-view-preferences` | `PutIssueViewPreference` | VIEW-PREF-01 |
| 2142 | GET | `/api/issue-views/` | `ListIssueViews` | VIEW-01 |
| 2143 | POST | `/api/issue-views/` | `CreateIssueView` | VIEW-01 |
| 2145 | GET | `/api/issue-views/{id}/` | `GetIssueViewByID` | VIEW-01 |
| 2146 | PATCH | `/api/issue-views/{id}/` | `UpdateIssueView` | VIEW-01 |
| 2147 | DELETE | `/api/issue-views/{id}/` | `DeleteIssueView` | VIEW-01 |
| 2152 | GET | `/api/attachments/{id}` | `GetAttachmentByID` | ISS-07 |
| 2158 | GET | `/api/attachments/{id}/content` | `GetAttachmentContent` | ISS-07 |
| 2159 | DELETE | `/api/attachments/{id}` | `DeleteAttachment` | ISS-07 |
| 2163 | GET | `/api/comments/{commentId}/sub-issue-preview` | `PreviewCommentSubIssue` | SCX-01 · 来源评论/回复快照预览 |
| 2164 | POST | `/api/comments/{commentId}/sub-issues` | `CreateCommentSubIssue` | SCX-01 · 手动或 Agent 子任务及不可变来源快照 |
| 2165 | PUT | `/api/comments/{commentId}/` | `UpdateComment` | ISS-03 |
| 2166 | DELETE | `/api/comments/{commentId}/` | `DeleteComment` | ISS-03 |
| 2172 | DELETE | `/api/comments/{commentId}/keep-replies` | `DeleteComment` | ISS-03 |
| 2173 | POST | `/api/comments/{commentId}/resolve` | `ResolveComment` | ISS-03 |
| 2174 | DELETE | `/api/comments/{commentId}/resolve` | `UnresolveComment` | ISS-03 |
| 2175 | POST | `/api/comments/{commentId}/reactions` | `AddReaction` | ISS-07 |
| 2176 | DELETE | `/api/comments/{commentId}/reactions` | `RemoveReaction` | ISS-07 |
| 2181 | GET | `/api/agents/` | `ListAgents` | AG-01 |
| 2182 | POST | `/api/agents/` | `CreateAgent` | AG-01 |
| 2187 | POST | `/api/agents/mika` | `CreateMikaAgent` | AG-01 |
| 2189 | GET | `/api/agents/{id}/` | `GetAgent` | AG-01 |
| 2190 | PUT | `/api/agents/{id}/` | `UpdateAgent` | AG-01 |
| 2191 | POST | `/api/agents/{id}/archive` | `ArchiveAgent` | AG-01 |
| 2192 | POST | `/api/agents/{id}/restore` | `RestoreAgent` | AG-01 |
| 2193 | POST | `/api/agents/{id}/cancel-tasks` | `CancelAgentTasks` | AG-01 |
| 2194 | GET | `/api/agents/{id}/tasks` | `ListAgentTasks` | AG-01 |
| 2195 | GET | `/api/agents/{id}/dingtalk/groups` | `ListDingTalkGroupsForAgent` | CHAN-01 |
| 2196 | GET | `/api/agents/{id}/tuitui/groups` | `ListTuituiGroupsForAgent` | CHAN-01 |
| 2197 | GET | `/api/agents/{id}/skills` | `ListAgentSkills` | AG-04 |
| 2198 | PUT | `/api/agents/{id}/skills` | `SetAgentSkills` | AG-04 |
| 2199 | POST | `/api/agents/{id}/skills/add` | `AddAgentSkills` | AG-04 |
| 2200 | GET | `/api/agents/{id}/labels` | `ListLabelsForAgent` | AG-01 |
| 2201 | POST | `/api/agents/{id}/labels` | `AttachLabelToAgent` | AG-01 |
| 2202 | DELETE | `/api/agents/{id}/labels/{labelId}` | `DetachLabelFromAgent` | AG-01 |
| 2203 | PUT | `/api/agents/{id}/skills/{skillId}/enabled` | `SetAgentSkillEnabled` | AG-04 |
| 2204 | PUT | `/api/agents/{id}/runtime-skills/enabled` | `SetAgentRuntimeSkillEnabled` | AG-04 |
| 2205 | DELETE | `/api/agents/{id}/skills/{skillId}` | `RemoveAgentSkill` | AG-04 |
| 2210 | GET | `/api/agents/{id}/mcp-servers` | `ListAgentMcpServers` | AG-04 |
| 2211 | POST | `/api/agents/{id}/mcp-servers` | `AddAgentMcpServer` | AG-04 |
| 2212 | PUT | `/api/agents/{id}/mcp-servers/{serverId}/enabled` | `SetAgentMcpServerEnabled` | AG-04 |
| 2213 | DELETE | `/api/agents/{id}/mcp-servers/{serverId}` | `RemoveAgentMcpServer` | AG-04 |
| 2219 | GET | `/api/agents/{id}/env` | `GetAgentEnv` | AG-01 |
| 2220 | PUT | `/api/agents/{id}/env` | `UpdateAgentEnv` | AG-01 |
| 2228 | GET | `/api/agent-builder/sessions/` | `ListAgentBuilderSessions` | AG-03 |
| 2229 | POST | `/api/agent-builder/sessions/` | `CreateAgentBuilderSession` | AG-03 |
| 2230 | PATCH | `/api/agent-builder/sessions/{sessionId}/runtime` | `SwitchAgentBuilderRuntime` | AG-03 |
| 2233 | PUT | `/api/agent-builder/sessions/{sessionId}/draft` | `SaveAgentBuilderDraft` | AG-03 |
| 2238 | GET | `/api/skills/` | `ListSkills` | SKL-01 |
| 2239 | POST | `/api/skills/` | `CreateSkill` | SKL-01 |
| 2240 | GET | `/api/skills/search` | `SearchSkills` | SEARCH-01 |
| 2241 | POST | `/api/skills/import` | `ImportSkill` | SKL-01 |
| 2243 | GET | `/api/skills/{id}/` | `GetSkill` | SKL-01 |
| 2244 | PUT | `/api/skills/{id}/` | `UpdateSkill` | SKL-01 |
| 2245 | DELETE | `/api/skills/{id}/` | `DeleteSkill` | SKL-01 |
| 2246 | POST | `/api/skills/{id}/refresh` | `RefreshSkill` | SKL-01 |
| 2247 | GET | `/api/skills/{id}/labels` | `ListLabelsForSkill` | SKL-01 |
| 2248 | POST | `/api/skills/{id}/labels` | `AttachLabelToSkill` | SKL-01 |
| 2249 | DELETE | `/api/skills/{id}/labels/{labelId}` | `DetachLabelFromSkill` | SKL-01 |
| 2250 | GET | `/api/skills/{id}/files` | `ListSkillFiles` | SKL-01 |
| 2251 | PUT | `/api/skills/{id}/files` | `UpsertSkillFile` | SKL-01 |
| 2252 | DELETE | `/api/skills/{id}/files/{fileId}` | `DeleteSkillFile` | SKL-01 |
| 2260 | GET | `/api/dashboard/usage/daily` | `GetDashboardUsageDaily` | OBS-01 |
| 2261 | GET | `/api/dashboard/usage/by-agent` | `GetDashboardUsageByAgent` | OBS-01 |
| 2262 | GET | `/api/dashboard/agent-runtime` | `GetDashboardAgentRunTime` | OBS-01 |
| 2263 | GET | `/api/dashboard/runtime/daily` | `GetDashboardRunTimeDaily` | OBS-01 |
| 2264 | GET | `/api/dashboard/failures/daily` | `GetDashboardFailuresDaily` | OBS-01 |
| 2265 | GET | `/api/dashboard/failures/by-agent` | `GetDashboardFailuresByAgent` | OBS-01 |
| 2270 | GET | `/api/runtimes/` | `ListAgentRuntimes` | RT-01 |
| 2272 | PATCH | `/api/runtimes/{runtimeId}/` | `UpdateAgentRuntime` | RT-01 |
| 2273 | GET | `/api/runtimes/{runtimeId}/usage` | `GetRuntimeUsage` | RT-USAGE-01 |
| 2274 | GET | `/api/runtimes/{runtimeId}/usage/by-agent` | `GetRuntimeUsageByAgent` | RT-USAGE-01 |
| 2275 | GET | `/api/runtimes/{runtimeId}/usage/by-hour` | `GetRuntimeUsageByHour` | RT-USAGE-01 |
| 2276 | GET | `/api/runtimes/{runtimeId}/activity` | `GetRuntimeTaskActivity` | RT-ACTIVITY-01 |
| 2277 | POST | `/api/runtimes/{runtimeId}/update` | `InitiateUpdate` | RT-03 |
| 2278 | GET | `/api/runtimes/{runtimeId}/update/{updateId}` | `GetUpdate` | RT-03 |
| 2279 | POST | `/api/runtimes/{runtimeId}/models` | `InitiateListModels` | RT-04 |
| 2280 | GET | `/api/runtimes/{runtimeId}/models/{requestId}` | `GetModelListRequest` | RT-04 |
| 2281 | POST | `/api/runtimes/{runtimeId}/local-skills` | `InitiateListLocalSkills` | RT-05 |
| 2282 | GET | `/api/runtimes/{runtimeId}/local-skills/{requestId}` | `GetLocalSkillListRequest` | RT-05 |
| 2283 | POST | `/api/runtimes/{runtimeId}/local-skills/import` | `InitiateImportLocalSkill` | RT-05 |
| 2284 | GET | `/api/runtimes/{runtimeId}/local-skills/import/{requestId}` | `GetLocalSkillImportRequest` | RT-05 |
| 2285 | DELETE | `/api/runtimes/{runtimeId}/` | `DeleteAgentRuntime` | RT-01 |
| 2293 | POST | `/api/runtimes/{runtimeId}/unbind-agents-and-delete` | `UnbindAgentsAndDeleteRuntime` | RT-01 |
| 2297 | POST | `/api/runtimes/{runtimeId}/archive-agents-and-delete` | `UnbindAgentsAndDeleteRuntime` | RT-01 |
| 2304 | GET | `/api/cloud-runtime/` | `GetCloudRuntimeService` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2305 | GET | `/api/cloud-runtime/healthz` | `GetCloudRuntimeHealth` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2306 | GET | `/api/cloud-runtime/readyz` | `GetCloudRuntimeReady` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2307 | GET | `/api/cloud-runtime/nodes` | `ListCloudRuntimeNodes` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2308 | POST | `/api/cloud-runtime/nodes` | `CreateCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2309 | DELETE | `/api/cloud-runtime/nodes` | `DeleteCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2310 | POST | `/api/cloud-runtime/nodes/start` | `StartCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2311 | POST | `/api/cloud-runtime/nodes/stop` | `StopCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2312 | POST | `/api/cloud-runtime/nodes/reboot` | `RebootCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2313 | POST | `/api/cloud-runtime/nodes/status` | `GetCloudRuntimeNodeStatus` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2314 | POST | `/api/cloud-runtime/nodes/exec` | `ExecCloudRuntimeNode` | CLOUD-RT-01 · self-host expected 403 / SCOPE exclusion |
| 2318 | POST | `/api/tasks/{taskId}/cancel` | `CancelTaskByUser` | ISS-04 |
| 2322 | GET | `/api/agent-task-snapshot` | `ListWorkspaceAgentTaskSnapshot` | AG-02 |
| 2326 | GET | `/api/working-agents` | `ListWorkspaceWorkingAgents` | AG-02 |
| 2331 | GET | `/api/agent-activity-30d` | `GetWorkspaceAgentActivity30d` | AG-02 |
| 2334 | GET | `/api/agent-run-counts` | `GetWorkspaceAgentRunCounts` | AG-02 |
| 2337 | POST | `/api/chat/sessions/` | `CreateChatSession` | CHAT-01 / CHAT-03 |
| 2338 | GET | `/api/chat/sessions/` | `ListChatSessions` | CHAT-01 / CHAT-03 |
| 2340 | GET | `/api/chat/sessions/{sessionId}/` | `GetChatSession` | CHAT-01 / CHAT-03 |
| 2341 | PATCH | `/api/chat/sessions/{sessionId}/` | `UpdateChatSession` | CHAT-02 |
| 2342 | PATCH | `/api/chat/sessions/{sessionId}/pin` | `SetChatSessionPinned` | CHAT-02 |
| 2343 | PATCH | `/api/chat/sessions/{sessionId}/archive` | `SetChatSessionArchived` | CHAT-02 |
| 2344 | DELETE | `/api/chat/sessions/{sessionId}/` | `DeleteChatSession` | CHAT-02 |
| 2345 | POST | `/api/chat/sessions/{sessionId}/messages` | `SendChatMessage` | CHAT-01 / CHAT-03 |
| 2346 | POST | `/api/chat/sessions/{sessionId}/onboarding` | `StartMikaOnboarding` | ONB-01 |
| 2349 | POST | `/api/chat/sessions/{sessionId}/quick-actions/regenerate` | `RegenerateChatQuickActions` | CHAT-SUGGEST-01 |
| 2350 | GET | `/api/chat/sessions/{sessionId}/messages` | `ListChatMessages` | CHAT-01 |
| 2351 | GET | `/api/chat/sessions/{sessionId}/messages/page` | `ListChatMessagesPage` | CHAT-01 |
| 2352 | GET | `/api/chat/sessions/{sessionId}/pending-task` | `GetPendingChatTask` | CHAT-QUEUE-READ-01 |
| 2353 | DELETE | `/api/chat/sessions/{sessionId}/queued-tasks` | `ClearQueuedChatTasks` | CHAT-QUEUE-CLEAR-01 |
| 2354 | POST | `/api/chat/sessions/{sessionId}/queued-tasks/{taskId}/prioritize` | `PrioritizeQueuedChatTask` | CHAT-QUEUE-PRIORITIZE-01 |
| 2355 | POST | `/api/chat/sessions/{sessionId}/read` | `MarkChatSessionRead` | CHAT-02 |
| 2358 | GET | `/api/chat/sessions/{sessionId}/draft-restores` | `ListChatDraftRestores` | CHAT-DRAFT-01 |
| 2359 | DELETE | `/api/chat/sessions/{sessionId}/draft-restores/{restoreId}` | `ConsumeChatDraftRestore` | CHAT-DRAFT-01 |
| 2362 | GET | `/api/chat/pending-tasks` | `ListPendingChatTasks` | CHAT-QUEUE-READ-01 |
| 2363 | GET | `/api/chat/pending-tasks/has-any` | `HasPendingChatTasks` | CHAT-QUEUE-READ-01 |
| 2366 | GET | `/api/chat/pinned-agents` | `ListChatPinnedAgents` | CHAT-PIN-01 |
| 2367 | POST | `/api/chat/pinned-agents` | `PinChatAgent` | CHAT-PIN-01 |
| 2368 | DELETE | `/api/chat/pinned-agents/{agentId}` | `UnpinChatAgent` | CHAT-PIN-01 |
| 2375 | GET | `/api/chat/history` | `GetChatChannelHistory` | CHAN-01 |
| 2376 | GET | `/api/chat/thread` | `GetChatThread` | CHAT-02 |
| 2380 | GET | `/api/inbox/` | `ListInbox` | INB-01 |
| 2384 | GET | `/api/inbox/archived` | `ListArchivedInbox` | INB-01 |
| 2385 | GET | `/api/inbox/archived/page` | `ListArchivedInboxPage` | INB-01 |
| 2386 | GET | `/api/inbox/archived/facets` | `GetArchivedInboxFacets` | INB-01 |
| 2387 | GET | `/api/inbox/unread-count` | `CountUnreadInbox` | INB-01 |
| 2390 | GET | `/api/inbox/unread-summary` | `UnreadInboxSummary` | INB-01 |
| 2391 | POST | `/api/inbox/mark-all-read` | `MarkAllInboxRead` | INB-01 |
| 2392 | POST | `/api/inbox/archive-all` | `ArchiveAllInbox` | INB-01 |
| 2393 | POST | `/api/inbox/archive-all-read` | `ArchiveAllReadInbox` | INB-01 |
| 2394 | POST | `/api/inbox/archive-completed` | `ArchiveCompletedInbox` | INB-01 |
| 2395 | POST | `/api/inbox/{id}/read` | `MarkInboxRead` | INB-01 |
| 2396 | POST | `/api/inbox/{id}/unread` | `MarkInboxUnread` | INB-01 |
| 2397 | POST | `/api/inbox/{id}/archive` | `ArchiveInboxItem` | INB-01 |
| 2398 | POST | `/api/inbox/{id}/unarchive` | `UnarchiveInboxItem` | INB-01 |
| 2403 | GET | `/api/notification-preferences/` | `GetNotificationPreferences` | USER-03 |
| 2404 | PATCH | `/api/notification-preferences/` | `PatchNotificationPreferences` | USER-03 |
| 2405 | PUT | `/api/notification-preferences/` | `UpdateNotificationPreferences` | USER-03 |

### 待盘点入口的源码归属复核（候选，不表示已验收）

以下归属由 Mutica 固定 SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 的路由、处理器和 Web 调用点交叉确认，并映射到候选叶项。AgentFlow 对照状态及剩余验收见 [候选叶项清单](CANDIDATE-LEAVES.md) 与 [候选项交叉对照](CROSSWALK.md)；入口映射本身不能证明 aligned。

| 入口簇 | Mutica 实现证据 | 初步功能归属 | 拆分/范围说明 |
|---|---|---|---|
| Issue quick actions | `server/cmd/server/router.go` 2024–2031；`server/internal/handler/quick_action.go` 487、522、596、717；`packages/views/settings/components/quick-actions-tab.tsx`；Issue 的 run/render 路由 | QACT-01 / QACT-02 | 定义 CRUD、任务上下文渲染、执行是独立可验收行为；检查权限、持久化、重复执行和任务副作用。 |
| Issue view preference | `router.go` 2139–2140；`server/internal/handler/issue_view_preference.go` 52–149；`packages/core/api/client.ts` 4286–4308 | VIEW-PREF-01；与 VIEW-01 分开 | 独立表/API 按用户、工作区和 scope 保存 hidden/order；命名 Issue View 的 query/display 是另一实体。 |
| Runtime inventory and controls | `router.go` 2269–2297；`server/internal/handler/runtime.go` 489、902、991、1200；页面 `packages/views/runtimes/components/runtimes-page.tsx`、`runtime-detail-page.tsx` | RT-01 / RT-USAGE-01 / RT-ACTIVITY-01 / RT-03～05；运行状态与 AG-02 交叉引用 | 区分 registry CRUD、runtime usage、task activity、daemon update、model discovery、runtime-local skill discovery/import；每项包含在线/超时/权限边界。 |
| Workspace runtime profiles | `router.go` 1660–1661、1704–1707；`server/internal/handler/runtime_profile.go` 132、219、242、280、475；`runtime-profiles-dialog.tsx` | RTP-01；daemon 配置读取与 DMN-02 交叉引用 | 工作区 profile 与已注册 runtime 实例不是同一对象；独立验 CRUD、引用/删除门禁及 daemon 可见范围。 |
| Local directory browser | `router.go` 1693；`server/internal/handler/local_dir_browser.go` 52–66；API client `packages/core/api/client.ts` 2855–2861 | DIR-01；PRO-03 只覆盖资源绑定/执行 | Mutica 浏览 API 部署机目录；与项目绑定及实际执行分别核验，覆盖 owner/admin gate、路径黑名单、隐藏项、符号链接与所选 daemon。 |
| Cloud runtime fleet | `router.go` 2303–2317；`server/internal/handler/cloud_runtime.go` 26–96；`packages/views/runtimes/components/cloud-runtime-dialog.tsx` | `CLOUD-RT-01` · self-host not-a-feature candidate | SaaS API 代理云节点；处理器测试明确自托管未配置代理时返回 403。当前 self-host profile 按 SCOPE.md 作为 not-a-feature 候选排除，同时保留关闭态部署验收；若未来要求 SaaS，再新建部署剖面。 |
| Cloud billing and subscriptions | `router.go` 1483、1919–1958；处理器位于 `server/internal/handler/cloud_billing*`、`cloud_subscription*`；`apps/web/app/billing/return/page.tsx` | BILL-01 · self-host not-a-feature candidate | 支付 webhook、余额/交易、checkout/portal、订阅/席位/权益仅 SaaS 目标纳入；本轮自托管验关闭态和不开上游，范围见 SCOPE.md。 |
| Composio connection | `router.go` 1199、1495、1874–1879；`packages/core/api/client.ts` 集成客户端 | INT-COMPOSIO-01 | 可选自托管连接；与插件包/安装 `PLG-PKG-01`、`PLG-INSTALL-01`、插件 MCP contribution `PLG-MCP-01` 和普通 MCP 工具调用分开比较授权、连接撤销和真实工具调用。 |
| Chat queue, draft, pin and suggestions | `router.go` 2349–2368；`packages/core/api/client.ts` 3549、3717–3738 及 chat query modules | CHAT-QUEUE-READ-01 / CHAT-QUEUE-CLEAR-01 / CHAT-QUEUE-PRIORITIZE-01 / CHAT-DRAFT-01 / CHAT-PIN-01 / CHAT-SUGGEST-01 | 队列读取、清空、优先执行、持久草稿恢复、固定 Agent、建议刷新分别登记；按会话 owner ACL、幂等和刷新恢复验收。 |
| Authentication, upload, feedback and telemetry | `router.go` 1450–1453、1599、1608、1612–1615；处理器 `auth.go`、`session.go`、`file.go`、`feedback.go`、`client_usage.go` | AUTH-LOGIN-01 / AUTH-SESSION-01 / AUTH-CLI-01 / AUTH-SUPPORT-02 / ANALYTICS-01 / FILE-UPLOAD-01 / FEEDBACK-01 / TELEMETRY-01 / INSTANCE-TELEMETRY-01；sales/waitlist scope-excluded | 登录/session、浏览器给 CLI 的短期会话交接和随后创建的 PAT 是一条调用链，PAT 生命周期另由 USER-02 验；附件按引用实体授权；公开 `/api/config` 同时承载匿名配置安全和可选 analytics 配置；客户端 PostHog 事件/异常、client usage 与服务端 instance snapshot 是三条独立数据流；销售及候补名单按 SCOPE.md 排除。 |

## Web 页面和路由

| 源文件 | 候选归属 |
|---|---|
| `apps/web/app/(auth)/invitations/page.tsx` | WSP-05 |
| `apps/web/app/(auth)/invite/[id]/page.tsx` | WSP-05 |
| `apps/web/app/(auth)/login/page.tsx` | AUTH-LOGIN-01 |
| `apps/web/app/(auth)/onboarding/page.tsx` | ONB-01 |
| `apps/web/app/(auth)/workspaces/new/page.tsx` | WSP-01 |
| `apps/web/app/(landing)/about/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/changelog/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/contact-sales/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/download/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/homepage/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/usecases/[slug]/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/(landing)/usecases/page.tsx` | SCOPE: excluded candidate · marketing page |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/[id]/page.tsx` | AG-01 / AG-02 / AG-04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/new/ai/[sessionId]/page.tsx` | AG-03 |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/new/ai/page.tsx` | AG-03 |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/new/manual/page.tsx` | AG-01 / AG-02 / AG-04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/new/page.tsx` | AG-01 / AG-02 / AG-04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/agents/page.tsx` | AG-01 / AG-02 / AG-04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/autopilots/[id]/page.tsx` | AUTO-01～04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/autopilots/page.tsx` | AUTO-01～04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/billing/page.tsx` | BILL-01 · self-host not-a-feature candidate |
| `apps/web/app/[workspaceSlug]/(dashboard)/chat/page.tsx` | CHAT-01～03 / CHAT-SUGGEST-01 / CHAT-QUEUE-READ-01 / CHAT-QUEUE-CLEAR-01 / CHAT-QUEUE-PRIORITIZE-01 / CHAT-PIN-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/inbox/page.tsx` | INB-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/issues/[id]/page.tsx` | ISS-01～08 / QACT-01～02 |
| `apps/web/app/[workspaceSlug]/(dashboard)/issues/page.tsx` | ISS-01～08 / QACT-02 |
| `apps/web/app/[workspaceSlug]/(dashboard)/members/[id]/page.tsx` | WSP-01 / USER-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/my-issues/page.tsx` | ISS-01 / ISS-05 / VIEW-01 / VIEW-PREF-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/projects/[id]/page.tsx` | PRO-01～05 |
| `apps/web/app/[workspaceSlug]/(dashboard)/projects/page.tsx` | PRO-01～05 |
| `apps/web/app/[workspaceSlug]/(dashboard)/runtimes/[id]/page.tsx` | RT-01 / RT-USAGE-01 / RT-ACTIVITY-01 / RT-03～05 / RTP-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/runtimes/[id]/runtime/[runtimeId]/page.tsx` | RT-01 / RT-USAGE-01 / RT-ACTIVITY-01 / RT-03～05 / RTP-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/runtimes/page.tsx` | RT-01 / RT-USAGE-01 / RT-ACTIVITY-01 / RT-03～05 / RTP-01 / CLOUD-RT-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/settings/page.tsx` | WSP-01～05 / USER-01～03 / CHAN-01 / PLG-PKG-01 / PLG-INSTALL-01 / PLG-TOKEN-01 / PLG-ACTION-01 / PLG-HOOK-01 / PLG-MCP-01 / PLG-STORAGE-01 / PLG-SURFACE-01 / QACT-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/skills/[id]/page.tsx` | SKL-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/skills/page.tsx` | SKL-01 |
| `apps/web/app/[workspaceSlug]/(dashboard)/squads/[id]/page.tsx` | TEAM-01～04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/squads/page.tsx` | TEAM-01～04 |
| `apps/web/app/[workspaceSlug]/(dashboard)/usage/page.tsx` | OBS-01 |
| `apps/web/app/[workspaceSlug]/attachments/[id]/preview/page.tsx` | ISS-07 / FILE-UPLOAD-01 |
| `apps/web/app/auth/callback/page.tsx` | AUTH-LOGIN-01 |
| `packages/core/platform/auth-initializer.tsx` + `packages/core/analytics/index.ts` | ANALYTICS-01 · 客户端 analytics 初始化、identify/reset、显式事件与异常发送 |
| `apps/web/app/billing/return/page.tsx` | BILL-01 · self-host not-a-feature candidate |
| `apps/web/app/dingtalk/bind/page.tsx` | CHAN-01 |
| `apps/web/app/favicon.ico/route.ts` | SCOPE: excluded candidate · static asset |
| `apps/web/app/join/page.tsx` | WSP-02 |
| `apps/web/app/lark/bind/page.tsx` | CHAN-01 |
| `apps/web/app/slack/bind/page.tsx` | CHAN-01 |
| `apps/web/app/telegram/bind/page.tsx` | CHAN-01 |
| `apps/web/app/tuitui/bind/page.tsx` | CHAN-01 |
| `apps/web/app/wecom/bind/page.tsx` | CHAN-01 |
## Mutica CLI 命令入口

固定 SHA 的 `server/cmd/multica/main.go` 将 21 个用户根命令注册为 core、runtime 和 additional 三组。除 process root 和 21 个根命令外，固定 checkout 有 173 条嵌套 Cobra `Use:` 声明：其中 16 条是无独立 handler 的分组容器、157 条是可执行子命令。加上 5 个根层可执行命令，共 162 条带 handler 的用户动作。下表把根命令和完整源文件 glob 映射到功能叶项，不重复增加分母。逐命令 `Use → handler → root leaf family` 索引见 [CLI 子命令语义签核表](CLI-SEMANTICS.md)；这些静态映射仍不等于 API/local effect、调用身份、角色 ACL 或副作用已签核。Mutica 自更新、版本打印及本地客户端配置按 `SCOPE.md` 作为客户端分发/配置范围排除。

| 命令组 | Cobra 根命令 | 固定版本源码 glob | Use 声明数（含 root） | 功能叶项映射 / 范围 |
|---|---|---|---|---|
| Core | `issue` | `cmd_issue*.go` | 37 | ISS-01～ISS-08、SEARCH-01、QACT-02、HITL-01；详情、评论/等待标记、运行与附件按原叶项验收 |
| Core | `project` | `cmd_project.go` | 12 | PRO-01～PRO-05、SEARCH-01 |
| Core | `label` | `cmd_label.go` | 6 | ISS-02、ISS-05 |
| Core | `property` | `cmd_property.go` | 11 | ISS-02、ISS-05 |
| Core | `agent` | `cmd_agent*.go` | 23 | AG-01、AG-02、AG-04、SKL-01；本地技能发现/导入另归 RT-05；创建引导与复制行为须按其具体子命令核验 |
| Core | `autopilot` | `cmd_autopilot.go` | 13 | AUTO-01～AUTO-04、PRO-04 |
| Core | `workspace` | `cmd_workspace.go` | 14 | WSP-01～WSP-05、SCM-01、RTP-01；仅映射该 CLI 实际暴露的操作 |
| Core | `repo` | `cmd_repo.go` | 5 | PRO-03、SCM-01 |
| Core | `skill` | `cmd_skill*.go` | 17 | SKL-01、AG-04 |
| Core | `squad` | `cmd_squad.go` | 12 | TEAM-01～TEAM-04 |
| Core | `chat` | `cmd_chat.go` | 3 | CHAT-01～CHAT-03；会话命令行为与 Web 叶项共用验收 ID |
| Runtime | `daemon` | `cmd_daemon*.go` | 8 | AUTH-CLI-01、DMN-01～DMN-05、AG-04、RT-05、AG-MEM-01、PLG-MCP-01；按真实 daemon 注册、心跳、领取、运行时本地技能发现/导入、Hermes 持久记忆、MCP 凭据解析、回报和恢复核验 |
| Runtime | `runtime` | `cmd_runtime*.go` | 14 | RT-01 / RT-USAGE-01 / RT-ACTIVITY-01 / RT-03～05 / RTP-01 |
| Additional | `auth` | `cmd_auth.go` | 3 | AUTH-SESSION-01、AUTH-CLI-01 |
| Additional | `user` | `cmd_user.go` | 4 | USER-01；若子命令涉及访问令牌，映射 USER-02 |
| Additional | `login` | `cmd_login.go` | 1 | AUTH-LOGIN-01、AUTH-SESSION-01 |
| Additional | `setup` | `cmd_setup.go` | 3 | ONB-01、WSP-01、AG-02 |
| Additional | `attachment` | `cmd_attachment.go` | 3 | FILE-UPLOAD-01、ISS-07、CHAT-01 |
| Additional | `config` | `cmd_config.go` | 3 | CLI 本地 server/profile 配置；属于客户端配置，不另计 Web 服务功能，登录与 workspace 行为仍归 AUTH/WSP 叶项 |
| Additional | `update` | `cmd_update.go` | 1 | GitHub Releases/Homebrew 客户端自更新；按分发工具记录，不进入自托管 Web 产品功能分母 |
| Additional | `version` | `cmd_version.go` | 1 | 客户端版本/build 元数据输出；按诊断工具记录，不另计产品功能 |

入口来源为 `main.go` 的根命令注册以及相应 `cmd_*.go` 文件。上表 21 个用户根命令共 194 条声明（各根加嵌套命令）；另有 `main.go` 的 `multica` root 声明 1 条，固定源码共 195 条 Cobra `Use:` 声明。编译期 preparation helper 不是用户命令，另在部署/执行器契约核验中检查。

## Desktop 页面、overlay 与 IPC 入口

Web 的 50 个 `apps/web/app/**/{page,route}.tsx` 文件已和固定 checkout 文件集合做精确比较，missing/stale 均为 0。Desktop 不是复用 Web route registry 的空壳；它有单独的 27 个 React Router `path` 声明，以下逐条映射到共用功能叶项。`agents/new/ai*` 是旧 `AG-03` deferred 页面，保留索引但不进入当前 80 项分母。

| Desktop path（`apps/desktop/src/renderer/src/routes.tsx`） | 功能叶项 / 范围 |
|---|---|
| `:workspaceSlug` | workspace route/layout scope，WSP-01；无独立功能分母 |
| `issues` | ISS-01～ISS-08、SEARCH-01、HITL-01 |
| `issues/:id` | ISS-01～ISS-08、SEARCH-01、HITL-01、QACT-02 |
| `projects` | PRO-01～PRO-05、SEARCH-01 |
| `projects/:id` | PRO-01～PRO-05、SEARCH-01 |
| `autopilots` | AUTO-01～AUTO-04、PRO-04 |
| `autopilots/:id` | AUTO-01～AUTO-04、PRO-04 |
| `my-issues` | ISS-01、ISS-05、SEARCH-01 |
| `runtimes` | RT-01、RT-USAGE-01、RT-ACTIVITY-01、RT-03～RT-05、RTP-01、CLOUD-RT-01 |
| `runtimes/:id` | RT-01、RT-USAGE-01、RT-ACTIVITY-01、RT-03～RT-05、RTP-01 |
| `runtimes/:id/runtime/:runtimeId` | RT-01、RT-03～RT-05、RTP-01 |
| `skills` | SKL-01、AG-04 |
| `skills/:id` | SKL-01、AG-04 |
| `agents` | AG-01、AG-02、AG-04 |
| `agents/new` | AG-01、AG-02、AG-04 |
| `agents/new/manual` | AG-01、AG-02、AG-04 |
| `agents/new/ai` | AG-03 · deferred/excluded from current denominator |
| `agents/new/ai/:sessionId` | AG-03 · deferred/excluded from current denominator |
| `agents/:id` | AG-01、AG-02、AG-04、SKL-01 |
| `members/:id` | WSP-01、USER-01 |
| `squads` | TEAM-01～TEAM-04 |
| `squads/:id` | TEAM-01～TEAM-04 |
| `inbox` | INB-01 |
| `chat` | CHAT-01～CHAT-03、CHAT-QUEUE-READ-01、CHAT-QUEUE-CLEAR-01、CHAT-QUEUE-PRIORITIZE-01、CHAT-DRAFT-01、CHAT-PIN-01、CHAT-SUGGEST-01 |
| `attachments/:id/preview` | FILE-UPLOAD-01、ISS-07、CHAT-01 |
| `usage` | OBS-01 |
| `settings` | WSP-01～WSP-05、USER-01～USER-03、CHAN-01、PLG-PKG-01、PLG-INSTALL-01、PLG-TOKEN-01、PLG-ACTION-01、PLG-HOOK-01、PLG-MCP-01、PLG-STORAGE-01、PLG-SURFACE-01、QACT-01 |

非 route 的 `WindowOverlay` 在同文件 100–105 及 navigation adapter 处理 workspace 创建、onboarding、invite/invitations：分别映射 WSP-01、ONB-01、WSP-05。桌面主进程 IPC 位于 `apps/desktop/src/main/index.ts` 660–832；本机目录选择器另在 `apps/desktop/src/main/local-directory.ts` 97–123。固定版本的 Main ↔ preload ↔ Renderer channel 对应已由 [Desktop IPC 静态索引](DESKTOP-IPC.md) 逐项列出（39 个 Main 注册、53 个 preload IPC 调用、14 个 Main→Renderer 事件）；调用语义仍需映射到功能叶项并验权限/副作用。IPC 调用用户能力时沿用对应共享叶项；OS 窗口/通知等纯平台壳不新增 parity ID。当前不引入 Electron 壳；IPC 层 auth、host daemon、目录选择器及原生通知的 Web/executor 差异依据[范围决定](evidence/T09-DESKTOP-IPC-SCOPE-DECISION-2026-11-29.md)接受，映射的共享叶项仍独立验收。Web/desktop telemetry 和 analytics 发送入口分别记为 TELEMETRY-01 / ANALYTICS-01，客户端行为不能由后端 daily snapshot 替代。

### 独立 Go 可执行入口（非 Mutica CLI 根命令）

固定 checkout 的 `server/cmd/**/main.go` 共发现以下 9 个可执行入口。它们按实际调用对象分开登记，不能因目录名 `cmd` 就全部算作用户产品功能；一次性数据修复/迁移、开发 fixture 生成和运维 listener 仍需在部署兼容检查中验证，不重复增加 parity 叶项。

| 可执行入口 | 作用与调用者 | 范围裁定/核验 |
|---|---|---|
| `cmd/server` | Web/API、后台 worker、scheduler、诊断/健康监听器 | Docker runtime image 打包并由 entrypoint 启动；功能由 HTTP/Web/worker 对应叶项验收，部署健康单独终验 |
| `cmd/multica` | 用户/daemon CLI | Docker runtime image 打包；上方 21 个根命令逐映射到共享叶项，不重复计数 |
| `cmd/migrate` | 操作员执行 PostgreSQL schema migration 和迁移前/后 hook | Docker runtime image 打包，entrypoint 启动时自动执行 `migrate up`；部署需确认版本顺序、失败中止及 AgentFlow MySQL-only migration 路径 |
| `cmd/maintenance` | 调用 loopback maintenance API 的操作员 CLI | Docker runtime image 打包但不由 entrypoint 自动运行；仅驱动上方 `MAINT-OPS-01` 内部 issue-status schema/data migration，默认关闭且 loopback；不计用户功能 |
| `cmd/backfill_codex_usage_cache` | 操作员修复历史 Codex 用量缓存并可重建小时汇总 | Docker runtime image 包含但 entrypoint 不自动运行；dry-run 默认，写入需 `--execute` 且必须给历史 cutoff；通过 `DATABASE_URL` 直连 PostgreSQL，未发现应用内授权/审计 |
| `cmd/backfill_delegated_failure_settled` | 操作员分批标记已结算的委派失败历史记录 | 不在 Dockerfile 构建清单；源码可手动 `go run`；keyset/checkpoint、advisory lock 支持中断续跑，但无 dry-run 或应用内授权/审计 |
| `cmd/backfill_issue_last_activity` | 操作员重建历史 issue 活动时间 | 不在 Dockerfile 构建清单；源码可手动 `go run`；必须在 migration 360 和所有 issue writer 升级后运行，批处理/锁可恢复；未发现应用内授权/审计 |
| `cmd/backfill_task_usage_hourly` | 操作员在 migration 阶段间补齐历史小时用量 | Docker runtime image 包含但 entrypoint 不自动运行；严格要求 migration 101+102 → backfill → migration 103+104/cron；部分月份会永久丢失旧 bucket，需 `--force-partial` 显式确认；使用 PostgreSQL advisory lock |
| `cmd/kit-export` | 开发者从指定 workspace 导出 starter-kit fixtures | 不在 Docker runtime image；由 Makefile `kit-export`/`kit-check` 以 `go run` 调用。检查模式只读，写模式改源码 fixture，拒绝导出凭据/机器专属设置；不作为部署服务功能 |

上述 9 项已与 Dockerfile、entrypoint、Makefile、GoReleaser 与 release workflow 交叉核对。发布物有四类：GoReleaser CLI archives/Homebrew、GHCR backend 与 web 多架构镜像、OCI Helm chart、Linux/Windows desktop installers；macOS desktop 走人工签名发布。Backend image 构建/复制 6 个入口（server、multica、migrate、maintenance、codex usage backfill、task hourly backfill），entrypoint 只自动执行 `migrate up` 和 server；两个随镜像的 backfill 仍需手工命令，另两个 backfill 与 kit-export 不进镜像。固定 Mutica SHA 当前没有本地 release tag，故**已核对发布工作流的 source-level artifact contract，但尚无该 SHA 的已发布 artifact 可供检查**；目标 SHA 被打 tag 且 CI 完成后，仍须核对 GitHub assets、两个镜像 digest/labels 与 chart metadata 是否都指向该 SHA。

四个 backfill 都通过 `DATABASE_URL` 直连 PostgreSQL，而非应用用户/API；源码没有 application-level authorization 或 audit ledger。Codex usage 有默认 dry-run 和 `--execute`/cutoff；task-usage hourly 支持 dry-run、但 `--force-partial` 会永久略过旧 bucket；delegated-failure 与 issue-last-activity 没有 dry-run，依赖 operator-reviewed preflight、批次/锁和恢复机制。它们不新增用户功能叶项；部署 runbook 必须明确谁可取用 DB 凭据、维护审批/工单记录位置、适用 release/migration 顺序、dry-run 或影响面复核、输出留存、重试/中断恢复及完成判据。只凭命令有锁或 dry-run 不能证明生产操作已授权留痕。

## 后台与部署入口

下表以 `server/cmd/server/main.go` 启动路径为准。运行时及角色分支仍须继续下钻到处理器。部署条件是代码观察，实际启用配置待确认。

| 源码锚点 | 启动入口 | 作用或条件 | 候选归属 |
|---|---|---|---|
| `server/cmd/server/main.go:410–412` | `hub.Run()` | 独立 in-memory realtime hub/WebSocket 服务；生命周期由主 server 管理 | RTIME-01 |
| `server/cmd/server/main.go:513–551` | 按 `REDIS_URL` 和 realtime relay mode 初始化 relay；sharded/dual 分支会启用 WeCom relay outbound | 固定源码与测试合同已逐项审；AgentFlow 当前无 WeCom outbound adapter，属于 `CHAN-01` 明确缺失。Mutica Go tests 本轮未运行，目标部署 Redis 配置未实测。见 [worker 签核](evidence/T09-WORKER-SIGNOFF-2026-11-29.md)。 | CHAN-01 |
| 551 | `wecomRelayOutbound.Start(relayCtx)` | 启动企业微信 relay outbound dispatcher；Mutica 的 Redis claim、startup replay 去重、lease handoff 重试、顺序投递和 bounded drain 有测试源码；AgentFlow 不以其他渠道的 DB ledger 代替 WeCom。见 [worker 签核](evidence/T09-WORKER-SIGNOFF-2026-11-29.md) | CHAN-01 |
| 556 | `relay.Start(relayCtx)` | 启动被选中的 legacy、dual 或 sharded realtime relay；当前冻结部署为单实例，Redis 多副本 fanout 记为架构有意差异；各业务事件仍在 CHAT/ISS/INB/TEAM 叶项验 ACL、cursor/replay 与撤权。Mutica Go tests 和真实 Redis 配置本轮未实跑。见 [worker 签核](evidence/T09-WORKER-SIGNOFF-2026-11-29.md) | RTIME-01 cross-reference |
| `server/cmd/server/main.go:589–590` | `analytics.NewFromEnv()` | 配置 `POSTHOG_API_KEY` 后创建 PostHog client 与 flush worker；未配置时 no-op | ANALYTICS-01 |
| `server/cmd/server/router.go:692–705` | Lark config/installation backfill | router 初始化时对已安装配置做兼容回填 | CHAN-01 |
| 724 | runRuntimeSweeper | 重连宽限和失联处理 | AG-02 / ISS-08 |
| 731 | starterkit.SweepAll | 初始化或补齐工作区默认数据 | ONB-01 / WSP-01 |
| 733 | telemetryWorker.Run | `DO_NOT_TRACK` 未设为 `1/true` 时启动；禁用时不构造 collector/HTTP client | INSTANCE-TELEMETRY-01 · config-gated |
| 735 | runDelegatedFailureRecoverySweeper | 委派失败恢复 | DMN-05 / ISS-04 / AUTO-04 |
| 738 | runBarrierSweeper | 父子任务屏障推进 | ISS-04 / ISS-06 |
| 742 | runLivenessSweeper | 任务存活、超时、线程等待通知与有限默认裁决 | ISS-04 / ISS-08 / HITL-01 |
| 746 | runRuntimeGCSweeper | 执行器资源回收和检查 | DMN-05 / ISS-08 |
| 749 | runSourceContextSweeper | 清理未提交附件对象意图、过期来源快照；独立限时 worker | SCX-01 |
| 750 | heartbeatScheduler.Run | Agent 心跳计划 | AG-02 · Agent heartbeat |
| 751 | runAutopilotFailureMonitor | 自动化故障监控和熔断 | AUTO-04 |
| 753 | runAutopilotQuotaReconciler | QuotaEnabled 时运行 | AUTO-04 / BILL-01 |
| 755–757 | runDBStatsLogger | 主库和条件启用的只读副本统计 | 部署观测候选 |
| 760–763 | WebhookDeliveryWorker、SeatCapacityWorker | 仅相关 worker 已配置时启动 | AUTO-04 / BILL-01 |
| 766 | TelegramOutbound.Start | 仅已配置 Telegram 投递器 | CHAN-01 |
| 770 | PRRefresh.Start | PR 刷新与缓存维护 | SCM-01 |
| 780 | ChannelSupervisor.Run | 渠道连接与租约，有 supervisor 时启动 | CHAN-01 |
| 788 | ChannelMediaReconciler.Run | 渠道媒体对账，有 reconciler 时启动 | CHAN-01 |
| 806 | TaskUsageHourlyJob | 用量定时聚合 | OBS-01 |
| 815 | AutopilotScheduleDispatchJob | 自动化定时派发 | AUTO-02 / AUTO-03 / AUTO-04 / PRO-04 |
| 820 | PluginHookScheduleDispatchJob | 插件定时钩子派发 | PLG-HOOK-01 |
| 827–855 | 指标、维护、profiling 和主服务监听器 | 指标及维护监听器条件启用 | deployment health / operations only |
| `server/cmd/server/router.go:1282–1300` | `NewPluginEventDispatcher` | router 构造时启动插件事件 dispatch worker 和 sweep loop，不经 `main.go` worker 清单 | PLG-HOOK-01 |

其他监听器的已知路由位置：`server/cmd/server/main.go:724–855` 启动主服务、metrics、maintenance、profiling 和 workers；`server/internal/metrics/server.go` 是独立 metrics listener；`server/internal/maintenance/http.go` 包含维护 job 创建、读取、控制和配置；`server/internal/profiling/server.go` 包含 pprof，归部署诊断。这些入口均需和主 HTTP 注册分开追踪。

维护 listener 不是 `router.go` 注册项，不计入上方 460 条主 HTTP 方法/路径记录；固定 SHA 的源码另有以下 7 条仅绑定 `127.0.0.1`、由 `MAINTENANCE_PORT` 可选启用的路由。它们由 `maintenance` CLI 驱动，不是普通 Web 页面入口。源码核对表明当前只注册 `issue_status_category` 数据迁移 processor，属 PostgreSQL 运维/迁移工具，按 `MAINT-OPS-01` 单独记录为自托管 AgentFlow 应用功能范围外；部署核对仍需确认 listener 未意外暴露。

| 方法 | 路径 | 处理器行为 | 候选归属 |
|---|---|---|---|
| POST | `/maintenance/jobs` | 创建带幂等键的维护任务 | MAINT-OPS-01 |
| GET | `/maintenance/jobs/{id}` | 读取任务状态和进度 | MAINT-OPS-01 |
| POST | `/maintenance/jobs/{id}/advance` | 推进任务一步 | MAINT-OPS-01 |
| POST | `/maintenance/jobs/{id}/pause` | 暂停任务 | MAINT-OPS-01 |
| POST | `/maintenance/jobs/{id}/resume` | 恢复任务 | MAINT-OPS-01 |
| POST | `/maintenance/jobs/{id}/cancel` | 取消任务 | MAINT-OPS-01 |
| POST | `/maintenance/jobs/{id}/configure` | 更新任务选项 | MAINT-OPS-01 |

`server/internal/profiling/server.go` 的 pprof listener 只作为诊断/部署入口核对，不计用户功能；确认其关闭态和绑定范围，不把诊断端点误算成产品功能。

### CLI daemon 本地 listener 与执行期 broker

这些不是 `router.go` 的公开 HTTP API，但会实际监听本机端口，必须与 CLI root 命令分开列出：

| 源码锚点 | 监听/调用入口 | 作用与边界 | 叶项映射 |
|---|---|---|---|
| `server/cmd/multica/cmd_auth.go:249–290` | CLI browser OAuth callback ephemeral listener | 浏览器登录回调仅绑定 loopback/临时端口；核对 state、监听生命周期、失败/取消与后续 PAT/profile 保存 | AUTH-CLI-01 |
| `server/internal/daemon/health.go:93–101,399–418`; start `daemon.go:2071–2083,2133–2142` | daemon local `/health`、`/shutdown`、`/repo/checkout` | CLI daemon 生命周期、健康检查与本机 checkout 控制面；检查绑定地址、鉴权、关闭和 checkout 路径限制 | DMN-01 / DMN-02 / PRO-03 |
| `server/internal/daemon/plugin_hook_mcp.go:74–124` | task-scoped plugin-hook MCP ephemeral loopback listener | 向实际运行时提供经授权的插件 hook MCP 工具；检查端口生命周期、来源校验、grant 撤销与 run 收尾 | PLG-HOOK-01 / PLG-MCP-01 / ISS-04 |
| `server/internal/daemon/remote_mcp_broker.go:55–75,112–150` | Remote MCP ephemeral loopback listener | 在受控 CLI 执行期间转发 Remote MCP 请求；检查 tool grant、task/run scope、取消及 listener 清理 | PLG-MCP-01 / ISS-04 |

## 权限、开关与状态索引

| 源码锚点 | 已确认入口边界 | 下一条盘点 |
|---|---|---|
| router.go 1498、1561、1574 | daemon、插件 bearer 和登录后的插件桥分别注册 | 逐类补凭据类型、资源归属、过期/撤权和拒绝条件 |
| router.go 1637–1832 | 工作区成员、owner/admin 以及 owner-only 删除分组 | 展开到各 HTTP 行，补 handler 内的对象级权限 |
| router.go 1919–1958 | 云计费与订阅路由；订阅读和写使用不同工作区门禁 | 验功能开关、云代理依赖与关闭时响应，记录产品范围裁定 |
| router.go 1199、1874–1879 | Composio 有工具开关和连接生命周期 | 核对可选用途及关闭后的登录/使用行为，确定独立叶项 |
| router.go 2303–2317 | 云运行时服务、健康、节点和生命周期代理；处理器测试确认自托管未配置代理时返回 403 | 将本地 daemon 与云运行时能力分开裁定 |
| server/internal/issuestatus/issuestatus.go | 七个内置任务状态，四个生命周期类别，目录支持归档状态拒绝 | 映射 ISS-02 / ISS-06 的状态转换、角色拒绝和派发影响 |
| server/pkg/db/queries/runtime.sql、server/internal/service/task.go | 已派发或执行中失联、离线延期重试与终态写入 | 按 ISS-04 / ISS-08 拆分领取前、执行中、已持久化输出三个时点 |

## 需要独立判定的行为

以下行为已拆成候选叶项或明确交叉引用。47 条候选输入已按 [归并决议](CANDIDATE-LEAVES.md) 映射到冻结的 80 个最终叶项；不能把入口数或候选行数直接加为分母。

| 候选行为 | Mutica 入口或来源 | 独立通过标准 |
|---|---|---|
| 登录、会话刷新和 CLI 授权 | `/auth/*`、`/api/auth/refresh`、`/api/cli-token` | AUTH-LOGIN-01 / AUTH-SESSION-01 / AUTH-CLI-01；`/api/cli-token` 返回会话 JWT 供 CLI 换取 PAT，`USER-02` 验 PAT 生命周期 |
| 工作区运行时配置 | `/api/workspaces/{id}/runtime-profiles`、daemon 配置读取 | RTP-01 |
| 执行器关联和移除 | `/api/daemon/*`、`/api/runtimes/*` | RT-01 |
| 任务快捷操作定义、预览和执行 | settings quick-actions、issue run/render handlers | QACT-01 / QACT-02；配置生命周期与任务副作用分别验 |
| 个人任务视图栏条目隐藏/排序偏好 | `/api/issue-view-preferences` | VIEW-PREF-01；与命名/共享 view 定义分开验 |
| Web 部署主机本地目录浏览 | `/api/workspaces/{id}/local-dirs` | DIR-01；与 PRO-03 目录资源绑定/执行分开验 |
| 聊天队列管理 | pending-task、queued-tasks、prioritize | 浏览器和 MySQL 核对队列可见、优先级、清空、重复请求和已领取消息。 |
| 停止后恢复聊天草稿 | draft-restores | 用真实会话验证生成、读取、一次性消费和私人会话隔离。 |
| 任务线程人工等待与恢复 | issue comment wait markers、`runLivenessSweeper`、owner 通知/后续 member 评论 | HITL-01；与 `in_review` barrier、插件 MCP grant 分开核验等待、通知、回应、恢复和有限默认裁决。 |
| 对话 Agent 置顶和快捷操作 | chat pinned-agents、chat quick-actions、全局 quick-actions | 验独立于会话置顶的保存、读取、刷新、删除和权限。 |
| 会话与渠道的历史关联 | `/api/chat/history`、`/api/chat/thread` | 按渠道核对身份绑定变化、历史查询与撤权之后的访问。 |
| 任务附件能力链接 | 签名下载、普通下载及网页预览 | 核对上传、预览和删除，过期或已撤权时不可取得附件内容。 |
| 评论回应与任务回应 | reaction handlers；现有 ISS-07 | 正反用例分开验证成员及 Agent、追加/撤回、实时事件和撤权。 |
| 子树订阅 | subscriber handlers；现有 ISS-07 | 核对子树继承、退订、通知行为与子任务权限变化。 |
| Composio 连接 | 连接初始化、回调、工具目录与撤销 | 范围裁定后验服务开关、授权主体、连接撤销及 Agent 工具可见范围。 |
| 外部增长与部署服务 | 云计费、云运行时、联系销售、候补名单、feedback、client usage、client analytics、self-host instance telemetry、维护后台 | 云服务和营销按 self-host 范围检查关闭态；FEEDBACK-01、TELEMETRY-01、INSTANCE-TELEMETRY-01 已进入 partial；ANALYTICS-01 仍缺 SDK/配置/数据管线；维护 HTTP 已裁定为内部迁移运维工具，部署只验默认关闭/loopback。 |

**当前盘点状态（未封口）**。HTTP 表有 460 条方法/路径记录、Web 索引有 50 个页面/路由文件及 1 个客户端 analytics 模块入口、后台启动表有 23 个启动组、Mutica CLI 注册 21 个根命令，且已登记 9 个独立 Go 可执行入口；另有 7 条 loopback maintenance 路由单独核对。`python scripts/check_mutica_entrypoint_index.py` 可复核 HTTP/Web/CLI/后台行数、映射非空和已登记叶项 ID 引用；当前通过。它只验证索引内部结构，不证明固定版本源码入口无漏扫，也不证明行为覆盖或验收。候选叶项见 [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)；产品范围和条件开关见 [SCOPE.md](SCOPE.md)。尚未完成 AgentFlow 双边实现/权限对照、叶项消重及部分 handler、worker、部署命令实际发布清单的行为核验；这些是盘点工作，不等于通过。

## AgentFlow 对话队列读取实现（2026-11-27）

| AgentFlow 入口 | 实现位置 | 权限/行为 | 验收状态 |
|---|---|---|---|
| `GET /api/chat/conversations/{conversation_id}/pending-runs` | `backend/routes/chat_api.py::get_conversation_pending_runs` | 仅会话 owner + 当前 workspace；返回 active head（状态、等待原因、消息 ID 和正文）及 FIFO queued follow-up。正文只在私有会话快照中返回。 | `tests.test_chat_queue` 覆盖 owner、FIFO、running head 和消息正文。 |
| `DELETE /api/chat/conversations/{conversation_id}/pending-runs` | `backend/routes/chat_api.py::clear_conversation_pending_runs` | owner 的未归档 Web 会话；保留 active head 或最高优先 queued head，取消剩余 queued 项并删除消息，保留 cancelled ChatRun 审计。 | `tests.test_chat_queue` 覆盖 active/unclaimed head、外键/审计、foreign owner；离线 Chromium 核验清空后的持久读取。 |
| `GET /api/chat/pending-runs?offset&limit` | `backend/routes/chat_api.py::list_pending_chat_runs` | 当前用户与 workspace 范围，按 Agent 可见性过滤；只返回 run/conversation ID、状态、时间，不返回消息正文。服务端 offset/limit 分页。 | `tests.test_chat_queue` 覆盖最小字段、分页、跨用户和 Agent 可见性。 |
| `GET /api/chat/pending-runs/has-any` | `backend/routes/chat_api.py::has_pending_chat_runs` | 与摘要列表同一 ACL 的 EXISTS 查询。 | `tests.test_chat_queue` 覆盖有队列、无队列及跨 owner。 |
| `POST /api/chat/runs/{run_id}/prioritize` | `backend/routes/chat_api.py::prioritize_chat_run` | 仅会话 owner 可把尚未领取的 Web follow-up 设为下一条，并同时请求停止当前运行；inactive/stale/cross-owner 返回冲突/404。 | `tests.test_chat_queue` 覆盖优先级落库、停止请求、worker 优先领取和 foreign owner 404。 |
| 对话中心 UI | `frontend/src/pages/ConversationCenter.tsx`、`frontend/src/components/chat/ChatPendingRuns.tsx` | 当前会话显示队列头和后续；正文已在消息记录时不重复显示。左侧可折叠 workspace pending panel 使用 server pagination；旧 scope 响应会被丢弃。 | Vitest、typecheck、lint、build 通过；隔离 MySQL + Chromium offline/online 均通过专项队列 UI 流程。 |

自托管部署剖面已有源码依据。Cloud runtime 与 billing 在未配置 cloud proxy 时为 403，workspace subscription flag 默认关闭；按 [SCOPE.md](SCOPE.md) 作为当前自托管目标的 not-a-feature 候选，并保留关闭态部署检查。Contact sales、cloud waitlist、官网营销页与 favicon 同样标记范围排除候选。Composio 仍是可配置自托管集成；FEEDBACK-01 已对齐范围内 API/UI；客户端 TELEMETRY-01 与部署级 INSTANCE-TELEMETRY-01 均为 partial；客户端 ANALYTICS-01 仍为 AgentFlow 源码 missing，按候选清单继续验。


## AgentFlow self-host instance telemetry 实现（2026-11-28）

| AgentFlow 入口 | 实现位置 | 行为与权限/副作用边界 | 验收证据 |
|---|---|---|---|
| FastAPI lifespan worker | backend/main.py::lifespan; backend/services/instance_telemetry.py::InstanceTelemetryWorker | 缺省启用；DO_NOT_TRACK=1/true 时在创建 MySQL collector 和 HTTP sender 前返回；使用 MySQL lease 选主。 | tests.test_instance_telemetry 覆盖关闭零构造、daily scheduling、durable retry 与每日成功去重。 |
| MySQL pending snapshot | backend/models/instance_telemetry.py; migrations 175–176 | singleton deployment UUID、日期、allowlisted body、重试时间/次数；不存 workspace/user/runtime identifier。 | migration discipline 对迁移幂等复跑；worker 测试校验持久 body 重试不变。 |
| First-party delivery | backend/services/instance_telemetry.py::FixedEndpointSender | 固定 HTTPS endpoint；5 秒 timeout、不跟随 redirect；HTTP 202 成功，429/5xx/网络错误有限退避；日志不写事件或身份。 | mock HTTP transport 验证固定 URL/no redirect；未向真实 receiver 发送测试 payload。部署在线投递与多进程故障切换仍待 T19。 |
