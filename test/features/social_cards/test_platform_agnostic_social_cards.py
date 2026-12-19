import subprocess
from pathlib import Path
from typing import Generator

import pytest
import stubs
from PIL import Image

from features.social_cards import card_renderer, card_template, video_card_compositor
from features.social_cards.card_layout import (
    CARD_INNER_PAD,
    CARD_OUTER_PAD,
    FONT_SIZE_BODY,
    FONT_SIZE_TITLE,
    PHOTO_CORNER_RADIUS,
    card_width_from_text,
)
from features.social_cards.card_links import prepare_post_links
from features.social_cards.link_preview import prepare_favicon
from features.social_cards.social_card_models import (
    SocialCardMode,
    SocialMediaKind,
)
from features.social_cards.video_card_timeline import plan_timeline
from features.videos.video_file_utils import inspect_video, video_meets_constraints
from util.config import config
from util.error_codes import INVALID_SOCIAL_CARD_VIDEO_CONFIGURATION, SOCIAL_CARD_VIDEO_COMPOSITION_FAILED
from util.errors import ConfigurationError, ExternalServiceError


@pytest.fixture
def local_logos(tmp_path: Path) -> Generator[None, None, None]:
    original_logos = config.logos.copy()
    original_cache = card_template._LOGO_CACHE.copy()
    logo_path = tmp_path / "logo.svg"
    logo_path.write_bytes(stubs.external.svg_bytes())
    try:
        for key in {*config.logos, "x-light", "x-dark"}:
            config.logos[key] = logo_path.as_uri()
        card_template._LOGO_CACHE.clear()
        yield
    finally:
        config.logos.clear()
        config.logos.update(original_logos)
        card_template._LOGO_CACHE.clear()
        card_template._LOGO_CACHE.update(original_cache)


def _run_test_ffmpeg(*arguments: str) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *arguments],
        capture_output = True,
        check = True,
    )


def _extract_frame(video_path: Path, output_path: Path, timestamp: float) -> Image.Image:
    _run_test_ffmpeg(
        "-ss", str(timestamp),
        "-i", str(video_path),
        "-frames:v", "1",
        str(output_path),
    )
    with Image.open(output_path) as frame:
        return frame.convert("RGB")


def _assert_color(pixel: tuple[int, int, int], expected: tuple[int, int, int], tolerance: int = 40) -> None:
    assert all(abs(actual - target) <= tolerance for actual, target in zip(pixel, expected, strict = True))


def _audio_is_silent(video_path: Path, start: float, duration: float) -> bool:
    result = subprocess.run(
        [
            "ffmpeg",
            "-v", "info",
            "-ss", str(start),
            "-t", str(duration),
            "-i", str(video_path),
            "-map", "0:a:0",
            "-af", "volumedetect",
            "-f", "null",
            "-",
        ],
        capture_output = True,
        check = True,
        text = True,
    )
    for line in result.stderr.splitlines():
        if "max_volume:" not in line:
            continue
        measured_volume = line.partition("max_volume:")[2].split()[0]
        return measured_volume == "-inf" or float(measured_volume) <= -80
    return False


