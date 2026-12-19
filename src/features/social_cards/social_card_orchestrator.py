from datetime import datetime, timedelta
from pathlib import Path

from di.di import DI
from features.chat.attachment.chat_attachment import ChatAttachment
from features.external_tools.configured_tool import ConfiguredTool
from features.external_tools.external_tool import ToolType
from features.social_cards import card_renderer, video_card_compositor
from features.social_cards.asset_workspace import SocialCardAssetWorkspace
from features.social_cards.card_links import prepare_post_links
from features.social_cards.link_preview import fetch_og_image_url, find_favicon_urls, prepare_favicon
from features.social_cards.providers.social_post_provider import SocialPostProvider
from features.social_cards.social_card_models import (
    SocialCardMode,
    SocialCardRenderResult,
    SocialCardTemplateResult,
    SocialCardVideoInput,
    SocialLinkPreviewAsset,
    SocialLinkReference,
    SocialLinkReferenceAsset,
    SocialMediaAsset,
    SocialMediaItem,
    SocialPost,
    SocialPostRenderAssets,
)
from features.social_cards.theme import pick_theme
from features.videos.video_file_utils import VIDEO_PREPARATION_SLOTS
from util import log
from util.error_codes import (
    IMAGE_GENERATION_FAILED,
    MEDIA_DOWNLOAD_FAILED,
    MISSING_CHAT_CONTEXT,
    TOOL_NOT_FOUND,
    WEB_FETCH_FAILED,
)
from util.errors import ConfigurationError, ExternalServiceError, NotFoundError, ServiceError, ValidationError


