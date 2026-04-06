import os
from dotenv import load_dotenv

load_dotenv()


def _require(var: str) -> str:
    val = os.getenv(var)
    if not val:
        raise RuntimeError(f"Missing required environment variable: {var}")
    return val


def _require_for_provider(var: str, provider: str) -> str:
    """Only require a variable if the active LLM_PROVIDER needs it."""
    val = os.getenv(var)
    if not val:
        raise RuntimeError(
            f"Missing required environment variable: {var} "
            f"(needed for LLM_PROVIDER={provider})"
        )
    return val


def _get_bool(var: str, default: str = "false") -> bool:
    return os.getenv(var, default).strip().lower() in ("true", "1", "yes", "on")


# -- YouTube -------------------------------------------------
YOUTUBE_API_KEY = _require("YOUTUBE_API_KEY")

_raw_channels = os.getenv("YOUTUBE_CHANNELS", "")
if not _raw_channels.strip():
    raise RuntimeError(
        "Missing required environment variable: YOUTUBE_CHANNELS. "
        "Set it to a comma-separated list of YouTube handles (without @)."
    )
YOUTUBE_CHANNELS: list[str] = [
    ch.strip() for ch in _raw_channels.split(",") if ch.strip()
]

# -- LLM Provider -------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()

if LLM_PROVIDER == "gemini":
    GEMINI_API_KEY = _require_for_provider("GEMINI_API_KEY", "gemini")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
elif LLM_PROVIDER == "openai":
    OPENAI_API_KEY = _require_for_provider("OPENAI_API_KEY", "openai")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
elif LLM_PROVIDER == "zhipu":
    ZHIPU_API_KEY = _require_for_provider("ZHIPU_API_KEY", "zhipu")
    ZHIPU_MODEL = os.getenv("ZHIPU_MODEL", "glm-4.7")
    ZHIPU_BASE_URL = os.getenv(
        "ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/coding/paas/v4"
    ).rstrip("/")
elif LLM_PROVIDER == "anthropic":
    ANTHROPIC_API_KEY = _require_for_provider("ANTHROPIC_API_KEY", "anthropic")
    ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")
elif LLM_PROVIDER == "ollama":
    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:latest")
    OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "ollama")
    OLLAMA_HTTP_TIMEOUT = int(os.getenv("OLLAMA_HTTP_TIMEOUT", "300"))
    OLLAMA_CLI_TIMEOUT = int(os.getenv("OLLAMA_CLI_TIMEOUT", "1200"))
    OLLAMA_ENABLE_CLI_FALLBACK = _get_bool("OLLAMA_ENABLE_CLI_FALLBACK", "true")
else:
    raise RuntimeError(
        f"Unknown LLM_PROVIDER: '{LLM_PROVIDER}'. "
        "Choose from: gemini, openai, zhipu, anthropic, ollama"
    )

# -- Summary Languages --------------------------------------
_raw_langs = os.getenv("SUMMARY_LANGUAGES", "English")
SUMMARY_LANGUAGES: list[str] = [
    lang.strip() for lang in _raw_langs.split(",") if lang.strip()
][:2]  # max 2 languages

# Cap transcript length for faster local-model inference.
MAX_TRANSCRIPT_CHARS = int(os.getenv("MAX_TRANSCRIPT_CHARS", "12000"))
ALLOW_WHISPER_FALLBACK = _get_bool("ALLOW_WHISPER_FALLBACK", "true")
FORCE_CHINESE_TRANSCRIPT = _get_bool("FORCE_CHINESE_TRANSCRIPT", "true")

# -- Verification -------------------------------------------
VERIFY_SUMMARY = _get_bool("VERIFY_SUMMARY", "false")

# -- Email ---------------------------------------------------
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_TIMEOUT = int(os.getenv("SMTP_TIMEOUT", "30"))
SENDER_EMAIL = _require("SENDER_EMAIL")
SENDER_PASSWORD = _require("SENDER_PASSWORD")
RECIPIENT_EMAIL = _require("RECIPIENT_EMAIL")
EMAIL_ENABLED = _get_bool("EMAIL_ENABLED", "true")
EMAIL_FAIL_OPEN = _get_bool("EMAIL_FAIL_OPEN", "false")

# -- Polling -------------------------------------------------
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "3600"))

PROCESSED_VIDEOS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "processed_videos.json"
)
