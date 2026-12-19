import re
from dataclasses import replace

from features.social_cards.social_card_models import SocialLinkReference, SocialPost
from features.web_browsing.uri_cleanup import extract_domain

MAX_LINK_PREVIEWS = 2

_URL_RE = re.compile(r"https?://\S+")
_TRAILING_PUNCT = ".,;:!?"
_CLOSING_PAIRS = {")": "(", "]": "[", "}": "{"}


def _trim_url_token(token: str) -> str:
    url = token
    while url:
        last = url[-1]
        if last in _TRAILING_PUNCT:
            url = url[:-1]
            continue
        opener = _CLOSING_PAIRS.get(last)
        if opener and url.count(last) > url.count(opener):
            url = url[:-1]
            continue
        break
    return url


def prepare_post_links(post: SocialPost) -> tuple[SocialPost, list[SocialLinkReference]]:
    capped_previews = list(post.link_previews[:MAX_LINK_PREVIEWS])
    matches: list[tuple[int, int, str]] = []
    for match in _URL_RE.finditer(post.text):
        url = _trim_url_token(match.group(0))
        if url:
            matches.append((match.start(), match.start() + len(url), url))

    if not matches:
        return replace(post, link_previews = capped_previews), []

    preview_urls = {preview.expanded_url.rstrip("/") for preview in capped_previews}
    if 1 <= len(matches) <= MAX_LINK_PREVIEWS and all(url.rstrip("/") in preview_urls for _, _, url in matches):
        tail_remainder = post.text[matches[0][0]:]
        for _, _, url in matches:
            tail_remainder = tail_remainder.replace(url, "", 1)
        if not tail_remainder.strip():
            stripped_text = post.text[:matches[0][0]].rstrip()
            return replace(post, text = stripped_text, link_previews = capped_previews), []

    references: list[SocialLinkReference] = []
    url_to_index: dict[str, int] = {}
    parts: list[str] = []
    cursor = 0
    for start, end, url in matches:
        norm = url.rstrip("/")
        index = url_to_index.get(norm)
        if index is None:
            index = len(references) + 1
            url_to_index[norm] = index
            references.append(
                SocialLinkReference(
                    index = index,
                    expanded_url = url,
                    domain = extract_domain(url),
                ),
            )
        parts.append(post.text[cursor:start])
        parts.append(f"[{index}]")
        cursor = end
    parts.append(post.text[cursor:])

    return replace(post, text = "".join(parts), link_previews = capped_previews), references
