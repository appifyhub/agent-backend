# Proposal

## Why

Today, choosing whose tools to use or which chat to notify can mean replacing the DI invoker. An alert owner, a CLI caller and a notification recipient have different roles; services should not need to impersonate one to work with another.

## What Changes

- **BREAKING (internal):** replace invoker fields, mutating identity injections and mixed-purpose DI cloning with typed invocation and target scopes. Keep verified authentication facts in the invocation, distinct from its actor bindings and the target. Migrate every caller; no compatibility layer.
- Support partial overrides, explicit clearing, eager resolution of supplied identities, reuse of domain snapshots, and explicit refresh and DB connection release.
- Distinguish conversational versus direct work and identify the client independently of transport. Let agent tool exposure use those facts without changing current defaults.
- Preserve existing permissions, payer and sponsorship rules, notification routing and worker session isolation. In particular, scheduled alerts remain the owner's responsibility, never the platform's.

## Capabilities

### New Capabilities

- `execution-context`: how an invocation identifies its origin, authorizes work on targets and carries scoped inputs across services and workers.

### Modified Capabilities

None. This replaces internal wiring; it does not introduce a new public API or change the generation contract.

## Impact

Affects DI, HTTP and webhook ingress, chat bursts and background workers, controllers, authorization, delivery SDKs, accounting, model resolution, agent tool binding and their test infrastructure. No storage migration or client changes are intended. Future CLI/native/GitHub conversations, MCP entry points, new tools and per-action model or tool overrides are outside this change.
