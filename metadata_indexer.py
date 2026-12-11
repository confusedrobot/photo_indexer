#!/usr/bin/env python3
"""
Metadata-only photo indexer - processes ALL photos without VLM inference.
Populates photo_index with existing metadata (EXIF, GPS, timestamps, descriptions)
for immediate browseability. VLM inference can be added later as background process.
"""
import os
import json
import sqlite3
import threading
import queue
import time
from pathlib import Path
from tqdm import tqdm

DB_PATH = '/home/malatortsev/llmlab/photo_indexer/photos.db'

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA busy_timeout=30000')
    conn.row_factory = sqlite3.Row
    return conn

def build_tags_from_metadata(photo):
    """Build searchable tags from existing metadata"""
    tags = []
    
    # Album/folder as tag
    if photo['local_path']:
        album = Path(photo['local_path']).parent.name
        if album and album != 'photos':
            tags.append(album.lower().replace('_', ' '))
    
    # Device info
    if photo['device_info']:
        try:
            dev = json.loads(photo['device_info'])
            if isinstance(dev, dict):
                model = dev.get('model', '').strip()
                if model:
                    tags.append(model.lower())
        except:
            pass
    
    # GPS location (reverse geocode would be better, but use coords as tags)
    if photo['latitude'] and photo['longitude']:
        tags.append(f"gps:{photo['latitude']:.4f},{photo['longitude']:.4f}")
    
    # Year/month from photo_taken_time
    if photo['photo_taken_time']:
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(photo['photo_taken_time'].replace('Z', '+00:00'))
            tags.append(str(dt.year))
            tags.append(dt.strftime('%B').lower())
        except:
            pass
    
    # User description keywords
    if photo['user_description']:
        # Simple keyword extraction
        words = photo['user_description'].lower().split()
        tags.extend([w for w in words if len(w) > 3][:10])
    
    # MIME type
    if photo['mime_type']:
        tags.append(photo['mime_type'].split('/')[-1].upper())
    
    return list(set(tags))  # dedupe

def process_photo_metadata(photo):
    """Create photo_index entry from existing metadata only"""
    photo_id = photo['id']
    
    # Build description from available metadata
    desc_parts = []
    if photo['user_description']:
        desc_parts.append(photo['user_description'])
    
    if photo['device_info']:
        try:
            dev = json.loads(photo['device_info'])
            if isinstance(dev, dict) and dev.get('model'):
                desc_parts.append(f"Taken with {dev['model']}")
        except:
            pass
    
    if photo['latitude'] and photo['longitude']:
        desc_parts.append(f"Location: {photo['latitude']:.6f}, {photo['longitude']:.6f}")
    
    description = ' '.join(desc_parts) if desc_parts else f"Photo: {photo['filename']}"
    
    # Scene type from album or basic classification
    scene_type = "photo"
    if photo['local_path']:
        album = Path(photo['local_path']).parent.name.lower()
        if any(kw in album for kw in ['beach', 'vacation', 'travel']):
            scene_type = "travel"
        elif any(kw in album for kw in ['party', 'wedding', 'event', 'celebration']):
            scene_type = "event"
        elif any(kw in album for kw in ['family', 'portrait', 'people']):
            scene_type = "portrait"
        elif any(kw in album for kw in ['food', 'restaurant', 'meal']):
            scene_type = "food"
        elif any(kw in album for kw in ['nature', 'landscape', 'park', 'hiking']):
            scene_type = "landscape"
    
    tags = build_tags_from_metadata(photo)
    
    return {
        'photo_id': photo_id,
        'scene_type': scene_type,
        'description': description,
        'objects_json': json.dumps([]),  # empty - no VLM
        'text_content': photo['user_description'] or '',
        'colors_json': json.dumps([]),   # empty - no VLM
        'tags_json': json.dumps(tags),
        'model_used': 'metadata-only',
        'processing_time_ms': 0
    }

def metadata_worker(worker_id, photo_queue, results_queue, stop_event):
    """Worker that processes photo metadata (no VLM)"""
    while not stop_event.is_set():
        try:
            photo = photo_queue.get(timeout=1)
        except queue.Empty:
            continue
        
        photo_id = photo['id']
        
        try:
            index_data = process_photo_metadata(photo)
            
            # Save to database
            conn = get_db()
            conn.execute('''
                INSERT INTO photo_index (photo_id, scene_type, description, objects_json, 
                                       text_content, colors_json, tags_json, model_used, 
                                       processing_time_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (index_data['photo_id'],
                  index_data['scene_type'],
                  index_data['description'],
                  index_data['objects_json'],
                  index_data['text_content'],
                  index_data['colors_json'],
                  index_data['tags_json'],
                  index_data['model_used'],
                  index_data['processing_time_ms']))
            
            conn.execute('UPDATE photos SET index_status = ?, indexed_at = ? WHERE id = ?', 
                        ('done', time.strftime('%Y-%m-%d %H:%M:%S'), photo_id))
            conn.commit()
            conn.close()
            
            results_queue.put((photo_id, 'success'))
            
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

def run_metadata_index(batch_size=None, num_workers=8):
    """Run metadata-only indexing for ALL pending photos"""
    conn = get_db()
    
    query = 'SELECT id, local_path, filename, mime_type, user_description, latitude, longitude, altitude, device_info, photo_taken_time, creation_time FROM photos WHERE index_status = ?'
    params = ['pending']
    
    if batch_size:
        query += ' LIMIT ?'
        params.append(batch_size)
    
    photos = conn.execute(query, params).fetchall()
    conn.close()
    
    if not photos:
        print("No pending photos to index")
        return
    
    print(f"Processing metadata for {len(photos)} photos with {num_workers} workers...")
    
    photo_queue = queue.Queue()
    results_queue = queue.Queue()
    stop_event = threading.Event()
    
    # Start workers
    threads = []
    for i in range(num_workers):
        t = threading.Thread(target=metadata_worker, args=(i, photo_queue, results_queue, stop_event))
        t.daemon = True
        t.start()
        threads.append(t)
    
    # Fill queue
    for photo in photos:
        photo_queue.put(dict(photo))
    
    # Progress tracking
    completed = 0
    errors = 0
    start_time = time.time()
    
    with tqdm(total=len(photos), desc="Metadata indexing") as pbar:
        while completed + errors < len(photos):
            try:
                result = results_queue.get(timeout=5)
                if result[1] == 'success':
                    completed += 1
                else:
                    errors += 1
                pbar.update(1)
                pbar.set_postfix({'done': completed, 'errors': errors})
            except queue.Empty:
                continue
    
    stop_event.set()
    for t in threads:
        t.join(timeout=5)
    
    elapsed = time.time() - start_time
    print(f"\nCompleted: {completed} success, {errors} errors in {elapsed:.1f}s")
    print(f"Average: {elapsed/max(1,completed+errors):.3f}s per photo")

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
        num_workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
        batch_size = int(sys.argv[2]) if len(sys.argv) > 2 else None
        run_metadata_index(batch_size, num_workers)