# Self-host instance telemetry

AgentFlow self-host deployments send one deployment-level aggregate snapshot per UTC day to the fixed first-party endpoint `https://telemetry.multica.ai/v1/telemetry/events`. It is enabled by default to match the fixed Mutica self-host contract. Set `DO_NOT_TRACK=1` or `DO_NOT_TRACK=true` (case-insensitive, surrounding whitespace ignored) in the backend environment to disable it. Other values leave it enabled.

The event contains a random deployment UUID, UTC snapshot time, normalized server version, coarse buckets for workspace/member/Agent/active runtime counts, and counts of task runs started/completed/failed/cancelled in the previous 24 hours. It does not include workspace IDs/names, user IDs/names/emails, project or task content, runtime credentials, request metadata, or memory/chat content. The payload is capped at 16 KiB.

The event is collected locally in MySQL. A singleton MySQL row persists the deployment UUID and pending snapshot for retry; multiple backend processes coordinate through a MySQL lease. Failed sends retry with bounded backoff. The fixed HTTPS sender has a five-second timeout, does not follow redirects, and never logs request/response bodies or identifiers. A pending snapshot has no workspace reference, so deleting a workspace does not alter it; it is cleared after successful delivery or when its UTC day expires. Database operators can remove `instance_telemetry_state` to reset the deployment identity and pending state.

This channel is separate from per-user Web client activity registration (`TELEMETRY-01`) and from optional product analytics (`ANALYTICS-01`).

## Optional client product analytics

The browser PostHog SDK is inert unless the backend has `POSTHOG_API_KEY` configured. The public project key and `POSTHOG_HOST` are exposed through `/api/config`; never put a PostHog private/API secret in either field. `ANALYTICS_DISABLED=true` overrides the key and disables initialization. The default host is `https://us.i.posthog.com`; deployments may use a compatible self-hosted host. `ANALYTICS_ENVIRONMENT` (fallback `APP_ENV`) is normalized to `production`, `staging`, or `dev`.

When enabled, the client sends only `client_unresponsive`, desktop-only `client_crash` if a desktop shell emits it, and `$exception`; no automatic pageviews, clicks, heatmaps, session recordings, or surveys are enabled. The web client currently emits long-task unresponsive signals and captures uncaught or React-boundary exceptions. Exception messages are scrubbed before sending and repeated redacted fingerprints are capped per tab session. Login identifies the user with the configured id/email/name properties; logout or account switching resets the client identity. This optional stream is independent of per-user activity registration and the deployment-level snapshot described above.
