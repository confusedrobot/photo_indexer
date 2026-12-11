#!/usr/bin/env python3
"""
Video frame extractor for preview thumbnails.
Extracts a frame from video files for web display.
Also serves video files directly for browser playback.
"""
import os
import sys
import hashlib
import subprocess
import threading
import queue
from pathlib import Path
from tqdm import tqdm

# Configuration
PHOTOS_ROOT = Path('/mnt/d/photos')
CACHE_ROOT = Path('/home/malatortsev/llmlab/photo_indexer/converted')
CACHE_ROOT.mkdir(parents=True, exist_ok=True)

MAX_DIMENSION = 480  # Preview thumbnail size

VIDEO_EXTENSIONS = {'.mov', '.MOV', '.mp4', '.MP4', '.avi', '.AVI', '.mkv', '.MKV', '.webm', '.WEBM'}

def get_cache_path(original_path: Path) -> Path:
    """Get cache path for a video preview."""
    try:
        rel = original_path.relative_to(PHOTOS_ROOT)
    except ValueError:
        rel = Path(hashlib.md5(str(original_path).encode()).hexdigest()[:16])
    # Use .jpg for preview
    cache_path = CACHE_ROOT / rel.with_suffix('.jpg')
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    return cache_path

def extract_video_frame(input_path: Path, output_path: Path, timestamp: str = '00:00:01') -> bool:
    """Extract a frame from video at given timestamp."""
    try:
        # ffmpeg command: extract frame at 1 second (or first keyframe)
        cmd = [
            'ffmpeg', '-y',
            '-ss', timestamp,
            '-i', str(input_path),
            '-vframes', '1',
            '-vf', f'scale=\'if(gt(iw,ih),{MAX_DIMENSION},-2)\':\'if(gt(iw,ih),-2,{MAX_DIMENSION})\'',
            '-q:v', '5',
            str(output_path)
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=30)
        return result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0
    except subprocess.TimeoutExpired:
        return False
    except Exception as e:
        print(f"Error extracting frame from {input_path}: {e}")
        return False

def get_or_extract_preview(original_path: Path) -> Path | None:
    """Get cached preview or extract on-demand."""
    if not original_path.exists():
        return None
    
    if original_path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp', '.gif'):
        return original_path
    
    cache_path = get_cache_path(original_path)
    if cache_path.exists():
        return cache_path
    
    print(f"Extracting preview: {original_path.name}")
    if extract_video_frame(original_path, cache_path):
        return cache_path
    
    return None

def batch_extract_previews(batch_size: int | None = None, num_workers: int = 8):
    """Batch extract previews from all video files."""
    video_files = []
    for ext in VIDEO_EXTENSIONS:
        video_files.extend(PHOTOS_ROOT.rglob(f'*{ext}'))
    
    if not video_files:
        print("No video files found")
        return
    
    if batch_size:
        video_files = video_files[:batch_size]
    
    print(f"Found {len(video_files)} video files to process")
    
    def worker(file_queue, results_queue):
        while True:
            try:
                f = file_queue.get(timeout=1)
            except queue.Empty:
                break
            cache_path = get_or_extract_preview(f)
            results_queue.put((f, cache_path is not None))
            file_queue.task_done()
    
    file_queue = queue.Queue()
    results_queue = queue.Queue()
    
    for f in video_files:
        file_queue.put(f)
    
    threads = []
    for i in range(num_workers):
        t = threading.Thread(target=worker, args=(file_queue, results_queue))
        t.daemon = True
        t.start()
        threads.append(t)
    
    converted = 0
    failed = 0
    
    with tqdm(total=len(video_files), desc="Extracting video frames") as pbar:
        while converted + failed < len(video_files):
            try:
                _, success = results_queue.get(timeout=5)
                if success:
                    converted += 1
                else:
                    failed += 1
                pbar.update(1)
                pbar.set_postfix({'converted': converted, 'failed': failed})
            except queue.Empty:
                continue
    
    for t in threads:
        t.join(timeout=5)
    
    print(f"\nDone: {converted} previews extracted, {failed} failed")
    print(f"Cache location: {CACHE_ROOT}")

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch', type=int, help='Limit to N files')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--test', type=str, help='Test extract single file')
    args = parser.parse_args()
    
    if args.test:
        p = Path(args.test)
        result = get_or_extract_preview(p)
        print(f"Result: {result}")
    else:
        batch_extract_previews(args.batch, args.workers)