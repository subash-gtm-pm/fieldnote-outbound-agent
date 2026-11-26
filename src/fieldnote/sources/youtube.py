"""YouTube captions.

Mock mode reads a recorded WebVTT fixture. Live mode may list caption tracks with
the official Data API. It does not download transcript text unless the operator
also supplies an OAuth token, and it never calls the unofficial timedtext endpoint.
"""

import re
from urllib.parse import urlencode

from fieldnote.compliance import robots_allowed
from fieldnote.config import Settings
from fieldnote.http import Fetcher, FetchError
from fieldnote.models import EvidenceItem
from fieldnote.sources.common import assign_timestamp, loads_json

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def gather_youtube(
    video_ids: list[str],
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[list[EvidenceItem], list[str]]:
    evidence: list[EvidenceItem] = []
    flags: list[str] = []
    for video_id in video_ids:
        if not VIDEO_ID_RE.fullmatch(video_id):
            flags.append("youtube_id_rejected")
            continue
        if settings.data_mode == "mock":
            caption_url = f"https://fixtures.fieldnote.invalid/youtube/{video_id}.vtt"
            if not robots_allowed(
                caption_url,
                fetcher,
                settings.user_agent,
                allow_if_missing=False,
            ):
                flags.append("youtube_blocked_by_robots")
                continue
            item, item_flags = _mock_caption(video_id, fetcher, settings)
        else:
            item, item_flags = _live_caption(video_id, fetcher, settings)
        flags.extend(item_flags)
        if item is not None:
            evidence.append(item)
    return evidence, flags


def _mock_caption(
    video_id: str,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[EvidenceItem | None, list[str]]:
    url = f"https://fixtures.fieldnote.invalid/youtube/{video_id}.vtt"
    try:
        result = fetcher.get(url, headers={"User-Agent": settings.user_agent}, bucket="youtube")
    except FetchError:
        return None, ["youtube_fixture_missing"]
    if result.status != 200:
        return None, ["youtube_fixture_missing"]
    text, talk = parse_vtt(result.body.decode("utf-8", errors="replace"))
    if not text.strip():
        return None, ["youtube_fixture_empty"]
    return (
        assign_timestamp(
            EvidenceItem(
                source_type="youtube_caption",
                url=f"https://fixtures.fieldnote.invalid/youtube/{video_id}",
                title=talk or f"YouTube captions {video_id}",
                excerpt=text[:4000],
                retrieved_at="",
                usable_for_personalization=True,
                metadata={"talk": talk or video_id, "video_id": video_id},
            )
        ),
        [],
    )


def _live_caption(
    video_id: str,
    fetcher: Fetcher,
    settings: Settings,
) -> tuple[EvidenceItem | None, list[str]]:
    if not settings.youtube_api_key:
        return None, ["youtube_skipped_no_key"]
    query = urlencode(
        {
            "part": "snippet",
            "videoId": video_id,
            "key": settings.youtube_api_key,
        }
    )
    list_url = f"https://www.googleapis.com/youtube/v3/captions?{query}"
    try:
        result = fetcher.get(
            list_url,
            headers={"User-Agent": settings.user_agent},
            bucket="youtube",
        )
    except FetchError:
        return None, ["youtube_unavailable"]
    if result.status != 200:
        return None, [f"youtube_error_{result.status}"]
    payload = loads_json(result.body)
    items = payload.get("items") if isinstance(payload, dict) else None
    if not items:
        return None, ["youtube_no_caption_track"]
    if not settings.youtube_oauth_token:
        return (
            assign_timestamp(
                EvidenceItem(
                    source_type="youtube_caption_unavailable",
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    title="YouTube caption track (not downloaded)",
                    excerpt=(
                        "A caption track is listed for this video, but Fieldnote does not "
                        "download YouTube captions without OAuth. No transcript text was retrieved."
                    ),
                    retrieved_at="",
                    usable_for_personalization=False,
                    metadata={"video_id": video_id},
                )
            ),
            ["youtube_transcript_not_downloaded"],
        )
    track_id = str(items[0].get("id") or "")
    if not track_id:
        return None, ["youtube_no_caption_track"]
    download = fetcher.get(
        f"https://www.googleapis.com/youtube/v3/captions/{track_id}?{urlencode({'tfmt': 'vtt'})}",
        headers={
            "User-Agent": settings.user_agent,
            "Authorization": f"Bearer {settings.youtube_oauth_token}",
        },
        bucket="youtube",
    )
    if download.status != 200:
        return None, ["youtube_transcript_not_downloaded"]
    text, talk = parse_vtt(download.body.decode("utf-8", errors="replace"))
    if not text.strip():
        return None, ["youtube_transcript_not_downloaded"]
    return (
        assign_timestamp(
            EvidenceItem(
                source_type="youtube_caption",
                url=f"https://www.youtube.com/watch?v={video_id}",
                title=talk or f"YouTube captions {video_id}",
                excerpt=text[:4000],
                retrieved_at="",
                usable_for_personalization=True,
                metadata={"talk": talk or video_id, "video_id": video_id},
            )
        ),
        [],
    )


def parse_vtt(text: str) -> tuple[str, str | None]:
    talk = None
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("NOTE talk:"):
            talk = line.split(":", 1)[1].strip()
            continue
        if not line or line.startswith(("WEBVTT", "NOTE")) or "-->" in line or line.isdigit():
            continue
        lines.append(line)
    return " ".join(lines), talk
