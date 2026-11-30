# Tasks

## 1. Accept and bound authenticated uploads

- [x] 1.1 Extend both CLI notify routes to distinguish multipart from the existing JSON payload. Cover private targeting and explicit chat targeting in controller tests, including revoked credentials, unauthorized chat and unchanged JSON behavior.
- [x] 1.2 Use standard multipart form parsing for ordered files and scalar fields. Enforce individual and combined file sizes before dispatch.
- [x] 1.3 Document both content types, optional fields, destination scope, limits and receipt/error shapes in the backend OpenAPI artifact; verify the two CLI routes still describe existing JSON consumers.

## 2. Prepare and deliver ordered attachments

- [x] 2.1 Share destination resolution with text notifications. Verify that an invalid later item or insufficient aggregate credits produces no send or charge.
- [x] 2.2 Prepare uploads from local content using existing format detection and attachment storage, not an intermediate download URL. Verify real PNG/JPEG fixtures are classified from bytes and mislabelled or unsupported contents cannot select photo delivery on extension alone.
- [x] 2.3 Dispatch stored attachments in order through the existing senders. Verify photo delivery respects the chat's media mode, including photo and document copies in `all` mode. Check that a missing `message` is rejected and an empty string leaves only the user/device attribution on the first attachment.

## 3. Preserve and report partial progress

- [x] 3.1 Finalize each successful item's normal message, attachment association and charge before proceeding; count only completed items. Inject a failure on item two and verify the first item's records survive in a fresh session and item three was not attempted.
- [x] 3.2 Verify the standard error message reports the confirmed count after a stopped dispatch, and complete success retains the usual receipt and final balance.
