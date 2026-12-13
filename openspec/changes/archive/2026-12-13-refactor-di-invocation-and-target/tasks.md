# Tasks

## Review protocol

Work in the order below. “Write paths” are producers that set, derive or propagate DI context, target and auth; “read paths” are consumers of those values. This is not a split by HTTP verb or by database reads/writes. A GET handler can produce the context a service later consumes.

Stop after the data definitions for owner review. For DI integration and each subsequent module or feature slice: present the production code and stop. Only after explicit code approval, update or run that slice's tests, report results, and stop before the next slice. Do not treat approval of one module as approval of the remaining phase. The verification criteria below apply after approval, not before it.

## 1. Data definitions only

- [x] 1.1 Define invocation context, target, auth and their necessary supporting types in `src/di/`. Present the fields, types and optionality for review. Do not wire DI, change callers or write tests in this milestone.

## 2. Integrate the types into DI

- [x] 2.1 Wire non-null `InteractionContext` and `InteractionTarget` at DI construction and expose `context` and `target`. Use an empty target by default and a temporary context default during migration. Implement typed partial derivation, clearing, eager identity and membership lookup, refresh and explicit connection release. Leave production call sites alone. Stop for code approval.
- [x] 2.2 After approval, update test DI provisioning/interception as needed and verify omission vs. clearing, empty target defaults, parent/sibling isolation, preserved invocation auth, immediate lookup errors including a missing session, eager membership lookup and reuse of absence, snapshot reuse/refresh and shared transaction survival/release.

## 3. Migrate write paths — one producer slice per review

- [x] 3.1 Bind invocations, targets and verified auth at web/API and CLI entry points. Review web JWT producers as one batch and CLI producers separately. After each approval verify caller vs. path identity, credential scope and direct mode; resolve recipients or merge partners in the owning flow rather than treating the URL's authorizing account as the destination.
- [x] 3.2 Bind Telegram and WhatsApp message contexts, then propagate them into deferred bursts and media workers. Review each integration separately; after approval verify per-message author/chat, preserved origin and fresh worker sessions.
- [x] 3.3 Bind internal jobs and external webhooks, and replace scope derivations in alerts, purchases/transfers, CLI delivery and announcements, one feature at a time. After each approval verify the initiator, origin and destination for each operation and preserve verified auth when deriving a scope.
  - Scheduled alerts and the Gumroad webhook now bind invocation context. Alert evaluation uses the alert owner's context without a delivery target; notification binds the alert chat as the target without changing the owner. Purchases, transfers, CLI notifications and developer announcements now bind their resolved delivery chats.
  - Gumroad, release notifications, scheduled alerts and cleanup share the `integration` client and start with the persisted background agent and no origin chat. They record `static_api_key` only when a key is verified. Gumroad verifies its own key when required; the other three verify the internal API key. The purchase record, not the webhook initiator, determines whose credits change.

## 4. Migrate read paths — one consumer slice per review

- [x] 4.1 Replace legacy reads in settings, attachment access, CLI access/notify, profile linking and other authorization/controller paths by module. After each approval verify existing self-only, resource-scoped, admin or revocation behavior as applicable.
  - Start with settings, then review attachment access, CLI access/notify and profile linking separately. Verify that only a member can issue a signed attachment link, redemption binds the issuer rather than the downloader, the link remains usable until expiry even if the issuer leaves the chat, and private downloads still require current membership.
  - Profile linking: authorize the original requester, then issue the replacement settings link for the surviving user, preserving the verified JWT platform without creating an origin chat. For both requester-survives and requester-is-merged cases, verify the URL user ID and decoded JWT `sub` equal the surviving ID and the platform claim is unchanged.
- [x] 4.2 Replace origin/destination reads in chat, SDK delivery, worker notifications and announcements by feature. After approval verify the actual destination selects the platform and a direct notification does not become an agent conversation.
  - **Delivery routing implemented and verified:** callers bind the resolved destination `ChatConfig` and pass it explicitly to `PlatformBotSDK`, including reactions and actions. Lower-level platform API calls use the external ID. WhatsApp sends charge immediately after the message is stored, not from the storage helper.
  - `MessageBurstService` binds the default reply target from the stored message chat before constructing the agent. Progress, social cards and media workers reuse that target; private or other destinations get a delivery-only child. Retargeting must not overwrite the origin or change the payer.
  - Finish the remaining chat and announcement origin/initiator reads in this milestone; the delivery SDK cutover does not mean all legacy context readers are gone. Keep chat lookup helpers in integrations; moving them to a possible chat configuration service is tracked separately in [#455](https://github.com/appifyhub/agent-backend/issues/455).
- [x] 4.3 Replace accounting and tool-account reads in alert evaluation/delivery, usage, spending, purchases, sponsorship and transfers by feature. After approval verify alert owner attribution, sponsor-aware tool billing, delivery charges, purchase credential selection and transfer ledger behavior in their respective modules.
  - Preserve release copywriting attribution before retiring its per-chat clone: the default summary has no usage chat, and a per-chat translation records usage against that destination. Do not bind a broadcast destination as the origin merely to supply the usage chat.
- [x] 4.4 Replace remaining legacy consumers, including agent preferences, membership and tool selection. Review by module; after approval check unchanged defaults and confirm each former invoker read now uses the intended role.

## 5. Finish the cutover

- [x] 5.1 Complete context-aware agent tool exposure. After approval verify existing chat tool exposure, model selection and credential checks are unchanged.
- [x] 5.2 At cutover, rename the existing `invoker_id` and `invoker_chat_id` constructor inputs to `initiator_id` and `origin_chat_id` and migrate callers in the same change. Require an explicit `InteractionContext` and remove the legacy-only lazy lookup branch. Keep object precedence: resolve an ID only when the corresponding context object is absent. Remove invoker accessors and injectors, the temporary derivation bridge, mixed-purpose clone, rollback helper and temporary context default. Replace the temporary `with_session()` forwarding wrapper with direct session-bound child construction that preserves snapshots and interceptor policy without querying or taking session ownership. After approval finish test fixtures and check for obsolete references in production, jobs, tests and examples. Leave no compatibility layer.
  - Migrate every remaining `invoker` reference outside OpenSpec, including API variables and logs, authorization and prompt arguments, CLI notifications, comments, examples, API documentation, test helpers and test names. Use initiator, origin, membership or target according to the role. Check case-insensitively after migrating the tests.
  - Remove `DI.require_invoker_chat_type()` and `DI.invoker_chat_type` once remaining callers read the type from the resolved origin or target chat, according to which role they need. Do not retain a DI chat-type resolver.
  - **Scheduled price alerts are the reference case.** The background agent initiates the batch. If Alice created an alert in Markets, both price evaluation and notification run with Alice as `context.initiator` and Markets as `context.origin`, matching the former invoker and invoker chat. Delivery also sets `target.chat` to Markets; `target.user` is empty. The next owner's alert derives from the batch, not from Alice's scope.
  - When retiring legacy readers, preserve owner-keyed price reuse and sponsor-aware tool billing. Verify that delivery preflight and the post-send charge use the current alert's owner even when announcement text is reused from another owner's alert. No public alert-service scoping API is needed.
- [x] 5.3 Run final offline integration checks for CLI delivery and scheduled alerts, affected pytest modules, Ruff and spacing checks. Confirm public payloads and persisted accounting semantics remain unchanged.
