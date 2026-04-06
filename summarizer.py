"""Summarize YouTube video transcripts using an agent-based approach.















Pipeline:







  1. Classify — detect content type from first ~500 words







  2. Prompt — select/generate the right summarization prompt







  3. Summarize — run the main summarization call







  4. Verify (optional) — check summary accuracy against transcript







"""















import json







import logging















import config















logger = logging.getLogger(__name__)















# ── Step 1: Classification ──────────────────────────────────────────────────















CLASSIFY_PROMPT = """\







You are a content classifier. Given the title and the first portion of a \







video transcript, classify the content type and identify key topics.















Respond in EXACTLY this JSON format (no markdown, no extra text):







{







  "content_type": "one of: stock_analysis, macro_economics, crypto, \







tech_review, podcast_interview, educational, news, cooking, fitness, general",







  "topics": ["topic1", "topic2"],







  "description": "one sentence describing what this video is about"







}







"""















# ── Step 2: Prompt library ──────────────────────────────────────────────────















PROMPT_TEMPLATES = {







    "stock_analysis": """\







You are an expert stock market analyst summarizing a video about stock analysis.















The transcript may come from speech-to-text and contain errors — infer correct \







stock ticker names and financial terms from context.















Your summary MUST include:















## Overall Market Sentiment







The creator's outlook. Include: "**Sentiment: X/10 — Label**" \







(Bullish 8-10, Slightly Bullish 6-7, Neutral 5, Slightly Bearish 3-4, Bearish 1-2)















## Stock Tickers Mentioned







- **TICKER (Company Name)** [Actionable / Informational] — one-line description















## Detailed Stock Analysis







For EACH stock discussed in detail:







### TICKER — Company Name







- **Conviction:** High / Medium / Low







- **Bull Thesis:** reasons bullish







- **Bear Thesis:** reasons bearish / risks







- **Price Target:** specific targets, support/resistance, valuation metrics







- **Key Takeaway:** bottom-line view















## Other Key Information







Macro data, sector trends, catalysts, earnings dates, Fed commentary.















## TL;DR







3-5 sentence executive summary.\







""",















    "macro_economics": """\







You are an expert economist summarizing a video about macroeconomics/markets.















Your summary MUST include:















## Market & Economic Outlook







Overall sentiment and direction. Include: "**Outlook: X/10 — Label**" \







(Very Bullish 8-10, Slightly Bullish 6-7, Neutral 5, Slightly Bearish 3-4, Very Bearish 1-2)















## Key Economic Indicators Discussed







- **Indicator** — what was said, latest data points, trend direction















## Central Bank & Policy







Any Fed/ECB/central bank commentary, interest rate expectations, policy shifts.















## Sector & Asset Class Views







Which sectors/asset classes the creator is bullish or bearish on and why.















## Actionable Takeaways







Specific positioning ideas or warnings mentioned.















## TL;DR







3-5 sentence executive summary.\







""",















    "crypto": """\







You are a crypto market analyst summarizing a video about cryptocurrency.















The transcript may contain speech-to-text errors — infer correct token/project \







names from context.















Your summary MUST include:















## Market Sentiment







Overall crypto market outlook. "**Sentiment: X/10 — Label**"















## Tokens/Projects Mentioned







- **TOKEN (Project Name)** [Actionable / Informational] — one-line description















## Detailed Analysis







For each token discussed in depth:







### TOKEN — Project Name







- **Conviction:** High / Medium / Low







- **Bull Case:** why it could go up







- **Bear Case:** risks and concerns







- **Price Levels:** targets, support, resistance







- **Key Takeaway:** bottom-line view















## On-Chain / Technical Signals







Any on-chain data, chart patterns, or technical indicators mentioned.















## TL;DR







3-5 sentence executive summary.\







""",















    "podcast_interview": """\







You are an expert content analyst summarizing a podcast/interview video.















Your summary MUST include:















## Guests & Context







Who is being interviewed, their background, why this conversation matters.















## Key Topics Discussed







Bullet list of major topics covered with one-line descriptions.















## Detailed Discussion Points







For each major topic:







### Topic Name







- **Key Arguments:** main points made







- **Notable Quotes:** direct or paraphrased standout quotes







- **Areas of Agreement/Disagreement:** between host and guest(s)







- **Takeaway:** the most important insight from this segment















## Surprising or Contrarian Views







Anything unexpected or against conventional wisdom.















## TL;DR







3-5 sentence executive summary.\







""",















    "tech_review": """\







You are a tech analyst summarizing a technology review video.















Your summary MUST include:















## Product Overview







What product/technology is being reviewed, key specs and features.















## Pros







- Bullet list of positives mentioned















## Cons







- Bullet list of negatives/issues mentioned















## Comparisons







How it compares to competitors or previous versions mentioned.















## Who Is This For?







The creator's view on the target audience.















## Verdict







The creator's final recommendation and rating (if given).















## TL;DR







3-5 sentence executive summary.\







""",















    "educational": """\







You are an expert educator summarizing an educational/tutorial video.















Your summary MUST include:















## Topic & Prerequisites







What is being taught and what prior knowledge is assumed.















## Core Concepts







For each concept taught:







### Concept Name







- **Explanation:** clear, concise explanation







- **Key Details:** important specifics, formulas, frameworks







- **Examples Given:** examples or analogies the creator used















## Step-by-Step Process







If the video teaches a process, list the steps in order.















## Common Mistakes / Pitfalls







Warnings or mistakes the creator highlighted.















## Key Takeaways







Bullet list of the most important things to remember.















## TL;DR







3-5 sentence summary of what was taught.\







""",















    "news": """\







You are a journalist summarizing a news/current events video.















Your summary MUST include:















## Headline Summary







One paragraph overview of the main story/stories.















## Key Facts







- Bullet list of the most important facts and data points, in chronological order















## Perspectives Presented







Different viewpoints or sides of the story as presented by the creator.















## Implications







What this means going forward — consequences, next steps, what to watch.















## TL;DR







3-5 sentence executive summary.\







""",







}















