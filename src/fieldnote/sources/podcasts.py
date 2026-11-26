"""Public podcast RSS feeds.

Fieldnote reads the feed and, when the show publishes a `podcast:transcript` URL,
fetches that file only if robots.txt allows it. Show notes for a different guest
are ignored so a popular feed cannot leak someone else's words into this brief.
"""

import re
import xml.etree.ElementTree as ET

from fieldnote.compliance import ComplianceError, robots_allowed, validate_public_https_url
from fieldnote.config import Settings
from fieldnote.http import Fetcher, FetchError
from fieldnote.models import EvidenceItem
from fieldnote.sources.common import assign_timestamp

TRANSCRIPT_TAG = "{https://podcastindex.org/namespace/1.0}transcript"
TAG_RE = re.compile(r"<[^>]+>")


def gather_podcasts(
    feed_urls: list[str],
    full_name: str,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[list[EvidenceItem], list[str]]:
    evidence: list[EvidenceItem] = []
    flags: list[str] = []
    for feed_url in feed_urls:
        try:
            validate_public_https_url(feed_url)
        except ComplianceError:
            flags.append("blocked_host")
            continue
        if not _allowed(feed_url, fetcher, settings):
            flags.append("feed_blocked_by_robots")
            continue
        try:
            result = fetcher.get(
                feed_url,
                headers={"User-Agent": settings.user_agent},
                bucket="podcast",
            )
        except FetchError:
            flags.append("feed_fetch_failed")
            continue
        if result.status != 200:
            flags.append("feed_fetch_failed")
            continue
        try:
            root = ET.fromstring(result.body)
        except ET.ParseError:
            flags.append("feed_bad_xml")
            continue
        channel = root.find("channel")
        if channel is None:
            flags.append("feed_bad_xml")
            continue
        show = (channel.findtext("title") or "podcast").strip()
        for item in channel.findall("item"):
            built, item_flags = _episode(item, show, full_name, fetcher, settings)
            flags.extend(item_flags)
            if built is not None:
                evidence.append(built)
    return evidence, flags


def _episode(
    item: ET.Element,
    show: str,
    full_name: str,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[EvidenceItem | None, list[str]]:
    flags: list[str] = []
    title = (item.findtext("title") or "").strip()
    description = TAG_RE.sub("", (item.findtext("description") or "")).strip()
    link = (item.findtext("link") or "").strip()
    if full_name.casefold() not in f"{title}\n{description}".casefold():
        return None, flags
    transcript_url = None
    transcript_el = item.find(TRANSCRIPT_TAG)
    if transcript_el is not None:
        transcript_url = (transcript_el.attrib.get("url") or "").strip() or None
    if transcript_url:
        try:
            validate_public_https_url(transcript_url)
        except ComplianceError:
            flags.append("blocked_host")
            transcript_url = None
        else:
            if not _allowed(transcript_url, fetcher, settings):
                flags.append("transcript_blocked_by_robots")
                transcript_url = None
    excerpt = None
    source_type = "podcast_shownotes"
    source_url = link
    if transcript_url:
        try:
            fetched = fetcher.get(
                transcript_url,
                headers={"User-Agent": settings.user_agent},
                bucket="podcast",
            )
        except FetchError:
            flags.append("transcript_fetch_failed")
            fetched = None
        if fetched is not None and fetched.status == 200:
            excerpt = fetched.body.decode("utf-8", errors="replace").strip()
            source_type = "podcast_transcript"
            source_url = transcript_url
    if not excerpt and description:
        excerpt = description
        source_url = link or source_url
        source_type = "podcast_shownotes"
    if not excerpt or not source_url:
        return None, flags
    evidence = assign_timestamp(
        EvidenceItem(
            source_type=source_type,  # type: ignore[arg-type]
            url=source_url,
            title=title or show,
            excerpt=excerpt[:4000],
            retrieved_at="",
            usable_for_personalization=True,
            metadata={"show": show, "episode": title},
        )
    )
    return evidence, flags


def _allowed(url: str, fetcher: Fetcher, settings: Settings) -> bool:
    return robots_allowed(
        url,
        fetcher,
        settings.user_agent,
        allow_if_missing=settings.data_mode == "live",
    )