@pytest.fixture(scope = "module")
def video_sources(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("social-card-video-sources")
    landscape = root / "landscape-audio.mp4"
    portrait = root / "portrait-silent.mp4"
    _run_test_ffmpeg(
        "-f", "lavfi",
        "-i", "color=c=red:size=160x90:rate=30:d=0.5",
        "-f", "lavfi",
        "-i", "sine=frequency=440:sample_rate=44100:duration=1",
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        str(landscape),
    )
    _run_test_ffmpeg(
        "-f", "lavfi",
        "-i", "color=c=green:size=90x160:rate=30:d=1",
        "-an",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        str(portrait),
    )
    portrait_long = root / "portrait-long-silent.mp4"
    _run_test_ffmpeg(
        "-f", "lavfi",
        "-i", "color=c=green:size=90x160:rate=30:d=3",
        "-an",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        str(portrait_long),
    )
    return {"landscape": landscape, "portrait": portrait, "portrait_long": portrait_long}


def test_social_post_domain_holds_platform_neutral_rendering_data(tmp_path: Path) -> None:
    media = stubs.domain.social_media_item(url = "https://example.com/image.jpg")
    link_preview = stubs.domain.social_link_preview(expanded_url = "https://example.com/article", title = "Example")
    embedded_post = stubs.domain.social_post(
        platform = stubs.domain.social_platform_brand(logo_light_key = "x_logo_light", logo_dark_key = "x_logo_dark"),
        author = stubs.domain.social_author(additional_profile_info = "Other", handle = "@other"),
        text = "embedded",
        source_url = "https://x.com/other/status/2",
    )

    post = stubs.domain.social_post(
        platform = stubs.domain.social_platform_brand(logo_light_key = "x_logo_light", logo_dark_key = "x_logo_dark"),
        author = stubs.domain.social_author(additional_profile_info = "Jane", handle = "@jane_doe"),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        media = [media],
        link_previews = [link_preview],
        embedded_post = embedded_post,
    )
    assets = stubs.domain.social_post_render_assets(
        avatar_path = tmp_path / "avatar.png",
        media = [stubs.domain.social_media_asset(media = media, path = tmp_path / "media.png")],
        link_previews = [
            stubs.domain.social_link_preview_asset(link_preview = link_preview, favicon_path = tmp_path / "favicon.png"),
        ],
        embedded_post = stubs.domain.social_post_render_assets(avatar_path = tmp_path / "embedded-avatar.png"),
    )

    assert post.author.handle == "@jane_doe"
    assert post.media[0].kind == SocialMediaKind.IMAGE
    assert post.link_previews[0].domain == "example.com"
    assert post.embedded_post is embedded_post
    assert assets.media[0].media is media
    assert assets.link_previews[0].link_preview is link_preview
    assert assets.embedded_post is not None


def test_dynamic_social_card_contracts_are_platform_neutral() -> None:
    dynamic = stubs.domain.social_dynamic_media(playback_url = "https://example.com/video.mp4")
    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO, dynamic_media = dynamic)
    result = stubs.domain.social_card_render_result(mode = SocialCardMode.VIDEO, public_url = "https://example.com/card.mp4")

    assert SocialCardMode.IMAGE.value == "image"
    assert SocialCardMode.VIDEO.value == "video"
    assert media.dynamic_media is dynamic
    assert result.public_url == "https://example.com/card.mp4"
    assert result.mode == SocialCardMode.VIDEO


@pytest.mark.usefixtures("local_logos")
def test_card_renderer_writes_png_to_path(tmp_path: Path) -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )
    assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None)
    output_path = tmp_path / "card.png"
    result = card_renderer.render(
        post = post,
        theme = stubs.domain.theme_colors(),
        assets = assets,
        output_path = output_path,
        short_url = post.source_url,
    )

    assert "hello world" in result.svg
    assert result.width > 0
    assert result.height > 0
    with Image.open(output_path) as rendered:
        assert rendered.format == "PNG"
        assert rendered.size == (result.width, result.height)


@pytest.mark.usefixtures("local_logos")
def test_card_template_consumes_neutral_social_post() -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None),
        short_url = post.source_url,
    )

    assert "hello world" in result.svg
    assert "x.com/jane_doe/status/1" in result.svg


@pytest.mark.usefixtures("local_logos")
def test_titled_post_renders_bold_title_above_body() -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )
    post.title = "Breaking News"

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None),
        short_url = post.source_url,
    )

    assert f'font-size="{FONT_SIZE_TITLE}"' in result.svg
    assert "Breaking News" in result.svg
    title_index = result.svg.index("Breaking News")
    body_index = result.svg.index("hello world")
    assert title_index < body_index


@pytest.mark.usefixtures("local_logos")
def test_title_wraps_across_lines() -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )
    post.title = " ".join(["extraordinarily-long-title-word"] * 40)

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None),
        short_url = post.source_url,
    )

    assert result.svg.count(f'font-size="{FONT_SIZE_TITLE}"') > 1


