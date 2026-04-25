#!/usr/bin/env python3
"""
Step 3: Translate subtitles from one language to another.

Three modes of operation:

1. **Agent mode (default, recommended)** — No API key needed.
   The AI agent translates subtitles using its own model.
   Works in two phases:
     Phase A — split:  Split SRT into batch JSON files for the agent to translate.
     Phase B — merge:  Merge translated batch JSON files back into a single SRT.

   Usage:
     # Phase A: Split into batches
     python3 03_translate_subtitles.py <input_srt> --mode agent-split \
       --target-lang zh [--source-lang en] [--batch-size 30] [--context-window 5]

     # (Agent translates each batch JSON file)

     # Phase B: Merge translated batches
     python3 03_translate_subtitles.py <input_srt> --mode agent-merge \
       --target-lang zh

2. **API mode** — Requires API key. Only use when user explicitly requests it.
     python3 03_translate_subtitles.py <input_srt> --mode api \
       --target-lang zh --api-key <key> [--base-url <url>] [--model <model>]

Output:
  <input_basename>_translated_<target_lang>.srt
"""

import argparse
import os
import re
import sys
import json
import time
import glob

# Language name mapping
LANG_NAMES = {
    'zh': '中文', 'en': 'English', 'ja': '日本語', 'ko': '한국어',
    'fr': 'Français', 'de': 'Deutsch', 'es': 'Español', 'pt': 'Português',
    'ru': 'Русский', 'ar': 'العربية', 'it': 'Italiano', 'th': 'ภาษาไทย',
    'vi': 'Tiếng Việt', 'id': 'Bahasa Indonesia',
}


def parse_srt(srt_path: str) -> list:
    """Parse SRT file into list of dicts with index, timestamp, text."""
    with open(srt_path, 'r', encoding='utf-8') as f:
        content = f.read().strip()

    blocks = re.split(r'\n\s*\n', content)
    entries = []

    for block in blocks:
        lines = block.strip().split('\n')
        if len(lines) >= 3:
            try:
                idx = int(lines[0].strip())
                timestamp = lines[1].strip()
                text = '\n'.join(lines[2:]).strip()
                entries.append({
                    'index': idx,
                    'timestamp': timestamp,
                    'text': text,
                })
            except ValueError:
                continue

    return entries


def write_srt(entries: list, output_path: str):
    """Write entries back to SRT format."""
    lines = []
    for i, entry in enumerate(entries, 1):
        lines.append(str(i))
        lines.append(entry['timestamp'])
        lines.append(entry['text'])
        lines.append('')  # blank line separator

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))


# ──────────────────────────────────────────────
# Agent mode: split / merge
# ──────────────────────────────────────────────

