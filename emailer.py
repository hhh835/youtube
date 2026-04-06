"""Send summary emails via SMTP."""

import html
import logging
import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config
from transcript_extractor import TranscriptBundle

logger = logging.getLogger(__name__)


def _smtp_hosts() -> list[str]:
    """Return preferred SMTP hosts, with Gmail-specific fallbacks."""
    primary = config.SMTP_SERVER.strip()
    hosts = [primary] if primary else []

    if primary in {"smtp.gmail.com", "gmail-smtp-msa.l.google.com", "smtp.googlemail.com"}:
        for host in ["gmail-smtp-msa.l.google.com", "smtp.gmail.com", "smtp.googlemail.com"]:
            if host not in hosts:
                hosts.append(host)

    return hosts or ["gmail-smtp-msa.l.google.com"]


def _markdown_to_html(md: str) -> str:
    """Minimal markdown-to-HTML conversion for email rendering."""
    import re

    html_text = md
    html_text = html_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html_text = re.sub(r"^### (.+)$", r"<h3>\\1</h3>", html_text, flags=re.MULTILINE)
    html_text = re.sub(r"^## (.+)$", r"<h2>\\1</h2>", html_text, flags=re.MULTILINE)
    html_text = re.sub(r"^# (.+)$", r"<h1>\\1</h1>", html_text, flags=re.MULTILINE)
    html_text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\\1</strong>", html_text)
    html_text = re.sub(r"^- (.+)$", r"<li>\\1</li>", html_text, flags=re.MULTILINE)
    html_text = re.sub(r"((?:<li>.*?</li>\n?)+)", r"<ul>\\1</ul>", html_text)
    html_text = re.sub(r"\n\n", r"<br><br>", html_text)
    return html_text


def _sanitize_filename(name: str) -> str:
    safe = "".join(ch for ch in name if ch.isalnum() or ch in (" ", "-", "_"))
    safe = "_".join(safe.split())
    return safe[:80] or "transcript"


def _summary_heading(label: str) -> str:
    return "中文重点笔记" if label == "中文笔记" else f"{label} 总结"


def _original_transcript_title(bundle: TranscriptBundle) -> str:
    code = (bundle.original_language_code or "").lower()
    if code.startswith("en"):
        return "原版英文字幕"
    if bundle.original_language_name:
        return f"原版字幕（{bundle.original_language_name}）"
    return "原版字幕"


def _chinese_transcript_title(bundle: TranscriptBundle) -> str:
    labels = {
        "original": "中文字幕",
        "youtube_track": "中文字幕（YouTube 现成字幕）",
        "youtube_translate": "中文字幕（YouTube 自动翻译）",
        "llm": "中文字幕（LLM 翻译）",
    }
    return labels.get(bundle.chinese_source, "中文字幕")


def _transcript_sections(bundle: TranscriptBundle) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []

    if bundle.has_distinct_chinese_translation:
        sections.append((_chinese_transcript_title(bundle), bundle.chinese_text))
    elif not bundle.chinese_text.strip():
        sections.append(("中文字幕", "未能生成中文全文翻译，本次邮件仅保留原版字幕。"))

    sections.append((_original_transcript_title(bundle), bundle.original_text or bundle.preferred_text))
    return sections