@pytest.mark.usefixtures("local_logos")
def test_title_only_post_reserves_no_body_region() -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )
    post.title = "Just a title"
    post.text = ""

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None),
        short_url = post.source_url,
    )

    assert "Just a title" in result.svg
    assert f'font-size="{FONT_SIZE_BODY}"' not in result.svg


@pytest.mark.usefixtures("local_logos")
def test_untitled_post_renders_unchanged() -> None:
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = stubs.domain.social_post_render_assets(media = [], link_previews = [], avatar_path = None),
        short_url = post.source_url,
    )

    assert post.title is None
    assert f'font-size="{FONT_SIZE_TITLE}"' not in result.svg
    assert "hello world" in result.svg


def test_card_width_from_text_includes_title_length() -> None:
    body = "x" * 400
    assert card_width_from_text(body) == 800
    assert card_width_from_text(body, "y" * 200) == 1000


@pytest.mark.usefixtures("local_logos")
def test_card_renderer_resolves_local_image_paths(tmp_path: Path) -> None:
    media = stubs.domain.social_media_item()
    link_preview = stubs.domain.social_link_preview(
    )
    favicon_path = prepare_favicon(
        stubs.external.image_file(tmp_path / "favicon-source.png"),
        tmp_path / "favicon.png",
    )
    assets = stubs.domain.social_post_render_assets(
        avatar_path = stubs.external.image_file(tmp_path / "avatar.png"),
        media = [stubs.domain.social_media_asset(
            media = media,
            path = stubs.external.image_file(tmp_path / "photo.png", (160, 90), color = (100, 50, 25)),
        )],
        link_previews = [
            stubs.domain.social_link_preview_asset(
                link_preview = link_preview,
                og_image_path = stubs.external.image_file(tmp_path / "og-image.png", (300, 200)),
                favicon_path = favicon_path,
            ),
        ],
    )
    output_path = tmp_path / "card.png"

    result = card_renderer.render(
        post = stubs.domain.social_post(
            platform = stubs.domain.social_platform_brand(logo_light_key = "x_logo_light", logo_dark_key = "x_logo_dark"),
            author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
            text = "hello world",
            source_url = "https://x.com/jane_doe/status/1",
            title = None,
            media = [],
            link_previews = [],
        ),
        theme = stubs.domain.theme_colors(),
        assets = assets,
        output_path = output_path,
        short_url = "https://short.example/1",
    )

    with Image.open(output_path) as rendered:
        assert rendered.size == (result.width, result.height)
        assert rendered.format == "PNG"
        placement = result.media_placements[0]
        center = (placement.x + placement.width // 2, placement.y + placement.height // 2)
        assert rendered.convert("RGB").getpixel(center) == (100, 50, 25)


@pytest.mark.usefixtures("local_logos")
def test_dynamic_media_is_full_width_before_tiled_photos(tmp_path: Path) -> None:
    video_one = stubs.domain.social_media_item(
        kind = SocialMediaKind.VIDEO,
        preview_url = "https://example.com/video-one.jpg",
        dynamic_media = stubs.domain.social_dynamic_media(playback_url = "https://example.com/video-one.mp4"),
    )
    photo_one = stubs.domain.social_media_item(url = "https://example.com/photo-one.jpg")
    video_two = stubs.domain.social_media_item(
        kind = SocialMediaKind.GIF,
        preview_url = "https://example.com/video-two.jpg",
        dynamic_media = stubs.domain.social_dynamic_media(playback_url = "https://example.com/video-two.mp4"),
    )
    photo_two = stubs.domain.social_media_item(url = "https://example.com/photo-two.jpg")
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "hello world",
        source_url = "https://x.com/jane_doe/status/1",
        title = None,
        media = [],
        link_previews = [],
    )
    post.media = [photo_one, video_one, photo_two, video_two]
    assets = stubs.domain.social_post_render_assets(
        media = [
            stubs.domain.social_media_asset(media = photo_one, path = stubs.external.image_file(tmp_path / "photo-one.png")),
            stubs.domain.social_media_asset(media = video_one, path = stubs.external.image_file(tmp_path / "video-one.png", (160, 90))),  # ruff: ignore[line-too-long]
            stubs.domain.social_media_asset(media = photo_two, path = stubs.external.image_file(tmp_path / "photo-two.png")),
            stubs.domain.social_media_asset(media = video_two, path = stubs.external.image_file(tmp_path / "video-two.png", (160, 90))),  # ruff: ignore[line-too-long]
        ],
    )

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = assets,
        short_url = post.source_url,
    )

    assert [placement.media for placement in result.media_placements] == [video_one, video_two, photo_one, photo_two]
    for placement in result.media_placements[:2]:
        assert placement.x == CARD_OUTER_PAD + CARD_INNER_PAD
        assert placement.width == 800 - 2 * CARD_INNER_PAD
        assert (
            placement.top_left_radius,
            placement.top_right_radius,
            placement.bottom_right_radius,
            placement.bottom_left_radius,
        ) == (PHOTO_CORNER_RADIUS,) * 4
    assert result.media_placements[2].y > result.media_placements[1].y
    assert str(tmp_path.resolve()) in result.svg


