# YouTube 视频摘要邮件代理

自动监控指定的 YouTube 频道，发现新视频后提取字幕，自动识别内容类型（股票、加密货币、播客、科技测评、教育、新闻等），调用你选择的 LLM 生成结构化摘要，并通过邮件发送给你。

当前实现是通过 `.env` 中的 `YOUTUBE_CHANNELS` 手动填写你想监控的博主/频道，不是直接读取你 YouTube 账号里的“关注列表”。

## 工作流程

项目使用一条基于代理思路的摘要流水线，尽量让摘要更贴近视频内容：

```text
1. CLASSIFY  — 识别视频类型（股票分析、播客、教程等）
2. PROMPT    — 为该类型选择最合适的摘要模板
3. SUMMARIZE — 调用 LLM 生成结构化摘要
4. VERIFY    — 可选的二次校验，用于减少错误和幻觉
```

## 支持的内容类型

| 类型 | 输出内容 |
|------|----------|
| **股票分析** | 情绪分数、股票代码、多空逻辑、目标价、观点强度 |
| **宏观经济** | 经济展望、指标解读、央行观点、行业影响 |
| **加密货币** | 市场情绪、代币分析、链上信号 |
| **播客 / 访谈** | 嘉宾背景、讨论主题、重要观点、反直觉结论 |
| **科技测评** | 规格、优缺点、对比、最终结论 |
| **教育内容** | 核心概念、步骤拆解、常见陷阱、关键收获 |
| **新闻** | 关键事实、不同视角、潜在影响 |
| **烹饪** | 当前可被分类识别，但会回落到通用摘要模板 |
| **健身** | 当前可被分类识别，但会回落到通用摘要模板 |
| **通用内容** | 根据内容自动调整结构的摘要 |

## 当前行为说明

- 监控对象是 **YouTube 频道 handle**，例如 `MrBeast`、`MeetKevin`
- 你可以把它理解成：**你想看谁，就把谁的频道名字填进去**
- 填写时不要带 `@`
- 支持 **批量监控多个频道**，在 `YOUTUBE_CHANNELS` 里用逗号分隔即可
- 每次轮询时，程序只检查 **每个频道最近 1 条上传视频**
- 因此单次最多处理的视频数 = `YOUTUBE_CHANNELS` 里配置的频道数
- 如果某个频道在两次轮询之间连续发了多条视频，当前版本只会看到其中最新的一条
- 第一次运行时，程序会把每个频道当前最新视频标记为“已见过”，之后只处理新上传内容
- 每个视频默认会生成一份 **中文笔记**；如果 `SUMMARY_LANGUAGES` 里还配置了别的语言，会继续生成额外语言版本
- 发送的邮件不仅包含摘要，还会包含 **双语字幕正文**，并附带一个字幕 `.txt` 附件

## 安装与配置

### 1. 准备 API Key

