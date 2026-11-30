# Proposal

## Why

CLI notifications can deliver text to a chat, but cannot deliver the local files the text describes. A before-and-after comparison should arrive as two photos with one caption, using the same backend delivery mechanisms the chat already uses.

## What Changes

- Accept multipart uploads on the existing CLI notification routes with ordered `attachments`, a required string `message` (empty for no caption), and the existing `platform` selector where applicable. Keep JSON text notifications unchanged.
- Resolve and authorize the destination once. Check upload limits, supported types and delivery credits before sending the first item.
- Use backend file detection, including image signatures, rather than trusting a filename or client MIME declaration. Use the existing single-photo sender for supported photos and the existing document sender for supported files. Do not add formats, platform transports, albums, or photo-plus-document duplicates.
- Store and deliver attachments in order. Apply the caption to the first item only, without a separate text message. Keep existing message recording and delivery charging.
- On a delivery failure, stop before sending later items and distinguish confirmed deliveries from the failed or unconfirmed item. A partial send is not an atomic failure the CLI can safely replay.

## Capabilities

### New Capabilities

- `cli-notification-attachments`: Authorized, ordered delivery of CLI uploads as captioned chat media using existing backend senders.

### Modified Capabilities

## Impact

Affects the CLI notification routes and OpenAPI contract, `CliNotifyService`, attachment ingestion, and dispatch to the Telegram and WhatsApp SDKs. `ChatAttachmentService.save` already accepts a file path, and the platform-specific senders accept stored attachments; uploads need not be downloaded again through the URL-based preparation helper. The matching `agent-cli` change is `add-notify-attachments`.
