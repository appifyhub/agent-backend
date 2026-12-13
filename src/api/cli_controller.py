from collections.abc import AsyncGenerator, Set
from contextlib import asynccontextmanager
from json import JSONDecodeError
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError as ModelValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.requests import Request as StarletteRequest

from api.mapper.cli_chat_api_mapper import delivery_to_api, domain_to_api
from api.model.cli_chat_response import CliChatResponse
from api.model.cli_connect_payload import CliConnectPayload
from api.model.cli_connect_response import CliConnectResponse
from api.model.cli_notify_chat_payload import CliNotifyChatPayload
from api.model.cli_notify_response import CliNotifyResponse
from api.model.cli_notify_user_payload import CliNotifyUserPayload
from api.model.cli_status_response import CliStatusResponse
from di.di import DI
from features.integrations.integrations import resolve_any_external_handle
from features.users.user import User
from util import log
from util.config import config
from util.error_codes import CLI_ACCESS_REVOKED, INVALID_LIMIT, INVALID_NOTIFICATION_MESSAGE, MISSING_CONTENT
from util.errors import AuthenticationError, ValidationError
from util.functions import parse_user_id

type CliNotifyPayloadAll = CliNotifyUserPayload | CliNotifyChatPayload

MAX_FILES = 10
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_FILE_BYTES = 100 * 1024 * 1024
MAX_SCALAR_BYTES = 16 * 1024


class CliController:

    __di: DI

    def __init__(self, di: DI):
        self.__di = di

    def status(self) -> CliStatusResponse:
        return CliStatusResponse(
            status = "ok",
            service_version = config.version,
            cli_version = self.__di.cli_version_service.get_version(),
        )

    def connect(self, payload: CliConnectPayload) -> CliConnectResponse:
        log.d("Connecting a CLI")
        connection = self.__di.cli_access_service.connect(payload.ttl_as_text, payload.device_id, payload.hostname, payload.os)
        handle, _ = resolve_any_external_handle(connection.user)
        return CliConnectResponse(
            token = connection.token,
            expires_at = connection.expires_at,
            user_id = connection.user.id.hex,
            user_display_name = connection.user.full_name or handle or connection.user.id.hex,
            credit_balance = connection.user.credit_balance,
        )

    def require_valid_cli_token(self) -> User:
        user = self.__di.authorization_service.validate_user(self.__di.context.auth.user_id)
        if self.__di.context.auth.cli_generation != user.cli_token_generation:
            raise AuthenticationError("CLI access was revoked", CLI_ACCESS_REVOKED)
        return user

    def revoke_all(self, user: str | User) -> None:
        user = self.__di.authorization_service.authorize_for_user(self.__di.context.initiator, user)
        log.d(f"Revoking all CLI access for user '{user.id.hex}'")
        self.__di.cli_access_service.revoke_all()

    def list_chats(self) -> list[CliChatResponse]:
        log.d(f"Listing CLI chats for user '{self.__di.context.initiator.id.hex}'")
        chats = self.__di.authorization_service.get_authorized_chats(self.__di.context.initiator)
        return [domain_to_api(chat) for chat in chats]

    async def handle_notify_user(self, request: StarletteRequest, user_id_hex: str) -> CliNotifyResponse:
        return await self.__handle_notify(request, user_id_hex, CliNotifyUserPayload)

    async def handle_notify_chat(self, request: StarletteRequest, chat_id: str) -> CliNotifyResponse:
        return await self.__handle_notify(request, chat_id, CliNotifyChatPayload)

    async def __handle_notify(self, request: StarletteRequest, target_id: str, model: type[CliNotifyPayloadAll]) -> CliNotifyResponse:  # ruff: ignore[line-too-long]
        def check_token() -> None:
            with self.__di.new_session() as db:
                self.__di.with_session(db).cli_controller.require_valid_cli_token()

        def send(payload: CliNotifyPayloadAll, attachments: list[tuple[Path, str]] | None) -> CliNotifyResponse:
            with self.__di.new_session() as db:
                di = self.__di.with_session(db)
                initiator = di.cli_controller.require_valid_cli_token()
                di = di.with_context(initiator = initiator)
                hostname = di.context.auth.cli_hostname
                if isinstance(payload, CliNotifyUserPayload):
                    di = di.with_target(user = parse_user_id(target_id))
                    return di.cli_controller.notify_user(hostname, di.target.user, payload, attachments)
                return di.cli_controller.notify_chat(hostname, target_id, payload, attachments)

        # check if multi-part form is sent, i.e. attachments are added to the payload
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() == "multipart/form-data":
            await run_in_threadpool(check_token)
            async with _stage_multipart_form(request, model.model_fields.keys()) as (fields, attachments):
                payload = model.model_validate(fields)
                return await run_in_threadpool(send, payload, attachments)

        # no attachments, proceed with plain JSON
        payload = await _parse_json_payload(request, model)
        return await run_in_threadpool(send, payload, None)

    def notify_user(self, hostname: str, user: str | User, payload: CliNotifyUserPayload, attachments: list[tuple[Path, str]] | None) -> CliNotifyResponse:  # ruff: ignore[line-too-long]
        user = self.__di.authorization_service.authorize_for_user(self.__di.context.initiator, user)
        log.d(f"Notifying user '{user.id.hex}' from a CLI")
        delivery = self.__di.cli_notify_service.notify_initiator(hostname, payload.message, payload.platform, attachments)
        return delivery_to_api(delivery.chat, delivery.user)

    def notify_chat(self, hostname: str, chat_id: str | UUID, payload: CliNotifyChatPayload, attachments: list[tuple[Path, str]] | None) -> CliNotifyResponse:  # ruff: ignore[line-too-long]
        log.d(f"Notifying chat '{chat_id}' for user '{self.__di.context.initiator.id.hex}' from a CLI")
        delivery = self.__di.cli_notify_service.notify_chat(hostname, chat_id, payload.message, attachments)
        return delivery_to_api(delivery.chat, delivery.user)


