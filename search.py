#!/usr/bin/env python3
"""
Search interface for indexed photos
"""
import sqlite3
import json
import sys

DB_PATH = 'photos.db'

def search_photos(query, limit=20):
    """Full-text search on photo descriptions"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    # Search in FTS table
    results = conn.execute('''
        SELECT p.id, p.filename, p.local_path, p.created_time,
           pi.scene_type, pi.description, pi.objects_json, pi.text_content,
           pi.colors_json, pi.tags_json
        FROM photo_search ps
        JOIN photo_index pi ON ps.rowid = pi.id
        JOIN photos p ON pi.photo_id = p.id
        WHERE photo_search MATCH ?
        ORDER BY rank
        LIMIT ?
    ''', (query, limit)).fetchall()
    
    conn.close()
    return results

def get_photo_by_id(photo_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    photo = conn.execute('SELECT * FROM photos WHERE id = ?', (photo_id,)).fetchone()
    index = conn.execute('SELECT * FROM photo_index WHERE photo_id = ?', (photo_id,)).fetchone()
    conn.close()
    return photo, index

def list_recent(limit=20):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    results = conn.execute('''
        SELECT p.id, p.filename, p.created_time, pi.scene_type, pi.description
        FROM photos p
        JOIN photo_index pi ON p.id = pi.photo_id
        WHERE p.index_status = 'done'
        ORDER BY p.indexed_at DESC
        LIMIT ?
    ''', (limit,)).fetchall()
    conn.close()
    return results

def get_stats():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute('SELECT COUNT(*) FROM photos').fetchone()[0]
    indexed = conn.execute("SELECT COUNT(*) FROM photos WHERE index_status = 'done'").fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM photos WHERE index_status = 'pending'").fetchone()[0]
    failed = conn.execute("SELECT COUNT(*) FROM photos WHERE index_status = 'failed'").fetchone()[0]
    conn.close()
    return {'total': total, 'indexed': indexed, 'pending': pending, 'failed': failed}

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python search.py [search|recent|stats|get] [query]")
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == 'search':
        query = ' '.join(sys.argv[2:]) if len(sys.argv) > 2 else ''
        results = search_photos(query)
        for r in results:
            print(f"[{r['id']}] {r['filename']} - {r['scene_type']}: {r['description'][:80]}...")
    
    elif cmd == 'recent':
        results = list_recent(20)
        for r in results:
            print(f"[{r['id']}] {r['filename']} ({r['created_time']}) - {r['scene_type']}")
    
    elif cmd == 'stats':
        stats = get_stats()
        print(f"Total: {stats['total']}, Indexed: {stats['indexed']}, Pending: {stats['pending']}, Failed: {stats['failed']}")
    
    elif cmd == 'get':
        if len(sys.argv) < 3:
            print("Usage: python search.py get <photo_id>")
            sys.exit(1)
        photo, index = get_photo_by_id(int(sys.argv[2]))
        if photo:
            print(f"Photo: {photo['filename']}")
            print(f"Path: {photo['local_path']}")
            print(f"Created: {photo['created_time']}")
            if index:
                print(f"Scene: {index['scene_type']}")
                print(f"Description: {index['description']}")
                print(f"Objects: {index['objects_json']}")
                print(f"Text: {index['text_content']}")
                print(f"Tags: {index['tags_json']}")
    
    else:
        print(f"Unknown command: {cmd}")