def test_video_card_compositor_preserves_audio_freezes_last_frame_and_masks_corners(
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 201), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"
    placement = stubs.domain.social_media_placement(
        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
        x = 20,
        y = 30,
        width = 100,
        height = 80,
        top_left_radius = 20,
        top_right_radius = 20,
        bottom_right_radius = 20,
        bottom_left_radius = 20,
    )

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["landscape"],
                placement = placement,
            ),
        ],
        output_path,
    )

    metadata = inspect_video(str(output_path))
    assert video_meets_constraints(metadata)
    assert (metadata.width, metadata.height) == (200, 202)
    assert metadata.audio_stream_count == 1
    assert metadata.duration_seconds == pytest.approx(1, abs = 0.1)
    assert list(tmp_path.glob("*-mask.png")) == []

    early_frame = _extract_frame(output_path, tmp_path / "early.png", 0.2)
    late_frame = _extract_frame(output_path, tmp_path / "late.png", 0.9)
    for frame in (early_frame, late_frame):
        _assert_color(frame.getpixel((placement.x + placement.width // 2, placement.y + placement.height // 2)), (255, 0, 0))
        for corner in (
            (placement.x, placement.y),
            (placement.x + placement.width - 1, placement.y),
            (placement.x + placement.width - 1, placement.y + placement.height - 1),
            (placement.x, placement.y + placement.height - 1),
        ):
            _assert_color(frame.getpixel(corner), (255, 255, 0))


def test_video_card_compositor_scales_portrait_video_and_generates_silent_audio(
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 240), color = (0, 0, 255))
    output_path = tmp_path / "card.mp4"
    placement = stubs.domain.social_media_placement(
        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
        x = 20,
        y = 30,
        width = 100,
        height = 178,
        top_left_radius = 20,
        top_right_radius = 20,
        bottom_right_radius = 20,
        bottom_left_radius = 20,
    )

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["portrait"],
                placement = placement,
            ),
        ],
        output_path,
    )

    metadata = inspect_video(str(output_path))
    assert video_meets_constraints(metadata)
    assert metadata.audio_stream_count == 1
    frame = _extract_frame(output_path, tmp_path / "portrait.png", 0.5)
    _assert_color(frame.getpixel((placement.x - 2, placement.y + placement.height // 2)), (0, 0, 255))
    _assert_color(frame.getpixel((placement.x + 2, placement.y + placement.height // 2)), (0, 128, 0))
    _assert_color(frame.getpixel((placement.x + placement.width // 2, placement.y + placement.height // 2)), (0, 128, 0))


def test_video_card_compositor_trims_to_configured_duration(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 200), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"
    original_limit = config.social_card_video_max_duration_s
    request.addfinalizer(lambda: setattr(config, "social_card_video_max_duration_s", original_limit))
    config.social_card_video_max_duration_s = 1

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["portrait_long"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                    x = 20,
                    y = 30,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
        ],
        output_path,
    )

    assert inspect_video(str(output_path)).duration_seconds == pytest.approx(1, abs = 0.1)


def test_video_card_compositor_rejects_invalid_duration_configuration(
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    original_limit = config.social_card_video_max_duration_s
    request.addfinalizer(lambda: setattr(config, "social_card_video_max_duration_s", original_limit))
    config.social_card_video_max_duration_s = 0
    output_path = tmp_path / "card.mp4"

    with pytest.raises(ConfigurationError) as error:
        video_card_compositor.compose(
            tmp_path / "static.png",
            [],
            output_path,
        )

    assert error.value.error_code == INVALID_SOCIAL_CARD_VIDEO_CONFIGURATION
    assert not output_path.exists()


def test_video_card_compositor_removes_partial_output_and_mask_after_process_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 200), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"

    run_process = subprocess.run

    def fail_process(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if Path(command[0]).name != "ffmpeg":
            return run_process(command, **kwargs)
        output_path.write_bytes(b"partial")
        return stubs.external.process_result(args = command, returncode = 1, stderr = "failed")

    # only fail the FFmpeg process; metadata inspection and composition logic remain real
    monkeypatch.setattr(video_card_compositor.subprocess, "run", fail_process)

    with pytest.raises(ExternalServiceError) as error:
        video_card_compositor.compose(
            static_card_path,
            [
                stubs.domain.social_card_video_input(
                    media_path = video_sources["landscape"],
                    placement = stubs.domain.social_media_placement(
                        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                        x = 20,
                        y = 30,
                        width = 100,
                        height = 80,
                        top_left_radius = 20,
                        top_right_radius = 20,
                        bottom_right_radius = 20,
                        bottom_left_radius = 20,
                    ),
                ),
            ],
            output_path,
        )

    assert error.value.error_code == SOCIAL_CARD_VIDEO_COMPOSITION_FAILED
    assert not output_path.exists()
    assert list(tmp_path.glob("*-mask.png")) == []


def test_video_card_compositor_reports_timeout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 200), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"

    run_process = subprocess.run

    def time_out_process(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if Path(command[0]).name != "ffmpeg":
            return run_process(command, **kwargs)
        raise subprocess.TimeoutExpired(["ffmpeg"], 300)

    # a subprocess timeout cannot be reproduced cheaply with local media
    monkeypatch.setattr(video_card_compositor.subprocess, "run", time_out_process)

    with pytest.raises(ExternalServiceError) as error:
        video_card_compositor.compose(
            static_card_path,
            [
                stubs.domain.social_card_video_input(
                    media_path = video_sources["landscape"],
                    placement = stubs.domain.social_media_placement(
                        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                        x = 20,
                        y = 30,
                        width = 100,
                        height = 80,
                        top_left_radius = 20,
                        top_right_radius = 20,
                        bottom_right_radius = 20,
                        bottom_left_radius = 20,
                    ),
                ),
            ],
            output_path,
        )

    assert error.value.error_code == SOCIAL_CARD_VIDEO_COMPOSITION_FAILED
    assert "timed out" in str(error.value)
    assert not output_path.exists()


def test_video_card_compositor_rejects_empty_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (200, 200), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"
    run_process = subprocess.run

    def empty_output(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if Path(command[0]).name != "ffmpeg":
            return run_process(command, **kwargs)
        return stubs.external.process_result(args = command)

    # simulate a successful system process that produces no file
    monkeypatch.setattr(video_card_compositor.subprocess, "run", empty_output)

    with pytest.raises(ExternalServiceError) as error:
        video_card_compositor.compose(
            static_card_path,
            [
                stubs.domain.social_card_video_input(
                    media_path = video_sources["landscape"],
                    placement = stubs.domain.social_media_placement(
                        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                        x = 20,
                        y = 30,
                        width = 100,
                        height = 80,
                        top_left_radius = 20,
                        top_right_radius = 20,
                        bottom_right_radius = 20,
                        bottom_left_radius = 20,
                    ),
                ),
            ],
            output_path,
        )

    assert error.value.error_code == SOCIAL_CARD_VIDEO_COMPOSITION_FAILED
    assert "empty output" in str(error.value)


def test_video_card_timeline_plans_source_order_under_one_accumulated_cap() -> None:
    timeline = plan_timeline([80.0, 80.0, 10.0], max_duration_seconds = 120.0)

    assert [(segment.source_index, segment.start_seconds, segment.duration_seconds) for segment in timeline] == [
        (0, 0.0, 80.0),
        (1, 80.0, 40.0),
    ]
    assert timeline[-1].end_seconds == 120.0


def test_video_card_compositor_plays_videos_sequentially_with_active_audio_only(
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    static_card = stubs.external.image_bitmap(size = (160, 220), color = (0, 0, 0))
    static_card.paste("yellow", (20, 20, 120, 100))
    static_card.paste("blue", (20, 120, 120, 200))
    static_card.save(static_card_path)
    output_path = tmp_path / "card.mp4"
    first_placement = stubs.domain.social_media_placement(
        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
        x = 20,
        y = 20,
        width = 100,
        height = 80,
        top_left_radius = 20,
        top_right_radius = 20,
        bottom_right_radius = 20,
        bottom_left_radius = 20,
    )
    second_placement = stubs.domain.social_media_placement(
        media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
        x = 20,
        y = 120,
        width = 100,
        height = 80,
        top_left_radius = 20,
        top_right_radius = 20,
        bottom_right_radius = 20,
        bottom_left_radius = 20,
    )

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(media_path = video_sources["landscape"], placement = first_placement),
            stubs.domain.social_card_video_input(media_path = video_sources["portrait"], placement = second_placement),
        ],
        output_path,
    )

    assert inspect_video(str(output_path)).duration_seconds == pytest.approx(2, abs = 0.1)
    first_segment = _extract_frame(output_path, tmp_path / "first-segment.png", 0.5)
    second_segment = _extract_frame(output_path, tmp_path / "second-segment.png", 1.8)
    _assert_color(first_segment.getpixel((70, 60)), (255, 0, 0))
    _assert_color(first_segment.getpixel((70, 160)), (0, 0, 255))
    _assert_color(second_segment.getpixel((70, 60)), (255, 0, 0))
    _assert_color(second_segment.getpixel((70, 160)), (0, 128, 0))
    assert not _audio_is_silent(output_path, start = 0.1, duration = 0.7)
    assert _audio_is_silent(output_path, start = 1.1, duration = 0.7)


def test_video_card_compositor_plays_video_then_gif_with_silent_gif_audio(
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    static_card = stubs.external.image_bitmap(size = (160, 220), color = (0, 0, 0))
    static_card.paste("yellow", (20, 20, 120, 100))
    static_card.paste("blue", (20, 120, 120, 200))
    static_card.save(static_card_path)
    output_path = tmp_path / "card.mp4"

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["portrait"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                    x = 20,
                    y = 20,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
            stubs.domain.social_card_video_input(
                media_path = video_sources["landscape"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.GIF),
                    x = 20,
                    y = 120,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
        ],
        output_path,
    )

    gif_segment = _extract_frame(output_path, tmp_path / "gif-segment.png", 1.5)
    _assert_color(gif_segment.getpixel((70, 60)), (0, 128, 0))
    _assert_color(gif_segment.getpixel((70, 160)), (255, 0, 0))
    assert _audio_is_silent(output_path, start = 0.1, duration = 1.7)


def test_video_card_compositor_keeps_gif_only_output_silent(
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    stubs.external.image_file(static_card_path, size = (160, 120), color = (255, 255, 0))
    output_path = tmp_path / "card.mp4"

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["landscape"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.GIF),
                    x = 20,
                    y = 20,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
        ],
        output_path,
    )

    assert inspect_video(str(output_path)).audio_stream_count == 1
    assert _audio_is_silent(output_path, start = 0.1, duration = 0.7)


def test_video_card_compositor_truncates_active_item_and_does_not_start_later_items(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    video_sources: dict[str, Path],
) -> None:
    static_card_path = tmp_path / "static.png"
    static_card = stubs.external.image_bitmap(size = (160, 320), color = (0, 0, 0))
    static_card.paste("yellow", (20, 20, 120, 100))
    static_card.paste("blue", (20, 120, 120, 200))
    static_card.paste("magenta", (20, 220, 120, 300))
    static_card.save(static_card_path)
    output_path = tmp_path / "card.mp4"
    original_limit = config.social_card_video_max_duration_s
    request.addfinalizer(lambda: setattr(config, "social_card_video_max_duration_s", original_limit))
    config.social_card_video_max_duration_s = 2

    video_card_compositor.compose(
        static_card_path,
        [
            stubs.domain.social_card_video_input(
                media_path = video_sources["landscape"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                    x = 20,
                    y = 20,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
            stubs.domain.social_card_video_input(
                media_path = video_sources["portrait_long"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                    x = 20,
                    y = 120,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
            stubs.domain.social_card_video_input(
                media_path = video_sources["landscape"],
                placement = stubs.domain.social_media_placement(
                    media = stubs.domain.social_media_item(kind = SocialMediaKind.VIDEO),
                    x = 20,
                    y = 220,
                    width = 100,
                    height = 80,
                    top_left_radius = 20,
                    top_right_radius = 20,
                    bottom_right_radius = 20,
                    bottom_left_radius = 20,
                ),
            ),
        ],
        output_path,
    )

    assert inspect_video(str(output_path)).duration_seconds == pytest.approx(2, abs = 0.1)
    final_segment = _extract_frame(output_path, tmp_path / "final-segment.png", 1.9)
    _assert_color(final_segment.getpixel((70, 60)), (255, 0, 0))
    _assert_color(final_segment.getpixel((70, 160)), (0, 128, 0))
    _assert_color(final_segment.getpixel((70, 260)), (255, 0, 255))


def test_prepare_post_links_strips_trailing_preview_only_links_under_policy_1() -> None:
    preview = stubs.domain.social_link_preview(expanded_url = "https://example.com/story", domain = "example.com")
    post = stubs.domain.social_post(
        text = "Read this article https://example.com/story",
        link_previews = [preview],
    )

    prepared, references = prepare_post_links(post)

    assert prepared.text == "Read this article"
    assert len(prepared.link_previews) == 1
    assert references == []


def test_prepare_post_links_numbers_inline_links_deduplicates_and_caps_previews_at_two() -> None:
    previews = [
        stubs.domain.social_link_preview(expanded_url = f"https://api{i}.example.dev", domain = f"api{i}.example.dev")
        for i in range(1, 4)
    ]
    post = stubs.domain.social_post(
        text = "- A: https://api1.example.dev\n- B: https://api2.example.dev / https://api1.example.dev\n- C: https://api3.example.dev",  # ruff: ignore[line-too-long]
        link_previews = previews,
    )

    prepared, references = prepare_post_links(post)

    assert prepared.text == "- A: [1]\n- B: [2] / [1]\n- C: [3]"
    assert len(prepared.link_previews) == 2
    assert [(r.index, r.domain) for r in references] == [
        (1, "api1.example.dev"),
        (2, "api2.example.dev"),
        (3, "api3.example.dev"),
    ]


@pytest.mark.usefixtures("local_logos")
def test_card_template_renders_inline_markers_references_and_embedded_urls() -> None:
    embedded = stubs.domain.social_post(text = "- Postcodes: http://openplzapi.org", media = [], link_previews = [])
    post = stubs.domain.social_post(
        author = stubs.domain.social_author(handle = "@jane_doe", avatar_url = None),
        text = "Check [1] and literal [9]",
        media = [],
        link_previews = [],
        embedded_post = embedded,
    )
    assets = stubs.domain.social_post_render_assets(
        avatar_path = None,
        media = [],
        link_previews = [],
        link_references = [
            stubs.domain.social_link_reference_asset(
                index = 1,
                expanded_url = "https://openplzapi.org",
                domain = "openplzapi.org",
                short_url = "https://to.appifyhub.com/k8M2p",
            ),
        ],
        embedded_post = stubs.domain.social_post_render_assets(avatar_path = None, media = [], link_previews = []),
    )

    result = card_template.build_svg(
        post = post,
        theme = stubs.domain.theme_colors(),
        card_width = 800,
        assets = assets,
        short_url = "https://to.appifyhub.com/post1",
    )

    assert "to.appifyhub.com/k8M2p" in result.svg
    assert " · openplzapi.org" in result.svg
    assert "openplzapi.org" in result.svg
    assert "http://openplzapi.org" not in result.svg
