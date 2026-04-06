"""Extract transcripts from YouTube videos.

Strategy:
  1. Prefer original-language captions, with English first when available.
  2. Reflow caption fragments into readable paragraphs instead of one short line per cue.
  3. Produce a Chinese transcript alongside the original transcript.
  4. If no captions, optionally fall back to Whisper and then translate if needed.
"""

import logging
import os
import re
import shutil
import textwrap

from dataclasses import dataclass
from typing import Optional

from youtube_transcript_api import YouTubeTranscriptApi

import config

logger = logging.getLogger(__name__)

AUDIO_TMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_tmp")
ENGLISH_CODES = ["en", "en-US", "en-GB"]
CHINESE_CODES = ["zh", "zh-Hans", "zh-Hant", "zh-CN", "zh-TW", "zh-HK"]
LANGUAGE_ALIASES = {
    "english": ENGLISH_CODES,
    "chinese": CHINESE_CODES,
    "traditional chinese": ["zh-Hant", "zh-TW", "zh-HK", "zh"],
    "simplified chinese": ["zh-Hans", "zh-CN", "zh"],
}
SENTENCE_ENDINGS = ".?!。！？"


@dataclass
class TranscriptBundle:
    """Structured transcript payload used by summarization and email delivery."""

    original_text: str
    chinese_text: str
    original_language_code: str
    original_language_name: str
    chinese_source: str = ""

    @property
    def preferred_text(self) -> str:
        return self.chinese_text or self.original_text

    @property
    def has_distinct_chinese_translation(self) -> bool:
        return bool(
            self.chinese_text.strip()
            and self.chinese_text.strip() != self.original_text.strip()
        )


def _preferred_caption_languages() -> list[str]:
    """Build preferred caption language codes from SUMMARY_LANGUAGES."""
    langs: list[str] = []
    langs.extend(ENGLISH_CODES)
    langs.extend(CHINESE_CODES)

    for lang in config.SUMMARY_LANGUAGES:
        key = lang.strip().lower()
        aliases = LANGUAGE_ALIASES.get(key, [key])
        langs.extend(aliases)

    seen = set()
    ordered = []
    for code in langs:
        clean = code.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        ordered.append(clean)
    return ordered


def _entry_attr(entry, name: str, default=None):
    if isinstance(entry, dict):
        return entry.get(name, default)
    return getattr(entry, name, default)


def _normalize_caption_text(text: str) -> str:
    text = (text or "").replace("\r", " ").replace("\n", " ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:!?，。！？；：、])", r"\1", text)
    return text


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _is_mostly_chinese(text: str) -> bool:
    if not text:
        return False

    cjk = 0
    letters = 0
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            cjk += 1
        if ch.isalpha():
            letters += 1

    if letters == 0:
        return cjk > 0
    return (cjk / letters) >= 0.2


def _needs_space(left: str, right: str) -> bool:
    if not left or not right:
        return False

    last = left[-1]
    first = right[0]

    if last.isspace() or first.isspace():
        return False
    if _contains_cjk(last) or _contains_cjk(first):
        return False
    if first in ",.;:!?%)]}，。！？；：、":
        return False
    if last in "([{/$#@":
        return False
    if first == "'" and last.isalnum():
        return False
    return True


def _join_segments(current: str, text: str) -> str:
    if not current:
        return text
    glue = " " if _needs_space(current, text) else ""
    return f"{current}{glue}{text}"


def _wrap_paragraph(text: str, width: int) -> str:
    return textwrap.fill(
        text,
        width=width,
        break_long_words=_contains_cjk(text),
        break_on_hyphens=False,
    )


