#!/usr/bin/env python3
"""
Incremental photo indexer - watches for new photos and indexes them quickly
Runs as a daemon, processes 10-100 photos/day in seconds
"""
import os
import json
import sqlite3
import base64
import requests
import time
import threading
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

DB_PATH = 'photos.db'
API_URL = 'http://localhost:8084/v1/chat/completions'  # Use first worker
MODEL = 'minicpm-v-2.6'
WATCH_DIR = Path('photos')

INDEX_PROMPT = """Analyze this photo for a photo management app. Output JSON only with:
{
  "scene_type": "brief scene classification",
  "description": "2-3 sentence detailed description", 
  "objects": [{"type": "object class", "description": "details", "bbox": null, "confidence": 0.9}],
  "text_content": "any visible text or OCR result",
  "colors": ["dominant", "colors"],
  "tags": ["searchable", "keywords"]
}"""

class PhotoIndexer:
    def __init__(self):
        self.session = requests.Session()
        self.processing = set()
        self.lock = threading.Lock()
    
    def encode_image(self, image_path):
        with open(image_path, 'rb') as f:
            return base64.b64encode(f.read()).decode()
    
    def index_photo(self, photo_id, local_path):
        if photo_id in self.processing:
            return
        
        with self.lock:
            self.processing.add(photo_id)
        
        try:
            if not os.path.exists(local_path):
                self.update_status(photo_id, 'failed', 'File not found')
                return
            
            self.update_status(photo_id, 'processing')
            
            start = time.time()
            b64 = self.encode_image(local_path)
            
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
            
            resp = self.session.post(API_URL, json=payload, timeout=60)
            resp.raise_for_status()
            result = resp.json()
            
            content = result['choices'][0]['message']['content']
            proc_time = int((time.time() - start) * 1000)
            
            # Parse JSON
            if content.strip().startswith('```json'):
                content = content.strip()[7:-3].strip()
            elif content.strip().startswith('```'):
                content = content.strip()[3:-3].strip()
            index_data = json.loads(content)
            
            # Save
            conn = sqlite3.connect(DB_PATH)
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
                  proc_time))
            
            conn.execute('UPDATE photos SET index_status = ?, indexed_at = ? WHERE id = ?', 
                        ('done', time.strftime('%Y-%m-%d %H:%M:%S'), photo_id))
            conn.commit()
            conn.close()
            
            print(f"Indexed {photo_id} in {proc_time}ms")
            
        except Exception as e:
            print(f"Error indexing {photo_id}: {e}")
            self.update_status(photo_id, 'failed', str(e))
        finally:
            with self.lock:
                self.processing.discard(photo_id)
    
    def update_status(self, photo_id, status, error=None):
        conn = sqlite3.connect(DB_PATH)
        if error:
            conn.execute('UPDATE photos SET index_status = ?, index_error = ? WHERE id = ?', 
                        (status, error, photo_id))
        else:
            conn.execute('UPDATE photos SET index_status = ?, indexed_at = ? WHERE id = ?', 
                        (status, time.strftime('%Y-%m-%d %H:%M:%S'), photo_id))
        conn.commit()
        conn.close()

class NewPhotoHandler(FileSystemEventHandler):
    def __init__(self, indexer):
        self.indexer = indexer
    
    def on_created(self, event):
        if event.is_directory:
            return
        if event.src_path.lower().endswith(('.jpg', '.jpeg', '.png', '.heic', '.webp')):
            photo_id = Path(event.src_path).stem
            print(f"New photo detected: {photo_id}")
            threading.Thread(target=self.indexer.index_photo, args=(photo_id, event.src_path)).start()

def run_daemon():
    """Run incremental indexer as daemon"""
    indexer = PhotoIndexer()
    event_handler = NewPhotoHandler(indexer)
    observer = Observer()
    observer.schedule(event_handler, str(WATCH_DIR), recursive=False)
    observer.start()
    
    print(f"Watching {WATCH_DIR} for new photos...")
    print("Press Ctrl+C to stop")
    
    try:
        while True:
            time.sleep(10)
            # Also check for any pending photos in DB (e.g., manually added)
            conn = sqlite3.connect(DB_PATH)
            pending = conn.execute('SELECT id, local_path FROM photos WHERE index_status = ?', ('pending',)).fetchall()
            conn.close()
            
            for row in pending:
                if row['id'] not in indexer.processing:
                    threading.Thread(target=indexer.index_photo, args=(row['id'], row['local_path'])).start()
    except KeyboardInterrupt:
        observer.stop()
    observer.join()

def index_pending():
    """Index all currently pending photos (for manual trigger)"""
    indexer = PhotoIndexer()
    conn = sqlite3.connect(DB_PATH)
    pending = conn.execute('SELECT id, local_path FROM photos WHERE index_status = ?', ('pending',)).fetchall()
    conn.close()
    
    print(f"Found {len(pending)} pending photos")
    threads = []
    for row in pending:
        t = threading.Thread(target=indexer.index_photo, args=(row['id'], row['local_path']))
        t.start()
        threads.append(t)
    
    for t in threads:
        t.join()
    print("Done")

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'daemon':
        run_daemon()
    elif len(sys.argv) > 1 and sys.argv[1] == 'pending':
        index_pending()
    else:
        print("Usage: python incremental_indexer.py [daemon|pending]")
