# Proposal

## Why

[Issue #455](https://github.com/appifyhub/agent-backend/issues/455) asks where delivery chat resolution belongs. Choosing a destination combines stored chats, message history and eligibility rules, so it belongs in `ChatConfigService`, not in a persistence repository or a collection of platform helpers.

## What Changes

- Move `find_private_chat`, `require_platform_chat` and `resolve_best_notification_chat` together into `di.chat_config_service` and remove the old helpers.
- Keep platform identity mapping and the WhatsApp window duration in integrations. Keep persistence in the existing repositories.
- Preserve each caller's recipient selection, missing-chat handling, target binding, delivery and billing.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This is a behavior-preserving refactor with no spec delta.

## Impact

The change affects DI, chat configuration, integrations, and seven callers across CLI, accounting and chat, plus their offline tests. No public API, database, dependency or billing changes.