def _entries_to_text(entries) -> str:
    """Merge caption cues into readable paragraphs instead of tiny one-line fragments."""
    width = max(50, int(getattr(config, "TRANSCRIPT_WRAP_CHARS", 100)))
    gap_threshold = float(getattr(config, "TRANSCRIPT_PARAGRAPH_GAP_SECONDS", 2.0))

    paragraphs: list[str] = []
    current = ""
    prev_end = None
    prev_text = None

    for entry in entries:
        text = _normalize_caption_text(_entry_attr(entry, "text", ""))
        if not text:
            continue
        if prev_text and text == prev_text:
            continue

        start = float(_entry_attr(entry, "start", 0) or 0)
        duration = float(_entry_attr(entry, "duration", 0) or 0)
        gap = None if prev_end is None else max(0.0, start - prev_end)

        if current and gap is not None and gap >= gap_threshold:
            paragraphs.append(current.strip())
            current = ""

        current = _join_segments(current, text)

        if len(current) >= width and (text[-1:] in SENTENCE_ENDINGS or (gap is not None and gap >= gap_threshold / 2)):
            paragraphs.append(current.strip())
            current = ""

        prev_end = start + duration
        prev_text = text

    if current:
        paragraphs.append(current.strip())

    return "\n\n".join(_wrap_paragraph(p, width) for p in paragraphs if p).strip()


def _format_plain_text(text: str) -> str:
    width = max(50, int(getattr(config, "TRANSCRIPT_WRAP_CHARS", 100)))
    clean = _normalize_caption_text(text)
    if not clean:
        return ""

    sentences = re.split(r"(?<=[。！？!?])\s+|(?<=\.)\s+(?=[A-Z0-9])", clean)
    paragraphs: list[str] = []
    current = ""

    for sentence in sentences:
        piece = sentence.strip()
        if not piece:
            continue

        candidate = _join_segments(current, piece) if current else piece
        if current and len(candidate) > int(width * 1.4):
            paragraphs.append(current.strip())
            current = piece
        else:
            current = candidate

        if len(current) >= width and current[-1:] in SENTENCE_ENDINGS:
            paragraphs.append(current.strip())
            current = ""

    if current:
        paragraphs.append(current.strip())

    if not paragraphs:
        paragraphs = [clean]

    return "\n\n".join(_wrap_paragraph(p, width) for p in paragraphs).strip()


def _is_chinese_code(language_code: str) -> bool:
    code = (language_code or "").strip().lower()
    return code.startswith("zh")


def _pick_chinese_translation_code(transcript) -> Optional[str]:
    """Pick a supported Chinese translation code from YouTube metadata."""
    langs = getattr(transcript, "translation_languages", None) or []
    codes = [getattr(item, "language_code", "") for item in langs]
    for cand in ("zh-Hans", "zh-Hant", "zh", "zh-CN", "zh-TW", "zh-HK"):
        if cand in codes:
            return cand
    return None


def _pick_source_transcript(transcript_list, available_tracks: list):
    for codes in (ENGLISH_CODES, CHINESE_CODES, _preferred_caption_languages()):
        for finder in (transcript_list.find_transcript, transcript_list.find_generated_transcript):
            try:
                return finder(codes)
            except Exception:
                continue
    return available_tracks[0] if available_tracks else None


def _pick_chinese_track(transcript_list, available_tracks: list):
    for finder in (transcript_list.find_transcript, transcript_list.find_generated_transcript):
        try:
            return finder(CHINESE_CODES)
        except Exception:
            continue

    for track in available_tracks:
        if _is_chinese_code(getattr(track, "language_code", "")):
            return track
    return None


def _fetch_track_text(transcript, video_id: str, label: str) -> Optional[str]:
    entries = transcript.fetch()
    text = _entries_to_text(entries)
    if text:
        logger.info(
            "Got %s captions for %s in %s (%d characters)",
            label,
            video_id,
            getattr(transcript, "language_code", "unknown"),
            len(text),
        )
        return text
    return None


