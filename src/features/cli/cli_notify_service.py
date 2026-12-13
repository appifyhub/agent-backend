from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import UUID

from requests import RequestException

from db.model.chat_config import ChatConfigDB
from di.di import DI
from features.chat.attachment.chat_attachment import ChatAttachment
from features.chat.config.chat_config import ChatConfig
from features.chat.supported_files import KNOWN_IMAGE_FORMATS, resolve_file_type
from features.integrations.integration_config import CLI_NOTIFICATION_PLATFORMS, TEXT_MESSAGE_LIMITS
from features.integrations.integrations import (
    find_private_chat,
    measure_text_message_length,
    resolve_best_notification_chat,
    resolve_external_handle,
    resolve_external_id,
    resolve_text_message_limit,
)
from features.users.user import User
from util import log
from util.error_codes import (
    INVALID_NOTIFICATION_MESSAGE,
    INVALID_PLATFORM,
    MISSING_CONTENT,
    NO_PRIVATE_CHAT,
    NOTIFICATION_DELIVERY_FAILED,
    UNSUPPORTED_MEDIA_TYPE,
)
from util.errors import AuthorizationError, ExternalServiceError, ValidationError


class CliNotifyService:

    @dataclass(frozen = True)
    class DeliveryResult:
        chat: ChatConfig
        user: User

    __di: DI

    def __init__(self, di: DI):
        self.__di = di

    def notify_initiator(
        self,
        hostname: str,
        message: str,
        platform: str | None,
        attachment_paths: list[tuple[Path, str]] | None,
    ) -> DeliveryResult:
        self.__di.authorization_service.require_user_is_chat_ready(self.__di.context.initiator)
        text = self.__validate_message(message, min_length = 0 if attachment_paths is not None else 1)
        chat = self.__resolve_private_chat(platform)
        if attachment_paths is not None:
            return self.__deliver_text_and_files(hostname, chat, text, attachment_paths)
        return self.__deliver_text_only(hostname, chat, text)

    def notify_chat(
        self,
        hostname: str,
        chat_id: str | UUID,
        message: str,
        attachment_paths: list[tuple[Path, str]] | None,
    ) -> DeliveryResult:
        self.__di.authorization_service.require_user_is_chat_ready(self.__di.context.initiator)
        text = self.__validate_message(message, min_length = 0 if attachment_paths is not None else 1)
        chat = self.__di.authorization_service.validate_chat_admin(self.__di.context.initiator, chat_id)
        if attachment_paths is not None:
            return self.__deliver_text_and_files(hostname, chat, text, attachment_paths)
        return self.__deliver_text_only(hostname, chat, text)

    # noinspection PyMethodMayBeStatic
    def __validate_message(self, message: str, min_length: int) -> str:
        text = message.strip()
        max_length = min(TEXT_MESSAGE_LIMITS.values())
        if not min_length <= len(text) <= max_length:
            raise ValidationError(f"Message must have {min_length} to {max_length} characters", INVALID_NOTIFICATION_MESSAGE)
        return text

    def __resolve_private_chat(self, platform: str | None) -> ChatConfig:
        # platform is specified exactly, let's try to find that chat first
        if platform is not None:
            chat_type = ChatConfigDB.ChatType.lookup(platform)
            if chat_type not in CLI_NOTIFICATION_PLATFORMS:
                raise ValidationError(f"Unsupported platform: {platform}", INVALID_PLATFORM)
            platform_chat = find_private_chat(self.__di.context.initiator, chat_type, self.__di)
            if platform_chat is None:
                raise AuthorizationError(f"No private {platform} chat is available", NO_PRIVATE_CHAT)
            return platform_chat

        # platform is not specified, let's do the best effort
        best_chat = resolve_best_notification_chat(self.__di.context.initiator, self.__di)
        if best_chat is not None:
            return best_chat
        raise AuthorizationError("No private chat is available", NO_PRIVATE_CHAT)

    def __deliver_text_only(self, hostname: str, chat: ChatConfig, text: str) -> DeliveryResult:
        final_text = self.__compose_text(hostname, chat, text)
        self.__di.spending_service.validate_message_delivery_pre_flight(chat, payer_id = self.__di.context.initiator.id)
        self.__di.release_context()
        chat_di = self.__di.with_target(chat = chat)
        try:
            chat_di.platform_bot_sdk().send_text_message(chat_di.target.chat, final_text)
        except RequestException as e:
            raise ExternalServiceError("The platform could not deliver the message", NOTIFICATION_DELIVERY_FAILED) from e
        owner = cast(User, self.__di.user_repo.get(self.__di.context.initiator.id))  # load again because credits change
        log.i(f"CLI notification delivered by user '{owner.id.hex}' to chat '{chat.chat_id.hex}'")
        return CliNotifyService.DeliveryResult(chat = chat, user = owner)

    def __deliver_text_and_files(self, hostname: str, chat: ChatConfig, text: str, attachment_paths: list[tuple[Path, str]]) -> DeliveryResult:  # ruff: ignore[line-too-long]
        if not attachment_paths:
            raise ValidationError("At least one attachment is required", MISSING_CONTENT)

        # resolve the author and the source of delivery
        identity = resolve_external_handle(self.__di.context.initiator, chat.chat_type) or resolve_external_id(self.__di.context.initiator, chat.chat_type)  # ruff: ignore[line-too-long]
        caption = f"🖥️  [{identity}@{hostname}] {text}".rstrip()

        # validate the whole batch before storing or sending the first file
        prepared = []
        for path, filename in attachment_paths:
            with path.open("rb") as file:
                mime_type, extension = resolve_file_type(content = file.read(32))
            if not mime_type:
                mime_type, extension = resolve_file_type(extension = Path(filename).suffix.removeprefix(".").lower())
                if extension in KNOWN_IMAGE_FORMATS:
                    raise ValidationError("Attachment does not match a supported file type", UNSUPPORTED_MEDIA_TYPE)
            if not mime_type:
                raise ValidationError("Attachment type is not recognized", UNSUPPORTED_MEDIA_TYPE)
            metadata = ChatAttachment(chat_id = chat.chat_id, uploader_user_id = self.__di.context.initiator.id, mime_type = mime_type, extension = extension)  # ruff: ignore[line-too-long]
            prepared.append((path, metadata))

        # prepare the sending mechanisms and validate funds
        delivery_count = len(prepared)
        if chat.media_mode == ChatConfigDB.MediaMode.all:
            delivery_count += sum(metadata.extension in KNOWN_IMAGE_FORMATS for _, metadata in prepared)
        self.__di.spending_service.validate_message_delivery_pre_flight(chat, payer_id = self.__di.context.initiator.id, message_count = delivery_count)  # ruff: ignore[line-too-long]
        self.__di.release_context()

        # store all attachments and send them
        chat_di = self.__di.with_target(chat = chat)
        for delivered_count, (path, metadata) in enumerate(prepared):
            try:
                attachment = self.__di.chat_attachment_service.save(metadata, file_path = path)
                url = self.__di.chat_attachment_service.create_public_url(attachment).url
                self.__di.release_context()
                i_caption = caption if delivered_count == 0 else None
                if attachment.extension in KNOWN_IMAGE_FORMATS:
                    chat_di.platform_bot_sdk().smart_send_photo(chat_di.target.chat, url, caption = i_caption)
                else:
                    chat_di.platform_bot_sdk().send_document(chat_di.target.chat, url, caption = i_caption)
            except Exception as e:
                log.e("CLI attachment delivery stopped", e)
                raise ExternalServiceError(
                    f"Attachment delivery stopped: {delivered_count} of {len(prepared)} attachments confirmed",
                    NOTIFICATION_DELIVERY_FAILED,
                ) from e

        # report back with the results
        owner = cast(User, self.__di.user_repo.get(self.__di.context.initiator.id))  # load again because credits change
        log.i(f"CLI notification delivered by user '{owner.id.hex}' to chat '{chat.chat_id.hex}'")
        return CliNotifyService.DeliveryResult(chat = chat, user = owner)

    def __compose_text(self, hostname: str, chat: ChatConfig, text: str) -> str:
        identity = resolve_external_handle(self.__di.context.initiator, chat.chat_type) or resolve_external_id(self.__di.context.initiator, chat.chat_type)  # ruff: ignore[line-too-long]
        prefix = f"🖥️  [{identity}@{hostname}] "
        limit = resolve_text_message_limit(chat.chat_type)
        full_text = prefix + text
        if limit is None or measure_text_message_length(full_text, chat.chat_type) <= limit:
            return full_text

        # if the message is too long, we need to trim it from the back
        longest_head = 0
        low, high = 0, len(text) - 1
        while low <= high:
            candidate = (low + high) // 2
            truncated = prefix + text[:candidate].rstrip() + "…"
            if measure_text_message_length(truncated, chat.chat_type) <= limit:
                longest_head = candidate
                low = candidate + 1
            else:
                high = candidate - 1
        return prefix + text[:longest_head].rstrip() + "…"
