#!/usr/bin/env python3
"""
HEIC to JPEG converter using pillow-heif (better format support).
"""
import os
import sys
import hashlib
import threading
import queue
from pathlib import Path
from tqdm import tqdm

try:
    from PIL import Image
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    print("ERROR: pillow-heif not installed. Run: pip install pillow-heif")
    sys.exit(1)

# Configuration
PHOTOS_ROOT = Path('/mnt/d/photos')
CACHE_ROOT = Path('/home/malatortsev/llmlab/photo_indexer/converted')
CACHE_ROOT.mkdir(parents=True, exist_ok=True)

JPEG_QUALITY = 85
MAX_DIMENSION = 2048

def get_cache_path(original_path: Path) -> Path:
    """Get cache path for a converted file."""
    try:
        rel = original_path.relative_to(PHOTOS_ROOT)
    except ValueError:
        rel = Path(hashlib.md5(str(original_path).encode()).hexdigest()[:16])
    cache_path = CACHE_ROOT / rel.with_suffix('.jpg')
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    return cache_path

def convert_heic_to_jpeg(input_path: Path, output_path: Path) -> bool:
    """Convert HEIC to JPEG using pillow-heif."""
    try:
        with Image.open(input_path) as img:
            # Convert to RGB if needed (HEIC can be other modes)
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                background.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
                img = background
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Resize if too large
            if max(img.size) > MAX_DIMENSION:
                img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)
            
            # Save as JPEG
            img.save(output_path, 'JPEG', quality=JPEG_QUALITY, optimize=True)
            return True
    except Exception as e:
        print(f"Error converting {input_path}: {e}")
        return False

def get_or_convert(original_path: Path) -> Path | None:
    """Get cached JPEG or convert on-demand."""
    if not original_path.exists():
        return None
    
    if original_path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp', '.gif'):
        return original_path
    
    cache_path = get_cache_path(original_path)
    if cache_path.exists():
        return cache_path
    
    if convert_heic_to_jpeg(original_path, cache_path):
        return cache_path
    
    return None

def batch_convert_heic(batch_size: int | None = None, num_workers: int = 8):
    """Batch convert all HEIC files."""
    heic_files = list(PHOTOS_ROOT.rglob('*.heic')) + list(PHOTOS_ROOT.rglob('*.HEIC')) + \
                 list(PHOTOS_ROOT.rglob('*.heif')) + list(PHOTOS_ROOT.rglob('*.HEIF'))
    
    if not heic_files:
        print("No HEIC files found")
        return
    
    if batch_size:
        heic_files = heic_files[:batch_size]
    
    print(f"Found {len(heic_files)} HEIC files to convert")
    
    def worker(file_queue, results_queue):
        while True:
            try:
                f = file_queue.get(timeout=1)
            except queue.Empty:
                break
            cache_path = get_or_convert(f)
            results_queue.put((f, cache_path is not None))
            file_queue.task_done()
    
    file_queue = queue.Queue()
    results_queue = queue.Queue()
    
    for f in heic_files:
        file_queue.put(f)
    
    threads = []
    for i in range(num_workers):
        t = threading.Thread(target=worker, args=(file_queue, results_queue))
        t.daemon = True
        t.start()
        threads.append(t)
    
    converted = 0
    failed = 0
    
    with tqdm(total=len(heic_files), desc="Converting HEIC") as pbar:
        while converted + failed < len(heic_files):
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
    
    print(f"\nDone: {converted} converted, {failed} failed")
    print(f"Cache location: {CACHE_ROOT}")

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch', type=int, help='Limit to N files')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--test', type=str, help='Test convert single file')
    args = parser.parse_args()
    
    if args.test:
        p = Path(args.test)
        result = get_or_convert(p)
        print(f"Result: {result}")
    else:
        batch_convert_heic(args.batch, args.workers)