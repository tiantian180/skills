#!/usr/bin/env python3
"""
Step 4: Generate video with burned-in subtitles.
All modes (bilingual / original / translated) use ASS format for consistent styling.

Supports 5 style presets and per-attribute overrides.

Usage:
  python3 04_burn_subtitles.py <video_path> --original-srt <path> --translated-srt <path> [--mode bilingual]
  python3 04_burn_subtitles.py <video_path> --original-srt <path> --mode original
  python3 04_burn_subtitles.py <video_path> --translated-srt <path> --mode translated

Style presets:
  python3 04_burn_subtitles.py <video_path> ... --style netflix
  python3 04_burn_subtitles.py <video_path> ... --style classic --primary-color "#FFFFFF"
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


# ---------------------------------------------------------------------------
# ffmpeg / ffprobe detection
# ---------------------------------------------------------------------------

def find_ffmpeg() -> str:
    ffmpeg_full = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'
    if os.path.isfile(ffmpeg_full):
        return ffmpeg_full
    return 'ffmpeg'


def find_ffprobe() -> str:
    ffprobe_full = '/opt/homebrew/opt/ffmpeg-full/bin/ffprobe'
    if os.path.isfile(ffprobe_full):
        return ffprobe_full
    return 'ffprobe'


FFMPEG = find_ffmpeg()
FFPROBE = find_ffprobe()


# ---------------------------------------------------------------------------
# Style presets
# ---------------------------------------------------------------------------
# Each preset defines primary & secondary subtitle styles.
# Colors use ASS &HAABBGGRR format.
# "0" for font_size means "auto-scale based on video resolution".

STYLE_PRESETS = {
    # White text, black outline, bottom-center. Clean and readable.
    'default': {
        'primary_color': '&H00FFFFFF',      # white
        'secondary_color': '&H00FFFFFF',    # white
        'outline_color': '&H00000000',      # black
        'back_color': '&H80000000',
        'primary_bold': True,
        'secondary_bold': False,
        'outline_width': 2,
        'shadow': 1,
        'border_style': 1,                  # outline + drop shadow
        'font_size': 0,                     # auto
        'bg_opacity': 0.0,
        'spacing': 8,
    },
    # Netflix-style: white semi-transparent background bar, no outline.
    'netflix': {
        'primary_color': '&H00FFFFFF',      # white
        'secondary_color': '&H00C8C8C8',   # light gray
        'outline_color': '&H00000000',
        'back_color': '&HB0000000',         # semi-transparent black bg
        'primary_bold': True,
        'secondary_bold': False,
        'outline_width': 0,
        'shadow': 0,
        'border_style': 3,                  # opaque box
        'font_size': 0,
        'bg_opacity': 0.7,
        'spacing': 8,
    },
    # YouTube-style: yellow primary, white secondary, bold outline.
    'youtube': {
        'primary_color': '&H0080FFFF',     # yellow (ASS BGR)
        'secondary_color': '&H00FFFFFF',   # white
        'outline_color': '&H00000000',     # black
        'back_color': '&H80000000',
        'primary_bold': True,
        'secondary_bold': False,
        'outline_width': 3,
        'shadow': 0,
        'border_style': 1,
        'font_size': 0,
        'bg_opacity': 0.0,
        'spacing': 8,
    },
    # Cinematic: large italic serif font, subtle shadow, no outline.
    'cinema': {
        'primary_color': '&H00FFFFFF',     # white
        'secondary_color': '&H00DDDDDD',  # light gray
        'outline_color': '&H00000000',
        'back_color': '&H00000000',
        'primary_bold': False,
        'secondary_bold': False,
        'primary_italic': True,
        'secondary_italic': True,
        'outline_width': 0,
        'shadow': 2,
        'border_style': 1,
        'font_size': 0,                    # auto (will be scaled larger)
        'font_size_scale': 1.2,            # 20% larger than default
        'bg_opacity': 0.0,
        'spacing': 10,
        'font_hint': 'serif',              # prefer serif fonts
    },
    # Minimal: smaller font, thin outline, semi-transparent.
    'minimal': {
        'primary_color': '&H00FFFFFF',
        'secondary_color': '&H00DDDDDD',
        'outline_color': '&H00333333',
        'back_color': '&H00000000',
        'primary_bold': False,
        'secondary_bold': False,
        'outline_width': 1,
        'shadow': 0,
        'border_style': 1,
        'font_size': 0,
        'font_size_scale': 0.85,           # slightly smaller
        'bg_opacity': 0.0,
        'spacing': 6,
    },
}


def hex_to_ass_color(hex_color: str) -> str:
    """Convert #RRGGBB or #AARRGGBB to ASS &HAABBGGRR format."""
    h = hex_color.lstrip('#')
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f'&H00{b:02X}{g:02X}{r:02X}'
    elif len(h) == 8:
        a, r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
        return f'&H{a:02X}{b:02X}{g:02X}{r:02X}'
    return hex_color  # fallback: already in ASS format


