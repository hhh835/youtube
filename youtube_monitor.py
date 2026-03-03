"""Monitor YouTube channels for new video uploads (Requests version)."""

import logging
import os
import requests

import config
from history import get_processed_ids, mark_seen

logger = logging.getLogger(__name__)

# 强制走 Clash HTTP 代理
PROXIES = {
    "http": "http://127.0.0.1:7890",
    "https": "http://127.0.0.1:7890",
}


def _resolve_channel_id(handle: str) -> str:
    url = "https://www.googleapis.com/youtube/v3/search"

    params = {
        "part": "snippet",
        "q": f"@{handle}",
        "type": "channel",
        "maxResults": 1,
        "key": config.YOUTUBE_API_KEY,
    }

    resp = requests.get(url, params=params, proxies=PROXIES, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    items = data.get("items", [])
    if not items:
        raise RuntimeError(f"Could not find channel for handle @{handle}")

    channel_id = items[0]["snippet"]["channelId"]
    logger.info("Resolved @%s -> %s", handle, channel_id)
    return channel_id


def _get_uploads_playlist(channel_id: str) -> str:
    url = "https://www.googleapis.com/youtube/v3/channels"

    params = {
        "part": "contentDetails",
        "id": channel_id,
        "key": config.YOUTUBE_API_KEY,
    }

    resp = requests.get(url, params=params, proxies=PROXIES, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    return data["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]


def _get_latest_video(playlist_id: str):
    url = "https://www.googleapis.com/youtube/v3/playlistItems"

    params = {
        "part": "snippet",
        "playlistId": playlist_id,
        "maxResults": 1,
        "key": config.YOUTUBE_API_KEY,
    }

    resp = requests.get(url, params=params, proxies=PROXIES, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    return data.get("items", [])


def initialize() -> None:
    if os.path.exists(config.PROCESSED_VIDEOS_FILE):
        return

    logger.info("First run detected — marking existing videos as seen...")

    for handle in config.YOUTUBE_CHANNELS:
        try:
            channel_id = _resolve_channel_id(handle)
            uploads_playlist = _get_uploads_playlist(channel_id)
            items = _get_latest_video(uploads_playlist)

            for item in items:
                vid_id = item["snippet"]["resourceId"]["videoId"]
                mark_seen(vid_id)

            logger.info("@%s: marked %d existing video(s) as seen",
                        handle, len(items))

        except Exception:
            logger.exception("Error initializing channel @%s", handle)

    logger.info("Initialization complete.")


def get_new_videos() -> list[dict]:
    initialize()

    processed = get_processed_ids()
    all_new = []

    for handle in config.YOUTUBE_CHANNELS:
        try:
            channel_id = _resolve_channel_id(handle)
            uploads_playlist = _get_uploads_playlist(channel_id)
            items = _get_latest_video(uploads_playlist)

            for item in items:
                snippet = item["snippet"]
                vid_id = snippet["resourceId"]["videoId"]

                if vid_id in processed:
                    continue

                all_new.append({
                    "video_id": vid_id,
                    "title": snippet["title"],
                    "published_at": snippet["publishedAt"],
                    "description": snippet.get("description", ""),
                    "channel": handle,
                })

            logger.info("@%s: %d new video(s)", handle, len(all_new))

        except Exception:
            logger.exception("Error checking channel @%s", handle)

    logger.info("Total: %d new video(s) across %d channel(s)",
                len(all_new), len(config.YOUTUBE_CHANNELS))

    return all_new