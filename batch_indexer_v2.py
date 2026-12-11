#!/usr/bin/env python3
"""
Batch photo indexer v2 - processes only supported image formats
Skips HEIC, MP4, MOV, AVI, HEIF
"""
import os
import json
import sqlite3
import base64
import requests
import threading
import queue
import time
from pathlib import Path
from tqdm import tqdm

DB_PATH = '/home/malatortsev/llmlab/photo_indexer/photos.db'
API_URLS = [
    'http://localhost:8084/v1/chat/completions',  # GPU ngl=20
    'http://localhost:8085/v1/chat/completions',  # CPU
    'http://localhost:8086/v1/chat/completions',  # CPU
    'http://localhost:8087/v1/chat/completions',  # CPU
]
MODEL = 'minicpm-v-2.6'

# Supported formats
SUPPORTED_EXTS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
UNSUPPORTED_EXTS = {'.heic', '.heif', '.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v', '.3gp'}

INDEX_PROMPT = """Analyze this photo for a photo management app. Output JSON only with:
{
  "scene_type": "brief scene classification",
  "description": "2-3 sentence detailed description",
  "objects": [{"type": "object class", "description": "details", "bbox": null, "confidence": 0.9}],
  "text_content": "any visible text or OCR result",
  "colors": ["dominant", "colors"],
  "tags": ["searchable", "keywords"]
}"""

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA busy_timeout=30000')
    conn.row_factory = sqlite3.Row
    return conn

def encode_image(image_path):
    with open(image_path, 'rb') as f:
        return base64.b64encode(f.read()).decode()

def index_photo_worker(worker_id, photo_queue, results_queue, stop_event):
    """Worker that processes photos from queue"""
    api_url = API_URLS[worker_id % len(API_URLS)]
    session = requests.Session()
    
    while not stop_event.is_set():
        try:
            photo = photo_queue.get(timeout=1)
        except queue.Empty:
            continue
        
        photo_id = photo['id']
        local_path = photo['local_path']
        ext = Path(local_path).suffix.lower()
        
        # Skip unsupported formats
        if ext in UNSUPPORTED_EXTS:
            results_queue.put((photo_id, 'skipped', f'Unsupported format: {ext}'))
            photo_queue.task_done()
            continue
        
        if not local_path or not os.path.exists(local_path):
            results_queue.put((photo_id, 'error', 'File not found'))
            photo_queue.task_done()
            continue
        
        # Mark as processing
        conn = get_db()
        conn.execute('UPDATE photos SET index_status = ? WHERE id = ?', ('processing', photo_id))
        conn.commit()
        conn.close()
        
        start_time = time.time()
        try:
            b64 = encode_image(local_path)
            
            payload = {
                "model": "minicpm-v-2.6",
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": INDEX_PROMPT},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                    ]
                }],
                "max_tokens": 500,
                "temperature": 0.1
            }
            
            resp = session.post(api_url, json=payload, timeout=120)
            resp.raise_for_status()
            result = resp.json()
            
            content = result['choices'][0]['message']['content']
            processing_time = int((time.time() - start_time) * 1000)
            
            # Parse JSON
            try:
                if content.strip().startswith('```json'):
                    content = content.strip()[7:-3].strip()
                elif content.strip().startswith('```'):
                    content = content.strip()[3:-3].strip()
                index_data = json.loads(content)
            except json.JSONDecodeError:
                import re
                match = re.search(r'\{.*\}', content, re.DOTALL)
                if match:
                    index_data = json.loads(match.group())
                else:
                    raise
            
            # Save to database
            conn = get_db()
            conn.execute('''
                INSERT INTO photo_index (photo_id, scene_type, description, objects_json, 
                                       text_content, colors_json, tags_json, model_used, 
                                       processing_time_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (photo_id,
                  index_data.get('scene_type', ''),
                  index_data.get('description', ''),
                  json.dumps(index_data.get('objects', [])),
                  index_data.get('text_content', ''),
                  json.dumps(index_data.get('colors', [])),
                  json.dumps(index_data.get('tags', [])),
                  'minicpm-v-2.6',
                  processing_time))
            
            conn.execute('UPDATE photos SET index_status = ?, indexed_at = ? WHERE id = ?', 
                        ('done', time.strftime('%Y-%m-%d %H:%M:%S'), photo_id))
            conn.commit()
            conn.close()
            
            results_queue.put((photo_id, 'success', processing_time))
            
        except Exception as e:
            try:
                conn = get_db()
                conn.execute('UPDATE photos SET index_status = ?, index_error = ? WHERE id = ?', 
                            ('failed', str(e), photo_id))
                conn.commit()
                conn.close()
            except:
                pass
            results_queue.put((photo_id, 'error', str(e)))
        
        photo_queue.task_done()

def run_batch_index(num_workers=4, batch_size=None, only_formats=None):
    """Run batch indexing with specified number of workers"""
    conn = get_db()
    
    query = 'SELECT id, local_path FROM photos WHERE index_status = ?'
    params = ['pending']
    
    if only_formats:
        placeholders = ','.join('?' * len(only_formats))
        query += f' AND LOWER(SUBSTR(local_path, -4)) IN ({placeholders})'
        params.extend([f'.{ext}' for ext in only_formats])
    
    if batch_size:
        query += ' LIMIT ?'
        params.append(batch_size)
    
    photos = conn.execute(query, params).fetchall()
    conn.close()
    
    if not photos:
        print("No pending photos to index")
        return
    
    print(f"Indexing {len(photos)} photos with {num_workers} workers...")
    
    photo_queue = queue.Queue()
    results_queue = queue.Queue()
    stop_event = threading.Event()
    
    # Start workers
    threads = []
    for i in range(num_workers):
        t = threading.Thread(target=index_photo_worker, args=(i, photo_queue, results_queue, stop_event))
        t.daemon = True
        t.start()
        threads.append(t)
    
    # Fill queue
    for photo in photos:
        photo_queue.put(dict(photo))
    
    # Progress tracking
    completed = 0
    errors = 0
    skipped = 0
    start_time = time.time()
    
    with tqdm(total=len(photos), desc="Indexing") as pbar:
        while completed + errors + skipped < len(photos):
            try:
                photo_id, status, info = results_queue.get(timeout=5)
                if status == 'success':
                    completed += 1
                elif status == 'error':
                    errors += 1
                elif status == 'skipped':
                    skipped += 1
                pbar.update(1)
                pbar.set_postfix({'done': completed, 'errors': errors, 'skipped': skipped})
            except queue.Empty:
                continue
    
    stop_event.set()
    for t in threads:
        t.join(timeout=5)
    
    elapsed = time.time() - start_time
    print(f"\nCompleted: {completed} success, {errors} errors, {skipped} skipped in {elapsed:.1f}s")
    print(f"Average: {elapsed/max(1,completed+errors):.1f}s per photo")

def get_stats():
    conn = get_db()
    stats = conn.execute('''
        SELECT index_status, COUNT(*) as count 
        FROM photos 
        GROUP BY index_status
    ''').fetchall()
    conn.close()
    for row in stats:
        print(f"  {row['index_status']}: {row['count']}")

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'stats':
        get_stats()
    else:
        num_workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
        batch_size = int(sys.argv[2]) if len(sys.argv) > 2 else None
        # Only process supported formats
        run_batch_index(num_workers, batch_size, only_formats=['.jpg', '.jpeg', '.png', '.gif', '.webp'])
