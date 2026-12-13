from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

import stubs
from util.di_utils import di_for_tests

from api.attachments_controller import AttachmentsController
from api.auth import verify_public_attachment_token
from di.di import DI
from features.chat.attachment.chat_attachment import ChatAttachment
from util.error_codes import ATTACHMENT_NOT_FOUND, NOT_CHAT_MEMBER
from util.errors import AuthorizationError, NotFoundError


class AttachmentsControllerTest(IsolatedAsyncioTestCase):

    di: DI
    controller: AttachmentsController
    attachment: ChatAttachment

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.di = self.di.with_context(initiator = self.di.user_repo.save(stubs.domain.user()))
        self.di.chat_config_repo.save(stubs.domain.chat_config())
        self.attachment = self.di.chat_attachment_service.save(stubs.domain.chat_attachment(), content = b"image data")
        self.controller = self.di.attachments_controller

    async def test_stream_private_attachment_returns_streaming_response(self):
        self.di.chat_membership_service.save(stubs.domain.chat_membership())

        response = self.controller.stream_private_attachment(self.attachment.id)

        self.assertEqual(response.media_type, self.attachment.mime_type)
        self.assertEqual(b"".join([chunk async for chunk in response.body_iterator]), b"image data")

    def test_stream_private_attachment_propagates_not_found(self):
        with self.assertRaises(NotFoundError) as context:
            self.controller.stream_private_attachment("missing")

        self.assertEqual(context.exception.error_code, ATTACHMENT_NOT_FOUND)

    def test_stream_private_attachment_propagates_non_member_error(self):
        with self.assertRaises(AuthorizationError) as context:
            self.controller.stream_private_attachment(self.attachment.id)

        self.assertEqual(context.exception.error_code, NOT_CHAT_MEMBER)

    async def test_stream_public_attachment_after_issuer_leaves_chat(self):
        membership = self.di.chat_membership_service.save(stubs.domain.chat_membership())
        link = self.di.chat_attachment_service.create_public_url(self.attachment)
        claims = verify_public_attachment_token(link.url.rsplit("/", 1)[1])
        self.di.chat_membership_repo.delete(membership.user_id, membership.chat_id)

        response = self.controller.stream_public_attachment(claims)

        self.assertEqual(response.media_type, self.attachment.mime_type)
        self.assertEqual(b"".join([chunk async for chunk in response.body_iterator]), b"image data")

    def test_stream_public_attachment_rejects_missing_or_mismatched_attachment(self):
        for claims in (
            stubs.api.public_attachment_token_claims(attachment_id = "missing"),
            stubs.api.public_attachment_token_claims(chat_id = uuid4().hex),
        ):
            with self.subTest(chat_id = claims.chat_id, attachment_id = claims.attachment_id):
                with self.assertRaises(NotFoundError) as context:
                    self.controller.stream_public_attachment(claims)
                self.assertEqual(context.exception.error_code, ATTACHMENT_NOT_FOUND)
