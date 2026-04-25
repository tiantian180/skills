#!/usr/bin/env python3
"""
Step 2: Extract subtitles from video.
- Mode 'extract': Extract embedded subtitle tracks using ffmpeg
- Mode 'transcribe': Transcribe audio to subtitles using faster-whisper

Usage:
  python3 02_extract_subtitles.py <video_path> --mode transcribe [--language auto] [--model medium]
  python3 02_extract_subtitles.py <video_path> --mode extract [--track-index 0]

Output:
  <video_basename>_original.srt in the same directory as the video
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile


def find_ffmpeg() -> str:
    """Find ffmpeg binary with subtitle filter support."""
    ffmpeg_full = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'
    if os.path.isfile(ffmpeg_full):
        return ffmpeg_full
    return 'ffmpeg'


def find_ffprobe() -> str:
    """Find ffprobe binary."""
    ffprobe_full = '/opt/homebrew/opt/ffmpeg-full/bin/ffprobe'
    if os.path.isfile(ffprobe_full):
        return ffprobe_full
    return 'ffprobe'


FFMPEG = find_ffmpeg()
FFPROBE = find_ffprobe()


def probe_subtitle_tracks(video_path: str) -> list:
    """Use ffprobe to list embedded subtitle tracks."""
    cmd = [
        FFPROBE, '-v', 'quiet',
        '-print_format', 'json',
        '-show_streams',
        '-select_streams', 's',
        video_path,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        data = json.loads(result.stdout)
        streams = data.get('streams', [])
        tracks = []
        for i, s in enumerate(streams):
            lang = s.get('tags', {}).get('language', 'unknown')
            codec = s.get('codec_name', 'unknown')
            tracks.append({'index': i, 'language': lang, 'codec': codec})
        return tracks
    except Exception as e:
        print(f'Warning: Could not probe subtitle tracks: {e}')
        return []


def extract_subtitle_track(video_path: str, output_srt: str, track_index: int = 0):
    """Extract an embedded subtitle track to SRT."""
    cmd = [
        FFMPEG, '-y',
        '-i', video_path,
        '-map', f'0:s:{track_index}',
        '-c:s', 'srt',
        output_srt,
    ]
    print(f'[Step 2] Extracting subtitle track {track_index} from video...')
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            print(f'Error extracting subtitles:\n{result.stderr}', file=sys.stderr)
            return False
        print(f'[Step 2] Extracted subtitles to: {output_srt}')
        return True
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        return False


def extract_audio(video_path: str, audio_path: str):
    """Extract audio from video for transcription."""
    cmd = [
        FFMPEG, '-y',
        '-i', video_path,
        '-vn',
        '-acodec', 'pcm_s16le',
        '-ar', '16000',
        '-ac', '1',
        audio_path,
    ]
    print(f'[Step 2] Extracting audio from video...')
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            print(f'Error extracting audio:\n{result.stderr}', file=sys.stderr)
            sys.exit(1)
        print(f'[Step 2] Audio extracted: {audio_path}')
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        sys.exit(1)


def format_timestamp(seconds: float) -> str:
    """Convert seconds to SRT timestamp format (HH:MM:SS,mmm)."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}'