def _chunk_text(text: str, max_chars: int) -> list[str]:
    paragraphs = [part.strip() for part in text.split("\n\n") if part.strip()]
    if not paragraphs:
        return [text.strip()] if text.strip() else []

    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if current and len(candidate) > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def _translate_text_to_chinese(text: str, video_id: str) -> Optional[str]:
    if not text.strip() or not getattr(config, "ENABLE_LLM_TRANSCRIPT_TRANSLATION", True):
        return None

    from summarizer import _llm_call

    system_prompt = (
        "You translate full YouTube transcripts into natural Chinese. "
        "Do not summarize, shorten, or explain. Preserve chronology, facts, numbers, "
        "tickers, names, URLs, and technical terms. Output only the translated transcript "
        "in readable paragraphs."
    )

    max_chars = max(1200, int(getattr(config, "TRANSLATION_MAX_CHARS", 4000)))
    translated_chunks: list[str] = []

    for idx, chunk in enumerate(_chunk_text(text, max_chars), start=1):
        user_message = (
            f"Translate this transcript chunk into Chinese. Chunk {idx}.\n\n"
            f"TRANSCRIPT CHUNK:\n{chunk}"
        )
        translated = (_llm_call(system_prompt, user_message) or "").strip()
        if not translated:
            raise RuntimeError(f"Empty translation chunk returned for {video_id}#{idx}")
        translated_chunks.append(translated)

    if not translated_chunks:
        return None

    merged = "\n\n".join(translated_chunks)
    formatted = _format_plain_text(merged)
    logger.info("Translated transcript to Chinese via LLM for %s (%d characters)", video_id, len(formatted))
    return formatted


def _fetch_chinese_text(source_transcript, transcript_list, available_tracks: list, video_id: str, original_text: str) -> tuple[str, str]:
    language_code = getattr(source_transcript, "language_code", "unknown")
    if _is_chinese_code(language_code):
        return original_text, "original"

    chinese_track = _pick_chinese_track(transcript_list, available_tracks)
    if chinese_track is not None:
        try:
            text = _fetch_track_text(chinese_track, video_id, "Chinese")
            if text:
                return text, "youtube_track"
        except Exception as e:
            logger.warning("Chinese caption track fetch failed for %s: %s", video_id, str(e)[:160])

    zh_code = _pick_chinese_translation_code(source_transcript)
    if zh_code:
        try:
            translated = source_transcript.translate(zh_code)
            translated_text = _fetch_track_text(translated, video_id, f"translated-{zh_code}")
            if translated_text:
                return translated_text, "youtube_translate"
        except Exception as e:
            logger.warning(
                "Caption translation to Chinese failed for %s (%s).",
                video_id,
                str(e)[:160],
            )

    try:
        translated_text = _translate_text_to_chinese(original_text, video_id)
        if translated_text:
            return translated_text, "llm"
    except Exception as e:
        logger.warning("LLM transcript translation failed for %s: %s", video_id, str(e)[:160])

    return "", ""


def _build_bundle_from_track(source_transcript, transcript_list, available_tracks: list, video_id: str) -> Optional[TranscriptBundle]:
    original_text = _fetch_track_text(source_transcript, video_id, "original")
    if not original_text:
        return None

    chinese_text, chinese_source = _fetch_chinese_text(
        source_transcript,
        transcript_list,
        available_tracks,
        video_id,
        original_text,
    )

    return TranscriptBundle(
        original_text=original_text,
        chinese_text=chinese_text,
        original_language_code=getattr(source_transcript, "language_code", "unknown"),
        original_language_name=getattr(source_transcript, "language", "original"),
        chinese_source=chinese_source,
    )


