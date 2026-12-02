# Channel outbound delivery design

## Intent

Make an accepted external-channel message's final Agent reply survive a service restart, including when the CLI runtime was offline at admission. Match the behavior visible in Mutica's persistent channel reply-delivery state machine while preserving AgentFlow's callback identity and privacy boundaries.

## Current behavior and evidence

- AgentFlow persists a callback receipt and a unique `ChatRun`, then synchronously sends the final reply from `routes/channel_api.py`. A queued/offline callback returns 202, but when `chat_queue` later completes that run no channel send is scheduled.
- A process crash after the `ChatRun` becomes terminal but before `adapter.send_message` loses the reply. A provider timeout after accepting a message has an unknown outcome, so retrying the inbound callback cannot safely send again.
- Mutica migration `502_channel_reply_delivery` persists one delivery row per user turn with a lease, phase, send state, provider message ID, and an explicit `unknown` outcome. Its Telegram path marks a send in flight before the provider call and does not resend when the outcome is unknown.

## Goals

- Persist the destination and one outbound delivery intent in the same transaction as callback admission.
- Keep the target encrypted at rest; never persist channel credentials or duplicate reply text in the delivery row.
- Activate the delivery only when the linked `ChatRun` reaches a sendable terminal state.
- Deliver queued external-channel runs after their runtime comes online.
- Use a fenced lease and durable pre-send state so concurrent workers cannot send twice.
- Recover `pending` intents after restart; transition expired `sending` intents to `unknown`, never replay them automatically.
- Revalidate that the conversation is still active, the channel route is still enabled, and the route identity still matches before sending.
- Return the provider message ID when known and expose delivery state on duplicate callback acknowledgements.

## Non-goals

- Exactly-once delivery: the supported provider APIs do not all accept a caller idempotency key. The system must represent uncertainty instead of promising delivery guarantees the provider cannot supply.
- Retrying `unknown` sends automatically or automatically rerunning the Agent.
- Replacing inbound event receipts, ChatRun leases, or channel adapters.
- Adding streaming chunks or an operator-facing manual retry UI in this change.

## Approaches

1. Add outbound fields to `ChannelWebhookReceipt`. This couples inbound deduplication state to a second lifecycle and creates many combined statuses.
2. Add delivery fields to `ChatRun`. This couples Agent execution state to external provider state and complicates non-channel runs.
3. Add a separate `ChannelOutboundDelivery` row uniquely keyed by ChatRun and receipt. **Chosen:** it mirrors Mutica's distinct delivery ledger, allows execution and delivery to have independent state machines, and retains one authoritative row for recovery.

## State and transaction contract

- Admission transaction creates `waiting_for_run` delivery with receipt/run/message/config references, encrypted external destination, and a hash of the channel route configuration.
- ChatRun finalization changes the delivery to `pending` only for completed/failed runs with a persisted deliverable message; cancellation or archived conversation changes it to `cancelled`. This update is in the same transaction as the run's terminal state.
- Worker claim atomically changes `pending` to `sending`, sets a random owner token and lease, and commits before contacting the provider.
- Provider success records `sent`, its message ID, and clears the lease. Any unclassified transport/API error records `unknown`; no automatic resend follows. A worker finding an expired `sending` lease also records `unknown`.
- The synchronous webhook path may claim and deliver its own newly pending row for fast response. The startup worker claims pending rows for recovery and for offline-queued runs. Both paths share the same CAS claim.
- Before send, recheck the conversation is active and still bound, the ChatRun is terminal, and ChannelConfig remains active with the same route fingerprint. If these checks fail, mark `cancelled` without external side effects.

## Invariants

- One callback receipt and one ChatRun can produce at most one delivery row.
- Only a row in `pending` can be claimed for a provider send.
- An expired or ambiguous send is never reset to `pending` automatically.
- The external target is encrypted; secrets and reply content are not copied into the delivery ledger.
- Archiving or revoking the channel route before send cancels pending delivery.
- Repeated inbound callback events never rerun the Agent or create another outbound row.

## Validation

Use disposable MySQL tests for migration, atomic admission, terminal activation, offline completion, parallel claims, crash-after-claim recovery to `unknown`, provider acceptance recorded once, duplicate callbacks, archived-route cancellation, and configuration drift. Exercise a real local HTTP provider stub through the real adapter protocol; no production channel account is used. Run the existing channel callback, chat queue, archive, and migration suites afterward.
