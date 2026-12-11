#!/usr/bin/env python3
"""
Google Photos downloader - fetches photos from Google Photos API
"""
import os
import json
import sqlite3
import requests
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from tqdm import tqdm
import time

SCOPES = ['https://www.googleapis.com/auth/photoslibrary.readonly']
DB_PATH = 'photos.db'
DOWNLOAD_DIR = Path('photos')
TOKEN_FILE = 'token.json'
CREDENTIALS_FILE = 'credentials.json'

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    with open('db_schema.sql') as f:
        conn.executescript(f.read())
    conn.commit()

def get_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(f"Place your Google OAuth credentials at {CREDENTIALS_FILE}")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
    return creds

def download_photos(max_photos=None, page_size=100):
    """Download all photos from Google Photos to local directory"""
    creds = get_credentials()
    service = build('photoslibrary', 'v1', credentials=creds, static_discovery=False)
    
    init_db()
    conn = get_db()
    DOWNLOAD_DIR.mkdir(exist_ok=True)
    
    next_page_token = None
    total_downloaded = 0
    
    with tqdm(desc="Fetching photos", unit="photo") as pbar:
        while True:
            if max_photos and total_downloaded >= max_photos:
                break
            
            body = {'pageSize': min(page_size, max_photos - total_downloaded) if max_photos else page_size}
            if next_page_token:
                body['pageToken'] = next_page_token
            
            results = service.mediaItems().list(**body).execute()
            items = results.get('mediaItems', [])
            
            if not items:
                break
            
            for item in items:
                photo_id = item['id']
                filename = item['filename']
                mime_type = item['mimeType']
                width = item['mediaMetadata']['width']
                height = item['mediaMetadata']['height']
                created_time = item['mediaMetadata']['creationTime']
                base_url = item['baseUrl']
                
                # Check if already in DB
                cursor = conn.execute('SELECT id FROM photos WHERE google_photos_id = ?', (photo_id,))
                if cursor.fetchone():
                    continue
                
                # Download image
                local_path = DOWNLOAD_DIR / f"{photo_id}_{filename}"
                try:
                    # Add =d for original quality download
                    download_url = f"{base_url}=d"
                    resp = requests.get(download_url, stream=True, timeout=30)
                    resp.raise_for_status()
                    
                    with open(local_path, 'wb') as f:
                        for chunk in resp.iter_content(chunk_size=8192):
                            f.write(chunk)
                    
                    file_size = local_path.stat().st_size
                    
                    conn.execute('''
                        INSERT INTO photos (google_photos_id, filename, local_path, mime_type, 
                                          width, height, file_size, created_time, index_status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (photo_id, filename, str(local_path), mime_type, 
                          width, height, file_size, created_time, 'pending'))
                    conn.commit()
                    total_downloaded += 1
                    pbar.update(1)
                    
                except Exception as e:
                    print(f"Failed to download {photo_id}: {e}")
            
            next_page_token = results.get('nextPageToken')
            if not next_page_token:
                break
            
            if max_photos and total_downloaded >= max_photos:
                break
    
    print(f"Downloaded {total_downloaded} photos")
    return total_downloaded

if __name__ == '__main__':
    import sys
    max_photos = int(sys.argv[1]) if len(sys.argv) > 1 else None
    download_photos(max_photos)
