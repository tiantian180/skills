#!/usr/bin/env python3
"""
Step 1: Download video from URL using yt-dlp.
Supports YouTube, Bilibili, Douyin/TikTok and thousands of other sites.

Usage:
  python3 01_download_video.py <video_url> [--output-dir DIR] [--resolution RES]

Example:
  python3 01_download_video.py "https://youtu.be/xxx" --output-dir ./output --resolution 1080p
"""

import argparse
import os
import re
import subprocess
import sys


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Clean up filename to be filesystem-safe."""
    name = os.path.basename(name)
    # Keep Chinese chars, alphanumeric, dash, dot, underscore
    name = re.sub(r'[^\w\u4e00-\u9fff\-\.]', '_', name)
    # Collapse multiple underscores
    name = re.sub(r'_+', '_', name).strip('_')
    if len(name) > max_len:
        base, ext = os.path.splitext(name)
        base = base[:max_len - len(ext)]
        name = base + ext
    return name


def download_video(url: str, output_dir: str, resolution: str = None,
                   cookies_from_browser: str = None) -> str:
    """
    Download a video using yt-dlp.
    Returns the path to the downloaded video file.
    """
    os.makedirs(output_dir, exist_ok=True)

    # Build format spec
    if resolution:
        height = resolution.rstrip('p')
        format_spec = f'bestvideo[height<={height}]+bestaudio/best[height<={height}]/best'
    else:
        format_spec = 'bestvideo[height<=1080]+bestaudio/best[height<=1080]/best'

    template = os.path.join(output_dir, '%(title)s.%(ext)s')

    cmd = [
        'yt-dlp',
        '-f', format_spec,
        '--merge-output-format', 'mp4',
        '-o', template,
        '--restrict-filenames',
        '--no-warnings',
        '--no-playlist',
        '--progress',
    ]

    # Add cookies support for sites that require authentication
    if cookies_from_browser:
        cmd.extend(['--cookies-from-browser', cookies_from_browser])

    # Auto-detect Node.js for n challenge solving (needed for pip-installed yt-dlp)
    import shutil
    node_path = shutil.which('node')
    if node_path:
        cmd.extend(['--js-runtimes', f'node:{node_path}'])

    cmd.append(url)

    print(f'[Step 1] Downloading video from: {url}')
    print(f'  Format: {format_spec}')
    print(f'  Output directory: {output_dir}')

    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=600)
        print(result.stdout)
    except subprocess.CalledProcessError as e:
        print(f'Error: yt-dlp failed:\n{e.stderr}', file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print('Error: yt-dlp not found. Install it with: brew install yt-dlp (or pip install yt-dlp)', file=sys.stderr)
        sys.exit(1)

    # Find the downloaded file
    video_files = [
        f for f in os.listdir(output_dir)
        if f.endswith(('.mp4', '.mkv', '.webm', '.mov', '.avi'))
    ]

    if not video_files:
        print('Error: No video file found after download.', file=sys.stderr)
        sys.exit(1)

    # Pick the most recently modified file
    video_files.sort(key=lambda f: os.path.getmtime(os.path.join(output_dir, f)), reverse=True)
    video_path = os.path.join(output_dir, video_files[0])

    # Sanitize filename
    safe_name = sanitize_filename(video_files[0])
    if safe_name != video_files[0]:
        new_path = os.path.join(output_dir, safe_name)
        os.rename(video_path, new_path)
        video_path = new_path

    size_mb = os.path.getsize(video_path) / (1024 * 1024)
    print(f'[Step 1] Download complete: {video_path} ({size_mb:.1f} MB)')
    return video_path


def main():
    parser = argparse.ArgumentParser(description='Download video from URL')
    parser.add_argument('url', help='Video URL to download')
    parser.add_argument('--output-dir', '-o', default='./video_translate_output',
                        help='Output directory (default: ./video_translate_output)')
    parser.add_argument('--resolution', '-r', default=None,
                        help='Max resolution, e.g. 1080p, 720p (default: 1080p)')
    parser.add_argument('--cookies-from-browser', '-c', default=None,
                        help='Browser name to extract cookies from: chrome, firefox, safari, edge, etc.')
    args = parser.parse_args()

    video_path = download_video(args.url, args.output_dir, args.resolution, args.cookies_from_browser)
    print(f'\nRESULT:{video_path}')


if __name__ == '__main__':
    main()
