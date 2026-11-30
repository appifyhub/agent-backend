# Design

## Context

`CliNotifyService` resolves a destination and performs delivery preflight before calling the text sender. `ChatAttachmentService.save` accepts a local file path. The Telegram and WhatsApp SDKs already take a stored `ChatAttachment` and optional caption, persist the sent message, charge delivery and associate the attachment with its message ID. In contrast, `PlatformBotSDK.send_photo` and `send_document` start by downloading a URL.

## Goals / Non-Goals

Keep destination resolution, authorization and accounting shared with existing notifications. Do not add platform APIs, albums, conversion formats, a second attachment store, or a public upload endpoint. This is delivery of individual items, not a transaction across chat platforms and the database.

## Decisions

1. **One multipart request to the same destination.** Preserve JSON handling. Multipart repeats `attachments` in order, requires a string `message` (empty for no caption), and accepts `platform` on the user route only.
2. **Bound the upload before dispatch.** Authenticate before reading the body. Use the standard request form parser with file-count and scalar-field limits. After parsing, enforce 20 MiB per file and 100 MiB combined before staging the files. Use client filenames only as basename/type hints.
3. **Archive the original upload.** Resolve upload types from content before filename hints. Save the original file through `ChatAttachmentService.save` without resizing or changing its background.
4. **Finish preflight before the first send.** Validate each file and check the current delivery cost times the number of items without charging or promising a reservation. Attribute the first attachment to the user/device even when the caption text is empty. Let the existing sender handle provider acceptance.
5. **Dispatch stored attachments sequentially.** Pass the stored attachment to the destination SDK's existing photo or document sender. Do not retry an ambiguous provider response as another media type. Each successful item retains its attachment association, message and charge even if a later item fails. Do not hold DB locks during external sends.
6. **Use the existing receipt and error envelope.** Success returns the existing receipt and final balance. A stopped dispatch reports the confirmed and total attachment counts in the standard delivery error message. Do not return client paths or raw payloads.

## Risks / Trade-offs

- Platform acceptance followed by a timeout or bookkeeping failure → never imply that the current item was not delivered; stop without replay. Preserve stored content needed by a provider that may still fetch it.
- Concurrent balance changes after preflight → retain the existing per-delivery spending checks and surface partial progress rather than precharging an entire batch.
- Parser spooling can exhaust resources before count checks → bound raw body consumption as well as file bytes/count; reject oversized bodies even without a declared length.

## Migration Plan

Release the additive backend contract before enabling uploads in the CLI. No stored format migration is required. Rolling back restores JSON-only requests; text-only clients remain compatible throughout.