class SocialCardOrchestrator:

    VISION_TOOL_TYPE: ToolType = ToolType.vision

    __api_tools: list[ConfiguredTool]
    __vision_tool: ConfiguredTool
    __di: DI

    def __init__(self, api_tools: list[ConfiguredTool], vision_tool: ConfiguredTool, di: DI):
        self.__api_tools = api_tools
        self.__vision_tool = vision_tool
        self.__di = di
        if self.__di.context.origin is None:
            raise ConfigurationError("An origin chat is required to generate a social card", MISSING_CHAT_CONTEXT)

    def execute(self, url: str, mode: SocialCardMode | None = None) -> SocialCardRenderResult:
        provider = self.__require_provider_for(url)
        post = provider.fetch(url)
        prepared_post, link_references = prepare_post_links(post)
        shortened_urls: dict[str, str | None] = {}
        shortener_available = True

        def shorten(target_url: str) -> str | None:
            nonlocal shortener_available
            if target_url in shortened_urls:
                return shortened_urls[target_url]
            if not shortener_available:
                return None
            result_url = self.__shorten_url(target_url)
            if result_url is None:
                shortener_available = False
            shortened_urls[target_url] = result_url
            return result_url

        with SocialCardAssetWorkspace(self.__di.photo_downloader()) as workspace:
            assets = self.__resolve_assets(prepared_post, workspace, shorten, link_references)
            theme = pick_theme(assets.avatar_path, [asset.path for asset in assets.media])
            short_url = shorten(prepared_post.source_url) or prepared_post.source_url
            static_output_path = workspace.new_path(".png")

            try:
                template = card_renderer.render(
                    post = prepared_post,
                    theme = theme,
                    assets = assets,
                    output_path = static_output_path,
                    short_url = short_url,
                )
            except Exception as e:
                raise ExternalServiceError("Card rendering failed", IMAGE_GENERATION_FAILED) from e

            output_path = static_output_path
            output_mode = SocialCardMode.IMAGE
            dynamic_media = [media for media in prepared_post.media if media.dynamic_media]
            if mode != SocialCardMode.IMAGE and dynamic_media:
                dynamic_output_path = workspace.new_path(".mp4")
                try:
                    video_inputs = self.__resolve_video_inputs(dynamic_media, template, workspace)
                    video_card_compositor.compose(
                        static_card_path = static_output_path,
                        media_inputs = video_inputs,
                        output_path = dynamic_output_path,
                    )
                    output_path = dynamic_output_path
                    output_mode = SocialCardMode.VIDEO
                except ServiceError as e:
                    log.w("Dynamic social-card rendering failed; using static card", e)

            attachment = self.__di.chat_attachment_service.save(
                attachment = ChatAttachment(chat_id = self.__di.context.origin.chat_id, uploader_user_id = self.__di.context.initiator.id),  # ruff: ignore[line-too-long]
                file_path = output_path,
            )
            public_url = self.__di.chat_attachment_service.create_public_url(attachment).url
            log.t(f"Social card generated successfully as {output_mode.value}")
            return SocialCardRenderResult(public_url = public_url, mode = output_mode)

    def __require_provider_for(self, url: str) -> SocialPostProvider:
        for provider_class in self.__di.social_post_provider_classes():
            if provider_class.can_handle(url):
                api_tool = self.__api_tool_for(provider_class.tool_type)
                if api_tool:
                    return self.__di.social_post_provider(provider_class, api_tool, self.__vision_tool)
                raise NotFoundError(f"Social cards require an API tool for '{provider_class.tool_type.value}'", TOOL_NOT_FOUND)
        raise ValidationError(f"Unsupported social post URL: {url}", WEB_FETCH_FAILED)

    def __api_tool_for(self, tool_type: ToolType) -> ConfiguredTool | None:
        for api_tool in self.__api_tools:
            if api_tool.purpose == tool_type:
                return api_tool
        return None

    def __resolve_assets(
        self,
        post: SocialPost,
        workspace: SocialCardAssetWorkspace,
        shorten,
        link_references: list[SocialLinkReference] | None = None,
    ) -> SocialPostRenderAssets:
        avatar_path = workspace.download_image(post.author.avatar_url) if post.author.avatar_url else None
        media_assets = self.__resolve_media_assets(post, workspace)
        link_preview_assets = self.__resolve_link_preview_assets(
            post, workspace, has_post_media = bool(media_assets), shorten = shorten,
        )
        link_reference_assets = [
            SocialLinkReferenceAsset(
                index = reference.index,
                expanded_url = reference.expanded_url,
                domain = reference.domain,
                short_url = shorten(reference.expanded_url),
            )
            for reference in (link_references or [])
        ]
        embedded_assets = self.__resolve_assets(post.embedded_post, workspace, shorten) if post.embedded_post else None
        return SocialPostRenderAssets(
            avatar_path = avatar_path,
            media = media_assets,
            link_previews = link_preview_assets,
            link_references = link_reference_assets,
            embedded_post = embedded_assets,
        )

    @staticmethod
    def __resolve_media_assets(post: SocialPost, workspace: SocialCardAssetWorkspace) -> list[SocialMediaAsset]:
        media_assets: list[SocialMediaAsset] = []
        for media in post.media:
            media_url = (media.preview_url or media.url) if media.dynamic_media else media.url or media.preview_url
            if not media_url:
                continue
            path = workspace.download_image(media_url)
            if path:
                media_assets.append(SocialMediaAsset(media = media, path = path))
        return media_assets

    @staticmethod
    def __resolve_video_inputs(
        dynamic_media: list[SocialMediaItem],
        template: SocialCardTemplateResult,
        workspace: SocialCardAssetWorkspace,
    ) -> list[SocialCardVideoInput]:
        video_inputs: list[SocialCardVideoInput] = []
        with VIDEO_PREPARATION_SLOTS:
            for media in dynamic_media:
                placement = next(
                    (placement for placement in template.media_placements if placement.media is media),
                    None,
                )
                dynamic = media.dynamic_media
                if placement is None or dynamic is None:
                    raise ExternalServiceError(
                        "Dynamic social-card media has no rendered poster",
                        MEDIA_DOWNLOAD_FAILED,
                    )
                media_path = workspace.download(dynamic.playback_url)
                if media_path is None:
                    raise ExternalServiceError(
                        "Could not download dynamic social-card media",
                        MEDIA_DOWNLOAD_FAILED,
                    )
                video_inputs.append(SocialCardVideoInput(media_path = media_path, placement = placement))
        return video_inputs

    def __resolve_link_preview_assets(
        self,
        post: SocialPost,
        workspace: SocialCardAssetWorkspace,
        has_post_media: bool,
        shorten,
    ) -> list[SocialLinkPreviewAsset]:
        link_preview_assets: list[SocialLinkPreviewAsset] = []
        for link_preview in post.link_previews:
            og_image_path = None
            if not has_post_media:
                if link_preview.image_url:
                    og_image_path = workspace.download_image(link_preview.image_url)
                if not og_image_path:
                    fallback_url = fetch_og_image_url(link_preview.expanded_url)
                    if fallback_url:
                        og_image_path = workspace.download_image(fallback_url)
            favicon_path = self.__resolve_favicon_path(link_preview.domain, link_preview.expanded_url, workspace)
            link_preview_assets.append(
                SocialLinkPreviewAsset(
                    link_preview = link_preview,
                    og_image_path = og_image_path,
                    favicon_path = favicon_path,
                    short_url = shorten(link_preview.expanded_url),
                ),
            )
        return link_preview_assets

    @staticmethod
    def __resolve_favicon_path(
        domain: str,
        expanded_url: str,
        workspace: SocialCardAssetWorkspace,
    ) -> Path | None:
        for favicon_url in find_favicon_urls(domain, expanded_url = expanded_url):
            source_path = workspace.download(favicon_url)
            if source_path:
                favicon_path = prepare_favicon(source_path, workspace.new_path(".png"))
                if favicon_path:
                    return favicon_path
        return None

    def __shorten_url(self, url: str) -> str | None:
        try:
            valid_until = datetime.now() + timedelta(days = 365)
            return self.__di.url_shortener(url, valid_until = valid_until).execute()
        except Exception as e:
            log.w("URL shortening failed, using original URL", e)
            return None
