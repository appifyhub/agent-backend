import uuid

from pydantic import SecretStr

from db.model.chat_config import ChatConfigDB
from db.model.user import UserDB
from features.users.user import User
from util.config import config

SPLIT_MESSAGES_DEFAULTS: dict[ChatConfigDB.ChatType, bool] = {
    ChatConfigDB.ChatType.telegram: True,
    ChatConfigDB.ChatType.whatsapp: False,
    ChatConfigDB.ChatType.github: False,
    ChatConfigDB.ChatType.background: False,
}
TEXT_MESSAGE_LIMITS: dict[ChatConfigDB.ChatType, int] = {
    ChatConfigDB.ChatType.telegram: 4096,
    ChatConfigDB.ChatType.whatsapp: 4096,
}
CLI_NOTIFICATION_PLATFORMS: list[ChatConfigDB.ChatType] = [
    ChatConfigDB.ChatType.telegram,
    ChatConfigDB.ChatType.whatsapp,
]


# === Core Agent (chat and core operations) ===

THE_AGENT = User(
    id = uuid.uuid5(uuid.NAMESPACE_DNS, "the-agent"),
    full_name = config.agent_bot_name,
    group = UserDB.Group.standard,
    telegram_username = config.telegram_bot_username,
    telegram_chat_id = str(config.telegram_bot_id),
    telegram_user_id = config.telegram_bot_id,
    whatsapp_user_id = config.whatsapp_phone_number_id,
    whatsapp_phone_number = SecretStr(config.whatsapp_bot_phone_number),
)

# === Background Agent (runs scheduled/background tasks) ===

# identity shell only; use its ID to load the persisted account and its settings
BACKGROUND_AGENT = User(
    id = uuid.uuid5(uuid.NAMESPACE_DNS, "the-agent-background"),
    full_name = config.background_bot_name,
    group = UserDB.Group.standard,
)

# === Publicly Known Agents ===

SYSTEM_AGENTS: list[User] = [THE_AGENT, BACKGROUND_AGENT]

# === Platform Reactions ===

TELEGRAM_REACTIONS: list[str] = [
    "👍", "👎", "❤", "🔥", "🥰", "👏", "😁", "🤔", "🤯", "😱", "🤬", "😢", "🎉", "🤩", "🤮", "💩",
    "🙏", "👌", "🕊", "🤡", "🥱", "🥴", "😍", "🐳", "🌚", "🌭", "💯", "🤣", "⚡", "🍌", "🏆", "💔",
    "🤨", "😐", "🍓", "🍾", "💋", "🖕", "😈", "😴", "😭", "🤓", "👻", "👨‍💻", "👀", "🎃", "🙈", "😇",
    "😨", "🤝", "✍", "🤗", "🫡", "🎅", "🎄", "☃", "💅", "🤪", "🗿", "🆒", "💘", "🙉", "🦄", "😘",
    "💊", "🙊", "😎", "👾", "🤷‍♂️", "😡",
]

WHATSAPP_REACTIONS: list[str] = [
    "👍", "👎", "❤", "🔥", "🥰", "👏", "😁", "🤔", "🤯", "😱", "🤬", "😢", "🎉", "🤩", "🤮", "💩",
    "🙏", "👌", "🕊", "🤡", "🥱", "🥴", "😍", "🐳", "🌚", "🌭", "💯", "🤣", "⚡", "🍌", "🏆",
    "💔", "🤨", "😐", "🍓", "🍾", "💋", "🖕", "😈", "😴", "😭", "🤓", "👻", "👨‍💻", "👀", "🎃", "🙈",
    "😇", "😨", "🤝", "✍", "🤗", "🫡", "🎅", "🎄", "☃", "💅", "🤪", "🗿", "🆒", "💘", "🙉", "🦄",
    "😘", "💊", "🙊", "😎", "👾", "🤷‍♂️", "😡",
]

# === Platform Notification Intervals (in seconds) ===

TELEGRAM_REACTION_INTERVAL_S = 30
TELEGRAM_REACTION_INITIAL_DELAY_S = 15

WHATSAPP_REACTION_INTERVAL_S = 15
WHATSAPP_REACTION_INITIAL_DELAY_S = 0
WHATSAPP_MESSAGING_WINDOW_HOURS = 24

# === Platform Media Size Limits (in bytes) ===

TELEGRAM_MAX_PHOTO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
WHATSAPP_MAX_PHOTO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

TELEGRAM_MAX_VIDEO_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
WHATSAPP_MAX_VIDEO_SIZE_BYTES = 16 * 1024 * 1024  # 16 MB
