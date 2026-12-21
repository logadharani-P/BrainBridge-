"""YouTube Data API v3 provider (official search/videos endpoints only).

No scraping is performed. API key is server-side only and never logged or
returned to clients.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.errors import (
    ResourceNotFoundError,
    ResourceProviderInvalidResponseError,
    VideoProviderNotConfiguredError,
)
from app.schemas.resources import VideoOut, VideoSearchPage
from app.services.resources.base import (
    VideoProvider,
    handle_http_status,
    parse_json_object,
    request_with_safe_errors,
)

YOUTUBE_BASE_URL = "https://www.googleapis.com/youtube/v3"
MAX_RESULTS = 50
_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?"
    r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)


def _string(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return None


def parse_iso8601_duration(value: object) -> int | None:
    """Convert a YouTube ISO-8601 duration (e.g. PT1H2M3S) to seconds."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    match = _DURATION_RE.match(cleaned)
    if not match:
        return None
    parts = {key: raw for key, raw in match.groupdict().items() if raw is not None}
    if not parts:
        return None
    days = int(parts.get("days", 0))
    hours = int(parts.get("hours", 0))
    minutes = int(parts.get("minutes", 0))
    seconds = float(parts.get("seconds", 0))
    total = days * 86400 + hours * 3600 + minutes * 60 + int(seconds)
    return total if total >= 0 else None


def parse_youtube_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _thumbnail_url(snippet: dict[str, Any]) -> str | None:
    thumbnails = snippet.get("thumbnails")
    if not isinstance(thumbnails, dict):
        return None
    for key in ("maxres", "standard", "high", "medium", "default"):
        entry = thumbnails.get(key)
        if isinstance(entry, dict):
            url = _string(entry.get("url"))
            if url:
                return url
    return None


def _video_from_parts(
    *,
    video_id: str,
    snippet: dict[str, Any],
    duration_iso8601: str | None,
) -> VideoOut | None:
    title = _string(snippet.get("title"))
    if not title:
        return None
    channel_id = _string(snippet.get("channelId"))
    channel_title = _string(snippet.get("channelTitle"))
    channel_url = (
        f"https://www.youtube.com/channel/{channel_id}" if channel_id else None
    )
    return VideoOut(
        provider="youtube",
        provider_id=video_id,
        title=title,
        description=_string(snippet.get("description")),
        channel_id=channel_id,
        channel_title=channel_title,
        channel_url=channel_url,
        thumbnail_url=_thumbnail_url(snippet),
        published_at=parse_youtube_datetime(snippet.get("publishedAt")),
        duration_iso8601=duration_iso8601,
        duration_seconds=parse_iso8601_duration(duration_iso8601),
        video_url=f"https://www.youtube.com/watch?v={video_id}",
        attribution="YouTube Data API v3",
    )


class YouTubeProvider(VideoProvider):
    name = "youtube"
    display_name = "YouTube"
    attribution = "YouTube Data API v3"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key.strip():
            raise VideoProviderNotConfiguredError()
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._client = client

    def _request(
        self, path: str, params: dict[str, Any], *, is_detail: bool = False
    ) -> dict[str, Any]:
        request_params = dict(params)
        request_params["key"] = self._api_key
        url = f"{YOUTUBE_BASE_URL}{path}"
        if self._client is not None:
            response = request_with_safe_errors(
                self._client,
                "GET",
                url,
                display_name=self.display_name,
                timeout_seconds=self._timeout_seconds,
                params=request_params,
            )
        else:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = request_with_safe_errors(
                    client,
                    "GET",
                    url,
                    display_name=self.display_name,
                    timeout_seconds=self._timeout_seconds,
                    params=request_params,
                )
        handle_http_status(response, display_name=self.display_name, is_detail=is_detail)
        return parse_json_object(response, display_name=self.display_name)

    def _fetch_durations(self, video_ids: list[str]) -> dict[str, str]:
        data = self._request(
            "/videos",
            {"part": "snippet,contentDetails", "id": ",".join(video_ids)},
        )
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )
        durations: dict[str, str] = {}
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            video_id = _string(item.get("id"))
            content_details = item.get("contentDetails")
            if video_id and isinstance(content_details, dict):
                duration = _string(content_details.get("duration"))
                if duration:
                    durations[video_id] = duration
        return durations

    def search(
        self, query: str, *, limit: int, page_token: str | None = None
    ) -> VideoSearchPage:
        bounded_limit = max(1, min(limit, MAX_RESULTS))
        params: dict[str, Any] = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": bounded_limit,
        }
        if page_token:
            params["pageToken"] = page_token
        data = self._request("/search", params)
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )

        next_page_token = _string(data.get("nextPageToken"))
        total: int | None = None
        page_info = data.get("pageInfo")
        if isinstance(page_info, dict):
            total_results = page_info.get("totalResults")
            if (
                isinstance(total_results, int)
                and not isinstance(total_results, bool)
                and total_results >= 0
            ):
                total = total_results

        partials: list[tuple[str, VideoOut]] = []
        for raw in raw_items[:bounded_limit]:
            if not isinstance(raw, dict):
                continue
            raw_id = raw.get("id")
            video_id = _string(raw_id.get("videoId")) if isinstance(raw_id, dict) else None
            if not video_id and isinstance(raw.get("resourceId"), dict):
                video_id = _string(raw["resourceId"].get("videoId"))
            snippet = raw.get("snippet")
            if not video_id or not isinstance(snippet, dict):
                continue
            parsed = _video_from_parts(
                video_id=video_id, snippet=snippet, duration_iso8601=None
            )
            if parsed is not None:
                partials.append((video_id, parsed))

        durations: dict[str, str] = {}
        if partials:
            durations = self._fetch_durations([video_id for video_id, _ in partials])

        items: list[VideoOut] = []
        for video_id, video in partials:
            duration = durations.get(video_id)
            if duration:
                items.append(
                    video.model_copy(
                        update={
                            "duration_iso8601": duration,
                            "duration_seconds": parse_iso8601_duration(duration),
                        }
                    )
                )
            else:
                items.append(video)

        return VideoSearchPage(
            provider=self.name,
            provider_name=self.display_name,
            attribution=self.attribution,
            items=items,
            total=total,
            limit=bounded_limit,
            page_token=page_token,
            next_page_token=next_page_token,
        )

    def get(self, video_id: str) -> VideoOut:
        cleaned = video_id.strip()
        if not cleaned:
            raise ResourceNotFoundError("Video not found.", code="resource_not_found")
        data = self._request(
            "/videos",
            {"part": "snippet,contentDetails", "id": cleaned},
            is_detail=True,
        )
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )
        if not raw_items:
            raise ResourceNotFoundError("Video not found.", code="resource_not_found")
        item = raw_items[0]
        if not isinstance(item, dict):
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )
        snippet = item.get("snippet")
        if not isinstance(snippet, dict):
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )
        resolved_id = _string(item.get("id")) or cleaned
        content_details = item.get("contentDetails")
        duration_iso8601 = None
        if isinstance(content_details, dict):
            duration_iso8601 = _string(content_details.get("duration"))
        parsed = _video_from_parts(
            video_id=resolved_id,
            snippet=snippet,
            duration_iso8601=duration_iso8601,
        )
        if parsed is None:
            raise ResourceProviderInvalidResponseError(
                "YouTube returned a response that could not be used. Please try again."
            )
        return parsed