def _get_youtube_captions(video_id: str) -> Optional[TranscriptBundle]:
    """Try to get captions from YouTube. Returns None if unavailable."""
    try:
        ytt = YouTubeTranscriptApi()
        transcript_list = ytt.list(video_id)
        available_tracks = list(transcript_list)
        if not available_tracks:
            return None

        source_transcript = _pick_source_transcript(transcript_list, available_tracks)
        if source_transcript is not None:
            bundle = _build_bundle_from_track(source_transcript, transcript_list, available_tracks, video_id)
            if bundle:
                return bundle

        for transcript in available_tracks:
            try:
                bundle = _build_bundle_from_track(transcript, transcript_list, available_tracks, video_id)
                if bundle:
                    logger.info(
                        "Using fallback caption track for %s (%s)",
                        video_id,
                        getattr(transcript, "language_code", "unknown"),
                    )
                    return bundle
            except Exception:
                continue

        return None
    except Exception as e:
        logger.warning("No YouTube captions for %s: %s", video_id, e)
        return None


def _transcribe_with_whisper(video_id: str) -> str:
    """Download audio with yt-dlp and transcribe with Whisper."""
    import whisper
    import yt_dlp

    os.makedirs(AUDIO_TMP_DIR, exist_ok=True)
    audio_path = os.path.join(AUDIO_TMP_DIR, f"{video_id}.mp3")

    try:
        logger.info("Downloading audio for %s...", video_id)
        ffmpeg_bin = shutil.which("ffmpeg")
        ffmpeg_location = os.path.dirname(ffmpeg_bin) if ffmpeg_bin else None
        ffmpeg_location = os.getenv("FFMPEG_LOCATION", ffmpeg_location)

        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(AUDIO_TMP_DIR, f"{video_id}.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "64",
            }],
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "nocheckcertificate": True,
            "ignoreerrors": False,
            "logtostderr": False,
            "user_agent": "com.google.android.youtube/19.29.37 (Linux; U; Android 14; en_US; Pixel 8 Pro) gzip",
            "referer": "https://www.youtube.com/",
            "extractor_args": {
                "youtube": {
                    "player_client": ["android"],
                    "skip": ["dash", "hls"],
                }
            },
        }
        if ffmpeg_location:
            ydl_opts["ffmpeg_location"] = ffmpeg_location

        url = f"https://www.youtube.com/watch?v={video_id}"
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        if not os.path.exists(audio_path):
            raise RuntimeError(f"Audio download failed for {video_id}")

        logger.info("Transcribing with Whisper (this may take a few minutes)...")
        model = whisper.load_model("base")
        result = model.transcribe(audio_path)
        text = _format_plain_text((result.get("text") or "").strip())

        logger.info("Whisper transcription for %s (%d characters)", video_id, len(text))
        return text

    finally:
        if os.path.exists(audio_path):
            os.remove(audio_path)


def get_transcript_bundle(video_id: str) -> TranscriptBundle:
    """Fetch transcript bundle with original text and Chinese translation when possible."""
    bundle = _get_youtube_captions(video_id)
    if bundle:
        return bundle

    if not getattr(config, "ALLOW_WHISPER_FALLBACK", True):
        raise RuntimeError(
            f"Could not extract transcript for video {video_id}. "
            "No YouTube captions found and ALLOW_WHISPER_FALLBACK=false."
        )

    logger.info("Falling back to Whisper transcription for %s", video_id)
    try:
        original_text = _transcribe_with_whisper(video_id)
        chinese_text = original_text if _is_mostly_chinese(original_text) else ""
        chinese_source = "original" if chinese_text else ""

        if not chinese_text:
            translated = _translate_text_to_chinese(original_text, video_id)
            if translated:
                chinese_text = translated
                chinese_source = "llm"

        return TranscriptBundle(
            original_text=original_text,
            chinese_text=chinese_text,
            original_language_code="auto",
            original_language_name="Whisper",
            chinese_source=chinese_source,
        )
    except Exception as e:
        logger.error("Whisper transcription failed for %s: %s", video_id, e)
        raise RuntimeError(
            f"Could not extract transcript for video {video_id}. "
            "Neither YouTube captions nor Whisper transcription succeeded."
        ) from e


def get_transcript(video_id: str) -> str:
    """Backward-compatible helper that returns the preferred transcript text."""
    return get_transcript_bundle(video_id).preferred_text