async def _parse_json_payload(request: StarletteRequest, model: type[CliNotifyPayloadAll]) -> CliNotifyPayloadAll:
    try:
        body = await request.json() if await request.body() else None
    except JSONDecodeError as e:
        raise RequestValidationError([{
            "type": "json_invalid",
            "loc": ("body", e.pos),
            "msg": "JSON decode error",
            "input": {},
            "ctx": {"error": e.msg},
        }], body = e.doc) from e
    except Exception as e:
        raise HTTPException(400, "There was an error parsing the body") from e

    if body is None:
        raise RequestValidationError([{"type": "missing", "loc": ("body",), "msg": "Field required", "input": None}])
    try:
        return model.model_validate(body, from_attributes = True)
    except ModelValidationError as e:
        errors = [dict(error, loc = ("body", *error["loc"])) for error in e.errors(include_url = False)]
        raise RequestValidationError(errors, body = body) from e


@asynccontextmanager
async def _stage_multipart_form(
    request: StarletteRequest,
    field_names: Set[str],
) -> AsyncGenerator[tuple[dict[str, str], list[tuple[Path, str]]], None]:
    async with request.form(max_files = MAX_FILES, max_fields = len(field_names), max_part_size = MAX_SCALAR_BYTES) as form:
        fields: dict[str, str] = {}
        files: list[tuple[UploadFile, str]] = []

        # validate the uploaded files
        total_file_bytes = 0
        for name, part in form.multi_items():
            if name == "attachments" and isinstance(part, UploadFile):
                if not part.size:
                    raise ValidationError("Attachments must not be empty", MISSING_CONTENT)
                if part.size > MAX_FILE_BYTES:
                    raise ValidationError("Each attachment must be at most 20 MiB", INVALID_LIMIT)
                total_file_bytes += part.size
                if total_file_bytes > MAX_TOTAL_FILE_BYTES:
                    raise ValidationError("Attachments must total at most 100 MiB", INVALID_LIMIT)
                basename = (part.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                if not basename:
                    raise ValidationError("An attachment filename is required", INVALID_NOTIFICATION_MESSAGE)
                files.append((part, basename))
            elif isinstance(part, str) and name in field_names and name not in fields:
                fields[name] = part
            else:
                raise ValidationError("Unexpected or repeated multipart field", INVALID_NOTIFICATION_MESSAGE)
        if not files:
            raise ValidationError("At least one attachment is required", MISSING_CONTENT)

        # validate the presence of a message
        if "message" not in fields:
            raise ValidationError("The message field is required", INVALID_NOTIFICATION_MESSAGE)

        def stage(directory: Path) -> list[tuple[Path, str]]:
            attachments = []
            for index, (file, basename) in enumerate(files):
                path = directory / str(index)
                with path.open("wb") as output:
                    copyfileobj(file.file, output)
                attachments.append((path, basename))
            return attachments

        with TemporaryDirectory(prefix = "cli-notify-") as directory:
            attachments = await run_in_threadpool(stage, Path(directory))
            yield fields, attachments