def send_summary_email(
    video_title: str,
    video_id: str,
    summaries: dict[str, str],
    channel: str,
    transcript_bundle: TranscriptBundle,
) -> None:
    """Send email with Chinese notes plus bilingual transcript sections."""
    if not config.EMAIL_ENABLED:
        logger.warning("EMAIL_ENABLED=false, skipping SMTP send for %s", video_id)
        return

    video_url = f"https://www.youtube.com/watch?v={video_id}"
    transcript_sections = _transcript_sections(transcript_bundle)

    root = MIMEMultipart("mixed")
    root["Subject"] = f"[@{channel}] 中文笔记 + 双语字幕：{video_title}"
    root["From"] = config.SENDER_EMAIL
    root["To"] = config.RECIPIENT_EMAIL

    alt = MIMEMultipart("alternative")
    root.attach(alt)

    text_parts = [
        f"频道：@{channel}\n"
        f"标题：{video_title}\n"
        f"链接：{video_url}\n"
    ]

    for label, summary in summaries.items():
        heading = _summary_heading(label)
        text_parts.append(f"\n{'=' * 80}\n{heading}\n{'=' * 80}\n\n{summary}")

    for section_title, section_text in transcript_sections:
        text_parts.append(f"\n{'=' * 80}\n{section_title}\n{'=' * 80}\n\n{section_text}")

    text_body = "\n".join(text_parts)

    summary_html_parts = []
    for label, summary in summaries.items():
        heading = _summary_heading(label)
        summary_html_parts.append(
            f'<div style="background:#f5f5f8;padding:8px 16px;margin:20px 0 10px 0;'
            f'border-radius:6px;font-weight:bold;font-size:16px;">{html.escape(heading)}</div>'
            f'{_markdown_to_html(summary)}'
        )

    transcript_html_parts = []
    for section_title, section_text in transcript_sections:
        transcript_html_parts.append(
            f'<h2 style="margin:28px 0 12px 0;">{html.escape(section_title)}</h2>'
            f'<div style="background:#fafafa;border:1px solid #eee;border-radius:6px;padding:14px;'
            f'line-height:1.8;white-space:pre-wrap;">{html.escape(section_text)}</div>'
        )

    summaries_html = "\n<hr style='border:1px solid #ddd;margin:26px 0;'>\n".join(summary_html_parts)
    transcript_html = "\n".join(transcript_html_parts)

    html_body = f"""\
<html>
<body style="font-family:Arial,sans-serif;max-width:960px;margin:0 auto;padding:20px;color:#111;">
  <div style="background:#111827;color:white;padding:18px;border-radius:8px 8px 0 0;">
    <h1 style="margin:0;font-size:20px;">中文笔记与双语字幕</h1>
    <p style="margin:8px 0 0 0;color:#d1d5db;">来源频道：@{html.escape(channel)}</p>
  </div>
  <div style="border:1px solid #e5e7eb;border-top:none;padding:20px;border-radius:0 0 8px 8px;">
    <h2 style="margin-top:0;">
      <a href="{video_url}" style="color:#dc2626;text-decoration:none;">{html.escape(video_title)}</a>
    </h2>
    <p><strong>视频链接：</strong><a href="{video_url}">{video_url}</a></p>
    <hr style="border:1px solid #eee;">
    {summaries_html}
    <hr style="border:1px solid #eee;margin:30px 0;">
    {transcript_html}
    <hr style="border:1px solid #eee;margin:30px 0;">
    <p style="color:#6b7280;font-size:12px;">由 YouTube Video Summarizer 生成 | LLM 提供方：{config.LLM_PROVIDER}</p>
  </div>
</body>
</html>"""

    alt.attach(MIMEText(text_body, "plain", "utf-8"))
    alt.attach(MIMEText(html_body, "html", "utf-8"))

    attachment_lines = [
        f"频道：@{channel}",
        f"标题：{video_title}",
        f"链接：{video_url}",
        "",
    ]
    for section_title, section_text in transcript_sections:
        attachment_lines.append("=" * 80)
        attachment_lines.append(section_title)
        attachment_lines.append("=" * 80)
        attachment_lines.append("")
        attachment_lines.append(section_text)
        attachment_lines.append("")

    filename = f"{video_id}_{_sanitize_filename(video_title)}_双语字幕.txt"
    attachment = MIMEApplication("\n".join(attachment_lines).encode("utf-8"), _subtype="octet-stream")
    attachment.add_header("Content-Disposition", "attachment", filename=filename)
    root.attach(attachment)

    logger.info("Sending email to %s", config.RECIPIENT_EMAIL)

    last_error = None
    for smtp_host in _smtp_hosts():
        try:
            logger.info("Trying SMTP host %s:%s", smtp_host, config.SMTP_PORT)
            if config.SMTP_PORT == 465:
                with smtplib.SMTP_SSL(
                    smtp_host,
                    config.SMTP_PORT,
                    timeout=config.SMTP_TIMEOUT,
                ) as server:
                    server.login(config.SENDER_EMAIL, config.SENDER_PASSWORD)
                    server.sendmail(config.SENDER_EMAIL, config.RECIPIENT_EMAIL, root.as_string())
            else:
                with smtplib.SMTP(
                    smtp_host,
                    config.SMTP_PORT,
                    timeout=config.SMTP_TIMEOUT,
                ) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(config.SENDER_EMAIL, config.SENDER_PASSWORD)
                    server.sendmail(config.SENDER_EMAIL, config.RECIPIENT_EMAIL, root.as_string())
            logger.info("Email sent successfully via %s", smtp_host)
            return
        except Exception as e:
            last_error = e
            logger.warning("SMTP host %s failed for %s: %s", smtp_host, video_id, str(e)[:200])

    if config.EMAIL_FAIL_OPEN:
        logger.warning(
            "Email send failed for %s but EMAIL_FAIL_OPEN=true, continuing. Error: %s",
            video_id,
            str(last_error)[:200] if last_error else "unknown error",
        )
        return
    raise last_error if last_error else RuntimeError("Email send failed with no captured error")