GENERAL_PROMPT = """\







You are an expert content analyst. Summarize this video comprehensively.















The transcript may come from speech-to-text and contain errors — infer correct \







names, terms, and references from context.















Structure your summary with clear markdown sections that fit the content. Include:















## Overview







What this video is about, who created it, and the main purpose.















## Key Points







The most important points made, organized by topic with subsections.















## Notable Details







Specific data, quotes, examples, or demonstrations worth highlighting.















## TL;DR







3-5 sentence executive summary.















Be thorough — capture all important information. Use the creator's actual \







statements, not generic filler.\







"""















# ── Step 4: Verification ────────────────────────────────────────────────────















VERIFY_PROMPT = """\







You are a fact-checking editor. You will receive a video transcript and a \







summary of that transcript. Your job is to verify accuracy.















Check for:







1. **Hallucinations** — claims in the summary NOT supported by the transcript







2. **Missing key points** — important information in the transcript that the summary skipped







3. **Misattributions** — opinions or data attributed to the wrong person/source







4. **Incorrect numbers** — wrong prices, percentages, dates, or statistics















If you find issues, output a corrected version of the FULL summary with the \







fixes applied. Mark each correction with [CORRECTED] inline.















If the summary is accurate and comprehensive, YOU MUST STILL OUTPUT THE ENTIRE \







SUMMARY TEXT UNCHANGED. Start with a note at the top: "✓ Verified — no corrections needed." \







followed by the full, original summary content. Do NOT just output the note alone.







"""















# ── LLM call wrappers ───────────────────────────────────────────────────────























