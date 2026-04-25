---
name: video-subtitle-translate
description: >
  Video subtitle translation skill that downloads videos, extracts/transcribes subtitles,
  translates them to any language, and generates videos with burned-in subtitles
  (bilingual, original, or translated). Supports YouTube, Bilibili, Douyin/TikTok,
  and all yt-dlp compatible platforms. This skill should be used when the user asks
  to translate a video, add subtitles to a video, extract subtitles, or create
  bilingual subtitle videos. Trigger phrases include "翻译视频", "视频翻译",
  "提取字幕", "双语字幕", "video translate", "subtitle", "bilingual subtitles".
---

# Video Subtitle Translate Skill

End-to-end video subtitle translation pipeline: download → extract subtitles → translate → burn subtitles into video.

## Prerequisites

The following tools must be available. Check and install as needed before running the pipeline:

```bash
# Required - ffmpeg-full includes libass/libfreetype for subtitle rendering
brew install ffmpeg-full    # Video/audio processing with subtitle support
pip install faster-whisper  # Speech-to-text (if transcribing)

# Optional (only for video download from URLs)
brew install yt-dlp         # or: pip install yt-dlp
```

> **Note**: The standard `brew install ffmpeg` may NOT include subtitle filters (ass/subtitles/drawtext).
> You need `ffmpeg-full` which includes `--enable-libass --enable-libfreetype`.
> The scripts auto-detect `ffmpeg-full` at `/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg` and use it when available.

## Pipeline Overview

| Step | Script | Description |
|------|--------|-------------|
| 1 | `scripts/01_download_video.py` | Download video from URL (optional) |
| 2 | `scripts/02_extract_subtitles.py` | Extract/transcribe subtitles to SRT |
| 3 | `scripts/03_translate_subtitles.py` | Translate SRT subtitles (agent or API) |
| 4 | `scripts/04_burn_subtitles.py` | Burn subtitles into video (ASS format) |

## Translation Mode Selection (CRITICAL)

**Default: Agent mode (no API key needed).** The AI agent translates subtitles using its own model.

> **⚠️ IMPORTANT — NEVER use the user's API key without explicit consent.**
> - Do NOT read or use `OPENAI_API_KEY` or any other API key environment variables by default.
> - Do NOT fall back to API mode silently.
> - Only use API mode (`--mode api`) when the user **explicitly requests** a specific external model.
> - If the user asks to translate and has not mentioned an API or model preference, **always use agent mode**.

## Workflow

### Determine Starting Point

- **User provides a video URL** → Start from Step 1 (download first)
- **User provides a local video file** → Skip Step 1, start from Step 2
- **User provides a video + existing SRT** → Skip Steps 1-2, start from Step 3

### Step 1: Download Video (Optional)

Only needed when the user provides a video URL instead of a local file.

```bash
python3 {SKILL_DIR}/scripts/01_download_video.py "<VIDEO_URL>" \
  --output-dir ./video_translate_output \
  --resolution 1080p
```

Arguments:
- `<VIDEO_URL>` - URL from YouTube, Bilibili, Douyin, etc.
- `--output-dir` - Where to save the video (default: `./video_translate_output`)
- `--resolution` - Max resolution: `1080p`, `720p`, etc. (default: `1080p`)
- `--cookies-from-browser` - Browser to extract cookies from: `chrome`, `safari`, `firefox`, `edge` (use for sites requiring login)

### Step 2: Extract Subtitles

Two modes available:

**Mode A: Transcribe audio (default, recommended)**
Uses faster-whisper for speech-to-text. Produces accurate timestamps.

```bash
python3 {SKILL_DIR}/scripts/02_extract_subtitles.py "<VIDEO_PATH>" \
  --mode transcribe \
  --language auto \
  --model medium
```

Model size options: `tiny` (fast, less accurate) → `base` → `small` → `medium` (recommended) → `large-v3` (best, slow).

