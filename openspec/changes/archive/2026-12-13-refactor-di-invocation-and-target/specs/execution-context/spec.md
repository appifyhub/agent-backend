# Execution context

## Purpose

Identify how work started and what it acts on without changing the caller, permissions or responsibility for costs when a service switches targets.

## ADDED Requirements

### Requirement: Invocation describes the interaction
Every invocation SHALL identify its interaction mode (direct or chat) and client/source independently of transport, operation and destination. The initiating user and originating chat SHALL be optional. Deferred work SHALL retain the invocation facts relevant to the action it continues.

#### Scenario: Direct notification to a chat
- **WHEN** a CLI caller requests delivery to a chat
- **THEN** the mode remains direct and the client remains CLI, with no originating chat; the destination determines the delivery platform.

#### Scenario: Multiple authors in a webhook
- **WHEN** a webhook includes messages from different users or chats
- **THEN** each message and its deferred processing use that message's author and originating chat, not those of another message in the batch.

### Requirement: Derived scopes isolate changes
A service SHALL be able to override only named fields of the invocation or target in a derived scope. Omission SHALL inherit, explicit null SHALL clear an optional field, and required fields SHALL NOT accept null. The parent and siblings SHALL remain unchanged. Changing either invocation identity SHALL invalidate its derived membership.

#### Scenario: Switch only the target user
- **WHEN** a service selects Bob on a child of a scope targeting Alice and chat A
- **THEN** the child targets Bob and chat A; its caller, auth and parent target remain unchanged.

#### Scenario: Clear bindings
- **WHEN** the caller clears the whole target
- **THEN** the target remains available with neither user nor chat bound, and the invocation is unchanged.
- **WHEN** the caller clears invocation bindings instead
- **THEN** initiating user, chat and membership are absent, while mode, client, auth and target are retained.

### Requirement: Resolution produces values or throws
Supplied identity IDs SHALL be resolved when binding the scope. Malformed or unknown IDs SHALL raise the corresponding structured error immediately, not become absent values, stored errors or internal dependency failures. A supplied domain object or unchanged snapshot SHALL be reusable without a new lookup.

#### Scenario: Unknown target
- **WHEN** a caller supplies a well-formed target ID which does not exist
- **THEN** derivation raises the appropriate not-found error and returns no child; the original scope remains usable.

#### Scenario: Binding without a database session
- **WHEN** a caller binds or refreshes a scope that requires a storage lookup but has not attached a database session
- **THEN** DI raises the missing database session error without opening a session implicitly.

### Requirement: Invocation membership is resolved when bound
When a complete initiator/origin pair is first bound, changes or is explicitly refreshed, DI SHALL look up membership without writing. Reading the context SHALL NOT query storage. An unchanged pair SHALL reuse its membership result, including absence, and the target SHALL NOT require a membership.

#### Scenario: An initiator has no membership
- **WHEN** scope binding finds no membership for the initiator and origin
- **THEN** reading the context or changing only the target reuses the absent result without querying membership again.

### Requirement: Refresh and release are explicit
Derivation SHALL neither refresh unchanged snapshots nor end a shared transaction by default. An explicit refresh SHALL reload the resulting identities, not the replaced ones. Explicit release SHALL end the current transaction without committing it, return its connection if held, and leave the session and domain snapshots reusable. Independent concurrent workers SHALL NOT share a session.

#### Scenario: Derive during an unfinished write
- **WHEN** a service changes target between two writes in the same transaction without requesting release
- **THEN** both writes can still commit together.

#### Scenario: Refresh and release together
- **WHEN** a service selects a new target and explicitly requests refresh and release
- **THEN** the resulting bindings are resolved from current storage, the connection is released after resolution, and a later read can use the same session again.

### Requirement: Authorization follows the caller and operation
The invocation SHALL carry any verified authentication facts separately from its actor bindings and the target. Derivation, clearing and refresh SHALL preserve those facts and SHALL NOT convey permission. Services SHALL apply the existing operation-specific authorization and revocation rules; the context provider SHALL NOT authorize, synchronize membership, charge accounts or perform other business operations.

#### Scenario: Authenticated user targets another account
- **WHEN** an authenticated caller selects another account for a self-only settings operation
- **THEN** the account selection does not authorize access and the operation remains forbidden.

### Requirement: Targets do not redefine payment responsibility
Changing target SHALL preserve the operation's existing usage attribution, credential selection, payer and delivery rules. Scheduled alerts SHALL run on behalf of their stored owner, never at the platform's expense because the trigger is a timer. Existing sponsor arrangements SHALL remain effective without making the sponsor the caller.

#### Scenario: Scheduled alert delivery
- **WHEN** a scheduled check processes an alert
- **THEN** the background agent remains the batch initiator; within each alert, its stored owner is the initiator and its chat is the origin. Delivery targets that chat with no target user. Lookup and announcement retain the owner's applicable tool and payment rules, and delivery retains the existing owner charge.

### Requirement: Preserve tool availability and model selection
The agent tool library SHALL be able to use invocation, target and authorization facts without granting new permissions. Existing tool exposure, model selection, compatibility checks and credential access rules SHALL be preserved.

#### Scenario: An existing chat continues
- **WHEN** an existing chat invocation runs with the same account preferences and credentials
- **THEN** the agent exposes the same tools and selects the same models as before the DI cutover.