def transcribe_audio(audio_path: str, output_srt: str, language: str = None, model_size: str = 'medium'):
    """Transcribe audio using faster-whisper and output SRT."""
    print(f'[Step 2] Transcribing audio with faster-whisper (model: {model_size})...')
    
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print('Error: faster-whisper not installed. Install with: pip install faster-whisper', file=sys.stderr)
        sys.exit(1)

    # Use CPU by default, auto-detect CUDA
    device = 'cpu'
    compute_type = 'int8'
    try:
        import torch
        if torch.cuda.is_available():
            device = 'cuda'
            compute_type = 'float16'
    except ImportError:
        pass

    print(f'  Device: {device}, Compute type: {compute_type}')
    print(f'  ⏳ 正在加载 Whisper {model_size} 模型，首次运行可能需要下载模型文件，请耐心等待...')
    sys.stdout.flush()
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    print(f'  ✅ 模型加载完成！')
    sys.stdout.flush()

    # Transcribe
    kwargs = {}
    if language and language != 'auto':
        kwargs['language'] = language

    print(f'  ⏳ 开始转录音频，处理中请勿中断...')
    sys.stdout.flush()
    segments, info = model.transcribe(audio_path, **kwargs)
    detected_lang = info.language
    print(f'  检测到的语言: {detected_lang} (置信度: {info.language_probability:.2f})')

    # Write SRT
    srt_entries = []
    for i, segment in enumerate(segments, 1):
        start_ts = format_timestamp(segment.start)
        end_ts = format_timestamp(segment.end)
        text = segment.text.strip()
        if text:
            srt_entries.append(f'{i}\n{start_ts} --> {end_ts}\n{text}\n')
            # Print progress every 10 segments and first 3
            if i <= 3 or i % 10 == 0:
                print(f'  [{i:3d}] {start_ts} --> {end_ts}  {text}')
                sys.stdout.flush()

    with open(output_srt, 'w', encoding='utf-8') as f:
        f.write('\n'.join(srt_entries))

    print(f'[Step 2] ✅ 转录完成: {output_srt} (共 {len(srt_entries)} 条字幕)')
    return detected_lang


def main():
    parser = argparse.ArgumentParser(description='Extract subtitles from video')
    parser.add_argument('video', help='Path to video file')
    parser.add_argument('--mode', '-m', choices=['transcribe', 'extract'], default='transcribe',
                        help='Mode: transcribe (speech-to-text) or extract (embedded subtitles)')
    parser.add_argument('--language', '-l', default='auto',
                        help='Language code for transcription (default: auto)')
    parser.add_argument('--model', default='medium',
                        help='Whisper model size: tiny/base/small/medium/large-v3 (default: medium)')
    parser.add_argument('--track-index', '-t', type=int, default=0,
                        help='Subtitle track index for extract mode (default: 0)')
    parser.add_argument('--output', '-o', default=None,
                        help='Output SRT path (default: auto-generated)')
    args = parser.parse_args()

    if not os.path.isfile(args.video):
        print(f'Error: Video file not found: {args.video}', file=sys.stderr)
        sys.exit(1)

    # Determine output path
    video_dir = os.path.dirname(os.path.abspath(args.video))
    video_base = os.path.splitext(os.path.basename(args.video))[0]
    output_srt = args.output or os.path.join(video_dir, f'{video_base}_original.srt')

    if args.mode == 'extract':
        # Check for embedded subtitles
        tracks = probe_subtitle_tracks(args.video)
        if not tracks:
            print('No embedded subtitle tracks found. Falling back to transcribe mode.')
            args.mode = 'transcribe'
        else:
            print(f'Found {len(tracks)} subtitle track(s):')
            for t in tracks:
                print(f'  Track {t["index"]}: language={t["language"]}, codec={t["codec"]}')
            success = extract_subtitle_track(args.video, output_srt, args.track_index)
            if not success:
                print('Extraction failed. Falling back to transcribe mode.')
                args.mode = 'transcribe'
            else:
                print(f'\nRESULT:{output_srt}')
                return

    if args.mode == 'transcribe':
        # Extract audio first
        audio_path = os.path.join(video_dir, f'{video_base}_audio.wav')
        extract_audio(args.video, audio_path)

        # Transcribe
        detected_lang = transcribe_audio(audio_path, output_srt, args.language, args.model)

        # Clean up audio file
        try:
            os.remove(audio_path)
            print(f'  Cleaned up temp audio file.')
        except:
            pass

        print(f'\nRESULT:{output_srt}')
        print(f'LANGUAGE:{detected_lang}')


if __name__ == '__main__':
    main()
