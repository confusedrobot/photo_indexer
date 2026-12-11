#!/usr/bin/env python3
"""
Photo Indexer Web UI - FastAPI backend + vanilla JS frontend
"""
import os
import json
import sqlite3
from pathlib import Path
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
import uvicorn

DB_PATH = '/home/malatortsev/llmlab/photo_indexer/photos.db'
PHOTOS_ROOT = '/mnt/d/photos'

app = FastAPI(title="Photo Indexer", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn

# --- Models ---
class PhotoSummary(BaseModel):
    id: int
    filename: str
    local_path: str
    album: str
    mime_type: str
    width: Optional[int]
    height: Optional[int]
    latitude: Optional[float]
    longitude: Optional[float]
    photo_taken_time: Optional[str]
    scene_type: Optional[str]
    description: Optional[str]
    tags: List[str]
    has_gps: bool

class AlbumSummary(BaseModel):
    name: str
    photo_count: int
    cover_photo_id: Optional[int]
    date_range: Optional[str]

class SearchResult(BaseModel):
    photos: List[PhotoSummary]
    total: int
    page: int
    page_size: int

class DateSummary(BaseModel):
    period: str
    photo_count: int
    cover_photo_id: Optional[int]

class DatePhotosResult(BaseModel):
    photos: List[PhotoSummary]
    total: int
    page: int
    page_size: int
    period: str

# --- API Routes ---
@app.get("/api/albums", response_model=List[AlbumSummary])
def list_albums():
    conn = get_db()
    try:
        rows = conn.execute('''
            SELECT 
                CASE 
                    WHEN local_path IS NULL OR local_path = '' THEN 'Unknown'
                    ELSE SUBSTR(local_path, LENGTH('/mnt/d/photos/') + 1, 
                         instr(SUBSTR(local_path, LENGTH('/mnt/d/photos/') + 1), '/') - 1)
                END as album,
                COUNT(*) as count,
                MIN(id) as first_id,
                MIN(photo_taken_time) as min_date,
                MAX(photo_taken_time) as max_date
            FROM photos 
            WHERE index_status = 'done'
            GROUP BY album
            ORDER BY count DESC
        ''').fetchall()
        
        albums = []
        for row in rows:
            album_name = row['album'] or 'Unknown'
            cover = conn.execute('''
                SELECT id FROM photos 
                WHERE index_status = 'done' AND local_path LIKE ? 
                ORDER BY photo_taken_time DESC LIMIT 1
            ''', (f'%/{album_name}/%',)).fetchone()
            
            albums.append(AlbumSummary(
                name=album_name,
                photo_count=row['count'],
                cover_photo_id=cover['id'] if cover else None,
                date_range=f"{row['min_date'][:10]} to {row['max_date'][:10]}" if row['min_date'] and row['max_date'] else None
            ))
        return albums
    finally:
        conn.close()

@app.get("/api/albums/{album_name}/photos", response_model=SearchResult)
def get_album_photos(
    album_name: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    conn = get_db()
    try:
        offset = (page - 1) * page_size
        
        total_row = conn.execute('''
            SELECT COUNT(*) as cnt FROM photos 
            WHERE index_status = 'done' AND local_path LIKE ?
        ''', (f'%/{album_name}/%',)).fetchone()
        total = total_row['cnt']
        
        rows = conn.execute('''
            SELECT p.id, p.filename, p.local_path, p.mime_type, p.width, p.height,
                   p.latitude, p.longitude, p.photo_taken_time,
                   pi.scene_type, pi.description, pi.tags_json
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.index_status = 'done' AND p.local_path LIKE ?
            ORDER BY p.photo_taken_time DESC
            LIMIT ? OFFSET ?
        ''', (f'%/{album_name}/%', page_size, offset)).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            photos.append(PhotoSummary(
                id=row['id'],
                filename=row['filename'],
                local_path=row['local_path'],
                album=album_name,
                mime_type=row['mime_type'],
                width=row['width'],
                height=row['height'],
                latitude=row['latitude'],
                longitude=row['longitude'],
                photo_taken_time=row['photo_taken_time'],
                scene_type=row['scene_type'],
                description=row['description'],
                tags=tags,
                has_gps=row['latitude'] is not None and row['longitude'] is not None
            ))
        
        return SearchResult(photos=photos, total=total, page=page, page_size=page_size)
    finally:
        conn.close()

@app.get("/api/search", response_model=SearchResult)
def search_photos(
    q: str = Query(..., min_length=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    conn = get_db()
    try:
        offset = (page - 1) * page_size
        
        total_row = conn.execute('''
            SELECT COUNT(*) as cnt FROM photo_search 
            WHERE photo_search MATCH ?
        ''', (q,)).fetchone()
        total = total_row['cnt']
        
        rows = conn.execute('''
            SELECT p.id, p.filename, p.local_path, p.mime_type, p.width, p.height,
                   p.latitude, p.longitude, p.photo_taken_time,
                   pi.scene_type, pi.description, pi.tags_json,
                   CASE 
                       WHEN p.local_path IS NULL OR p.local_path = '' THEN 'Unknown'
                       ELSE SUBSTR(p.local_path, LENGTH('/mnt/d/photos/') + 1, 
                            instr(SUBSTR(p.local_path, LENGTH('/mnt/d/photos/') + 1), '/') - 1)
                   END as album
            FROM photo_search ps
            JOIN photo_index pi ON ps.rowid = pi.id
            JOIN photos p ON pi.photo_id = p.id
            WHERE p.index_status = 'done' AND photo_search MATCH ?
            ORDER BY rank
            LIMIT ? OFFSET ?
        ''', (q, page_size, offset)).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            album = row['album'] or 'Unknown'
            photos.append(PhotoSummary(
                id=row['id'],
                filename=row['filename'],
                local_path=row['local_path'],
                album=album,
                mime_type=row['mime_type'],
                width=row['width'],
                height=row['height'],
                latitude=row['latitude'],
                longitude=row['longitude'],
                photo_taken_time=row['photo_taken_time'],
                scene_type=row['scene_type'],
                description=row['description'],
                tags=tags,
                has_gps=row['latitude'] is not None and row['longitude'] is not None
            ))
        
        return SearchResult(photos=photos, total=total, page=page, page_size=page_size)
    finally:
        conn.close()

@app.get("/api/photos/{photo_id}")
def get_photo_detail(photo_id: int):
    conn = get_db()
    try:
        row = conn.execute('''
            SELECT p.*, pi.scene_type, pi.description, pi.objects_json, pi.text_content,
                   pi.colors_json, pi.tags_json, pi.model_used, pi.processing_time_ms
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.id = ?
        ''', (photo_id,)).fetchone()
        
        if not row:
            raise HTTPException(404, "Photo not found")
        
        return dict(row)
    finally:
        conn.close()

@app.get("/api/photos/{photo_id}/file")
def get_photo_file(photo_id: int):
    conn = get_db()
    try:
        row = conn.execute('SELECT local_path, mime_type FROM photos WHERE id = ?', (photo_id,)).fetchone()
        if not row or not row['local_path']:
            raise HTTPException(404, "Photo file not found")
        
        file_path = Path(row['local_path'])
        mime_type = row['mime_type']
        
        # For HEIC/HEIF, serve converted JPEG
        if mime_type and mime_type.lower() in ('.heic', '.heif'):
            from heic_converter import get_or_convert
            converted = get_or_convert(file_path)
            if converted and converted.exists():
                return FileResponse(converted, media_type='image/jpeg')
        
        # For video files, serve preview image for thumbnails
        if mime_type and mime_type.lower() in ('.mov', '.mp4', '.avi', '.mkv', '.webm'):
            from video_preview import get_or_extract_preview
            preview = get_or_extract_preview(file_path)
            if preview and preview.exists():
                return FileResponse(preview, media_type='image/jpeg')
        
        if not file_path.exists():
            raise HTTPException(404, "Photo file not found on disk")
        
        return FileResponse(file_path, media_type=mime_type or 'application/octet-stream')
    finally:
        conn.close()


@app.get("/api/photos/{photo_id}/video")
def get_photo_video(photo_id: int):
    """Serve actual video file for playback."""
    conn = get_db()
    try:
        row = conn.execute('SELECT local_path, mime_type FROM photos WHERE id = ?', (photo_id,)).fetchone()
        if not row or not row['local_path']:
            raise HTTPException(404, "Video file not found")
        
        file_path = Path(row['local_path'])
        mime_type = row['mime_type']
        
        if not file_path.exists():
            raise HTTPException(404, "Video file not found on disk")
        
        # Serve video with proper headers for streaming
        return FileResponse(
            file_path, 
            media_type=mime_type or 'video/mp4',
            headers={
                "Accept-Ranges": "bytes",
                "Content-Disposition": "inline"
            }
        )
    finally:
        conn.close()


# --- Date-based Navigation Endpoints ---
class DateSummary(BaseModel):
    period: str
    photo_count: int
    cover_photo_id: Optional[int]

class DatePhotosResult(BaseModel):
    photos: List[PhotoSummary]
    total: int
    page: int
    page_size: int
    period: str

@app.get("/api/dates/years", response_model=List[DateSummary])
def list_years():
    """List all years with photo counts"""
    conn = get_db()
    try:
        rows = conn.execute('''
            SELECT 
                CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) as year,
                COUNT(*) as count,
                MIN(id) as first_id
            FROM photos 
            WHERE index_status = 'done' 
              AND photo_taken_time IS NOT NULL
              AND photo_taken_time != ''
            GROUP BY year
            ORDER BY year DESC
        ''').fetchall()
        
        years = []
        for row in rows:
            year = row['year']
            cover = conn.execute('''
                SELECT id FROM photos 
                WHERE index_status = 'done' 
                  AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                ORDER BY photo_taken_time DESC LIMIT 1
            ''', (year,)).fetchone()
            years.append(DateSummary(
                period=str(year),
                photo_count=row['count'],
                cover_photo_id=cover['id'] if cover else None
            ))
        return years
    finally:
        conn.close()

@app.get("/api/dates/{year}/months", response_model=List[DateSummary])
def list_months(year: int):
    """List months in a year with photo counts"""
    conn = get_db()
    try:
        rows = conn.execute('''
            SELECT 
                CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) as month,
                COUNT(*) as count,
                MIN(id) as first_id
            FROM photos 
            WHERE index_status = 'done' 
              AND photo_taken_time IS NOT NULL
              AND photo_taken_time != ''
              AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
            GROUP BY month
            ORDER BY month DESC
        ''', (year,)).fetchall()
        
        months = []
        for row in rows:
            month = row['month']
            cover = conn.execute('''
                SELECT id FROM photos 
                WHERE index_status = 'done' 
                  AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                  AND CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                ORDER BY photo_taken_time DESC LIMIT 1
            ''', (year, month)).fetchone()
            months.append(DateSummary(
                period=f"{year}-{month:02d}",
                photo_count=row['count'],
                cover_photo_id=cover['id'] if cover else None
            ))
        return months
    finally:
        conn.close()

@app.get("/api/dates/{year}/{month}/days", response_model=List[DateSummary])
def list_days(year: int, month: int):
    """List days in a month with photo counts"""
    conn = get_db()
    try:
        rows = conn.execute('''
            SELECT 
                CAST(strftime('%d', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) as day,
                COUNT(*) as count,
                MIN(id) as first_id
            FROM photos 
            WHERE index_status = 'done' 
              AND photo_taken_time IS NOT NULL
              AND photo_taken_time != ''
              AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
            GROUP BY day
            ORDER BY day DESC
        ''', (year, month)).fetchall()
        
        days = []
        for row in rows:
            day = row['day']
            cover = conn.execute('''
                SELECT id FROM photos 
                WHERE index_status = 'done' 
                  AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                  AND CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                  AND CAST(strftime('%d', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
                ORDER BY photo_taken_time DESC LIMIT 1
            ''', (year, month, day)).fetchone()
            days.append(DateSummary(
                period=f"{year}-{month:02d}-{day:02d}",
                photo_count=row['count'],
                cover_photo_id=cover['id'] if cover else None
            ))
        return days
    finally:
        conn.close()

@app.get("/api/dates/{year}/photos", response_model=DatePhotosResult)
def get_year_photos(
    year: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    """Get photos for a specific year"""
    conn = get_db()
    try:
        offset = (page - 1) * page_size
        
        total_row = conn.execute('''
            SELECT COUNT(*) as cnt FROM photos 
            WHERE index_status = 'done' 
              AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
        ''', (year,)).fetchone()
        total = total_row['cnt']
        
        rows = conn.execute('''
            SELECT p.id, p.filename, p.local_path, p.mime_type, p.width, p.height,
                   p.latitude, p.longitude, p.photo_taken_time,
                   pi.scene_type, pi.description, pi.tags_json
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.index_status = 'done' 
              AND CAST(strftime('%Y', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
            ORDER BY p.photo_taken_time DESC
            LIMIT ? OFFSET ?
        ''', (year, page_size, offset)).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            photos.append(PhotoSummary(
                id=row['id'],
                filename=row['filename'],
                local_path=row['local_path'],
                album=row['local_path'].split('/')[-2] if row['local_path'] else 'Unknown',
                mime_type=row['mime_type'],
                width=row['width'],
                height=row['height'],
                latitude=row['latitude'],
                longitude=row['longitude'],
                photo_taken_time=row['photo_taken_time'],
                scene_type=row['scene_type'],
                description=row['description'],
                tags=tags,
                has_gps=row['latitude'] is not None and row['longitude'] is not None
            ))
        
        return DatePhotosResult(
            photos=photos, total=total, page=page, page_size=page_size,
            period=str(year)
        )
    finally:
        conn.close()

@app.get("/api/dates/{year}/{month}/photos", response_model=DatePhotosResult)
def get_month_photos(
    year: int,
    month: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    """Get photos for a specific month"""
    conn = get_db()
    try:
        offset = (page - 1) * page_size
        
        total_row = conn.execute('''
            SELECT COUNT(*) as cnt FROM photos 
            WHERE index_status = 'done' 
              AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
        ''', (year, month)).fetchone()
        total = total_row['cnt']
        
        rows = conn.execute('''
            SELECT p.id, p.filename, p.local_path, p.mime_type, p.width, p.height,
                   p.latitude, p.longitude, p.photo_taken_time,
                   pi.scene_type, pi.description, pi.tags_json
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.index_status = 'done' 
              AND CAST(strftime('%Y', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%m', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
            ORDER BY p.photo_taken_time DESC
            LIMIT ? OFFSET ?
        ''', (year, month, page_size, offset)).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            photos.append(PhotoSummary(
                id=row['id'],
                filename=row['filename'],
                local_path=row['local_path'],
                album=row['local_path'].split('/')[-2] if row['local_path'] else 'Unknown',
                mime_type=row['mime_type'],
                width=row['width'],
                height=row['height'],
                latitude=row['latitude'],
                longitude=row['longitude'],
                photo_taken_time=row['photo_taken_time'],
                scene_type=row['scene_type'],
                description=row['description'],
                tags=tags,
                has_gps=row['latitude'] is not None and row['longitude'] is not None
            ))
        
        return DatePhotosResult(
            photos=photos, total=total, page=page, page_size=page_size,
            period=f"{year}-{month:02d}"
        )
    finally:
        conn.close()

@app.get("/api/dates/{year}/{month}/{day}/photos", response_model=DatePhotosResult)
def get_day_photos(
    year: int,
    month: int,
    day: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    """Get photos for a specific day"""
    conn = get_db()
    try:
        offset = (page - 1) * page_size
        
        total_row = conn.execute('''
            SELECT COUNT(*) as cnt FROM photos 
            WHERE index_status = 'done' 
              AND CAST(strftime('%Y', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%m', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%d', datetime(photo_taken_time, 'unixepoch')) AS INTEGER) = ?
        ''', (year, month, day)).fetchone()
        total = total_row['cnt']
        
        rows = conn.execute('''
            SELECT p.id, p.filename, p.local_path, p.mime_type, p.width, p.height,
                   p.latitude, p.longitude, p.photo_taken_time,
                   pi.scene_type, pi.description, pi.tags_json
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.index_status = 'done' 
              AND CAST(strftime('%Y', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%m', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
              AND CAST(strftime('%d', datetime(p.photo_taken_time, 'unixepoch')) AS INTEGER) = ?
            ORDER BY p.photo_taken_time DESC
            LIMIT ? OFFSET ?
        ''', (year, month, day, page_size, offset)).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            photos.append(PhotoSummary(
                id=row['id'],
                filename=row['filename'],
                local_path=row['local_path'],
                album=row['local_path'].split('/')[-2] if row['local_path'] else 'Unknown',
                mime_type=row['mime_type'],
                width=row['width'],
                height=row['height'],
                latitude=row['latitude'],
                longitude=row['longitude'],
                photo_taken_time=row['photo_taken_time'],
                scene_type=row['scene_type'],
                description=row['description'],
                tags=tags,
                has_gps=row['latitude'] is not None and row['longitude'] is not None
            ))
        
        return DatePhotosResult(
            photos=photos, total=total, page=page, page_size=page_size,
            period=f"{year}-{month:02d}-{day:02d}"
        )
    finally:
        conn.close()

@app.get("/api/photos/{photo_id}")
def get_photo_detail(photo_id: int):
    conn = get_db()
    try:
        row = conn.execute('''
            SELECT p.*, pi.scene_type, pi.description, pi.objects_json, pi.text_content,
                   pi.colors_json, pi.tags_json, pi.model_used, pi.processing_time_ms
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.id = ?
        ''', (photo_id,)).fetchone()
        
        if not row:
            raise HTTPException(404, "Photo not found")
        
        return dict(row)
    finally:
        conn.close()

@app.get("/api/photos/{photo_id}/file")
def get_photo_file(photo_id: int):
    conn = get_db()
    try:
        row = conn.execute('SELECT local_path, mime_type FROM photos WHERE id = ?', (photo_id,)).fetchone()
        if not row or not row['local_path']:
            raise HTTPException(404, "Photo file not found")
        
        file_path = Path(row['local_path'])
        mime_type = row['mime_type']
        
        # For HEIC/HEIF, serve converted JPEG
        if mime_type and mime_type.lower() in ('.heic', '.heif'):
            from heic_converter import get_or_convert
            converted = get_or_convert(file_path)
            if converted and converted.exists():
                return FileResponse(converted, media_type='image/jpeg')
        
        # For video files, serve preview image for thumbnails
        if mime_type and mime_type.lower() in ('.mov', '.mp4', '.avi', '.mkv', '.webm'):
            from video_preview import get_or_extract_preview
            preview = get_or_extract_preview(file_path)
            if preview and preview.exists():
                return FileResponse(preview, media_type='image/jpeg')
        
        if not file_path.exists():
            raise HTTPException(404, "Photo file not found on disk")
        
        return FileResponse(file_path, media_type=mime_type or 'application/octet-stream')
    finally:
        conn.close()


@app.get("/api/photos/{photo_id}/video")
def get_photo_video(photo_id: int):
    """Serve actual video file for playback."""
    conn = get_db()
    try:
        row = conn.execute('SELECT local_path, mime_type FROM photos WHERE id = ?', (photo_id,)).fetchone()
        if not row or not row['local_path']:
            raise HTTPException(404, "Video file not found")
        
        file_path = Path(row['local_path'])
        mime_type = row['mime_type']
        
        if not file_path.exists():
            raise HTTPException(404, "Video file not found on disk")
        
        # Serve video with proper headers for streaming
        return FileResponse(
            file_path, 
            media_type=mime_type or 'video/mp4',
            headers={
                "Accept-Ranges": "bytes",
                "Content-Disposition": "inline"
            }
        )
    finally:
        conn.close()

@app.get("/api/map/photos")
def get_map_photos(
    bbox: Optional[str] = Query(None, description="min_lon,min_lat,max_lon,max_lat"),
    limit: int = Query(1000, ge=1, le=10000)
):
    """Get photos with GPS coordinates for map display"""
    conn = get_db()
    try:
        query = '''
            SELECT p.id, p.filename, p.local_path, p.latitude, p.longitude, 
                   p.photo_taken_time, pi.description, pi.tags_json
            FROM photos p
            LEFT JOIN photo_index pi ON p.id = pi.photo_id
            WHERE p.index_status = 'done' 
              AND p.latitude IS NOT NULL 
              AND p.longitude IS NOT NULL
        '''
        params = []
        
        if bbox:
            try:
                min_lon, min_lat, max_lon, max_lat = map(float, bbox.split(','))
                query += ' AND p.longitude BETWEEN ? AND ? AND p.latitude BETWEEN ? AND ?'
                params.extend([min_lon, max_lon, min_lat, max_lat])
            except:
                pass
        
        query += ' ORDER BY p.photo_taken_time DESC LIMIT ?'
        params.append(limit)
        
        rows = conn.execute(query, params).fetchall()
        
        photos = []
        for row in rows:
            tags = json.loads(row['tags_json']) if row['tags_json'] else []
            photos.append({
                'id': row['id'],
                'filename': row['filename'],
                'local_path': row['local_path'],
                'lat': row['latitude'],
                'lon': row['longitude'],
                'date': row['photo_taken_time'],
                'description': row['description'],
                'tags': tags
            })
        return photos
    finally:
        conn.close()

@app.get("/api/stats")
def get_stats():
    conn = get_db()
    try:
        stats = {}
        stats['total_photos'] = conn.execute("SELECT COUNT(*) FROM photos WHERE index_status = 'done'").fetchone()[0]
        stats['with_gps'] = conn.execute("SELECT COUNT(*) FROM photos WHERE index_status = 'done' AND latitude IS NOT NULL").fetchone()[0]
        stats['with_vlm'] = conn.execute("SELECT COUNT(*) FROM photo_index WHERE model_used = 'minicpm-v-2.6'").fetchone()[0]
        stats['with_metadata'] = conn.execute("SELECT COUNT(*) FROM photo_index WHERE model_used = 'metadata-only'").fetchone()[0]
        stats['albums'] = conn.execute('''
            SELECT COUNT(DISTINCT 
                CASE WHEN local_path IS NULL THEN 'Unknown'
                ELSE SUBSTR(local_path, LENGTH('/mnt/d/photos/') + 1, 
                     instr(SUBSTR(local_path, LENGTH('/mnt/d/photos/') + 1), '/') - 1)
                END) FROM photos WHERE index_status = 'done'
        ''').fetchone()[0]
        return stats
    finally:
        conn.close()

# --- Static file serving ---
@app.get("/")
def index():
    return FileResponse('/home/malatortsev/llmlab/photo_indexer/web/index.html')

# Serve static files
app.mount("/static", StaticFiles(directory="/home/malatortsev/llmlab/photo_indexer/web/static"), name="static")

if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=8088)