from dataclasses import dataclass
from typing import Literal

from di.di import DI
from features.integrations.integrations import (
    resolve_agent_user,
    resolve_external_handle,
    resolve_private_chat_id,
)
from util import log
from util.error_codes import UNEXPECTED_ERROR, UNKNOWN_COMMAND
from util.errors import NotFoundError

COMMAND_START = "start"
COMMAND_SETTINGS = "settings"
COMMAND_HELP = "help"
COMMAND_CONNECT = "connect"
SUPPORTED_COMMANDS = [COMMAND_START, COMMAND_SETTINGS, COMMAND_HELP, COMMAND_CONNECT]


def is_known_command(raw_input: str | None, agent_handle: str | None) -> bool:
    if not raw_input:
        return False
    parts = raw_input.split()
    if not parts or not parts[0].startswith("/"):
        return False
    full_command_with_tag = parts[0]
    if "@" in full_command_with_tag:
        core_command, bot_tag = full_command_with_tag.split("@", 1)
        if bot_tag != agent_handle:
            return False
    else:
        core_command = full_command_with_tag
    return core_command[1:] in SUPPORTED_COMMANDS


class CommandProcessor:

    @dataclass
    class Result:
        status: Literal["failed", "ignored", "success"]
        error_message: str | None = None
        error_code: int | None = None

    __di: DI

    def __init__(self, di: DI):
        self.__di = di

    def execute(self, raw_input: str) -> Result:
        log.t(f"Starting to evaluate command input '{raw_input}'")
        try:
            if not raw_input:
                log.w("Nothing to process")
                return CommandProcessor.Result("ignored")
            command_parts = raw_input.split()
            if command_parts and command_parts[0].startswith("/"):
                # bot is sometimes tagged like this: /start@my_bot
                full_command_with_tag = command_parts[0]  # discard command arguments
                core_command: str
                if "@" in full_command_with_tag:
                    core_command, bot_tag = full_command_with_tag.split("@")
                    agent_user = resolve_agent_user(self.__di.context.origin.chat_type)
                    agent_handle = resolve_external_handle(agent_user, self.__di.context.origin.chat_type)
                    if bot_tag != agent_handle:
                        log.d(f"Unknown bot tagged: '{bot_tag}'")
                        return CommandProcessor.Result("ignored")
                else:
                    core_command = full_command_with_tag
                command_name = core_command[1:]
                command_args = command_parts[1:]
                if command_name in SUPPORTED_COMMANDS:
                    status = self.__handle_config_commands(command_name, command_args)
                    return CommandProcessor.Result(status)
            log.t("No known command found")
            return CommandProcessor.Result("ignored")
        except Exception as e:
            log.e("Failed to process command (unrecognized error)", e)
            return CommandProcessor.Result("failed", "Failed to process command.", UNEXPECTED_ERROR)

    def __handle_config_commands(self, command_name: str, command_args: list[str]) -> Literal["failed", "ignored", "success"]:
        log.t(f"Processing the config command '{command_name}' and args '{command_args}'")

        if command_name in [COMMAND_START, COMMAND_SETTINGS]:
            # try to accept a sponsorship (works if this is the first message and user is pre-sponsored)
            if command_name == COMMAND_START:
                if self.__di.sponsorship_service.accept_sponsorship(self.__di.context.initiator):
                    log.d("Accepted a sponsorship by messaging the bot")
                    return "success"
            # no sponsorship accepted, so let's share the settings link
            settings_url = self.__di.settings_controller.create_settings_link().settings_link
            delivery_di = self.__with_private_delivery_target()
            delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, settings_url)
            log.t("Shared the settings link with the user")
            return "success"

        if command_name == COMMAND_HELP:
            # share the help link
            help_url = self.__di.settings_controller.create_help_link()
            delivery_di = self.__with_private_delivery_target()
            delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, help_url)
            log.t("Shared the help link with the user")
            return "success"

        if command_name == COMMAND_CONNECT:
            # handle profile connection
            if not command_args:
                # no connect key provided, send settings link
                settings_url = self.__di.settings_controller.create_settings_link().settings_link
                delivery_di = self.__with_private_delivery_target()
                delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, settings_url)
                log.d("Shared the settings link with the user (no connect key provided)")
                return "success"

            # try to connect profiles
            connect_key = command_args[0].strip().upper()
            result = self.__di.profile_connect_service.connect_profiles(self.__di.context.initiator, connect_key)
            if result.status == self.__di.profile_connect_service.Status.success:
                delivery_di = self.__with_private_delivery_target()
                delivery_di.platform_bot_sdk().send_text_message(delivery_di.target.chat, "✅")
                log.t("Profile connection successful")
                return "success"

            # invalid key, send settings link
            log.w(f"Failed to connect profiles: {result.message}")
            settings_url = self.__di.settings_controller.create_settings_link().settings_link
            delivery_di = self.__with_private_delivery_target()
            delivery_di.platform_bot_sdk().send_text_message(delivery_di.target.chat, result.message)
            delivery_di.platform_bot_sdk().send_button_link(delivery_di.target.chat, settings_url)
            log.t("Shared the settings link with the user (invalid connect key)")
            return "success"

        raise NotFoundError(f"Unknown command '{command_name}'", UNKNOWN_COMMAND)

    def __with_private_delivery_target(self) -> DI:
        platform_private_chat_id = resolve_private_chat_id(self.__di.context.initiator, self.__di.context.origin.chat_type) or "-1"  # ruff: ignore[line-too-long]
        target_chat = self.__di.chat_config_service.require_platform_chat(platform_private_chat_id, self.__di.context.origin.chat_type)  # ruff: ignore[line-too-long]
        return self.__di.with_target(chat = target_chat)