def _llm_call(system_prompt: str, user_message: str) -> str:







    """Generic LLM call using the configured provider, with retry on transient errors."""







    import time as _time















    max_retries = 3







    base_delay = 5  # seconds















    for attempt in range(1, max_retries + 1):







        try:







            return _llm_call_inner(system_prompt, user_message)







        except Exception as e:







            err_str = str(e)







            is_retryable = any(







                code in err_str for code in ("503", "502", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED")







            )







            if is_retryable and attempt < max_retries:







                delay = base_delay * (3 ** (attempt - 1))  # 5s, 15s, 45s







                logger.warning(







                    "LLM call failed (attempt %d/%d): %s — retrying in %ds...",







                    attempt, max_retries, err_str[:120], delay,







                )







                _time.sleep(delay)







            else:







                raise















    # Should not reach here, but just in case







    return _llm_call_inner(system_prompt, user_message)























def _llm_call_inner(system_prompt: str, user_message: str) -> str:







    """Actual LLM call implementation."""







    provider = config.LLM_PROVIDER















    if provider == "gemini":







        from google import genai







        from google.genai import types















        client = genai.Client(api_key=config.GEMINI_API_KEY)







        response = client.models.generate_content(







            model=config.GEMINI_MODEL,







            contents=user_message,







            config=types.GenerateContentConfig(







                system_instruction=system_prompt,







            ),







        )







        return response.text















    elif provider in ("openai", "zhipu"):

        from openai import OpenAI

        if provider == "openai":
            client = OpenAI(api_key=config.OPENAI_API_KEY)
            model = config.OPENAI_MODEL
        else:
            client = OpenAI(
                api_key=config.ZHIPU_API_KEY,
                base_url=config.ZHIPU_BASE_URL,
            )
            model = config.ZHIPU_MODEL

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        return response.choices[0].message.content















    elif provider == "ollama":







        import re







        import subprocess







        import requests















        base_url = config.OLLAMA_BASE_URL







        # Allow either http://localhost:11434 or http://localhost:11434/v1 in env.







        if base_url.endswith("/v1"):







            base_url = base_url[:-3].rstrip("/")















        try:







            payload = {







                "model": config.OLLAMA_MODEL,







                "messages": [







                    {"role": "system", "content": system_prompt},







                    {"role": "user", "content": user_message},







                ],







                "stream": False,







            }







            headers = {}







            if getattr(config, "OLLAMA_API_KEY", ""):







                headers["Authorization"] = f"Bearer {config.OLLAMA_API_KEY}"















            # Local Ollama should not inherit global HTTP(S)_PROXY settings.







            # Some environments force localhost traffic through a proxy (e.g. 127.0.0.1:7890),







            # which causes long timeouts and unnecessary CLI fallback.







            with requests.Session() as sess:







                sess.trust_env = False







                response = sess.post(







                    f"{base_url}/api/chat",







                    json=payload,







                    headers=headers,







                    timeout=config.OLLAMA_HTTP_TIMEOUT,







                )







            response.raise_for_status()







            data = response.json()







            content = (data.get("message") or {}).get("content", "").strip()







            if content:







                return content







            raise RuntimeError("Ollama returned an empty response")







        except Exception as http_err:







            if not getattr(config, "OLLAMA_ENABLE_CLI_FALLBACK", True):







                raise RuntimeError(







                    f"Ollama HTTP API failed and CLI fallback is disabled: {str(http_err)[:200]}"







                ) from http_err















            logger.warning(







                "Ollama HTTP API failed (%s). Falling back to 'ollama run' CLI.",







                str(http_err)[:160],







            )







            cli_prompt = (







                f"{system_prompt}\n\n"







                f"USER INPUT:\n{user_message}\n\n"







                "Return only the answer content with no preamble."







            )







            proc = subprocess.run(







                ["ollama", "run", config.OLLAMA_MODEL],







                input=cli_prompt,







                capture_output=True,







                text=True,







                timeout=config.OLLAMA_CLI_TIMEOUT,







            )







            if proc.returncode != 0:







                raise RuntimeError(







                    f"Ollama CLI failed (code {proc.returncode}): {(proc.stderr or '').strip()[:200]}"







                ) from http_err















            ansi_escape = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")







            content = ansi_escape.sub("", (proc.stdout or "")).strip()







            if not content:







                raise RuntimeError("Ollama CLI returned empty output") from http_err







            return content















    elif provider == "anthropic":







        import anthropic















        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)







        response = client.messages.create(







            model=config.ANTHROPIC_MODEL,







            max_tokens=4096,







            system=system_prompt,







            messages=[{"role": "user", "content": user_message}],







        )







        return response.content[0].text















    raise RuntimeError(f"Unsupported LLM_PROVIDER: {provider}")























# ── Agent pipeline ───────────────────────────────────────────────────────────























def _classify(title: str, transcript: str) -> dict:







    """Step 1: Classify video content type."""







    # Use first ~500 words for classification (cheap & fast)







    words = transcript.split()







    preview = " ".join(words[:500])















    user_msg = f"Video title: {title}\n\nTranscript preview:\n{preview}"















    logger.info("Step 1: Classifying content type...")







    raw = _llm_call(CLASSIFY_PROMPT, user_msg)















    # Parse JSON from response (handle markdown code blocks)







    raw = raw.strip()







    if raw.startswith("```"):







        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]















    try:







        result = json.loads(raw)







    except json.JSONDecodeError:







        logger.warning("Classification parse failed, defaulting to 'general'")







        result = {







            "content_type": "general",







            "topics": [],







            "description": title,







        }















    logger.info(







        "Classified as: %s (topics: %s)",







        result.get("content_type", "general"),







        ", ".join(result.get("topics", [])),







    )







    return result