For short videos or quick tests, use `base` or `small`. For production quality, use `medium` or `large-v3`.

**Mode B: Extract embedded subtitles**
If the video already has subtitle tracks baked in:

```bash
python3 {SKILL_DIR}/scripts/02_extract_subtitles.py "<VIDEO_PATH>" \
  --mode extract \
  --track-index 0
```

The script auto-detects embedded subtitle tracks. If none exist, it falls back to transcription mode.

Output: `<video_name>_original.srt`

### Step 3: Translate Subtitles

#### Agent Mode (Default — No API Key Needed)

The agent translates subtitles directly using a reliable batch-based workflow. This is a three-phase process:

**Phase A — Split into batches:**

```bash
python3 {SKILL_DIR}/scripts/03_translate_subtitles.py "<ORIGINAL_SRT>" \
  --mode agent-split \
  --target-lang zh \
  --source-lang en \
  --batch-size 30 \
  --context-window 5
```

This creates a `*_translate_batches/` directory with:
- `_metadata.json` — overall translation metadata
- `batch_0000.json`, `batch_0001.json`, ... — one file per batch

**Phase B — Agent translates each batch:**

For each batch file (`batch_NNNN.json`), the agent must:

1. Read the batch JSON file
2. Translate all entries in the `"entries"` array
3. Write translations back to the `"translations"` array in the same file
4. Carry forward context from the previous batch for coherence

Each batch JSON has this structure:
```json
{
  "batch_index": 0,
  "total_batches": 17,
  "source_lang": "en",
  "target_lang": "zh",
  "context": [],
  "entries": [
    {"index": 1, "timestamp": "00:00:00,000 --> 00:00:06,919", "text": "Hello everybody..."},
    ...
  ],
  "translations": []
}
```

The agent fills in `"translations"` as a flat array of strings, one per entry, in the same order.

##### Agent Translation Procedure (MUST FOLLOW)

For each batch file, in order from `batch_0000.json` to the last:

1. **Read** the batch JSON file.

2. **Translate** all entries. Apply the following translation guidelines:

   **Core Translation Rules:**
   - Produce natural, fluent translations suitable for **on-screen subtitles** (concise, easy to read at a glance)
   - Preserve the **speaker's tone and register** — casual speech stays casual, formal stays formal
   - Translate **every line**, including filler words ("Yeah" → "是啊", "Um" → "嗯", "Oh" → "噢") — do NOT leave any line untranslated or empty
   - Keep **proper nouns** in their well-known localized form when one exists (e.g., game/anime character names), otherwise keep the original or transliterate
   - Keep **brand names, platform names, URLs** as-is (YouTube, Reddit, Discord, Spotify, Etsy, etc.)
   - Subtitles are **spoken language** — use colloquial, natural phrasing, not stiff written-style translation
   - When the source is fragmented across multiple subtitle entries (one sentence split into 2-3 entries), each translated entry should still make sense on its own as displayed text, but together they should form the complete meaning
   - **Internet slang and memes**: Translate to equivalent expressions in the target language when possible (e.g., "cursed" → "有毒", "peak" → "巅峰/绝了", "built different" → "与众不同")
   - For **exclamations and reactions** keep them short and punchy (e.g., "Oh my God!" → "天哪！", "No way!" → "不是吧！")

   **Context & Consistency Rules:**
   - If `"context"` is non-empty, use it to maintain **terminology consistency** and **tone continuity** with the previous batch
   - Character names, recurring terms, and slang MUST remain consistent throughout the entire video
   - If the video discusses a specific domain (gaming, anime, tech, etc.), use the **standard terminology** for that domain in the target language

3. **Write back** the translations as a JSON array of strings into `"translations"` in the batch file. The array MUST have exactly the same length as `"entries"`.