def is_hex_color(s: str) -> bool:
    return bool(re.match(r'^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$', s))


# ---------------------------------------------------------------------------
# SRT parsing
# ---------------------------------------------------------------------------

def parse_srt(srt_path: str) -> list:
    with open(srt_path, 'r', encoding='utf-8') as f:
        content = f.read().strip()

    blocks = re.split(r'\n\s*\n', content)
    entries = []
    for block in blocks:
        lines = block.strip().split('\n')
        if len(lines) >= 3:
            try:
                idx = int(lines[0].strip())
                timestamp_line = lines[1].strip()
                text = '\n'.join(lines[2:]).strip()
                match = re.match(
                    r'(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})',
                    timestamp_line
                )
                if match:
                    g = match.groups()
                    start = f'{g[0]}:{g[1]}:{g[2]}.{g[3][:2]}'
                    end = f'{g[4]}:{g[5]}:{g[6]}.{g[7][:2]}'
                    entries.append({
                        'index': idx,
                        'start': start,
                        'end': end,
                        'text': text,
                    })
            except ValueError:
                continue
    return entries


def get_video_resolution(video_path: str) -> tuple:
    cmd = [
        FFPROBE, '-v', 'quiet',
        '-print_format', 'json',
        '-show_streams',
        '-select_streams', 'v:0',
        video_path,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        data = json.loads(result.stdout)
        stream = data['streams'][0]
        return int(stream['width']), int(stream['height'])
    except Exception:
        return 1920, 1080


# ---------------------------------------------------------------------------
# ASS generation
# ---------------------------------------------------------------------------

def compute_font_sizes(video_height: int, custom_size: int = 0, scale: float = 1.0) -> tuple:
    """
    Compute (primary_size, secondary_size).
    If custom_size > 0, use it as primary; otherwise auto-scale.
    scale: multiplier on auto-computed size (e.g. cinema=1.2, minimal=0.85).
    """
    if custom_size > 0:
        primary = custom_size
    else:
        # Auto-scale: target ~1/20 of video height for primary
        primary = max(24, int(video_height / 20 * scale))
    secondary = max(16, int(primary * 0.72))
    return primary, secondary


def build_style_config(preset_name: str, overrides: dict) -> dict:
    """Merge preset with user overrides."""
    base = dict(STYLE_PRESETS.get(preset_name, STYLE_PRESETS['default']))

    # Apply overrides
    color_fields = ['primary_color', 'secondary_color', 'outline_color']
    for k in color_fields:
        if k in overrides and overrides[k]:
            v = overrides[k]
            base[k] = hex_to_ass_color(v) if is_hex_color(v) else v

    int_fields = ['outline_width', 'shadow', 'font_size', 'spacing']
    for k in int_fields:
        if k in overrides and overrides[k] is not None:
            base[k] = int(overrides[k])

    float_fields = ['bg_opacity']
    for k in float_fields:
        if k in overrides and overrides[k] is not None:
            base[k] = float(overrides[k])

    bool_fields = ['primary_bold', 'secondary_bold']
    for k in bool_fields:
        if k in overrides and overrides[k] is not None:
            base[k] = overrides[k]

    return base


def generate_ass(entries_primary: list, entries_secondary: list | None,
                 video_width: int, video_height: int,
                 output_ass: str, font_name: str, style_cfg: dict,
                 position: str = 'bottom', margin_v: int = 0):
    """
    Generate ASS subtitle file.
    - If entries_secondary is None, single-language mode.
    - Otherwise, bilingual: primary (larger) on bottom, secondary (smaller) above it,
      separated by `spacing` pixels.
    """
    font_size_scale = style_cfg.get('font_size_scale', 1.0)
    primary_size, secondary_size = compute_font_sizes(
        video_height, style_cfg.get('font_size', 0), font_size_scale
    )

    bold_p = -1 if style_cfg.get('primary_bold') else 0
    bold_s = -1 if style_cfg.get('secondary_bold') else 0
    italic_p = -1 if style_cfg.get('primary_italic') else 0
    italic_s = -1 if style_cfg.get('secondary_italic') else 0

    alignment = 2 if position == 'bottom' else 8  # 2=bottom-center, 8=top-center

    # Spacing between primary and secondary lines (in pixels)
    spacing_gap = style_cfg.get('spacing', 8)

    # Secondary (original) sits at the bottom; Primary (translated) sits above it.
    if margin_v <= 0:
        margin_v_secondary = max(20, video_height // 30)
    else:
        margin_v_secondary = margin_v

    # Primary (translated, larger) is above secondary: its margin = secondary margin + secondary font size + spacing gap
    margin_v_primary = margin_v_secondary + secondary_size + spacing_gap

    outline = style_cfg.get('outline_width', 2)
    shadow = style_cfg.get('shadow', 1)
    border_style = style_cfg.get('border_style', 1)
    letter_spacing = 1  # letter spacing within text

    # Cinema preset: hint to use serif font if user didn't override
    if style_cfg.get('font_hint') == 'serif' and font_name == 'Arial':
        font_name = 'Times New Roman'

    # Build back_color with opacity for netflix-style background box
    back_color = style_cfg.get('back_color', '&H80000000')
    if style_cfg.get('bg_opacity', 0) > 0 and border_style == 3:
        opacity = int((1.0 - style_cfg['bg_opacity']) * 255)
        bc = back_color.lstrip('&H')
        if len(bc) >= 6:
            bgr = bc[-6:]
            back_color = f'&H{opacity:02X}{bgr}'

    header = f"""[Script Info]
Title: Subtitles
ScriptType: v4.00+
WrapStyle: 0
PlayResX: {video_width}
PlayResY: {video_height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Primary,{font_name},{primary_size},{style_cfg['primary_color']},&H000000FF,{style_cfg['outline_color']},{back_color},{bold_p},{italic_p},0,0,100,100,{letter_spacing},0,{border_style},{outline},{shadow},{alignment},20,20,{margin_v_primary},1
Style: Secondary,{font_name},{secondary_size},{style_cfg['secondary_color']},&H000000FF,{style_cfg['outline_color']},{back_color},{bold_s},{italic_s},0,0,100,100,0,0,{border_style},{outline},{shadow},{alignment},20,20,{margin_v_secondary},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []

    if entries_secondary is not None:
        # Bilingual mode
        pri_map = {e['index']: e for e in entries_primary}
        sec_map = {e['index']: e for e in entries_secondary}
        all_indices = sorted(set(list(pri_map.keys()) + list(sec_map.keys())))

        for idx in all_indices:
            pri = pri_map.get(idx)
            sec = sec_map.get(idx)
            ref = pri or sec
            if not ref:
                continue
            start, end = ref['start'], ref['end']

            if pri:
                events.append(f'Dialogue: 0,{start},{end},Primary,,0,0,0,,{pri["text"]}')
            if sec:
                events.append(f'Dialogue: 1,{start},{end},Secondary,,0,0,0,,{sec["text"]}')
    else:
        # Single-language mode
        for e in entries_primary:
            events.append(f'Dialogue: 0,{e["start"]},{e["end"]},Primary,,0,0,0,,{e["text"]}')

    with open(output_ass, 'w', encoding='utf-8') as f:
        f.write(header)
        f.write('\n'.join(events))
        f.write('\n')

    print(f'  Generated ASS subtitle: {output_ass}')
    return output_ass


# ---------------------------------------------------------------------------
# Subtitle burning
# ---------------------------------------------------------------------------

def burn_subtitles(video_path: str, ass_path: str, output_path: str):
    """Burn ASS subtitles into video using ffmpeg."""
    print(f'[Step 4] Burning subtitles into video...')
    print(f'  Input: {video_path}')
    print(f'  Subtitles: {ass_path}')
    print(f'  Output: {output_path}')

    # Copy ASS to a temp file with a simple name to avoid path escaping issues
    tmp_dir = tempfile.mkdtemp(prefix='vt_sub_')
    tmp_sub = os.path.join(tmp_dir, 'sub.ass')
    shutil.copy2(ass_path, tmp_sub)

    cmd = [
        FFMPEG, '-y',
        '-i', video_path,
        '-vf', f'ass={tmp_sub}',
        '-c:a', 'copy',
        '-c:v', 'libx264',
        '-crf', '23',
        '-preset', 'medium',
        output_path,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if result.returncode != 0:
            print(f'Error burning subtitles:\n{result.stderr}', file=sys.stderr)
            sys.exit(1)

        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f'[Step 4] Video with subtitles generated: {output_path} ({size_mb:.1f} MB)')
        return output_path
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        sys.exit(1)
    finally:
        try:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description='Burn subtitles into video with customizable styles',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Style presets: default, netflix, youtube, cinema, minimal
  default  - White text, black outline, bottom-center. Clean and readable.
  netflix  - Netflix-style: white semi-transparent background bar, no outline.
  youtube  - YouTube-style: yellow primary, white secondary, bold outline.
  cinema   - Cinematic: large italic serif font, subtle shadow, no outline.
  minimal  - Minimal: smaller font, thin outline, semi-transparent.

Examples:
  # Default style
  %(prog)s video.mp4 --original-srt en.srt --translated-srt zh.srt

  # Netflix style with custom font size
  %(prog)s video.mp4 --original-srt en.srt --mode original --style netflix --font-size 48

  # Custom colors on default preset
  %(prog)s video.mp4 ... --primary-color "#00FF00" --secondary-color "#CCCCCC"
""")

    # Required
    parser.add_argument('video', help='Input video file')
    parser.add_argument('--original-srt', default=None, help='Original language SRT file')
    parser.add_argument('--translated-srt', default=None, help='Translated language SRT file')
    parser.add_argument('--mode', choices=['bilingual', 'original', 'translated'],
                        default='bilingual', help='Subtitle mode (default: bilingual)')
    parser.add_argument('--output', '-o', default=None, help='Output video path')

    # Style
    parser.add_argument('--style', choices=list(STYLE_PRESETS.keys()), default='default',
                        help='Style preset (default: default)')
    parser.add_argument('--font', default='Arial',
                        help='Font name (default: Arial). Chinese: "PingFang SC", "Noto Sans CJK SC"')
    parser.add_argument('--primary-lang', choices=['translated', 'original'], default='translated',
                        help='Primary (larger) subtitle language for bilingual mode')

    # Style overrides (optional)
    parser.add_argument('--primary-color', default=None,
                        help='Primary subtitle color (#RRGGBB or ASS &HAABBGGRR)')
    parser.add_argument('--secondary-color', default=None,
                        help='Secondary subtitle color (#RRGGBB or ASS &HAABBGGRR)')
    parser.add_argument('--outline-color', default=None,
                        help='Outline/border color (#RRGGBB)')
    parser.add_argument('--font-size', type=int, default=None,
                        help='Primary font size in px (0 = auto-scale by resolution)')
    parser.add_argument('--outline-width', type=int, default=None,
                        help='Outline width (0-4, default varies by preset)')
    parser.add_argument('--shadow', type=int, default=None,
                        help='Shadow distance (0 = no shadow)')
    parser.add_argument('--bg-opacity', type=float, default=None,
                        help='Background box opacity (0-1, only effective with netflix-style border)')
    parser.add_argument('--bold', action='store_true', default=None,
                        help='Force primary subtitle bold')
    parser.add_argument('--no-bold', action='store_true', default=False,
                        help='Force primary subtitle non-bold')
    parser.add_argument('--position', choices=['bottom', 'top'], default='bottom',
                        help='Subtitle position (default: bottom)')
    parser.add_argument('--margin-v', type=int, default=0,
                        help='Vertical margin in px (0 = auto)')
    parser.add_argument('--spacing', type=int, default=None,
                        help='Vertical spacing between primary and secondary lines in bilingual mode (px, default: 8)')

    args = parser.parse_args()

    if not os.path.isfile(args.video):
        print(f'Error: Video file not found: {args.video}', file=sys.stderr)
        sys.exit(1)

    # Build style config
    bold_override = None
    if args.bold:
        bold_override = True
    elif args.no_bold:
        bold_override = False

    overrides = {
        'primary_color': args.primary_color,
        'secondary_color': args.secondary_color,
        'outline_color': args.outline_color,
        'font_size': args.font_size,
        'outline_width': args.outline_width,
        'shadow': args.shadow,
        'bg_opacity': args.bg_opacity,
        'primary_bold': bold_override,
        'spacing': args.spacing,
    }
    # Remove None values
    overrides = {k: v for k, v in overrides.items() if v is not None}

    style_cfg = build_style_config(args.style, overrides)

    # Video info
    video_dir = os.path.dirname(os.path.abspath(args.video))
    video_base = os.path.splitext(os.path.basename(args.video))[0]
    width, height = get_video_resolution(args.video)
    print(f'  Video resolution: {width}x{height}')
    print(f'  Style preset: {args.style}')

    if args.mode == 'bilingual':
        if not args.original_srt or not args.translated_srt:
            print('Error: Bilingual mode requires both --original-srt and --translated-srt',
                  file=sys.stderr)
            sys.exit(1)

        original_entries = parse_srt(args.original_srt)
        translated_entries = parse_srt(args.translated_srt)

        if args.primary_lang == 'translated':
            pri_entries, sec_entries = translated_entries, original_entries
        else:
            pri_entries, sec_entries = original_entries, translated_entries

        ass_path = os.path.join(video_dir, f'{video_base}_bilingual.ass')
        generate_ass(
            pri_entries, sec_entries,
            width, height, ass_path,
            font_name=args.font, style_cfg=style_cfg,
            position=args.position, margin_v=args.margin_v,
        )

        output_path = args.output or os.path.join(video_dir, f'{video_base}_bilingual.mp4')
        result = burn_subtitles(args.video, ass_path, output_path)

    elif args.mode == 'original':
        if not args.original_srt:
            print('Error: Original mode requires --original-srt', file=sys.stderr)
            sys.exit(1)

        entries = parse_srt(args.original_srt)
        ass_path = os.path.join(video_dir, f'{video_base}_original.ass')
        generate_ass(
            entries, None,
            width, height, ass_path,
            font_name=args.font, style_cfg=style_cfg,
            position=args.position, margin_v=args.margin_v,
        )

        output_path = args.output or os.path.join(video_dir, f'{video_base}_subtitled.mp4')
        result = burn_subtitles(args.video, ass_path, output_path)

    elif args.mode == 'translated':
        if not args.translated_srt:
            print('Error: Translated mode requires --translated-srt', file=sys.stderr)
            sys.exit(1)

        entries = parse_srt(args.translated_srt)
        ass_path = os.path.join(video_dir, f'{video_base}_translated.ass')
        generate_ass(
            entries, None,
            width, height, ass_path,
            font_name=args.font, style_cfg=style_cfg,
            position=args.position, margin_v=args.margin_v,
        )

        output_path = args.output or os.path.join(video_dir, f'{video_base}_subtitled.mp4')
        result = burn_subtitles(args.video, ass_path, output_path)

    print(f'\nRESULT:{result}')


if __name__ == '__main__':
    main()