def agent_split(input_srt: str, target_lang: str, source_lang: str,
                batch_size: int = 30, context_window: int = 5):
    """
    Phase A: Split SRT into batch JSON files for the agent to translate.

    Each batch JSON contains:
    {
      "batch_index": 0,
      "total_batches": N,
      "source_lang": "en",
      "target_lang": "zh",
      "context": [  // previous translated lines for coherence (empty for first batch)
        {"index": 28, "source": "...", "translation": "..."},
        ...
      ],
      "entries": [
        {"index": 1, "timestamp": "00:00:00,000 --> 00:00:06,919", "text": "Hello everybody..."},
        ...
      ],
      "translations": []   // agent fills this in
    }

    Returns the batch directory path and total number of batches.
    """
    entries = parse_srt(input_srt)
    if not entries:
        print('Error: No subtitle entries found.', file=sys.stderr)
        sys.exit(1)

    # Create batch directory
    input_dir = os.path.dirname(os.path.abspath(input_srt))
    input_base = os.path.splitext(os.path.basename(input_srt))[0]
    input_base = re.sub(r'_original$', '', input_base)
    batch_dir = os.path.join(input_dir, f'{input_base}_translate_batches')
    os.makedirs(batch_dir, exist_ok=True)

    total_batches = (len(entries) + batch_size - 1) // batch_size

    # Write metadata
    metadata = {
        'input_srt': os.path.abspath(input_srt),
        'input_base': input_base,
        'source_lang': source_lang or 'auto',
        'target_lang': target_lang,
        'total_entries': len(entries),
        'batch_size': batch_size,
        'context_window': context_window,
        'total_batches': total_batches,
        'output_srt': os.path.join(input_dir, f'{input_base}_translated_{target_lang}.srt'),
    }
    with open(os.path.join(batch_dir, '_metadata.json'), 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    # Write batch files
    for batch_idx in range(total_batches):
        start = batch_idx * batch_size
        end = min(start + batch_size, len(entries))
        batch_entries = entries[start:end]

        batch_data = {
            'batch_index': batch_idx,
            'total_batches': total_batches,
            'source_lang': source_lang or 'auto',
            'target_lang': target_lang,
            'context': [],  # will be filled by previous batch results
            'entries': batch_entries,
            'translations': [],  # agent fills this
        }

        batch_file = os.path.join(batch_dir, f'batch_{batch_idx:04d}.json')
        with open(batch_file, 'w', encoding='utf-8') as f:
            json.dump(batch_data, f, ensure_ascii=False, indent=2)

    print(f'[Step 3 - Agent Split] Created {total_batches} batch files in:')
    print(f'  {batch_dir}')
    print(f'  Total entries: {len(entries)}')
    print(f'  Batch size: {batch_size}, Context window: {context_window}')
    print(f'\nBATCH_DIR:{batch_dir}')
    print(f'TOTAL_BATCHES:{total_batches}')
    print(f'METADATA:{os.path.join(batch_dir, "_metadata.json")}')

    return batch_dir, total_batches


def agent_merge(input_srt: str, target_lang: str, output_srt: str = None):
    """
    Phase B: Merge translated batch JSON files back into a single SRT.

    Reads all batch_NNNN.json files, extracts translations, and writes the final SRT.
    """
    input_dir = os.path.dirname(os.path.abspath(input_srt))
    input_base = os.path.splitext(os.path.basename(input_srt))[0]
    input_base = re.sub(r'_original$', '', input_base)
    batch_dir = os.path.join(input_dir, f'{input_base}_translate_batches')

    if not os.path.isdir(batch_dir):
        print(f'Error: Batch directory not found: {batch_dir}', file=sys.stderr)
        sys.exit(1)

    # Read metadata
    meta_path = os.path.join(batch_dir, '_metadata.json')
    if os.path.isfile(meta_path):
        with open(meta_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)
        if not output_srt:
            output_srt = metadata.get('output_srt')

    if not output_srt:
        output_srt = os.path.join(input_dir, f'{input_base}_translated_{target_lang}.srt')

    # Collect all batch files in order
    batch_files = sorted(glob.glob(os.path.join(batch_dir, 'batch_*.json')))
    if not batch_files:
        print(f'Error: No batch files found in {batch_dir}', file=sys.stderr)
        sys.exit(1)

    translated_entries = []
    missing_translations = 0

    for bf in batch_files:
        with open(bf, 'r', encoding='utf-8') as f:
            batch_data = json.load(f)

        entries = batch_data['entries']
        translations = batch_data.get('translations', [])

        if len(translations) != len(entries):
            print(f'  Warning: {os.path.basename(bf)} has {len(translations)} translations '
                  f'for {len(entries)} entries. Padding with originals.')
            missing_translations += len(entries) - len(translations)

        for i, entry in enumerate(entries):
            if i < len(translations) and translations[i]:
                translated_entries.append({
                    'index': entry['index'],
                    'timestamp': entry['timestamp'],
                    'text': translations[i],
                })
            else:
                translated_entries.append({
                    'index': entry['index'],
                    'timestamp': entry['timestamp'],
                    'text': entry['text'],  # fallback to original
                })

    write_srt(translated_entries, output_srt)

    print(f'[Step 3 - Agent Merge] Merged {len(translated_entries)} entries from '
          f'{len(batch_files)} batches')
    if missing_translations:
        print(f'  Warning: {missing_translations} entries used original text (missing translations)')
    print(f'  Output: {output_srt}')
    print(f'\nRESULT:{output_srt}')

    return output_srt


# ──────────────────────────────────────────────
# API mode (only when user explicitly requests)
# ──────────────────────────────────────────────

def translate_batch_with_api(texts: list, source_lang: str, target_lang: str,
                             api_key: str, base_url: str, model: str,
                             context_lines: list = None) -> list:
    """Translate a batch of texts using OpenAI-compatible API."""
    import urllib.request
    import urllib.error

    target_name = LANG_NAMES.get(target_lang, target_lang)
    source_name = LANG_NAMES.get(source_lang, source_lang) if source_lang else 'auto-detected'

    numbered_texts = '\n'.join([f'[{i+1}] {t}' for i, t in enumerate(texts)])

    context_block = ''
    if context_lines:
        ctx = '\n'.join([
            f'  {c["src"]}  ->  {c["tgt"]}'
            for c in context_lines
        ])
        context_block = f"""
For consistency, here are the most recent translated lines for context (do NOT re-translate these):
{ctx}

"""

    prompt = f"""Translate the following subtitle lines from {source_name} to {target_name}.
{context_block}Rules:
- Keep the [N] numbering format exactly as given
- Maintain the same number of output lines as input
- Translations must be natural and fluent - suitable for on-screen subtitles
- Keep proper nouns as-is or transliterate appropriately
- Stay consistent with terminology and tone from the context lines above
- Short filler lines (e.g., "Yeah", "Um") should still be translated
- Output format: [N] translated_text (one per line, matching input numbering)

Input ({len(texts)} lines):
{numbered_texts}

Output:"""

    url = f'{base_url}/chat/completions'
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}',
    }
    body = json.dumps({
        'model': model,
        'messages': [
            {
                'role': 'system',
                'content': (
                    f'You are a professional subtitle translator specializing in '
                    f'{source_name} to {target_name} translation. '
                    f'Produce concise, natural translations suitable for video subtitles. '
                    f'Maintain consistent terminology and tone throughout.'
                ),
            },
            {'role': 'user', 'content': prompt},
        ],
        'temperature': 0.3,
        'max_tokens': 4096,
    }).encode('utf-8')

    req = urllib.request.Request(url, data=body, headers=headers)

    max_retries = 3
    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                reply = data['choices'][0]['message']['content'].strip()

            translated = []
            for line in reply.split('\n'):
                line = line.strip()
                match = re.match(r'\[(\d+)\]\s*(.*)', line)
                if match:
                    translated.append(match.group(2).strip())

            if len(translated) == len(texts):
                return translated

            lines_raw = [l.strip() for l in reply.split('\n') if l.strip()]
            cleaned = []
            for l in lines_raw:
                m = re.match(r'^\[?\d+\]?\s*[.:)]\s*(.*)', l)
                cleaned.append(m.group(1) if m else l)

            if len(cleaned) >= len(texts):
                return cleaned[:len(texts)]
            else:
                return cleaned + texts[len(cleaned):]

        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < max_retries - 1:
                wait = (attempt + 1) * 5
                print(f'  Rate limited, waiting {wait}s...')
                time.sleep(wait)
            else:
                raise
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(2)
            else:
                raise