4. **Update context** for the next batch: After writing translations, also update the `"context"` field of the **next** batch file with the last N entries (N = context_window from metadata, default 5) from the current batch, in the format:
   ```json
   "context": [
     {"index": 26, "source": "original text", "translation": "translated text"},
     ...
   ]
   ```
   This gives the next batch translation context for coherence. Skip this for the last batch.

5. **Proceed** to the next batch file. Repeat until all batches are translated.

##### Efficient Batch Translation Pattern

To translate a batch efficiently, use this pattern:

```
Read batch file → Generate all translations at once → Write back with replace_in_file
```

When translating, output a JSON array of translated strings. Example for a batch with 3 entries:

```json
"translations": ["大家好，欢迎来到弹丸论破Reddit探索周。", "噢，太好了！", "特别嘉宾——黑白熊。"]
```

**CRITICAL**: The `"translations"` array must have **exactly** the same number of elements as `"entries"`. Each element corresponds to the entry at the same index. Never skip, merge, or reorder entries.

**Phase C — Merge translated batches:**

```bash
python3 {SKILL_DIR}/scripts/03_translate_subtitles.py "<ORIGINAL_SRT>" \
  --mode agent-merge \
  --target-lang zh
```

This reads all translated batch files, assembles them into a single SRT, and writes the final `*_translated_<lang>.srt` file.

#### API Mode (Only When User Explicitly Requests)

> **Only use this mode if the user explicitly asks to use an external model or provides an API key.**

```bash
python3 {SKILL_DIR}/scripts/03_translate_subtitles.py "<ORIGINAL_SRT>" \
  --mode api \
  --target-lang zh \
  --source-lang en \
  --batch-size 20 \
  --context-window 5 \
  --api-key "<KEY>" --base-url "<URL>" --model "<MODEL>"
```

API mode environment variables (only used in `--mode api`):
- `OPENAI_API_KEY` - API key
- `OPENAI_BASE_URL` - API endpoint (default: `https://api.openai.com/v1`)
- `OPENAI_MODEL` - Model name (default: `gpt-4o-mini`)

### Step 4: Burn Subtitles into Video

All modes use ASS format for consistent, high-quality subtitle rendering with full style control.

#### Subtitle Modes

**Bilingual (default, recommended)**
Shows both original and translated subtitles stacked vertically.

```bash
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "<VIDEO_PATH>" \
  --original-srt "<ORIGINAL_SRT>" \
  --translated-srt "<TRANSLATED_SRT>" \
  --mode bilingual \
  --primary-lang translated
```

**Original only**
```bash
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "<VIDEO_PATH>" \
  --original-srt "<ORIGINAL_SRT>" \
  --mode original
```

**Translated only**
```bash
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "<VIDEO_PATH>" \
  --translated-srt "<TRANSLATED_SRT>" \
  --mode translated
```

#### Style Presets

Use `--style` to quickly apply a predefined look:

| Preset | Description |
|--------|-------------|
| `default` | White text, black outline, bottom-center. Clean and readable. |
| `netflix` | Netflix-style: white semi-transparent background bar, no outline. |
| `youtube` | YouTube-style: yellow primary, white secondary, bold outline. |
| `cinema` | Cinematic: large italic serif font, subtle shadow, no outline. |
| `minimal` | Minimal: smaller font, thin outline, semi-transparent. |

```bash
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "<VIDEO_PATH>" \
  --original-srt "<ORIGINAL_SRT>" \
  --translated-srt "<TRANSLATED_SRT>" \
  --mode bilingual \
  --style youtube
```

#### Custom Style Parameters

Override individual style properties on top of any preset:

| Parameter | Description | Default |
|-----------|-------------|---------|
| `--font` | Font name | `Arial` (use `PingFang SC` or `Noto Sans CJK SC` for Chinese) |
| `--primary-font-size` | Primary subtitle font size | `22` |
| `--secondary-font-size` | Secondary subtitle font size | `18` |
| `--primary-color` | Primary subtitle color (ASS format `&HBBGGRR`) | `&H00FFFFFF` (white) |
| `--secondary-color` | Secondary subtitle color | `&H00FFFFFF` (white) |
| `--outline-size` | Outline thickness | `2` |
| `--outline-color` | Outline color | `&H00000000` (black) |
| `--shadow-offset` | Shadow distance | `1` |
| `--margin-v` | Vertical margin from bottom (px) | `30` |
| `--alignment` | ASS alignment (2=bottom-center, 8=top-center) | `2` |
| `--bg-color` | Background box color (empty=no background) | _(none)_ |
| `--spacing` | Vertical spacing between primary and secondary lines (px) | `8` |
| `--primary-lang` | Which language is primary (larger) in bilingual mode | `translated` |

Example with custom style:
```bash
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "<VIDEO_PATH>" \
  --original-srt "<ORIGINAL_SRT>" \
  --translated-srt "<TRANSLATED_SRT>" \
  --mode bilingual \
  --style default \
  --font "PingFang SC" \
  --primary-font-size 26 \
  --primary-color "&H0000FFFF"
```

#### Output

- `--output` - Custom output video path (default: auto-generated based on mode)

Default output filenames:
- Bilingual: `<video_name>_bilingual.mp4`
- Original/Translated: `<video_name>_subtitled.mp4`

## Full Pipeline Example (Agent Mode)

Translate a YouTube video with bilingual Chinese-English subtitles:

```bash
# Step 1: Download
python3 {SKILL_DIR}/scripts/01_download_video.py "https://youtu.be/EXAMPLE" -o ./output

# Step 2: Extract subtitles
python3 {SKILL_DIR}/scripts/02_extract_subtitles.py "./output/video.mp4" --model medium

# Step 3a: Split into batches
python3 {SKILL_DIR}/scripts/03_translate_subtitles.py "./output/video_original.srt" \
  --mode agent-split --target-lang zh --batch-size 30

# Step 3b: (Agent translates each batch — see "Agent Translation Procedure" above)

# Step 3c: Merge translated batches
python3 {SKILL_DIR}/scripts/03_translate_subtitles.py "./output/video_original.srt" \
  --mode agent-merge --target-lang zh

# Step 4: Burn bilingual subtitles with YouTube style
python3 {SKILL_DIR}/scripts/04_burn_subtitles.py "./output/video.mp4" \
  --original-srt "./output/video_original.srt" \
  --translated-srt "./output/video_translated_zh.srt" \
  --mode bilingual \
  --style youtube \
  --font "PingFang SC"
```

## After Completion

When the pipeline finishes successfully, remind the user:

1. **Preview the output video** to check subtitle timing and style
2. **Adjust style** if needed — suggest trying different `--style` presets or custom parameters
3. **Output files location** — list all generated files (SRT, ASS, MP4) with their paths
4. If the user wants to re-burn with different styles, only Step 4 needs to be re-run (Steps 1-3 outputs are reusable)

## Error Handling

- If `yt-dlp` is not installed and Step 1 is needed, prompt the user to install it: `brew install yt-dlp` or `pip install yt-dlp`
- If `faster-whisper` is not installed and Step 2 transcription is needed, prompt to install: `pip install faster-whisper`
- If ffmpeg subtitle filter fails (e.g. "No such filter: subtitles/ass"), install ffmpeg-full: `brew install ffmpeg-full`
- For YouTube downloads requiring authentication, add `--cookies-from-browser chrome` (or `safari`/`firefox`)

## Intermediate Files

All intermediate files are saved alongside the video for inspection:
- `*_original.srt` - Extracted/transcribed subtitles
- `*_translate_batches/` - Batch JSON files (agent mode intermediate)
- `*_translated_<lang>.srt` - Translated subtitles
- `*_subtitled.ass` / `*_bilingual.ass` - ASS subtitle file (all modes use ASS)
- `*_bilingual.mp4` / `*_subtitled.mp4` - Final output video