#### YouTube Data API v3 Key（必填）
1. 打开 [Google Cloud Console](https://console.cloud.google.com/)
2. 新建项目，或选择现有项目
3. 进入 `APIs & Services > Library`
4. 搜索 `YouTube Data API v3` 并启用
5. 进入 `APIs & Services > Credentials`
6. 点击 `Create Credentials > API Key`
7. 复制生成的 Key，填入 `YOUTUBE_API_KEY`
8. 建议在 `Restrict Key` 中把权限限制到 YouTube Data API v3

#### LLM 提供商（任选其一）

| 提供商 | 费用 | 获取方式 |
|--------|------|----------|
| **Gemini** | 有免费额度 | 打开 [Google AI Studio](https://aistudio.google.com/apikey) 创建 API Key |
| **智谱 GLM 4.7** | 按调用计费 | 打开 [智谱开放平台](https://open.bigmodel.cn/) 创建 API Key，模型填写 `glm-4.7` |
| **Anthropic Claude** | 按调用计费 | 打开 [Anthropic Console](https://console.anthropic.com/) 创建 API Key |
| **Ollama（本地）** | 本地算力 | 安装 [Ollama](https://ollama.com/download)，再执行 `ollama pull llama3.2` |
| **OpenAI** | 按调用计费 | 当前代码仍支持，但 README 示例默认改为智谱 `glm-4.7` |

对于 Ollama 模式，程序会优先尝试本地 HTTP API；如果失败，会自动回退到 `ollama run` CLI。

#### Gmail 应用专用密码（用于发邮件）
1. 打开 [Google 账号安全设置](https://myaccount.google.com/security)
2. 启用 `两步验证`
3. 打开 [应用专用密码](https://myaccount.google.com/apppasswords)
4. 选择 `Mail` 和设备后生成密码
5. 复制 16 位密码，填入 `SENDER_PASSWORD`

> 如果你不用 Gmail，需要把 `SMTP_SERVER` 和 `SMTP_PORT` 改成对应邮箱服务商的配置，例如 Outlook 可使用 `smtp.office365.com:587`。

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

如果视频没有可用字幕，程序会回退到 Whisper 音频转写；此时需要系统安装 `ffmpeg`。

macOS：

```bash
brew install ffmpeg
```

Windows：

1. 安装 ffmpeg
2. 确保 `ffmpeg` 已加入系统 `PATH`

### 3. 配置环境变量

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cp .env.example .env
```

然后编辑 `.env`，填写你自己的配置，例如：

```env
# 要监控的 YouTube 博主 / 频道（逗号分隔，不带 @）
YOUTUBE_CHANNELS=RhinoFinance,MeetKevin,MrBeast

YOUTUBE_API_KEY=你的_youtube_api_key

# 可选值：gemini, openai, zhipu, anthropic, ollama
LLM_PROVIDER=zhipu

# 智谱 GLM 4.7
ZHIPU_API_KEY=你的_zhipu_api_key
ZHIPU_MODEL=glm-4.7
ZHIPU_BASE_URL=https://open.bigmodel.cn/api/coding/paas/v4

# 摘要语言，最多 2 种
SUMMARY_LANGUAGES=Chinese,English

# 是否启用二次校验
VERIFY_SUMMARY=false

# 邮件配置
SENDER_EMAIL=you@gmail.com
SENDER_PASSWORD=abcd efgh ijkl mnop
RECIPIENT_EMAIL=you@gmail.com
```

#### `YOUTUBE_CHANNELS` 到底怎么填

这一步不用懂技术，按下面做就行：

1. 打开你想关注的 YouTube 博主主页
2. 看浏览器地址栏
3. 找到网址里 `@` 后面的那一段
4. 把这段文字填进 `YOUTUBE_CHANNELS`
5. 如果要同时监控多个博主，就用英文逗号隔开

例如：

- 主页是 `https://www.youtube.com/@MrBeast`，就填 `MrBeast`
- 主页是 `https://www.youtube.com/@LexFridman`，就填 `LexFridman`
- 主页是 `https://www.youtube.com/@LinusTechTips`，就填 `LinusTechTips`

那么你就可以这样写：

```env
YOUTUBE_CHANNELS=MrBeast,LexFridman,LinusTechTips
```

注意：

- 不要写完整链接
- 不要带 `@`
- 多个频道直接用英文逗号隔开
- 这里只是手动写一个你想监控的频道列表，不是自动读取你 YouTube 账号的订阅列表

## 启动方式

### 运行一次，检查当前是否有新视频

```bash
python main.py
```

### 持续运行，每隔一段时间轮询一次

```bash
python main.py --poll
```

默认轮询间隔由 `.env` 里的 `POLL_INTERVAL` 控制，默认值是 `3600` 秒。

### 测试指定视频

```bash
python main.py --video dQw4w9WgXcQ
```

### 查看历史记录

```bash
python main.py --history
```

### 重试之前失败的视频

```bash
python main.py --retry
```

## 配置项说明

| 变量名 | 是否必填 | 默认值 | 说明 |
|--------|----------|--------|------|
| `YOUTUBE_CHANNELS` | 是 | 无 | 要监控的频道名称，逗号分隔，不带 `@` |
| `YOUTUBE_API_KEY` | 是 | 无 | YouTube Data API v3 Key |
| `LLM_PROVIDER` | 否 | `gemini` | 可选：`gemini`、`openai`、`zhipu`、`anthropic`、`ollama` |
| `GEMINI_API_KEY` | gemini 时必填 | 无 | Gemini API Key |
| `GEMINI_MODEL` | 否 | `gemini-2.0-flash` | Gemini 模型名 |
| `OPENAI_API_KEY` | openai 时必填 | 无 | OpenAI API Key |
| `OPENAI_MODEL` | 否 | `gpt-4o-mini` | OpenAI 模型名 |
| `ZHIPU_API_KEY` | zhipu 时必填 | 无 | 智谱 API Key |
| `ZHIPU_MODEL` | 否 | `glm-4.7` | 智谱模型名 |
| `ZHIPU_BASE_URL` | 否 | `https://open.bigmodel.cn/api/coding/paas/v4` | 智谱兼容接口地址 |
| `ANTHROPIC_API_KEY` | anthropic 时必填 | 无 | Anthropic API Key |
| `ANTHROPIC_MODEL` | 否 | `claude-sonnet-4-5-20250929` | Claude 模型名 |
| `OLLAMA_BASE_URL` | ollama 时必填 | `http://localhost:11434` | Ollama 本地服务地址 |
| `OLLAMA_MODEL` | 否 | `llama3.2:latest` | 本地模型名 |
| `OLLAMA_API_KEY` | 否 | `ollama` | OpenAI 兼容客户端占位 Key |
| `OLLAMA_HTTP_TIMEOUT` | 否 | `300` | Ollama HTTP 调用超时秒数 |
| `OLLAMA_CLI_TIMEOUT` | 否 | `1200` | `ollama run` 回退超时秒数 |
| `SUMMARY_LANGUAGES` | 否 | `English` | 摘要语言，最多 2 个，逗号分隔 |
| `MAX_TRANSCRIPT_CHARS` | 否 | `12000` | 超长字幕截断上限，避免摘要调用过慢 |
| `ALLOW_WHISPER_FALLBACK` | 否 | `true` | 没有 YouTube 字幕时是否回退到 Whisper |
| `VERIFY_SUMMARY` | 否 | `false` | 是否启用二次校验 |
| `SMTP_SERVER` | 否 | `smtp.gmail.com` | SMTP 服务器地址 |
| `SMTP_PORT` | 否 | `587` | SMTP 端口 |
| `SMTP_TIMEOUT` | 否 | `30` | SMTP 超时秒数 |
| `SENDER_EMAIL` | 是 | 无 | 发件邮箱 |
| `SENDER_PASSWORD` | 是 | 无 | SMTP 密码 / 应用专用密码 |
| `RECIPIENT_EMAIL` | 是 | 无 | 收件邮箱 |
| `EMAIL_ENABLED` | 否 | `true` | 是否真的发邮件；关闭后只跑处理流程 |
| `EMAIL_FAIL_OPEN` | 否 | `false` | 邮件发送失败时是否仍继续标记流程成功 |
| `POLL_INTERVAL` | 否 | `3600` | 两次轮询之间的秒数 |

## 后台运行（可选）

### cron

```bash
crontab -e
```

每小时检查一次：

```text
0 * * * * cd /path/to/AutoYoutubeSummaryEmailAgent && /usr/bin/python3 main.py >> /tmp/yt-summarizer.log 2>&1
```

### systemd（Linux）

创建 `/etc/systemd/system/yt-summarizer.service`：

```ini
[Unit]
Description=YouTube Video Summarizer
After=network.target

[Service]
Type=simple
WorkingDirectory=/path/to/AutoYoutubeSummaryEmailAgent
ExecStart=/usr/bin/python3 main.py --poll
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
```

然后执行：

```bash
sudo systemctl enable yt-summarizer
sudo systemctl start yt-summarizer
```

## 项目结构

```text
main.py                  — 主入口，负责 CLI 和轮询流程
youtube_monitor.py       — 通过 YouTube Data API 检测新上传视频
transcript_extractor.py  — 提取字幕，失败时回退到 Whisper
summarizer.py            — 摘要流水线：分类 -> 选模板 -> 生成 -> 校验
emailer.py               — 通过 SMTP 格式化并发送邮件
config.py                — 从 .env 加载配置
```

## 大致成本

每个视频通常会触发 2 到 3 次 LLM 调用：分类、摘要，以及可选的校验。

如果原视频不是中文，程序还可能额外调用一次 LLM 用于把字幕翻译成中文。

| | Gemini | 智谱 GLM 4.7 | Anthropic | Ollama |
|---|---|---|---|---|
| 不开启校验 | 取决于额度 | 按调用计费 | 按调用计费 | 本地算力 |
| 开启校验 | 更高 | 更高 | 更高 | 本地算力 |
| 每增加一种语言 | 更高 | 更高 | 更高 | 本地算力 |

- **YouTube Data API**：通常有免费额度，每次轮询大约消耗若干配额
- **邮件**：Gmail SMTP 一般可免费使用

## 这个分支的增强内容

相对于原始项目，这个分支增加了以下改进：

- 对临时性 API 错误增加自动重试，覆盖 `503 UNAVAILABLE` 和 `429 RESOURCE_EXHAUSTED`
- 改进 Whisper 回退逻辑，减少无字幕视频出现 `403 Forbidden` 的下载失败
- 显式处理 `ffmpeg` 路径，方便在 cron 或后台服务环境中运行
- 兼容 Python 3.9
- 改进校验提示词，避免 `VERIFY_SUMMARY=true` 时返回空摘要

## 致谢

本项目基于 [Aysea-AutoYoutubeSummaryEmailAgent](https://github.com/SunFish98/Aysea-AutoYoutubeSummaryEmailAgent) 分叉并扩展，感谢原作者 [SunFish98](https://github.com/SunFish98) 提供的基础实现。
