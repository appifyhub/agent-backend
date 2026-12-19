# Design

## Context

The nine calls in seven modules use three distinct lookup contracts. In particular, Telegram's user ID and stored private chat ID are not interchangeable. See [the proposal](proposal.md) for the ownership decision.

## Goals / Non-Goals

**Goals:** Return the same `ChatConfig`, `None` or structured error for the same recipient, platform, history and time. Use the caller's existing DI scope.

**Non-Goals:** No CRUD facade, destination caching, session management, access checks, SDK calls or billing logic in the service. Leave unrelated direct repository consumers alone.

## Decisions

### One service, three contracts

Add `ChatConfigService` in `src/features/chat/config/chat_config_service.py`, registered like `ChatMembershipService` as a lazy dependency on each DI instance. Keep the existing method names, dropping only the `di` argument. A repository alone would have to own platform policy and message history; a second resolver would split a small, cohesive set of operations.

- `find_private_chat(user, chat_type)` uses integration `resolve_external_id` (Telegram user ID or WhatsApp user ID) and looks up the external ID and platform together. Missing identity, missing row or a non-private chat returns `None`. No activity check applies, including for explicitly selected WhatsApp.
- `require_platform_chat(platform_chat_id, chat_type)` uses the supplied ID as-is. It does not filter on privacy. A miss raises `NotFoundError` with `CHAT_CONFIG_NOT_FOUND` and the existing message. Keep `resolve_private_chat_id` and missing-ID handling at the call sites, including the command processor's `"-1"` fallback.
- `resolve_best_notification_chat(user)` considers only private chats. A private service method queries `ChatMessageRepository.get_latest_by_chat(chat.chat_id, limit = 1, author_id = user.id)` for the user's latest non-temporary message in each chat, avoiding magic-number limits and unnecessary row scans. Keep the 24-hour duration in `integration_config.py`. WhatsApp qualifies only when that message is less than 24 hours old. It wins if Telegram has no qualifying user timestamp or WhatsApp's timestamp is newer. Otherwise return Telegram, even without activity, or `None` if unavailable. Telegram has no age limit and wins ties.

### Callers retain delivery decisions

| Callers | Contract to preserve |
| --- | --- |
| `CliNotifyService` | Explicit platform uses private lookup without fallback; omitted platform uses automatic selection. Keep CLI validation and `NO_PRIVATE_CHAT`. |
| `CliAccessService` | Automatically select for the initiator; skip the device alert if unavailable. |
| `PurchaseService` | Resolve for the purchaser on the refreshed purchaser scope, not the agent's tool scope. Keep the existing missing-chat error handling. |
| `CreditTransferService` | Resolve separately for the supplied sender or receiver; skip an unavailable destination. The initiator remains the delivery payer. |
| `ChatAgent`, `CommandProcessor`, `llm_tool_library` (settings and help) | Require the supplied platform chat on the origin platform and retain each caller's fallback or error response. |

Callers continue to bind the destination with `with_target`, pass the chat explicitly to `PlatformBotSDK`, and own preflight, session release and notification handling. Inferring the recipient from DI would misroute transfers.

## Risks / Trade-offs

- Combining lookup paths could change the Telegram ID source or reject explicitly selected WhatsApp chats → retain distinct entry points and verify with differing IDs and stale activity.
- Moving only some consumers could leave duplicate selection policies → migrate production and test callers together and remove the old functions without aliases.

## Migration Plan

Ship one code change. No data migration or client coordination is needed. Roll back by reverting the change as a unit.
