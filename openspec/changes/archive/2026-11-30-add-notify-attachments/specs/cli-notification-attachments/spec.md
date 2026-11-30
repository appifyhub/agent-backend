# Spec Delta

## Purpose

Deliver uploaded CLI attachments to the same authorized destinations as text notifications, using the backend's existing photo and document delivery capabilities.

## ADDED Requirements

### Requirement: Authorized multipart notifications
The service SHALL accept ordered `attachments` file parts and require a string `message` field in multipart requests to either CLI notification route. The string MAY be empty. Existing authentication, destination selection and JSON behavior SHALL remain unchanged.

#### Scenario: Same destination for the entire batch
- **WHEN** an authenticated user submits two files to their private notification route with a platform selected
- **THEN** both files target the same authorized private chat on that platform

#### Scenario: Unauthorized chat
- **WHEN** a token holder uploads to a chat they are not authorized to notify
- **THEN** the request is rejected without storing a chat attachment, sending a message, or charging for delivery

### Requirement: Validate before dispatch
The service SHALL enforce file count, individual size and total size limits, check that each nonempty attachment is eligible for an existing sender, and check available delivery credits for the batch before dispatching any item.

#### Scenario: Invalid second item
- **WHEN** the first attachment qualifies but a later attachment is empty or exceeds an upload limit
- **THEN** no attachment is delivered or billed

#### Scenario: Insufficient balance for the batch
- **WHEN** the destination charges per delivery and the balance covers one item but not both
- **THEN** the service rejects the request before sending the first item

### Requirement: Ordered media and caption delivery
The service SHALL deliver attachments in request order. It SHALL identify supported photos from their content and deliver them according to the chat's media mode. It SHALL send other supported files as documents. Only the first attachment SHALL carry a caption: the user/device attribution followed by the message text, if any. The service SHALL NOT send a standalone text message or group attachments into an album.

#### Scenario: Screenshot comparison
- **WHEN** the destination is configured to send photos without document copies and the request contains two supported PNG screenshots with the message `Before and after`
- **THEN** two individual photos are sent in order, the first carrying the attributed caption and the second carrying no caption

#### Scenario: Comparison in all media mode
- **WHEN** the same two screenshots are sent to a chat with media mode `all`
- **THEN** each screenshot is sent as a photo and a document before the next screenshot is delivered; both copies of the first carry the attributed caption and neither copy of the second carries a caption

#### Scenario: Document followed by a photo
- **WHEN** a supported PDF precedes a supported JPEG, a message is supplied, and the destination is configured to send images as photos without document copies
- **THEN** the document carries the caption and the photo is sent second without it

#### Scenario: Missing message field
- **WHEN** an authorized attachment request omits `message`
- **THEN** it is rejected before storing or sending attachments

#### Scenario: Empty message string
- **WHEN** an authorized attachment request sends an empty `message` string
- **THEN** the first attachment carries only the user/device attribution, subsequent attachments carry no caption, and no standalone text is sent

### Requirement: Delivery accounting and outcome
The service SHALL record and charge successful deliveries through the existing media senders. It SHALL return ordinary notification success only after all items succeed. On a dispatch failure it SHALL stop, return a non-success response with the number of confirmed leading items when known, and not replay the batch.

#### Scenario: Second send is unconfirmed
- **WHEN** the first of three items completes and the second sender fails without confirming delivery
- **THEN** the error message reports one of three attachments confirmed, the first delivery is retained, and the third is not attempted