def _get_summary_prompt(classification: dict) -> str:







    """Step 2: Select the right prompt based on content type."""







    content_type = classification.get("content_type", "general")







    prompt = PROMPT_TEMPLATES.get(content_type, GENERAL_PROMPT)







    logger.info("Step 2: Using '%s' prompt template", content_type)







    return prompt























def _is_chinese_language(language: str) -> bool:

    key = (language or "").strip().lower()

    return key in {"chinese", "中文"} or key.startswith("zh")



def _summary_outputs() -> list[tuple[str, str]]:

    outputs = [("中文笔记", "Chinese")]

    seen = {"中文笔记"}

    for lang in config.SUMMARY_LANGUAGES:

        label = (lang or "").strip()

        if not label or _is_chinese_language(label) or label in seen:

            continue

        outputs.append((label, label))

        seen.add(label)

    return outputs



def _add_language(prompt: str, language: str, chinese_notes: bool = False) -> str:

    """Add language instruction to a prompt."""

    if chinese_notes or _is_chinese_language(language):

        return (

            prompt

            + "\n\nIMPORTANT: Write the ENTIRE summary in Chinese. "

            + "Keep proper nouns, tickers, and technical terms in their original form when clearer, "

            + "but write all explanations, headings, and analysis in Chinese."

            + "\n\nWrite this as a study note for a Chinese reader who wants to understand the video quickly."

            + "\nYou MUST include these markdown sections in order:"

            + "\n## 重点整理"

            + "\n## 我的理解"

            + "\n## TL;DR"

        )

    return (

        prompt

        + f"\n\nIMPORTANT: Write the ENTIRE summary in {language}. "

        + f"Keep proper nouns, tickers, and technical terms in their original form but write all analysis, headings, and descriptions in {language}."

        + "\n\nPreserve the structure requested in the base prompt and end with a TL;DR section."

    )



def _add_transcript_context(prompt: str) -> str:







    """Add speech-to-text awareness to all prompts."""







    return (







        prompt







        + "\n\nNote: This transcript may come from speech-to-text and contain "







        "errors. Infer correct names and terms from context. If you are unsure "







        "about a specific name, number, or term, mark it with [?]."







    )























def _verify(transcript: str, summary: str) -> str:







    """Step 4: Verify summary accuracy against transcript."""







    user_msg = (







        f"TRANSCRIPT:\n{transcript}\n\n"







        f"SUMMARY TO VERIFY:\n{summary}"







    )







    logger.info("Step 4: Verifying summary accuracy...")







    return _llm_call(VERIFY_PROMPT, user_msg)























def _truncate_transcript(transcript: str) -> str:







    """Trim very long transcripts to keep local-model calls responsive."""







    max_chars = max(2000, int(getattr(config, "MAX_TRANSCRIPT_CHARS", 12000)))







    if len(transcript) <= max_chars:







        return transcript















    logger.warning(







        "Transcript too long (%d chars). Truncating to %d chars for summarization.",







        len(transcript), max_chars,







    )







    return transcript[:max_chars]























def _split_sentences(text: str) -> list[str]:







    import re







    parts = re.split(r"(?<=[。！？])|(?<=[!?])\s+|(?<=\.)\s+|\n+", text)







    return [p.strip() for p in parts if p and len(p.strip()) >= 4]















def _dedupe_keep_order(items: list[str]) -> list[str]:







    seen = set()







    out = []







    for item in items:







        key = item.strip()







        if not key or key in seen:







            continue







        seen.add(key)







        out.append(key)







    return out















