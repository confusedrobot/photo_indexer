-- Photo index database schema
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    google_photos_id TEXT UNIQUE NOT NULL,
    filename TEXT NOT NULL,
    local_path TEXT,
    mime_type TEXT,
    width INTEGER,
    height INTEGER,
    file_size INTEGER,
    created_time TEXT,
    downloaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
    indexed_at TEXT,
    index_status TEXT DEFAULT 'pending',
    index_error TEXT
);

CREATE TABLE IF NOT EXISTS photo_index (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER NOT NULL,
    scene_type TEXT,
    description TEXT,
    objects_json TEXT,
    text_content TEXT,
    colors_json TEXT,
    tags_json TEXT,
    model_used TEXT,
    indexed_at TEXT DEFAULT CURRENT_TIMESTAMP,
    processing_time_ms INTEGER,
    FOREIGN KEY (photo_id) REFERENCES photos(id)
);

CREATE INDEX IF NOT EXISTS idx_photos_google_id ON photos(google_photos_id);
CREATE INDEX IF NOT EXISTS idx_photos_status ON photos(index_status);
CREATE INDEX IF NOT EXISTS idx_index_photo_id ON photo_index(photo_id);

-- For full-text search
CREATE VIRTUAL TABLE IF NOT EXISTS photo_search USING fts5(
    photo_id,
    description,
    text_content,
    tags,
    content='photo_index',
    content_rowid='id'
);

-- Trigger to keep FTS in sync
CREATE TRIGGER IF NOT EXISTS photo_index_ai AFTER INSERT ON photo_index BEGIN
    INSERT INTO photo_search(rowid, photo_id, description, text_content, tags)
    VALUES (new.id, new.photo_id, new.description, new.text_content, 
            (SELECT json_group_array(value) FROM json_each(new.tags_json)));
END;

CREATE TRIGGER IF NOT EXISTS photo_index_ad AFTER DELETE ON photo_index BEGIN
    INSERT INTO photo_search(photo_search, rowid, photo_id, description, text_content, tags)
    VALUES ('delete', old.id, old.photo_id, old.description, old.text_content, 
            (SELECT json_group_array(value) FROM json_each(old.tags_json)));
END;

CREATE TRIGGER IF NOT EXISTS photo_index_au AFTER UPDATE ON photo_index BEGIN
    INSERT INTO photo_search(photo_search, rowid, photo_id, description, text_content, tags)
    VALUES ('delete', old.id, old.photo_id, old.description, old.text_content,
            (SELECT json_group_array(value) FROM json_each(old.tags_json)));
    INSERT INTO photo_search(rowid, photo_id, description, text_content, tags)
    VALUES (new.id, new.photo_id, new.description, new.text_content,
            (SELECT json_group_array(value) FROM json_each(new.tags_json)));
END;
