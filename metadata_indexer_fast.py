#!/usr/bin/env python3
"""
Optimized metadata indexer - uses batch inserts for speed.
Processes ALL photos without VLM inference.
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
BATCH_SIZE = 500  # commit every 500 photos

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=60.0, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA busy_timeout=60000')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.row_factory = sqlite3.Row
    return conn

def build_tags_from_metadata(photo):
    """Build searchable tags from existing metadata"""
    tags = []
    
    if photo['local_path']:
        album = Path(photo['local_path']).parent.name
        if album and album != 'photos':
            tags.append(album.lower().replace('_', ' '))
    
    if photo['device_info']:
        try:
            dev = json.loads(photo['device_info'])
            if isinstance(dev, dict):
                model = dev.get('model', '').strip()
                if model:
                    tags.append(model.lower())
        except:
            pass
    
    if photo['latitude'] and photo['longitude']:
        tags.append(f"gps:{photo['latitude']:.4f},{photo['longitude']:.4f}")
    
    if photo['photo_taken_time']:
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(photo['photo_taken_time'].replace('Z', '+00:00'))
            tags.append(str(dt.year))
            tags.append(dt.strftime('%B').lower())
        except:
            pass
    
    if photo['user_description']:
        words = photo['user_description'].lower().split()
        tags.extend([w for w in words if len(w) > 3][:10])
    
    if photo['mime_type']:
        tags.append(photo['mime_type'].split('/')[-1].upper())
    
    return list(set(tags))

def process_batch(photos_batch):
    """Process a batch of photos - returns list of index_data"""
    results = []
    now = time.strftime('%Y-%m-%d %H:%M:%S')
    
    for photo in photos_batch:
        photo_id = photo['id']
        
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
        
        results.append((
            photo_id,
            scene_type,
            description,
            json.dumps([]),  # objects
            photo['user_description'] or '',
            json.dumps([]),  # colors
            json.dumps(tags),
            'metadata-only',
            0,
            now,
            photo_id  # for photos table update
        ))
    
    return results

def run_metadata_index_fast(batch_size=None, num_workers=1):
    """Run metadata-only indexing with batch commits"""
    conn = get_db()
    
    query = '''SELECT id, local_path, filename, mime_type, user_description, 
                      latitude, longitude, altitude, device_info, photo_taken_time, creation_time
               FROM photos WHERE index_status = ?'''
    params = ['pending']
    
    if batch_size:
        query += ' LIMIT ?'
        params.append(batch_size)
    
    photos = conn.execute(query, params).fetchall()
    conn.close()
    
    if not photos:
        print("No pending photos to index")
        return
    
    print(f"Processing metadata for {len(photos)} photos (batch commits every {BATCH_SIZE})...")
    
    # Process in batches
    total = len(photos)
    completed = 0
    errors = 0
    start_time = time.time()
    
    with tqdm(total=total, desc="Metadata indexing") as pbar:
        for i in range(0, total, BATCH_SIZE):
            batch = photos[i:i + BATCH_SIZE]
            
            try:
                index_data = process_batch(batch)
                
                # Batch insert
                conn = get_db()
                conn.executemany('''
                    INSERT INTO photo_index (photo_id, scene_type, description, objects_json, 
                                           text_content, colors_json, tags_json, model_used, 
                                           processing_time_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', [row[:9] for row in index_data])
                
                # Batch update photos table - index_status='done', indexed_at=timestamp
                conn.executemany('''
                    UPDATE photos SET index_status = 'done', indexed_at = ? WHERE id = ?
                ''', [(row[10], row[0]) for row in index_data])
                
                conn.commit()
                conn.close()
                
                completed += len(batch)
                pbar.update(len(batch))
                pbar.set_postfix({'done': completed, 'errors': errors, 'rate': f'{completed/(time.time()-start_time):.1f}/s'})
                
            except Exception as e:
                errors += len(batch)
                # Mark failed individually
                try:
                    conn = get_db()
                    for photo in batch:
                        conn.execute('UPDATE photos SET index_status = ?, index_error = ? WHERE id = ?', 
                                    ('failed', str(e), photo['id']))
                    conn.commit()
                    conn.close()
                except:
                    pass
                pbar.update(len(batch))
                pbar.set_postfix({'done': completed, 'errors': errors})
    
    elapsed = time.time() - start_time
    print(f"\nCompleted: {completed} success, {errors} errors in {elapsed:.1f}s")
    print(f"Average: {elapsed/max(1,completed+errors):.3f}s per photo ({completed/elapsed:.1f} photos/sec)")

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
        batch_size = int(sys.argv[1]) if len(sys.argv) > 1 else None
        run_metadata_index_fast(batch_size)