# Photo Indexer System

Local photo management with AI-powered indexing using MiniCPM-V 2.6.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    Photo Indexer System                          │
├─────────────────────────────────────────────────────────────────┤
│  Google Photos API  →  Download  →  Local Storage  →  Index    │
│       (100k)           (batch)         (photos/)           (4x)  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
                    ┌───────────────────────┐
                    │   SQLite + FTS5       │
                    │   (searchable index)  │
                    └───────────────────────┘
                              ↓
                    ┌───────────────────────┐
                    │   Search API          │
                    │   (CLI / Web UI)      │
                    └───────────────────────┘
```

## Components

| Component | Purpose |
|-----------|---------|
| `google_photos_downloader.py` | Download from Google Photos API |
| `batch_indexer.py` | 4-worker parallel indexer (100k photos) |
| `incremental_indexer.py` | Daemon for new photos (10-100/day) |
| `search.py` | Search CLI |
| `start_workers.sh` | Launch 4 llama-servers |

## Quick Start

### 1. Set up Google Photos API
1. Go to Google Cloud Console
2. Enable Photos Library API
3. Create OAuth 2.0 credentials
4. Save as `credentials.json` in photo_indexer/

### 2. Start Workers
```bash
cd ~/llmlab/photo_indexer
./start_workers.sh
```

### 3. Download Photos
```bash
# Download all (or limit with number)
python google_photos_downloader.py [max_photos]
```

### 4. Batch Index (100k photos, ~6 days with 4 workers)
```bash
# Index all pending
python batch_indexer.py 4

# Or index in batches
python batch_indexer.py 4 5000
```

### 5. Incremental Indexing (for new photos)
```bash
# Run as daemon (watches photos/ directory)
python incremental_indexer.py daemon

# Or manually index pending
python incremental_indexer.py pending
```

### 6. Search
```bash
# Full-text search
python search.py search "beach sunset"

# Recent photos
python search.py recent

# Stats
python search.py stats

# Get details
python search.py get 123
```

## Database Schema

- `photos` - Photo metadata + download status
- `photo_index` - AI-generated descriptions, objects, tags
- `photo_search` - FTS5 full-text search

## Hardware Requirements

- RTX 3050 6GB (or better) - 4 workers use ~5.3 GB each
- 177 GB RAM - plenty for 4 workers + OS
- 36 CPU threads - 9 per worker

## Performance

| Task | Time |
|------|------|
| 100k photos (4 workers) | ~6 days |
| 10-100 new photos/day | < 5 minutes |
| Search query | < 100ms |

## Environment

- Python 3.10+
- llama.cpp with CUDA (built with mtmd support)
- MiniCPM-V 2.6 Q4_K_M model (~5.3 GB VRAM each)
