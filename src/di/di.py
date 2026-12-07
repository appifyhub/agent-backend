from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import replace
from datetime import datetime, timedelta
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from sqlalchemy.orm import Session

from db.model.chat_config import ChatConfigDB
from di.execution_context import InteractionClient, InteractionContext, InteractionTarget, InteractionType
from di.interception import DIInterceptor, dependency
from features.chat.attachment.chat_attachment import ChatAttachment
from features.chat.config.chat_config import ChatConfig
from features.external_tools.configured_tool import ConfiguredTool
from features.users.user import User
from util.config import config
from util.error_codes import DI_DEPENDENCY_NOT_MET
from util.errors import InternalError

if TYPE_CHECKING:

    from google.genai import Client as GoogleSDKClient
    from langchain_core.documents import Document
    from langchain_core.language_models import BaseChatModel
    from langchain_perplexity import ChatPerplexity
    from openai import OpenAI
    from pyuploadcare import Uploadcare
    from replicate import Replicate as ReplicateSDKClient
    from xai_sdk import Client as XAISDKClient

    from api.authorization_service import AuthorizationService
    from api.cli_controller import CliController
    from api.gumroad_controller import GumroadController
    from api.profile_connect_controller import ProfileConnectController
    from api.purchases_controller import PurchasesController
    from api.settings_controller import SettingsController
    from api.sponsorships_controller import SponsorshipsController
    from api.transfers_controller import TransfersController
    from api.usage_controller import UsageController
    from features.accounting.purchases.purchase_record_repo import PurchaseRecordRepository
    from features.accounting.purchases.purchase_service import PurchaseService
    from features.accounting.spending.spending_service import SpendingService
    from features.accounting.transfers.credit_transfer_service import CreditTransferService
    from features.accounting.usage.decorators.chat_model_usage_tracking_decorator import ChatModelUsageTrackingDecorator
    from features.accounting.usage.decorators.google_ai_usage_tracking_decorator import GoogleAIUsageTrackingDecorator
    from features.accounting.usage.decorators.google_search_usage_tracking_decorator import GoogleSearchUsageTrackingDecorator
    from features.accounting.usage.decorators.http_usage_tracking_decorator import HTTPUsageTrackingDecorator
    from features.accounting.usage.decorators.openai_usage_tracking_decorator import OpenAIUsageTrackingDecorator
    from features.accounting.usage.decorators.replicate_usage_tracking_decorator import ReplicateUsageTrackingDecorator
    from features.accounting.usage.decorators.web_fetcher_usage_tracking_decorator import WebFetcherUsageTrackingDecorator
    from features.accounting.usage.decorators.x_ai_usage_tracking_decorator import XAIUsageTrackingDecorator
    from features.accounting.usage.usage_record_repo import UsageRecordRepository
    from features.accounting.usage.usage_tracking_service import UsageTrackingService
    from features.announcements.release_summary_service import ReleaseSummaryService
    from features.announcements.sys_announcements_service import SysAnnouncementsService
    from features.audio.audio_transcriber import AudioTranscriber
    from features.chat.attachment.chat_attachment_repo import ChatAttachmentRepository
    from features.chat.attachment.chat_attachment_service import ChatAttachmentService
    from features.chat.attachment.storage.attachment_storage import AttachmentStorage
    from features.chat.attachment.storage.local_attachment_storage import LocalAttachmentStorage
    from features.chat.attachment.storage.s3_attachment_storage import S3AttachmentStorage
    from features.chat.attachment.storage.s3_client import S3Client
    from features.chat.attachment.storage.uploadcare_attachment_storage import UploadcareAttachmentStorage
    from features.chat.chat_agent import ChatAgent
    from features.chat.chat_attachment_processor import ChatAttachmentProcessor
    from features.chat.chat_progress_notifier import ChatProgressNotifier
    from features.chat.command_processor import CommandProcessor
    from features.chat.config.chat_config_repo import ChatConfigRepository
    from features.chat.dev_announcements_service import DevAnnouncementsService
    from features.chat.domain_langchain_mapper import DomainLangchainMapper
    from features.chat.llm_tools.llm_tool_library import LLMToolLibrary
    from features.chat.membership.chat_membership_repo import ChatMembershipRepository
    from features.chat.membership.chat_membership_service import ChatMembershipService
    from features.chat.message.chat_message_repo import ChatMessageRepository
    from features.chat.message_burst_repo import ChatMessageBurstRepository
    from features.chat.message_burst_service import MessageBurstService
    from features.chat.telegram.sdk.telegram_bot_api import TelegramBotAPI
    from features.chat.telegram.sdk.telegram_bot_sdk import TelegramBotSDK
    from features.chat.telegram.telegram_chat_inbound_service import TelegramChatInboundService
    from features.chat.telegram.telegram_domain_mapper import TelegramDomainMapper
    from features.chat.whatsapp.sdk.whatsapp_bot_api import WhatsAppBotAPI
    from features.chat.whatsapp.sdk.whatsapp_bot_sdk import WhatsAppBotSDK
    from features.chat.whatsapp.whatsapp_chat_inbound_service import WhatsAppChatInboundService
    from features.chat.whatsapp.whatsapp_domain_mapper import WhatsAppDomainMapper
    from features.cleanup.cleanup_service import CleanupService
    from features.cli.cli_access_service import CliAccessService
    from features.cli.cli_notify_service import CliNotifyService
    from features.cli.cli_version_service import CliVersionService
    from features.connect.profile_connect_service import ProfileConnectService
    from features.currencies.asset_alert_service import AssetAlertService
    from features.currencies.asset_price_service import AssetPriceService
    from features.currencies.exchange_rate_fetcher import ExchangeRateFetcher
    from features.currencies.price_alert_repo import PriceAlertRepository
    from features.currencies.stock_quote_fetcher import StockQuoteFetcher
    from features.documents.document_search import DocumentSearch
    from features.documents.docx_loader import DocxLoader
    from features.documents.langchain_embeddings_adapter import LangChainEmbeddingsAdapter
    from features.documents.pdf_loader import PdfLoader
    from features.documents.plain_text_loader import PlainTextLoader
    from features.external_tools.access_token_resolver import AccessTokenResolver
    from features.external_tools.tool_choice_resolver import ToolChoiceResolver
    from features.images.computer_vision_analyzer import ComputerVisionAnalyzer
    from features.images.image_api_utils import UnifiedImageParameters
    from features.images.simple_image_generator import SimpleImageGenerator
    from features.images.smart_image_generator import SmartImageGenerator
    from features.integrations.delivery.messaging_price_service import MessagingPriceService
    from features.integrations.platform_bot_sdk import PlatformBotSDK
    from features.social_cards.providers.social_post_provider import SocialPostProvider
    from features.social_cards.providers.twitter_social_post_provider import TwitterSocialPostProvider
    from features.social_cards.social_card_orchestrator import SocialCardOrchestrator
    from features.sponsorships.sponsorship_repo import SponsorshipRepository
    from features.sponsorships.sponsorship_service import SponsorshipService
    from features.support.user_support_service import UserSupportService
    from features.tools_cache.tools_cache_repo import ToolsCacheRepository
    from features.users.user_repo import UserRepository
    from features.videos.simple_video_generator import SimpleVideoGenerator
    from features.videos.smart_video_generator import SmartVideoGenerator
    from features.videos.video_api_utils import UnifiedVideoParameters
    from features.web_browsing.ai_web_search import AIWebSearch
    from features.web_browsing.html_content_cleaner import HTMLContentCleaner
    from features.web_browsing.photo_downloader import PhotoDownloader
    from features.web_browsing.twitter_status_fetcher import TwitterStatusFetcher
    from features.web_browsing.url_shortener import UrlShortener
    from features.web_browsing.web_fetcher import WebFetcher
    from util.http_client import HTTPClient
    from util.translations_cache import TranslationsCache