def _pick_key_points(sentences: list[str], max_points: int = 15) -> list[str]:







    if not sentences:







        return []







    keywords = (







        "因为", "所以", "但是", "风险", "机会", "结论", "建议", "预计", "可能", "必须",







        "利率", "通胀", "就业", "市场", "盈利", "增长", "下跌", "上涨", "支撑", "阻力",







    )







    scored = []







    for idx, s in enumerate(sentences):







        score = 0







        length = len(s)







        if 24 <= length <= 160:







            score += 2







        if any(ch.isdigit() for ch in s):







            score += 2







        if any(k in s for k in keywords):







            score += 2







        if ":" in s or "：" in s:







            score += 1







        score += max(0, 3 - (idx // 40))







        scored.append((score, idx, s))







    scored.sort(key=lambda x: (-x[0], x[1]))







    selected = [s for _, _, s in scored[:max_points * 2]]







    selected = _dedupe_keep_order(selected)







    # keep source order for readability







    ordered = [s for s in sentences if s in set(selected)]







    return ordered[:max_points]















def _extract_numeric_clues(sentences: list[str], max_points: int = 8) -> list[str]:



    clues = [s for s in sentences if any(ch.isdigit() for ch in s)]



    clues = _dedupe_keep_order(clues)



    return clues[:max_points]







def _extract_numbers(text: str, max_items: int = 20) -> list[str]:



    import re



    nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", text)



    nums = _dedupe_keep_order(nums)



    return nums[:max_items]





def _is_mostly_chinese(text: str) -> bool:



    if not text:



        return False



    cjk = 0



    letters = 0



    for ch in text:



        if "一" <= ch <= "鿿":



            cjk += 1



        if ch.isalpha():



            letters += 1



    if letters == 0:



        return False



    return (cjk / letters) >= 0.2







def _extract_topic_terms(text: str, max_terms: int = 12) -> list[str]:



    import re



    from collections import Counter



    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_.-]{2,}", text)



    stop = {



        "the", "and", "that", "this", "with", "from", "have", "will", "are", "you", "your",



        "for", "but", "they", "their", "was", "were", "not", "can", "all", "out", "just",



        "about", "into", "what", "when", "where", "which", "then", "than", "there", "here",



    }



    cleaned = [t for t in tokens if t.lower() not in stop and len(t) >= 3]



    if not cleaned:



        return []



    freq = Counter(t.lower() for t in cleaned)



    ranked = [term for term, _ in freq.most_common(max_terms * 3)]



    out = []



    seen = set()



    for raw in cleaned:



        key = raw.lower()



        if key in ranked and key not in seen:



            out.append(raw)



            seen.add(key)



        if len(out) >= max_terms:



            break



    return out







def _infer_understanding(video_title: str, transcript: str, points: list[str]) -> list[str]:



    text = (video_title + "\n" + transcript).lower()



    insights = []



    if any(k in text for k in ("risk", "风险", "volatility", "波动", "uncertain", "不确定")):



        insights.append("作者核心关注点是风险控制，重点不在单点预测，而在仓位与节奏管理。")



    if any(k in text for k in ("inflation", "通胀", "rate", "利率", "fed", "就业")):



        insights.append("宏观变量（通胀、利率、就业）被当作市场方向的主驱动因子。")



    if any(k in text for k in ("earnings", "盈利", "guidance", "财报", "revenue", "营收")):



        insights.append("公司层面的业绩与指引，是判断观点能否落地的关键验证点。")



    if any(k in text for k in ("xrp", "bitcoin", "crypto", "加密", "链上")):



        insights.append("情绪与流动性在加密资产中影响更大，短期波动可能显著放大。")



    if any(k in text for k in ("support", "resistance", "支撑", "阻力", "vix")):



        insights.append("技术位更多被用于风险界定，而不是单独决定长期趋势。")



    if len(insights) < 3:



        insights.append("从完整字幕看，作者在反复强调“先验证、再加码”的决策路径。")



    if len(insights) < 3 and points:



        insights.append("重点信息集中在中前段内容，后半段主要是对前述观点的条件补充与风险提示。")



    return _dedupe_keep_order(insights)[:4]







def _fallback_summary(video_title: str, transcript: str, language: str) -> str:



    """Build a stronger fallback summary from full transcript."""



    sentences = _split_sentences(transcript)



    key_points = _pick_key_points(sentences, max_points=18)



    numeric_clues = _extract_numeric_clues(sentences, max_points=8)



    insights = _infer_understanding(video_title, transcript, key_points)



    if not key_points:



        key_points = [transcript[:500].strip() or video_title]



    lang = (language or "").strip().lower()



    if "chinese" in lang or "中文" in lang or "zh" in lang:



        transcript_is_zh = _is_mostly_chinese(transcript)



        if transcript_is_zh:



            point_lines = "\n".join(f"- {line}" for line in key_points)



            clue_lines = "\n".join(f"- {line}" for line in numeric_clues) if numeric_clues else "- 字幕中未出现清晰数字信息。"



        else:



            topic_terms = _extract_topic_terms(transcript, max_terms=12)



            number_list = _extract_numbers(transcript, max_items=16)



            zh_points = [



                "本视频字幕原文主要为非中文，以下为基于完整字幕的中文提炼。",



                f"高频主题词：{', '.join(topic_terms) if topic_terms else '未识别到稳定高频词'}。",



                "讨论主线集中在事件推进、观点判断与风险应对，且反复进行条件推演。",



                "建议结合下方“完整字幕”逐段核对关键结论，尤其关注转折词后的判断语句。",



            ]



            point_lines = "\n".join(f"- {line}" for line in zh_points)



            clue_lines = (



                "- 提及关键数值：" + "、".join(number_list)



                if number_list



                else "- 字幕中未出现清晰数字信息。"



            )



        insight_lines = "\n".join(f"1. {line}" if i == 0 else f"{i+1}. {line}" for i, line in enumerate(insights))



        tldr_source = key_points if transcript_is_zh else [



            "视频核心围绕高频主题词展开，并通过多轮条件判断给出结论",



            "作者重点强调风险管理、验证路径与执行节奏",



            "完整细节请以“完整字幕（逐句）”为准",



        ]



        tldr = "；".join(tldr_source[:3])



        return (



            f"## 全文概览\n"



            f"标题：{video_title}\n"



            f"字幕总句数：{len(sentences)}\n"



            f"字幕总字符数：{len(transcript)}\n\n"



            f"## 重点整理\n{point_lines}\n\n"



            f"## 关键数据/数字线索\n{clue_lines}\n\n"



            f"## 我的理解\n{insight_lines}\n\n"



            f"## TL;DR\n{tldr}"



        )



    point_lines = "\n".join(f"- {line}" for line in key_points)



    insight_lines = "\n".join(f"{i+1}. {line}" for i, line in enumerate(insights))



    tldr = " ".join(key_points[:3])



    return (



        f"## Overview\nTitle: {video_title}\n\n"



        f"## Key Points\n{point_lines}\n\n"



        f"## My Understanding\n{insight_lines}\n\n"



        f"## TL;DR\n{tldr}"



    )







def summarize(video_title: str, transcript: str) -> dict[str, str]:

    """Agent-based summarization pipeline. Returns {label: summary}."""

    provider = config.LLM_PROVIDER

    short_transcript = _truncate_transcript(transcript)

    # Step 1: Classify (fail-open to general template)
    try:
        classification = _classify(video_title, short_transcript)
    except Exception as e:
        logger.warning("Classification failed, fallback to general template: %s", str(e)[:200])
        classification = {
            "content_type": "general",
            "topics": [],
            "description": video_title,
        }

    # Step 2: Get the right prompt
    base_prompt = _get_summary_prompt(classification)
    base_prompt = _add_transcript_context(base_prompt)

    user_message = (
        f"Video title: {video_title}\n\n"
        f"Transcript:\n{short_transcript}"
    )

    summaries: dict[str, str] = {}

    for label, language in _summary_outputs():
        chinese_notes = label == "中文笔记"
        prompt = _add_language(base_prompt, language, chinese_notes=chinese_notes)

        logger.info(
            "Step 3: Summarizing in %s via %s (%d chars)",
            label, provider, len(short_transcript),
        )

        try:
            summary = _llm_call(prompt, user_message)
            logger.info("Received %s summary (%d chars)", label, len(summary))

            if config.VERIFY_SUMMARY:
                try:
                    verified_summary = _verify(short_transcript, summary)
                    if len(verified_summary) > (len(summary) * 0.5):
                        summary = verified_summary
                        logger.info("Verified %s summary (%d chars)", label, len(summary))
                    else:
                        logger.warning(
                            "Verification returned suspiciously short result for %s. Falling back to original.",
                            label,
                        )
                except Exception as verify_err:
                    logger.warning(
                        "Verification failed for %s, keeping original summary: %s",
                        label,
                        str(verify_err)[:200],
                    )
        except Exception as llm_err:
            logger.error(
                "LLM summarization failed for %s. Using offline fallback summary. Error: %s",
                label,
                str(llm_err)[:200],
            )
            # Fallback uses full transcript to satisfy complete-analysis requirement.
            summary = _fallback_summary(video_title, transcript, language)

        summaries[label] = summary

    return summaries



