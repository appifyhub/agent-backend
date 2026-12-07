from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:

    from features.chat.config.chat_config import ChatConfig
    from features.chat.membership.chat_membership import ChatMembership
    from features.users.user import User


class InteractionType(StrEnum):

    direct = "direct"
    chat = "chat"


class InteractionClient(StrEnum):

    web = "web"
    cli = "cli"
    telegram = "telegram"
    whatsapp = "whatsapp"
    api_gumroad = "api_gumroad"
    internal = "internal"


class AuthType(StrEnum):

    web_jwt = "web_jwt"
    cli_jwt = "cli_jwt"
    connect_key = "connect_key"
    public_attachment = "public_attachment"
    internal_api_key = "internal_api_key"
    telegram_secret = "telegram_secret"
    whatsapp_signature = "whatsapp_signature"
    gumroad_key = "gumroad_key"


@dataclass(frozen = True)
class InteractionContext:
    mode: InteractionType
    client: InteractionClient
    initiator: User | None = None
    origin: ChatConfig | None = None
    membership: ChatMembership | None = None
    auth: AuthContext | None = None


@dataclass(frozen = True)
class InteractionTarget:
    user: User | None = None
    chat: ChatConfig | None = None


@dataclass(frozen = True)
class AuthContext:
    kind: AuthType
    user_id: UUID | None = None
    cli_generation: int | None = None
    cli_hostname: str | None = None