def translate_subtitles_api(input_srt: str, output_srt: str, source_lang: str,
                            target_lang: str, api_key: str, base_url: str,
                            model: str, batch_size: int = 20,
                            context_window: int = 5):
    """Translate all subtitles using external API (only when user explicitly requests)."""
    entries = parse_srt(input_srt)
    if not entries:
        print('Error: No subtitle entries found.', file=sys.stderr)
        sys.exit(1)

    print(f'[Step 3 - API Mode] Translating {len(entries)} subtitle entries...')
    print(f'  Source: {source_lang or "auto"} -> Target: {target_lang}')
    print(f'  Model: {model}')
    print(f'  Batch size: {batch_size}, context window: {context_window}')

    translated_entries = []
    total_batches = (len(entries) + batch_size - 1) // batch_size

    for batch_idx in range(0, len(entries), batch_size):
        batch = entries[batch_idx:batch_idx + batch_size]
        texts = [e['text'] for e in batch]
        current_batch = batch_idx // batch_size + 1

        print(f'  Translating batch {current_batch}/{total_batches} '
              f'({len(texts)} entries)...')

        ctx = []
        if translated_entries and context_window > 0:
            window = translated_entries[-context_window:]
            for te in window:
                orig_idx = te['index'] - 1
                if 0 <= orig_idx < len(entries):
                    ctx.append({
                        'src': entries[orig_idx]['text'],
                        'tgt': te['text'],
                    })

        try:
            translated_texts = translate_batch_with_api(
                texts, source_lang, target_lang,
                api_key, base_url, model,
                context_lines=ctx if ctx else None,
            )
        except Exception as e:
            print(f'  Warning: Batch translation failed: {e}')
            print(f'  Keeping original text for this batch.')
            translated_texts = texts

        for entry, trans_text in zip(batch, translated_texts):
            translated_entries.append({
                'index': entry['index'],
                'timestamp': entry['timestamp'],
                'text': trans_text,
            })

    write_srt(translated_entries, output_srt)
    print(f'[Step 3 - API Mode] Translation complete: {output_srt} '
          f'({len(translated_entries)} entries)')
    return output_srt


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='Translate subtitle file (agent mode or API mode)')
    parser.add_argument('input_srt', help='Input SRT file path')
    parser.add_argument('--mode', '-m', default='agent-split',
                        choices=['agent-split', 'agent-merge', 'api'],
                        help='Translation mode (default: agent-split)')
    parser.add_argument('--target-lang', '-t', default='zh',
                        help='Target language code (default: zh)')
    parser.add_argument('--source-lang', '-s', default=None,
                        help='Source language code (default: auto-detect)')
    parser.add_argument('--output', '-o', default=None,
                        help='Output SRT path (default: auto-generated)')
    parser.add_argument('--batch-size', type=int, default=30,
                        help='Entries per batch for agent mode (default: 30)')
    parser.add_argument('--context-window', type=int, default=5,
                        help='Previous translated lines as context (default: 5)')
    # API-only options
    parser.add_argument('--api-key', default=None,
                        help='[API mode only] API key')
    parser.add_argument('--base-url', default=None,
                        help='[API mode only] API base URL')
    parser.add_argument('--model', default=None,
                        help='[API mode only] Model name')
    args = parser.parse_args()

    if not os.path.isfile(args.input_srt):
        print(f'Error: SRT file not found: {args.input_srt}', file=sys.stderr)
        sys.exit(1)

    input_dir = os.path.dirname(os.path.abspath(args.input_srt))
    input_base = os.path.splitext(os.path.basename(args.input_srt))[0]
    input_base = re.sub(r'_original$', '', input_base)

    if args.mode == 'agent-split':
        agent_split(args.input_srt, args.target_lang, args.source_lang,
                     args.batch_size, args.context_window)

    elif args.mode == 'agent-merge':
        output_srt = args.output or os.path.join(
            input_dir, f'{input_base}_translated_{args.target_lang}.srt')
        agent_merge(args.input_srt, args.target_lang, output_srt)

    elif args.mode == 'api':
        api_key = args.api_key or os.environ.get('OPENAI_API_KEY', '')
        base_url = args.base_url or os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1')
        model = args.model or os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')

        if not api_key:
            print('Error: API mode requires an API key.', file=sys.stderr)
            print('  Use --api-key <key> or set OPENAI_API_KEY environment variable.',
                  file=sys.stderr)
            print('  Or use the default agent mode (--mode agent-split) which needs no API key.',
                  file=sys.stderr)
            sys.exit(1)

        output_srt = args.output or os.path.join(
            input_dir, f'{input_base}_translated_{args.target_lang}.srt')
        result = translate_subtitles_api(
            args.input_srt, output_srt,
            args.source_lang, args.target_lang,
            api_key, base_url, model,
            args.batch_size, args.context_window,
        )
        print(f'\nRESULT:{result}')


if __name__ == '__main__':
    main()
