"""Monitor YouTube channels for new video uploads."""

import logging
import os
import time

import requests

import config
from history import get_processed_ids, mark_seen

logger = logging.getLogger(__name__)

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


def _yt_get(path: str, params: dict, label: str, max_attempts: int = 3) -> dict:
    """Call YouTube Data API with retry for transient network failures."""
    query = dict(params)
    query["key"] = config.YOUTUBE_API_KEY

    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.get(f"{YOUTUBE_API_BASE}/{path}", params=query, timeout=20)
            # 4xx (like bad key/quota) should fail fast without retry loops.
            if 400 <= resp.status_code < 500:
                raise RuntimeError(f"{label} failed: HTTP {resp.status_code} {resp.text[:200]}")
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            if attempt >= max_attempts:
                raise RuntimeError(f"{label} failed after {max_attempts} attempts: {e}") from e
            delay = 2 ** (attempt - 1)
            logger.warning("%s failed (%s). retrying in %ss...", label, str(e)[:120], delay)
            time.sleep(delay)


def _get_channel_content_details(handle: str) -> dict:
    """Get channel details by handle. Fallback to search when needed."""
    # Fast path: direct handle lookup
    direct = _yt_get(
        "channels",
        {
            "part": "contentDetails,snippet",
            "forHandle": handle,
            "maxResults": 1,
        },
        f"resolve channel @{handle} via forHandle",
    )
    items = direct.get("items", [])
    if items:
        item = items[0]
        logger.info("Resolved @%s -> %s", handle, item.get("id", "unknown"))
        return item

    # Fallback: search by @handle then query channel details by ID
    search = _yt_get(
        "search",
        {
            "part": "snippet",
            "q": f"@{handle}",
            "type": "channel",
            "maxResults": 1,
        },
        f"resolve channel @{handle} via search",
    )
    s_items = search.get("items", [])
    if not s_items:
        raise RuntimeError(f"Could not find channel for handle @{handle}")

    channel_id = s_items[0]["snippet"]["channelId"]
    details = _yt_get(
        "channels",
        {
            "part": "contentDetails,snippet",
            "id": channel_id,
            "maxResults": 1,
        },
        f"get channel details @{handle}",
    )
    c_items = details.get("items", [])
    if not c_items:
        raise RuntimeError(f"Could not load channel details for @{handle}")

    logger.info("Resolved @%s -> %s", handle, channel_id)
    return c_items[0]


def _get_new_videos_for_channel(handle: str, processed: set[str]) -> list[dict]:
    """Fetch new (unprocessed) videos from a single channel."""
    channel = _get_channel_content_details(handle)
    uploads_playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]

    pl_resp = _yt_get(
        "playlistItems",
        {
            "part": "snippet",
            "playlistId": uploads_playlist,
            "maxResults": 1,
        },
        f"get latest upload @{handle}",
    )

    new_videos = []
    for item in pl_resp.get("items", []):
        snippet = item["snippet"]
        vid_id = snippet["resourceId"]["videoId"]
        if vid_id in processed:
            continue
        new_videos.append({
            "video_id": vid_id,
            "title": snippet["title"],
            "published_at": snippet["publishedAt"],
            "description": snippet.get("description", ""),
            "channel": handle,
        })

    return new_videos


def initialize() -> None:
    """First-run setup: mark latest existing videos as processed."""
    if os.path.exists(config.PROCESSED_VIDEOS_FILE):
        return

    logger.info("First run detected — marking existing videos as seen...")
    for handle in config.YOUTUBE_CHANNELS:
        try:
            channel = _get_channel_content_details(handle)
            uploads_playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
            pl_resp = _yt_get(
                "playlistItems",
                {
                    "part": "snippet",
                    "playlistId": uploads_playlist,
                    "maxResults": 1,
                },
                f"init latest upload @{handle}",
            )
            for item in pl_resp.get("items", []):
                mark_seen(item["snippet"]["resourceId"]["videoId"])
            logger.info("@%s: marked %d existing video(s) as seen", handle, len(pl_resp.get("items", [])))
        except Exception as e:
            logger.warning("Error initializing channel @%s: %s", handle, str(e)[:180])

    logger.info("Initialization complete. Will only process new uploads from now on.")


def get_new_videos() -> list[dict]:
    """Return new (unprocessed) videos from all configured channels."""
    initialize()

    processed = get_processed_ids()
    all_new = []

    for handle in config.YOUTUBE_CHANNELS:
        try:
            videos = _get_new_videos_for_channel(handle, processed)
            all_new.extend(videos)
            logger.info("@%s: %d new video(s)", handle, len(videos))
        except Exception as e:
            logger.warning("Error checking channel @%s: %s", handle, str(e)[:180])

    logger.info("Total: %d new video(s) across %d channel(s)", len(all_new), len(config.YOUTUBE_CHANNELS))
    return all_new