DEFAULT_CONTEXT = InteractionContext(InteractionType.direct, InteractionClient.internal)


class _Unset(Enum):

    value = auto()


class DI:

    _interceptor: DIInterceptor | None

    # Dynamic dependencies
    _db: Session | None
    _invoker_id: str | None
    _invoker_chat_id: str | None
    _invoker: User | None
    _invoker_chat: ChatConfig | None
    _context: InteractionContext
    _target: InteractionTarget
    # SDKs
    _telegram_bot_api: "TelegramBotAPI | None"
    _whatsapp_bot_api: "WhatsAppBotAPI | None"
    _telegram_bot_sdk: "TelegramBotSDK | None"
    _whatsapp_bot_sdk: "WhatsAppBotSDK | None"
    # Repositories
    _user_repo: "UserRepository | None"
    _chat_config_repo: "ChatConfigRepository | None"
    _chat_membership_repo: "ChatMembershipRepository | None"
    _chat_membership_service: "ChatMembershipService | None"
    _chat_message_repo: "ChatMessageRepository | None"
    _chat_message_burst_repo: "ChatMessageBurstRepository | None"
    _chat_attachment_repo: "ChatAttachmentRepository | None"
    _sponsorship_repo: "SponsorshipRepository | None"
    _tools_cache_repo: "ToolsCacheRepository | None"
    _price_alert_repo: "PriceAlertRepository | None"
    _usage_record_repo: "UsageRecordRepository | None"
    _purchase_record_repo: "PurchaseRecordRepository | None"
    # Services
    _cleanup_service: "CleanupService | None"
    _message_burst_service: "MessageBurstService | None"
    _chat_attachment_service: "ChatAttachmentService | None"
    _attachment_storage: "AttachmentStorage | None"
    _sponsorship_service: "SponsorshipService | None"
    _credit_transfer_service: "CreditTransferService | None"
    _profile_connect_service: "ProfileConnectService | None"
    _cli_access_service: "CliAccessService | None"
    _cli_notify_service: "CliNotifyService | None"
    _cli_version_service: "CliVersionService | None"
    _authorization_service: "AuthorizationService | None"
    _usage_tracking_service: "UsageTrackingService | None"
    _purchase_service: "PurchaseService | None"
    _spending_service: "SpendingService | None"
    _messaging_price_service: "MessagingPriceService | None"
    # Controllers
    _settings_controller: "SettingsController | None"
    _sponsorships_controller: "SponsorshipsController | None"
    _transfers_controller: "TransfersController | None"
    _usage_controller: "UsageController | None"
    _profile_connect_controller: "ProfileConnectController | None"
    _cli_controller: "CliController | None"
    _gumroad_controller: "GumroadController | None"
    _purchases_controller: "PurchasesController | None"
    # Internal tools
    _access_token_resolver: "AccessTokenResolver | None"
    _tool_choice_resolver: "ToolChoiceResolver | None"
    _domain_langchain_mapper: "DomainLangchainMapper | None"
    _telegram_domain_mapper: "TelegramDomainMapper | None"
    _whatsapp_domain_mapper: "WhatsAppDomainMapper | None"
    _telegram_chat_inbound_service: "TelegramChatInboundService | None"
    _whatsapp_chat_inbound_service: "WhatsAppChatInboundService | None"
    _translations_cache: "TranslationsCache | None"
    # Features & Dynamic Instances
    _llm_tool_library: "LLMToolLibrary | None"
    _command_processor: "CommandProcessor | None"
    _asset_price_service: "AssetPriceService | None"
    _exchange_rate_fetcher: "ExchangeRateFetcher | None"
    _stock_quote_fetcher: "StockQuoteFetcher | None"

    def __init__(
        self,
        db: Session | None = None,
        invoker_id: str | None = None,
        invoker_chat_id: str | None = None,
        interceptor: DIInterceptor | None = None,
        context: InteractionContext = DEFAULT_CONTEXT,
        target: InteractionTarget = InteractionTarget(),
        target_user_id: str | UUID | None = None,
    ):
        self._interceptor = interceptor
        # Dynamic dependencies
        self._db = db
        self._invoker_id = invoker_id
        self._invoker_chat_id = invoker_chat_id
        self._invoker = None
        self._invoker_chat = None
        self._context = context
        self._target = target
        # SDKs
        self._telegram_bot_api = None
        self._whatsapp_bot_api = None
        self._telegram_bot_sdk = None
        self._whatsapp_bot_sdk = None
        # Repositories
        self._user_repo = None
        self._chat_config_repo = None
        self._chat_membership_repo = None
        self._chat_membership_service = None
        self._chat_message_repo = None
        self._chat_message_burst_repo = None
        self._chat_attachment_repo = None
        self._sponsorship_repo = None
        self._tools_cache_repo = None
        self._price_alert_repo = None
        self._usage_record_repo = None
        self._purchase_record_repo = None
        # Services
        self._cleanup_service = None
        self._message_burst_service = None
        self._chat_attachment_service = None
        self._attachment_storage = None
        self._sponsorship_service = None
        self._credit_transfer_service = None
        self._profile_connect_service = None
        self._cli_access_service = None
        self._cli_notify_service = None
        self._cli_version_service = None
        self._authorization_service = None
        self._usage_tracking_service = None
        self._purchase_service = None
        self._spending_service = None
        self._messaging_price_service = None
        # Controllers
        self._settings_controller = None
        self._sponsorships_controller = None
        self._transfers_controller = None
        self._usage_controller = None
        self._profile_connect_controller = None
        self._cli_controller = None
        self._gumroad_controller = None
        self._purchases_controller = None
        # Internal tools
        self._access_token_resolver = None
        self._tool_choice_resolver = None
        self._domain_langchain_mapper = None
        self._telegram_domain_mapper = None
        self._whatsapp_domain_mapper = None
        self._telegram_chat_inbound_service = None
        self._whatsapp_chat_inbound_service = None
        self._translations_cache = None
        # Features & Dynamic Instances
        self._llm_tool_library = None
        self._command_processor = None
        self._asset_price_service = None
        self._exchange_rate_fetcher = None
        self._stock_quote_fetcher = None

        # legacy-only callers keep lazy invoker resolution until they supply an interaction context
        if context is not DEFAULT_CONTEXT:
            if invoker_id is not None and context.initiator is None:
                self._invoker = self.authorization_service.validate_user(invoker_id)
                context = replace(context, initiator = self._invoker)
            if invoker_chat_id is not None and context.origin is None:
                self._invoker_chat = self.authorization_service.validate_chat(invoker_chat_id)
                context = replace(context, origin = self._invoker_chat)
        if target_user_id is not None:
            self._target = replace(target, user = self.authorization_service.validate_user(target_user_id))

        membership = None
        if context.initiator is not None and context.origin is not None and context.origin.chat_id is not None:
            membership = self.chat_membership_repo.get(context.initiator.id, context.origin.chat_id)
        if membership != context.membership:
            context = replace(context, membership = membership)
        self._context = context

    # === Cloning ===

    def clone(
        self,
        db: Session | None = None,
        invoker_id: str | None = None,
        invoker_chat_id: str | None = None,
    ) -> "DI":
        child = DI(
            db or self._db,
            invoker_id or self._invoker_id,
            invoker_chat_id or self._invoker_chat_id,
            interceptor = self._interceptor,
        )
        child._context = self._context
        child._target = self._target
        return child

    # === Invocation and target ===

    @property
    def context(self) -> InteractionContext:
        return self._context

    @property
    def target(self) -> InteractionTarget:
        return self._target

    def with_context(
        self,
        mode: InteractionType | _Unset = _Unset.value,
        client: InteractionClient | _Unset = _Unset.value,
        initiator: User | UUID | None | _Unset = _Unset.value,
        origin: ChatConfig | UUID | None | _Unset = _Unset.value,
        refresh_context: bool = False,
        release_context: bool = False,
    ) -> "DI":
        context = self.context
        return self.__derive_scope(
            context = replace(
                context,
                mode = context.mode if mode is _Unset.value else mode,
                client = context.client if client is _Unset.value else client,
            ),
            initiator = context.initiator if initiator is _Unset.value else initiator,
            origin = context.origin if origin is _Unset.value else origin,
            user = _Unset.value,
            chat = _Unset.value,
            refresh = refresh_context,
            release = release_context,
        )

    def with_target(
        self,
        user: User | UUID | None | _Unset = _Unset.value,
        chat: ChatConfig | UUID | None | _Unset = _Unset.value,
        refresh_context: bool = False,
        release_context: bool = False,
    ) -> "DI":
        return self.__derive_scope(
            context = self.context,
            initiator = self.context.initiator,
            origin = self.context.origin,
            user = user,
            chat = chat,
            refresh = refresh_context,
            release = release_context,
        )

    def clear_context(self) -> "DI":
        return self.with_context(initiator = None, origin = None)

    def clear_target(self) -> "DI":
        return self.with_target(user = None, chat = None)

    def refresh_context(self) -> "DI":
        return self.with_target(refresh_context = True)

    def release_context(self) -> None:
        if self._db is not None and self._db.in_transaction():
            self._db.rollback()

    def __derive_scope(
        self,
        context: InteractionContext,
        initiator: User | UUID | None,
        origin: ChatConfig | UUID | None,
        user: User | UUID | None | _Unset,
        chat: ChatConfig | UUID | None | _Unset,
        refresh: bool,
        release: bool,
    ) -> "DI":
        target_user = self.target.user
        target_chat = self.target.chat
        user = target_user if user is _Unset.value else user
        chat = target_chat if chat is _Unset.value else chat

        # reuse snapshots unless refreshing; resolve each resulting ID only once

        def resolve_user(value: User | UUID | None, resolved: User | None = None) -> User | None:
            if refresh and isinstance(value, User):
                value = value.id
            if not isinstance(value, UUID):
                return value
            for snapshot in (resolved,) if refresh else (resolved, context.initiator, target_user):
                if snapshot is not None and snapshot.id == value:
                    return snapshot
            return self.authorization_service.validate_user(value)

        def resolve_chat(value: ChatConfig | UUID | None, resolved: ChatConfig | None = None) -> ChatConfig | None:
            if refresh and isinstance(value, ChatConfig) and value.chat_id is not None:
                value = value.chat_id
            if not isinstance(value, UUID):
                return value
            for snapshot in (resolved,) if refresh else (resolved, context.origin, target_chat):
                if snapshot is not None and snapshot.chat_id == value:
                    return snapshot
            return self.authorization_service.validate_chat(value)

        initiator = resolve_user(initiator, user if not refresh and isinstance(user, User) else None)
        origin = resolve_chat(origin, chat if not refresh and isinstance(chat, ChatConfig) else None)
        user = resolve_user(user, initiator)
        chat = resolve_chat(chat, origin)

        # keep the membership result only while the initiator and origin stay the same
        membership = None
        if initiator is not None and origin is not None and origin.chat_id is not None:
            if (
                not refresh
                and context.initiator is not None
                and context.origin is not None
                and initiator.id == context.initiator.id
                and origin.chat_id == context.origin.chat_id
            ):
                membership = context.membership
            else:
                membership = self.chat_membership_repo.get(initiator.id, origin.chat_id)
        if initiator is not context.initiator or origin is not context.origin or membership is not context.membership:
            context = replace(context, initiator = initiator, origin = origin, membership = membership)

        # release only after lookups finish, then bind the snapshots to the child
        if release:
            self.release_context()

        child = self.clone()
        child._context = context
        if user is not target_user or chat is not target_chat:
            child._target = InteractionTarget(user = user, chat = chat)
        return child

    # === Dynamic dependencies ===

    @property
    def db(self) -> Session:
        if self._db is None:
            raise InternalError("Database session not provided", DI_DEPENDENCY_NOT_MET)
        return self._db

    @dependency()
    def new_session(self) -> AbstractContextManager[Session]:
        """Return a fresh session scope managed by the SQL layer."""
        from db.sql import get_detached_session
        return get_detached_session()

    def rollback_db_session(self) -> None:
        if self.db.in_transaction():
            self.db.rollback()

    @property
    def invoker_id(self) -> str:
        if self._invoker_id is None:
            raise InternalError("Invoker ID not provided", DI_DEPENDENCY_NOT_MET)
        return self._invoker_id

    @property
    def invoker_chat_id(self) -> str:
        if self._invoker_chat_id is None:
            raise InternalError("Invoker chat ID not provided", DI_DEPENDENCY_NOT_MET)
        return self._invoker_chat_id

    @property
    def invoker(self) -> User:
        if self._invoker is None:
            try:
                self._invoker = self.authorization_service.validate_user(self.invoker_id)
            except Exception as e:
                raise InternalError(f"Invoker validation failed: {e}", DI_DEPENDENCY_NOT_MET) from e
        return self._invoker

    @property
    def invoker_chat(self) -> ChatConfig | None:
        if self._invoker_chat_id is not None and self._invoker_chat is None:
            try:
                self._invoker_chat = self.authorization_service.validate_chat(self.invoker_chat_id)
            except Exception as e:
                raise InternalError(f"Invoker chat validation failed: {e}", DI_DEPENDENCY_NOT_MET) from e
        return self._invoker_chat

    @property
    def invoker_chat_type(self) -> ChatConfigDB.ChatType | None:
        if self.invoker_chat is not None:
            return self.invoker_chat.chat_type
        return None

    def require_invoker_chat(self) -> ChatConfig:
        if self.invoker_chat is None:
            raise InternalError("Chat context is required for this operation", DI_DEPENDENCY_NOT_MET)
        return self.invoker_chat

    def require_invoker_chat_type(self) -> ChatConfigDB.ChatType:
        if self.invoker_chat_type is None:
            raise InternalError("Chat type is required for this operation", DI_DEPENDENCY_NOT_MET)
        return self.invoker_chat_type

    # === Dynamic injections ===

    def inject_db_session(self, db: Session) -> None:
        """Attach the initial session, leaving its lifetime under the caller's control."""
        if self._db is not None:
            raise InternalError("Database session already provided; clone DI to use another session", DI_DEPENDENCY_NOT_MET)
        self._db = db

    def inject_invoker_id(self, invoker_id: str | None):
        self._invoker_id = invoker_id
        if self._invoker and self._invoker.id.hex != invoker_id:
            self._invoker = None

    def inject_invoker(self, invoker: User | None):
        if not invoker:
            self._invoker = None
            self._invoker_id = None
            return
        self._invoker = invoker
        if not self._invoker_id or self._invoker_id != invoker.id:
            self._invoker_id = invoker.id.hex

    def inject_invoker_chat_id(self, invoker_chat_id: str | None):
        self._invoker_chat_id = invoker_chat_id
        if self._invoker_chat and self._invoker_chat.chat_id.hex != invoker_chat_id:
            self._invoker_chat = None

    def inject_invoker_chat(self, invoker_chat: ChatConfig | None):
        if not invoker_chat:
            self._invoker_chat = None
            self._invoker_chat_id = None
            return
        self._invoker_chat = invoker_chat
        if not self._invoker_chat_id or self._invoker_chat_id != invoker_chat.chat_id.hex:
            self._invoker_chat_id = invoker_chat.chat_id.hex

    # === SDKs ===

    @property
    @dependency(cache = "_telegram_bot_api")
    def telegram_bot_api(self) -> "TelegramBotAPI":
        if self._telegram_bot_api is None:
            from features.chat.telegram.sdk.telegram_bot_api import TelegramBotAPI
            self._telegram_bot_api = TelegramBotAPI()
        return self._telegram_bot_api

    @property
    @dependency(cache = "_whatsapp_bot_api")
    def whatsapp_bot_api(self) -> "WhatsAppBotAPI":
        if self._whatsapp_bot_api is None:
            from features.chat.whatsapp.sdk.whatsapp_bot_api import WhatsAppBotAPI
            self._whatsapp_bot_api = WhatsAppBotAPI()
        return self._whatsapp_bot_api

    @property
    @dependency(cache = "_telegram_bot_sdk")
    def telegram_bot_sdk(self) -> "TelegramBotSDK":
        if self._telegram_bot_sdk is None:
            from features.chat.telegram.sdk.telegram_bot_sdk import TelegramBotSDK
            self._telegram_bot_sdk = TelegramBotSDK(self)
        return self._telegram_bot_sdk

    @property
    @dependency(cache = "_whatsapp_bot_sdk")
    def whatsapp_bot_sdk(self) -> "WhatsAppBotSDK":
        if self._whatsapp_bot_sdk is None:
            from features.chat.whatsapp.sdk.whatsapp_bot_sdk import WhatsAppBotSDK
            self._whatsapp_bot_sdk = WhatsAppBotSDK(self)
        return self._whatsapp_bot_sdk

    # === Repositories ===

    @property
    @dependency(cache = "_user_repo")
    def user_repo(self) -> "UserRepository":
        if self._user_repo is None:
            from features.users.user_repo import UserRepository
            self._user_repo = UserRepository(self.db)
        return self._user_repo

    @property
    @dependency(cache = "_chat_config_repo")
    def chat_config_repo(self) -> "ChatConfigRepository":
        if self._chat_config_repo is None:
            from features.chat.config.chat_config_repo import ChatConfigRepository
            self._chat_config_repo = ChatConfigRepository(self.db)
        return self._chat_config_repo

    @property
    @dependency(cache = "_chat_membership_repo")
    def chat_membership_repo(self) -> "ChatMembershipRepository":
        if self._chat_membership_repo is None:
            from features.chat.membership.chat_membership_repo import ChatMembershipRepository
            self._chat_membership_repo = ChatMembershipRepository(self.db)
        return self._chat_membership_repo

    @property
    @dependency(cache = "_chat_membership_service")
    def chat_membership_service(self) -> "ChatMembershipService":
        if self._chat_membership_service is None:
            from features.chat.membership.chat_membership_service import ChatMembershipService
            self._chat_membership_service = ChatMembershipService(self)
        return self._chat_membership_service

    @property
    @dependency(cache = "_chat_message_repo")
    def chat_message_repo(self) -> "ChatMessageRepository":
        if self._chat_message_repo is None:
            from features.chat.message.chat_message_repo import ChatMessageRepository
            self._chat_message_repo = ChatMessageRepository(self.db)
        return self._chat_message_repo

    @property
    @dependency(cache = "_chat_message_burst_repo")
    def chat_message_burst_repo(self) -> "ChatMessageBurstRepository":
        if self._chat_message_burst_repo is None:
            from features.chat.message_burst_repo import ChatMessageBurstRepository
            self._chat_message_burst_repo = ChatMessageBurstRepository(self.db)
        return self._chat_message_burst_repo

    @property
    @dependency(cache = "_chat_attachment_repo")
    def chat_attachment_repo(self) -> "ChatAttachmentRepository":
        if self._chat_attachment_repo is None:
            from features.chat.attachment.chat_attachment_repo import ChatAttachmentRepository
            self._chat_attachment_repo = ChatAttachmentRepository(self.db)
        return self._chat_attachment_repo

    @property
    @dependency(cache = "_sponsorship_repo")
    def sponsorship_repo(self) -> "SponsorshipRepository":
        if self._sponsorship_repo is None:
            from features.sponsorships.sponsorship_repo import SponsorshipRepository
            self._sponsorship_repo = SponsorshipRepository(self.db)
        return self._sponsorship_repo

    @property
    @dependency(cache = "_tools_cache_repo")
    def tools_cache_repo(self) -> "ToolsCacheRepository":
        if self._tools_cache_repo is None:
            from features.tools_cache.tools_cache_repo import ToolsCacheRepository
            self._tools_cache_repo = ToolsCacheRepository(self.db)
        return self._tools_cache_repo

    @property
    @dependency(cache = "_price_alert_repo")
    def price_alert_repo(self) -> "PriceAlertRepository":
        if self._price_alert_repo is None:
            from features.currencies.price_alert_repo import PriceAlertRepository
            self._price_alert_repo = PriceAlertRepository(self.db)
        return self._price_alert_repo

    @property
    @dependency(cache = "_usage_record_repo")
    def usage_record_repo(self) -> "UsageRecordRepository":
        if self._usage_record_repo is None:
            from features.accounting.usage.usage_record_repo import UsageRecordRepository
            self._usage_record_repo = UsageRecordRepository(self.db)
        return self._usage_record_repo

    @property
    @dependency(cache = "_purchase_record_repo")
    def purchase_record_repo(self) -> "PurchaseRecordRepository":
        if self._purchase_record_repo is None:
            from features.accounting.purchases.purchase_record_repo import PurchaseRecordRepository
            self._purchase_record_repo = PurchaseRecordRepository(self.db)
        return self._purchase_record_repo

    # === Services ===

    @property
    @dependency(cache = "_cleanup_service")
    def cleanup_service(self) -> "CleanupService":
        if self._cleanup_service is None:
            from features.cleanup.cleanup_service import CleanupService
            self._cleanup_service = CleanupService(self)
        return self._cleanup_service

    @property
    @dependency(cache = "_message_burst_service")
    def message_burst_service(self) -> "MessageBurstService":
        if self._message_burst_service is None:
            from features.chat.message_burst_service import MessageBurstService
            self._message_burst_service = MessageBurstService(self)
        return self._message_burst_service

    @property
    @dependency(cache = "_chat_attachment_service")
    def chat_attachment_service(self) -> "ChatAttachmentService":
        if self._chat_attachment_service is None:
            from features.chat.attachment.chat_attachment_service import ChatAttachmentService
            self._chat_attachment_service = ChatAttachmentService(self)
        return self._chat_attachment_service

    @property
    @dependency(cache = "_attachment_storage")
    def attachment_storage(self) -> "AttachmentStorage":
        if self._attachment_storage is None:
            from features.chat.attachment.storage.local_attachment_storage import LocalAttachmentStorage
            from features.chat.attachment.storage.s3_attachment_storage import S3AttachmentStorage
            from features.chat.attachment.storage.uploadcare_attachment_storage import UploadcareAttachmentStorage
            for storage_type, create in (
                (S3AttachmentStorage, self.s3_attachment_storage),
                (UploadcareAttachmentStorage, self.uploadcare_attachment_storage),
                (LocalAttachmentStorage, self.local_attachment_storage),
            ):
                # in order, we find the first storage type that can be used
                if storage_type.can_be_used():
                    self._attachment_storage = create()
                    break
            self._attachment_storage.ensure_ready()
        return self._attachment_storage

    @dependency()
    def local_attachment_storage(self, root: Path = Path(".local/s3")) -> "LocalAttachmentStorage":
        from features.chat.attachment.storage.local_attachment_storage import LocalAttachmentStorage
        return LocalAttachmentStorage(root = root)

    @dependency()
    def s3_attachment_storage(self) -> "S3AttachmentStorage":
        from features.chat.attachment.storage.s3_attachment_storage import S3AttachmentStorage
        return S3AttachmentStorage(client = self.s3_client())

    @dependency()
    def uploadcare_attachment_storage(self) -> "UploadcareAttachmentStorage":
        from features.chat.attachment.storage.uploadcare_attachment_storage import UploadcareAttachmentStorage
        return UploadcareAttachmentStorage(client = self.uploadcare_client(), http_client = self.http_client())

    @dependency()
    def s3_client(self) -> "S3Client":
        from boto3 import client
        from botocore.config import Config as BotoConfig

        from features.chat.attachment.storage.s3_client import S3Client
        return cast(S3Client, client(
            "s3",
            endpoint_url = config.s3_base_url,
            region_name = config.s3_region,
            aws_access_key_id = config.s3_access_key.get_secret_value(),
            aws_secret_access_key = config.s3_secret_key.get_secret_value(),
            config = BotoConfig(s3 = {"addressing_style": "path"}),
        ))

    @dependency()
    def uploadcare_client(self) -> "Uploadcare":
        from pyuploadcare import Uploadcare
        return Uploadcare(
            public_key = config.uploadcare_public_key,
            secret_key = config.uploadcare_private_key.get_secret_value(),
            cdn_base = f"https://{config.uploadcare_cdn_id}.ucarecd.net/",
        )

    @dependency()
    def http_client(self) -> "HTTPClient":
        from requests import api
        return api

    @property
    @dependency(cache = "_sponsorship_service")
    def sponsorship_service(self) -> "SponsorshipService":
        if self._sponsorship_service is None:
            from features.sponsorships.sponsorship_service import SponsorshipService
            self._sponsorship_service = SponsorshipService(self)
        return self._sponsorship_service

    @property
    @dependency(cache = "_credit_transfer_service")
    def credit_transfer_service(self) -> "CreditTransferService":
        if self._credit_transfer_service is None:
            from features.accounting.transfers.credit_transfer_service import CreditTransferService
            self._credit_transfer_service = CreditTransferService(self)
        return self._credit_transfer_service

    @property
    @dependency(cache = "_authorization_service")
    def authorization_service(self) -> "AuthorizationService":
        if self._authorization_service is None:
            from api.authorization_service import AuthorizationService
            self._authorization_service = AuthorizationService(self)
        return self._authorization_service

    @property
    @dependency(cache = "_usage_tracking_service")
    def usage_tracking_service(self) -> "UsageTrackingService":
        if self._usage_tracking_service is None:
            from features.accounting.usage.usage_tracking_service import UsageTrackingService
            self._usage_tracking_service = UsageTrackingService(self)
        return self._usage_tracking_service

    @property
    @dependency(cache = "_profile_connect_service")
    def profile_connect_service(self) -> "ProfileConnectService":
        if self._profile_connect_service is None:
            from features.connect.profile_connect_service import ProfileConnectService
            self._profile_connect_service = ProfileConnectService(self)
        return self._profile_connect_service

    @property
    @dependency(cache = "_cli_access_service")
    def cli_access_service(self) -> "CliAccessService":
        if self._cli_access_service is None:
            from features.cli.cli_access_service import CliAccessService
            self._cli_access_service = CliAccessService(self)
        return self._cli_access_service

    @property
    @dependency(cache = "_cli_notify_service")
    def cli_notify_service(self) -> "CliNotifyService":
        if self._cli_notify_service is None:
            from features.cli.cli_notify_service import CliNotifyService
            self._cli_notify_service = CliNotifyService(self)
        return self._cli_notify_service

    @property
    @dependency(cache = "_cli_version_service")
    def cli_version_service(self) -> "CliVersionService":
        if self._cli_version_service is None:
            from features.cli.cli_version_service import CliVersionService
            self._cli_version_service = CliVersionService(self)
        return self._cli_version_service

    @property
    @dependency(cache = "_purchase_service")
    def purchase_service(self) -> "PurchaseService":
        if self._purchase_service is None:
            from features.accounting.purchases.purchase_service import PurchaseService
            self._purchase_service = PurchaseService(self)
        return self._purchase_service

    @property
    @dependency(cache = "_spending_service")
    def spending_service(self) -> "SpendingService":
        if self._spending_service is None:
            from features.accounting.spending.spending_service import SpendingService
            self._spending_service = SpendingService(self)
        return self._spending_service

    @property
    @dependency(cache = "_messaging_price_service")
    def messaging_price_service(self) -> "MessagingPriceService":
        if self._messaging_price_service is None:
            from features.integrations.delivery.messaging_price_service import MessagingPriceService
            self._messaging_price_service = MessagingPriceService()
        return self._messaging_price_service

    # === Controllers ===

    @property
    @dependency(cache = "_settings_controller")
    def settings_controller(self) -> "SettingsController":
        if self._settings_controller is None:
            from api.settings_controller import SettingsController
            self._settings_controller = SettingsController(self)
        return self._settings_controller

    @property
    @dependency(cache = "_sponsorships_controller")
    def sponsorships_controller(self) -> "SponsorshipsController":
        if self._sponsorships_controller is None:
            from api.sponsorships_controller import SponsorshipsController
            self._sponsorships_controller = SponsorshipsController(self)
        return self._sponsorships_controller

    @property
    @dependency(cache = "_transfers_controller")
    def transfers_controller(self) -> "TransfersController":
        if self._transfers_controller is None:
            from api.transfers_controller import TransfersController
            self._transfers_controller = TransfersController(self)
        return self._transfers_controller

    @property
    @dependency(cache = "_usage_controller")
    def usage_controller(self) -> "UsageController":
        if self._usage_controller is None:
            from api.usage_controller import UsageController
            self._usage_controller = UsageController(self)
        return self._usage_controller

    @property
    @dependency(cache = "_profile_connect_controller")
    def profile_connect_controller(self) -> "ProfileConnectController":
        if self._profile_connect_controller is None:
            from api.profile_connect_controller import ProfileConnectController
            self._profile_connect_controller = ProfileConnectController(self)
        return self._profile_connect_controller

    @property
    @dependency(cache = "_cli_controller")
    def cli_controller(self) -> "CliController":
        if self._cli_controller is None:
            from api.cli_controller import CliController
            self._cli_controller = CliController(self)
        return self._cli_controller

    @property
    @dependency(cache = "_gumroad_controller")
    def gumroad_controller(self) -> "GumroadController":
        if self._gumroad_controller is None:
            from api.gumroad_controller import GumroadController
            self._gumroad_controller = GumroadController(self)
        return self._gumroad_controller

    @property
    @dependency(cache = "_purchases_controller")
    def purchases_controller(self) -> "PurchasesController":
        if self._purchases_controller is None:
            from api.purchases_controller import PurchasesController
            self._purchases_controller = PurchasesController(self)
        return self._purchases_controller

    # === Internal tools ===

    @property
    @dependency(cache = "_access_token_resolver")
    def access_token_resolver(self) -> "AccessTokenResolver":
        if self._access_token_resolver is None:
            from features.external_tools.access_token_resolver import AccessTokenResolver
            self._access_token_resolver = AccessTokenResolver(self)
        return self._access_token_resolver

    @property
    @dependency(cache = "_tool_choice_resolver")
    def tool_choice_resolver(self) -> "ToolChoiceResolver":
        if self._tool_choice_resolver is None:
            from features.external_tools.tool_choice_resolver import ToolChoiceResolver
            self._tool_choice_resolver = ToolChoiceResolver(self)
        return self._tool_choice_resolver

    # noinspection PyMethodMayBeStatic
    @property
    @dependency(cache = "_translations_cache")
    def translations_cache(self) -> "TranslationsCache":
        from util.translations_cache import TranslationsCache
        return TranslationsCache()

    @property
    @dependency(cache = "_domain_langchain_mapper")
    def domain_langchain_mapper(self) -> "DomainLangchainMapper":
        if self._domain_langchain_mapper is None:
            from features.chat.domain_langchain_mapper import DomainLangchainMapper
            self._domain_langchain_mapper = DomainLangchainMapper()
        return self._domain_langchain_mapper

    @property
    @dependency(cache = "_telegram_domain_mapper")
    def telegram_domain_mapper(self) -> "TelegramDomainMapper":
        if self._telegram_domain_mapper is None:
            from features.chat.telegram.telegram_domain_mapper import TelegramDomainMapper
            self._telegram_domain_mapper = TelegramDomainMapper()
        return self._telegram_domain_mapper

    @property
    @dependency(cache = "_whatsapp_domain_mapper")
    def whatsapp_domain_mapper(self) -> "WhatsAppDomainMapper":
        if self._whatsapp_domain_mapper is None:
            from features.chat.whatsapp.whatsapp_domain_mapper import WhatsAppDomainMapper
            self._whatsapp_domain_mapper = WhatsAppDomainMapper()
        return self._whatsapp_domain_mapper

    @property
    @dependency(cache = "_telegram_chat_inbound_service")
    def telegram_chat_inbound_service(self) -> "TelegramChatInboundService":
        if self._telegram_chat_inbound_service is None:
            from features.chat.telegram.telegram_chat_inbound_service import TelegramChatInboundService
            self._telegram_chat_inbound_service = TelegramChatInboundService(self)
        return self._telegram_chat_inbound_service

    @property
    @dependency(cache = "_whatsapp_chat_inbound_service")
    def whatsapp_chat_inbound_service(self) -> "WhatsAppChatInboundService":
        if self._whatsapp_chat_inbound_service is None:
            from features.chat.whatsapp.whatsapp_chat_inbound_service import WhatsAppChatInboundService
            self._whatsapp_chat_inbound_service = WhatsAppChatInboundService(self)
        return self._whatsapp_chat_inbound_service

    # === Features & Dynamic Instances ===

    @dependency()
    def base_chat_langchain_model(self, configured_tool: ConfiguredTool) -> "BaseChatModel":
        from features.llm import langchain_factory

        membership = None
        if self._invoker_id is not None and (chat := self.invoker_chat) is not None:
            membership = self.chat_membership_service.get(self.invoker.id, chat.chat_id)
        return langchain_factory.create(configured_tool, membership)

    @dependency()
    def chat_langchain_model(
        self,
        configured_tool: ConfiguredTool,
    ) -> "ChatModelUsageTrackingDecorator":
        from features.accounting.usage.decorators.chat_model_usage_tracking_decorator import ChatModelUsageTrackingDecorator

        return ChatModelUsageTrackingDecorator(
            self.base_chat_langchain_model(configured_tool),
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
            self.rollback_db_session,
        )

    @dependency()
    def perplexity_search_model(self, configured_tool: ConfiguredTool) -> "ChatPerplexity":
        from langchain_perplexity import ChatPerplexity

        from features.accounting.usage.decorators.perplexity_search_usage_tracking_decorator import (
            PerplexitySearchUsageTrackingDecorator,
        )

        model = cast(ChatPerplexity, self.base_chat_langchain_model(configured_tool))
        model.disable_streaming = True
        model.client.responses = PerplexitySearchUsageTrackingDecorator(
            wrapped_responses = model.client.responses,
            tracking_service = self.usage_tracking_service,
            spending_service = self.spending_service,
            configured_tool = configured_tool,
            rollback_db_session = self.rollback_db_session,
        )
        return model

    # noinspection PyMethodMayBeStatic
    @dependency()
    def base_replicate_client(self, api_token: str, timeout_s: float | None = None) -> "ReplicateSDKClient":
        from httpx import Timeout
        from replicate import Replicate as ReplicateSDKClient

        return ReplicateSDKClient(
            bearer_token = api_token,
            timeout = Timeout(timeout_s) if timeout_s is not None else None,
        )

    @dependency()
    def replicate_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
        output_image_sizes: list[str] | None = None,
        input_image_sizes: list[str] | None = None,
        output_video_size: str | None = None,
        output_video_duration_seconds: float | None = None,
    ) -> "ReplicateUsageTrackingDecorator":
        from features.accounting.usage.decorators.replicate_usage_tracking_decorator import ReplicateUsageTrackingDecorator

        base_client = self.base_replicate_client(configured_tool.token.get_secret_value(), timeout_s)
        return ReplicateUsageTrackingDecorator(
            base_client,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
            self.rollback_db_session,
            output_image_sizes,
            input_image_sizes,
            output_video_size,
            output_video_duration_seconds,
        )

    # noinspection PyMethodMayBeStatic
    @dependency()
    def base_google_ai_client(
        self,
        api_key: str,
        timeout_s: float | None = None,
    ) -> "GoogleSDKClient":
        from google.genai import Client as GoogleSDKClient
        from google.genai.types import HttpOptions

        http_options: HttpOptions | None = None
        if timeout_s is not None:
            http_options = HttpOptions(timeout = int(timeout_s * 1000))
        return GoogleSDKClient(api_key = api_key, http_options = http_options)

    @dependency()
    def google_ai_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
        output_image_sizes: list[str] | None = None,
        input_image_sizes: list[str] | None = None,
    ) -> "GoogleAIUsageTrackingDecorator":
        from features.accounting.usage.decorators.google_ai_usage_tracking_decorator import GoogleAIUsageTrackingDecorator

        base_client = self.base_google_ai_client(configured_tool.token.get_secret_value(), timeout_s)
        return GoogleAIUsageTrackingDecorator(
            base_client,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
            self.rollback_db_session,
            output_image_sizes,
            input_image_sizes,
        )

    @dependency()
    def google_search_client(
        self,
        configured_tool: ConfiguredTool,
    ) -> "GoogleSearchUsageTrackingDecorator":
        from features.accounting.usage.decorators.google_search_usage_tracking_decorator import GoogleSearchUsageTrackingDecorator

        base_client = self.base_google_ai_client(configured_tool.token.get_secret_value(), config.web_timeout_s * 6)
        return GoogleSearchUsageTrackingDecorator(
            base_client,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
        )

    # noinspection PyMethodMayBeStatic
    @dependency()
    def base_x_ai_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
    ) -> "XAISDKClient":
        from xai_sdk import Client as XAISDKClient

        return XAISDKClient(api_key = configured_tool.token.get_secret_value(), timeout = timeout_s)

    @dependency()
    def x_ai_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
        output_image_sizes: list[str] | None = None,
        input_image_sizes: list[str] | None = None,
    ) -> "XAIUsageTrackingDecorator":
        from features.accounting.usage.decorators.x_ai_usage_tracking_decorator import XAIUsageTrackingDecorator

        base_client = self.base_x_ai_client(configured_tool, timeout_s)
        return XAIUsageTrackingDecorator(
            base_client,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
            self.rollback_db_session,
            output_image_sizes,
            input_image_sizes,
        )

    # noinspection PyMethodMayBeStatic
    @dependency()
    def base_open_ai_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
    ) -> "OpenAI":
        from openai import OpenAI

        return OpenAI(api_key = configured_tool.token.get_secret_value(), timeout = timeout_s)

    @dependency()
    def open_ai_client(
        self,
        configured_tool: ConfiguredTool,
        timeout_s: float | None = None,
    ) -> "OpenAIUsageTrackingDecorator":
        from features.accounting.usage.decorators.openai_usage_tracking_decorator import OpenAIUsageTrackingDecorator

        base_client = self.base_open_ai_client(configured_tool, timeout_s)
        return OpenAIUsageTrackingDecorator(
            base_client,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
        )

    @dependency()
    def openai_embeddings(self, configured_tool: ConfiguredTool) -> "LangChainEmbeddingsAdapter":
        from features.documents.langchain_embeddings_adapter import LangChainEmbeddingsAdapter

        client = self.open_ai_client(configured_tool)
        return LangChainEmbeddingsAdapter(client, configured_tool.definition.id)

    @dependency()
    def tracked_http_get(self, configured_tool: ConfiguredTool) -> "HTTPUsageTrackingDecorator":
        from features.accounting.usage.decorators.http_usage_tracking_decorator import HTTPUsageTrackingDecorator

        return HTTPUsageTrackingDecorator(
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
        )

    @property
    @dependency(cache = "_llm_tool_library")
    def llm_tool_library(self) -> "LLMToolLibrary":
        if self._llm_tool_library is None:
            from features.chat.llm_tools.llm_tool_library import LLMToolLibrary
            self._llm_tool_library = LLMToolLibrary(self)
        return self._llm_tool_library

    @dependency()
    def platform_bot_sdk(self) -> "PlatformBotSDK":
        from features.integrations.platform_bot_sdk import PlatformBotSDK
        return PlatformBotSDK(di = self)

    @dependency()
    def chat_progress_notifier(
        self,
        message_id: str,
        auto_start: bool = False,
    ) -> "ChatProgressNotifier":
        from features.chat.chat_progress_notifier import ChatProgressNotifier
        return ChatProgressNotifier(message_id, self, auto_start)

    @property
    @dependency(cache = "_command_processor")
    def command_processor(self) -> "CommandProcessor":
        if self._command_processor is None:
            from features.chat.command_processor import CommandProcessor
            self._command_processor = CommandProcessor(self)
        return self._command_processor

    @dependency()
    def chat_agent(
        self,
        trigger_message_text: str,
        trigger_message_id: str,
        cutoff_sent_at: datetime,
        cutoff_ingestion_order: int,
        explicitly_addressed: bool,
        configured_tool: ConfiguredTool | None,
    ) -> "ChatAgent":
        from features.chat.chat_agent import ChatAgent
        return ChatAgent(
            trigger_message_text = trigger_message_text,
            trigger_message_id = trigger_message_id,
            configured_tool = configured_tool,
            di = self,
            cutoff_sent_at = cutoff_sent_at,
            cutoff_ingestion_order = cutoff_ingestion_order,
            explicitly_addressed = explicitly_addressed,
        )

    @dependency()
    def web_fetcher(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        cache_ttl_html: timedelta | None = None,
        cache_ttl_json: timedelta | None = None,
        auto_fetch_html: bool = False,
        auto_fetch_json: bool = False,
        force: bool = False,
    ) -> "WebFetcher":
        from features.web_browsing.web_fetcher import WebFetcher
        return WebFetcher(
            url, self,
            headers, params,
            cache_ttl_html, cache_ttl_json,
            auto_fetch_html, auto_fetch_json,
            force,
        )

    @dependency()
    def tracked_web_fetcher(
        self,
        configured_tool: ConfiguredTool,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        cache_ttl_html: timedelta | None = None,
        cache_ttl_json: timedelta | None = None,
        auto_fetch_html: bool = False,
        auto_fetch_json: bool = False,
        force: bool = False,
    ) -> "WebFetcherUsageTrackingDecorator":
        from features.accounting.usage.decorators.web_fetcher_usage_tracking_decorator import WebFetcherUsageTrackingDecorator

        base_fetcher = self.web_fetcher(
            url, headers, params,
            cache_ttl_html, cache_ttl_json,
            auto_fetch_html, auto_fetch_json,
            force,
        )
        return WebFetcherUsageTrackingDecorator(
            base_fetcher,
            self.usage_tracking_service,
            self.spending_service,
            configured_tool,
        )

    @dependency()
    def html_content_cleaner(self, raw_html: str) -> "HTMLContentCleaner":
        from features.web_browsing.html_content_cleaner import HTMLContentCleaner
        return HTMLContentCleaner(raw_html, self)

    @dependency()
    def twitter_status_fetcher(
        self,
        tweet_id: str,
        x_api_tool: ConfiguredTool,
        vision_tool: ConfiguredTool,
    ) -> "TwitterStatusFetcher":
        from features.web_browsing.twitter_status_fetcher import TwitterStatusFetcher
        return TwitterStatusFetcher(tweet_id, x_api_tool, vision_tool, self)

    # noinspection PyMethodMayBeStatic
    @dependency()
    def photo_downloader(self, bearer_token: str | None = None) -> "PhotoDownloader":
        from features.web_browsing.photo_downloader import PhotoDownloader
        return PhotoDownloader(bearer_token = bearer_token)

    # noinspection PyMethodMayBeStatic
    def social_post_provider_classes(self) -> list[type["SocialPostProvider"]]:
        from features.social_cards.providers.twitter_social_post_provider import TwitterSocialPostProvider
        return [TwitterSocialPostProvider]

    @dependency()
    def twitter_social_post_provider(self, api_tool: ConfiguredTool, vision_tool: ConfiguredTool) -> "TwitterSocialPostProvider":
        from features.social_cards.providers.twitter_social_post_provider import TwitterSocialPostProvider
        return TwitterSocialPostProvider(self, api_tool, vision_tool)

    @dependency()
    def social_post_provider(self,
        provider_class: type["SocialPostProvider"],
        api_tool: ConfiguredTool,
        vision_tool: ConfiguredTool,
    ) -> "SocialPostProvider":
        from features.social_cards.providers.twitter_social_post_provider import TwitterSocialPostProvider
        if provider_class == TwitterSocialPostProvider:
            return self.twitter_social_post_provider(api_tool, vision_tool)
        raise InternalError(f"Unsupported social post provider class: {provider_class}", DI_DEPENDENCY_NOT_MET)

    @dependency()
    def social_card_orchestrator(self, api_tools: list[ConfiguredTool], vision_tool: ConfiguredTool) -> "SocialCardOrchestrator":
        from features.social_cards.social_card_orchestrator import SocialCardOrchestrator
        return SocialCardOrchestrator(api_tools, vision_tool, self)

    # noinspection PyMethodMayBeStatic
    @dependency()
    def url_shortener(
        self,
        long_url: str,
        custom_slug: str | None = None,
        valid_until: datetime | None = None,
        max_visits: int | None = None,
    ) -> "UrlShortener":
        from features.web_browsing.url_shortener import UrlShortener
        return UrlShortener(long_url, custom_slug, valid_until, max_visits)

    @property
    @dependency(cache = "_asset_price_service")
    def asset_price_service(self) -> "AssetPriceService":
        if self._asset_price_service is None:
            from features.currencies.asset_price_service import AssetPriceService
            self._asset_price_service = AssetPriceService(self)
        return self._asset_price_service

    @property
    @dependency(cache = "_exchange_rate_fetcher")
    def exchange_rate_fetcher(self) -> "ExchangeRateFetcher":
        if self._exchange_rate_fetcher is None:
            from features.currencies.exchange_rate_fetcher import ExchangeRateFetcher
            self._exchange_rate_fetcher = ExchangeRateFetcher(self)
        return self._exchange_rate_fetcher

    @property
    @dependency(cache = "_stock_quote_fetcher")
    def stock_quote_fetcher(self) -> "StockQuoteFetcher":
        if self._stock_quote_fetcher is None:
            from features.currencies.stock_quote_fetcher import StockQuoteFetcher
            self._stock_quote_fetcher = StockQuoteFetcher(self)
        return self._stock_quote_fetcher

    @dependency()
    def ai_web_search(self, search_query: str, configured_tool: ConfiguredTool) -> "AIWebSearch":
        from features.web_browsing.ai_web_search import AIWebSearch
        return AIWebSearch(search_query, configured_tool, self)

    @dependency()
    def asset_alert_service(self, target_chat_id: str | None) -> "AssetAlertService":
        from features.currencies.asset_alert_service import AssetAlertService
        return AssetAlertService(target_chat_id, self)

    @dependency()
    def smart_image_generator(
        self,
        raw_prompt: str,
        attachment_ids: list[str],
        urls: list[str],
        configured_copywriter_tool: ConfiguredTool,
        configured_image_gen_tool: ConfiguredTool,
        aspect_ratio: str | None = None,
        output_size: str | None = None,
    ) -> "SmartImageGenerator":
        from features.images.smart_image_generator import SmartImageGenerator
        return SmartImageGenerator(
            raw_prompt = raw_prompt,
            attachment_ids = attachment_ids,
            urls = urls,
            configured_copywriter_tool = configured_copywriter_tool,
            configured_image_gen_tool = configured_image_gen_tool,
            di = self,
            aspect_ratio = aspect_ratio,
            output_size = output_size,
        )

    @dependency()
    def simple_image_generator(
        self,
        configured_tool: ConfiguredTool,
        parameters: UnifiedImageParameters,
        input_attachments: list[ChatAttachment],
        input_image_urls: list[str],
        input_image_sizes: list[str] | None,
        output_image_sizes: list[str] | None,
    ) -> "SimpleImageGenerator":
        from features.images.simple_image_generator import SimpleImageGenerator
        return SimpleImageGenerator(
            configured_tool = configured_tool,
            parameters = parameters,
            input_attachments = input_attachments,
            input_image_urls = input_image_urls,
            input_image_sizes = input_image_sizes,
            output_image_sizes = output_image_sizes,
            di = self,
        )

    @dependency()
    def simple_video_generator(
        self,
        configured_tool: ConfiguredTool,
        parameters: UnifiedVideoParameters,
    ) -> "SimpleVideoGenerator":
        from features.videos.simple_video_generator import SimpleVideoGenerator
        return SimpleVideoGenerator(configured_tool, parameters, self)

    @dependency()
    def smart_video_generator(
        self,
        raw_prompt: str,
        attachment_ids: list[str],
        urls: list[str],
        configured_copywriter_tool: ConfiguredTool,
        configured_video_gen_tool: ConfiguredTool,
        duration: str | None = None,
        aspect_ratio: str | None = None,
        output_size: str | None = None,
    ) -> "SmartVideoGenerator":
        from features.videos.smart_video_generator import SmartVideoGenerator
        return SmartVideoGenerator(
            raw_prompt = raw_prompt,
            attachment_ids = attachment_ids,
            urls = urls,
            configured_copywriter_tool = configured_copywriter_tool,
            configured_video_gen_tool = configured_video_gen_tool,
            di = self,
            duration = duration,
            aspect_ratio = aspect_ratio,
            output_size = output_size,
        )

    @dependency()
    def computer_vision_analyzer(
        self,
        job_id: str,
        image_mime_types: list[str],
        configured_tool: ConfiguredTool,
        image_urls: list[str] | None = None,
        image_b64s: list[str] | None = None,
        additional_context: str | None = None,
    ) -> "ComputerVisionAnalyzer":
        from features.images.computer_vision_analyzer import ComputerVisionAnalyzer
        return ComputerVisionAnalyzer(job_id, image_mime_types, configured_tool, self, image_urls, image_b64s, additional_context)

    @dependency()
    def plain_text_loader(self, job_id: str, document_url: str) -> "PlainTextLoader":
        from features.documents.plain_text_loader import PlainTextLoader
        return PlainTextLoader(job_id, document_url, http_client = self.http_client())

    @dependency()
    def docx_loader(self, job_id: str, document_url: str) -> "DocxLoader":
        from features.documents.docx_loader import DocxLoader
        return DocxLoader(job_id, document_url, http_client = self.http_client())

    # noinspection PyMethodMayBeStatic
    @dependency()
    def pdf_loader(self, job_id: str, document_url: str) -> "PdfLoader":
        from features.documents.pdf_loader import PdfLoader
        return PdfLoader(job_id, document_url)

    @dependency()
    def document_search(
        self,
        job_id: str,
        documents: list[Document],
        embedding_tool: ConfiguredTool,
        copywriter_tool: ConfiguredTool,
        additional_context: str | None = None,
    ) -> "DocumentSearch":
        from features.documents.document_search import DocumentSearch
        return DocumentSearch(job_id, documents, embedding_tool, copywriter_tool, self, additional_context)

    @dependency()
    def audio_transcriber(
        self,
        job_id: str,
        audio_content: bytes,
        extension: str,
        transcriber_tool: ConfiguredTool,
        copywriter_tool: ConfiguredTool,
    ) -> "AudioTranscriber":
        from features.audio.audio_transcriber import AudioTranscriber
        return AudioTranscriber(
            job_id, audio_content, extension,
            transcriber_tool, copywriter_tool, self,
        )

    @dependency()
    def chat_attachment_processor(
        self,
        additional_context: str | None,
        attachment_ids: list[str] | None,
        urls: list[str] | None,
    ) -> "ChatAttachmentProcessor":
        from features.chat.chat_attachment_processor import ChatAttachmentProcessor
        return ChatAttachmentProcessor(additional_context, attachment_ids, urls, self)

    @dependency()
    def dev_announcements_service(
        self,
        raw_message: str,
        target_handle: str | None,
        configured_tool: ConfiguredTool,
    ) -> "DevAnnouncementsService":
        from features.chat.dev_announcements_service import DevAnnouncementsService
        return DevAnnouncementsService(raw_message, target_handle, configured_tool, self)

    @dependency()
    def sys_announcements_service(
        self,
        raw_information: str,
        target_chat: ChatConfig,
        configured_tool: ConfiguredTool,
    ) -> "SysAnnouncementsService":
        from features.announcements.sys_announcements_service import SysAnnouncementsService
        return SysAnnouncementsService(raw_information, target_chat, configured_tool, self)

    @dependency()
    def release_summary_service(
        self,
        raw_notes: str,
        target_chat: ChatConfig | None,
        configured_tool: ConfiguredTool,
    ) -> "ReleaseSummaryService":
        from features.announcements.release_summary_service import ReleaseSummaryService
        return ReleaseSummaryService(raw_notes, target_chat, configured_tool, self)

    @dependency()
    def user_support_service(
        self,
        user_input: str,
        github_author: str | None,
        include_platform_handle: bool,
        include_full_name: bool,
        request_type_str: str | None,
        configured_tool: ConfiguredTool,
    ) -> "UserSupportService":
        from features.support.user_support_service import UserSupportService
        return UserSupportService(
            user_input, github_author,
            include_platform_handle, include_full_name,
            request_type_str, configured_tool, self,
        )
