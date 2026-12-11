// Photo Indexer Frontend App
class PhotoApp {
    constructor() {
        this.currentView = 'albums';
        this.currentAlbum = null;
        this.currentSearch = '';
        this.currentPage = 1;
        this.pageSize = 50;
        this.map = null;
        this.markers = [];
        
        this.initElements();
        this.bindEvents();
        this.loadStats();
        this.loadAlbums();
    }

    initElements() {
        // Views
        this.views = {
            albums: document.getElementById('albums-view'),
            photos: document.getElementById('photos-view'),
            search: document.getElementById('search-view'),
            map: document.getElementById('map-view'),
            dates: document.getElementById('dates-view')
        };
        
        // Grids
        this.albumsGrid = document.getElementById('albums-grid');
        this.photosGrid = document.getElementById('photos-grid');
        this.searchGrid = document.getElementById('search-grid');
        
        // Date navigator
        this.yearsGrid = document.getElementById('years-grid');
        this.monthsGrid = document.getElementById('months-grid');
        this.daysGrid = document.getElementById('days-grid');
        this.datesYearsLevel = document.getElementById('dates-years');
        this.datesMonthsLevel = document.getElementById('dates-months');
        this.datesDaysLevel = document.getElementById('dates-days');
        this.monthsYearEl = document.getElementById('months-year');
        this.daysYearMonthEl = document.getElementById('days-year-month');
        
        // Pagination
        this.photosPagination = document.getElementById('photos-pagination');
        this.searchPagination = document.getElementById('search-pagination');
        
        // Headers
        this.albumTitle = document.getElementById('album-title');
        this.albumCount = document.getElementById('album-count');
        this.searchQueryEl = document.getElementById('search-query');
        this.searchCount = document.getElementById('search-count');
        this.mapCount = document.getElementById('map-count');
        
        // Search
        this.searchInput = document.getElementById('search-input');
        this.searchResults = document.getElementById('search-results');
        
        // Modal
        this.modal = document.getElementById('photo-modal');
        this.modalImg = document.getElementById('modal-img');
        this.modalTitle = document.getElementById('modal-title');
        this.modalMeta = document.getElementById('modal-meta');
        this.modalTags = document.getElementById('modal-tags');
        this.modalDescription = document.getElementById('modal-description');
        this.modalClose = document.getElementById('modal-close');
        
        // Stats
        this.statsEl = document.getElementById('stats');
    }

    bindEvents() {
        // Navigation
        document.getElementById('back-btn').onclick = () => this.showView('albums');
        document.getElementById('search-back-btn').onclick = () => this.showView('albums');
        document.getElementById('map-back-btn').onclick = () => this.showView('albums');
        document.getElementById('dates-back-btn').onclick = () => this.showView('albums');
        document.getElementById('map-btn').onclick = () => this.showView('map');
        document.getElementById('dates-btn').onclick = () => this.showDatesView('years');
        
        // Search
        this.searchInput.addEventListener('input', (e) => this.handleSearchInput(e.target.value));
        this.searchInput.addEventListener('focus', () => {
            if (this.searchInput.value.length >= 2) this.showSearchDropdown();
        });
        document.addEventListener('click', (e) => {
            if (!e.target.closest('.header-actions')) this.hideSearchDropdown();
        });
        
        // Modal
        this.modalClose.onclick = () => this.closeModal();
        this.modal.onclick = (e) => {
            if (e.target === this.modal) this.closeModal();
        };
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') this.closeModal();
        });
    }

    showView(viewName) {
        this.showLoading(true);
        Object.values(this.views).forEach(v => v.classList.remove('active'));
        this.views[viewName].classList.add('active');
        this.currentView = viewName;
        
        if (viewName === 'map') this.initMap();
        this.showLoading(false);
    }

    showLoading(show) {
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            if (show) overlay.classList.remove('hidden');
            else overlay.classList.add('hidden');
        }
    }

    async loadStats() {
        try {
            const res = await fetch('/api/stats');
            const stats = await res.json();
            this.statsEl.textContent = `${stats.total_photos.toLocaleString()} photos • ${stats.albums} albums • ${stats.with_gps.toLocaleString()} with GPS`;
        } catch (err) {
            console.error('Failed to load stats:', err);
        }
    }

    async loadAlbums() {
        this.showLoading(true);
        try {
            const res = await fetch('/api/albums');
            const albums = await res.json();
            this.renderAlbums(albums);
        } catch (err) {
            console.error('Failed to load albums:', err);
            this.albumsGrid.innerHTML = '<div class="error">Failed to load albums</div>';
        } finally {
            this.showLoading(false);
        }
    }

    renderAlbums(albums) {
        this.albumsGrid.innerHTML = albums.map(album => `
            <div class="album-card" data-album="${this.escapeHtml(album.name)}">
                ${album.cover_photo_id 
                    ? `<img class="album-cover" src="/api/photos/${album.cover_photo_id}/file" alt="${this.escapeHtml(album.name)}" loading="lazy">`
                    : `<div class="album-cover" style="display:flex;align-items:center;justify-content:center;color:var(--fg-muted);">📁</div>`
                }
                <div class="album-info">
                    <div class="album-name">${this.escapeHtml(album.name)}</div>
                    <div class="album-count">${album.photo_count.toLocaleString()} photos ${album.date_range ? '• ' + album.date_range : ''}</div>
                </div>
            </div>
        `).join('');

        // Bind click events
        this.albumsGrid.querySelectorAll('.album-card').forEach(card => {
            card.onclick = () => this.openAlbum(card.dataset.album);
        });
    }

    async openAlbum(albumName) {
        this.currentAlbum = albumName;
        this.currentPage = 1;
        this.albumTitle.textContent = albumName;
        this.showView('photos');
        await this.loadAlbumPhotos();
    }

    async loadAlbumPhotos() {
        this.showLoading(true);
        try {
            const res = await fetch(`/api/albums/${encodeURIComponent(this.currentAlbum)}/photos?page=${this.currentPage}&page_size=${this.pageSize}`);
            const data = await res.json();
            this.renderPhotos(this.photosGrid, data.photos);
            this.albumCount.textContent = `${data.total.toLocaleString()} photos`;
            this.renderPagination(this.photosPagination, data);
        } catch (err) {
            console.error('Failed to load album photos:', err);
            this.photosGrid.innerHTML = '<div class="error">Failed to load photos</div>';
        } finally {
            this.showLoading(false);
        }
    }

    async handleSearchInput(query) {
        if (query.length < 2) {
            this.hideSearchDropdown();
            return;
        }
        
        try {
            // Add * for FTS5 prefix matching
            const ftsQuery = query.split(' ').map(term => term + '*').join(' ');
            const res = await fetch(`/api/search?q=${encodeURIComponent(ftsQuery)}&page=1&page_size=10`);
            const data = await res.json();
            this.renderSearchDropdown(data.photos);
        } catch (err) {
            console.error('Search failed:', err);
        }
    }

    renderSearchDropdown(photos) {
        if (photos.length === 0) {
            this.searchResults.innerHTML = '<div class="search-dropdown-empty">No results</div>';
        } else {
            this.searchResults.innerHTML = photos.map(photo => {
                const isVideo = photo.mime_type && ['.mov', '.mp4', '.avi', '.mkv', '.webm'].includes(photo.mime_type.toLowerCase());
                return `
                <div class="search-dropdown-item" data-id="${photo.id}">
                    <img class="search-dropdown-thumb" src="/api/photos/${photo.id}/file" alt="" loading="lazy">
                    <div class="search-dropdown-info">
                        <div class="search-dropdown-title">${this.escapeHtml(photo.filename)}${isVideo ? ' 🎬' : ''}</div>
                        <div class="search-dropdown-album">${this.escapeHtml(photo.album)}</div>
                    </div>
                </div>
            `}).join('');
            
            this.searchResults.querySelectorAll('.search-dropdown-item').forEach(item => {
                item.onclick = () => {
                    const id = parseInt(item.dataset.id);
                    if (!isNaN(id)) {
                        this.hideSearchDropdown();
                        this.openPhoto(id);
                    }
                };
            });
        }
        this.showSearchDropdown();
    }

    showSearchDropdown() {
        this.searchResults.classList.add('active');
    }

    hideSearchDropdown() {
        this.searchResults.classList.remove('active');
    }

    async performSearch(query) {
        this.currentSearch = query;
        this.currentPage = 1;
        this.searchQueryEl.textContent = query;
        this.showView('search');
        await this.loadSearchResults();
    }

    async loadSearchResults() {
        this.showLoading(true);
        try {
            // Add * for FTS5 prefix matching
            const ftsQuery = this.currentSearch.split(' ').map(term => term + '*').join(' ');
            const res = await fetch(`/api/search?q=${encodeURIComponent(ftsQuery)}&page=${this.currentPage}&page_size=${this.pageSize}`);
            const data = await res.json();
            this.renderPhotos(this.searchGrid, data.photos);
            this.searchCount.textContent = `${data.total.toLocaleString()} results`;
            this.renderPagination(this.searchPagination, data);
        } catch (err) {
            console.error('Search failed:', err);
            this.searchGrid.innerHTML = '<div class="error">Search failed</div>';
        } finally {
            this.showLoading(false);
        }
    }

    renderPhotos(grid, photos) {
        grid.innerHTML = photos.map(photo => {
            const isVideo = photo.mime_type && ['.mov', '.mp4', '.avi', '.mkv', '.webm'].includes(photo.mime_type.toLowerCase());
            return `
            <div class="photo-card" data-id="${photo.id}">
                ${isVideo 
                    ? `<img class="photo-thumb" src="/api/photos/${photo.id}/file" alt="${this.escapeHtml(photo.filename)}" loading="lazy">`
                    : `<img class="photo-thumb" src="/api/photos/${photo.id}/file" alt="${this.escapeHtml(photo.filename)}" loading="lazy">`
                }
                <div class="photo-info">
                    <div class="photo-filename">${this.escapeHtml(photo.filename)}${isVideo ? ' 🎬' : ''}</div>
                    <div class="photo-date">${photo.photo_taken_time ? new Date(parseInt(photo.photo_taken_time) * 1000).toLocaleDateString() : 'Unknown date'}</div>
                </div>
            </div>
        `}).join('');

        grid.querySelectorAll('.photo-card').forEach(card => {
            card.onclick = () => this.openPhoto(parseInt(card.dataset.id));
        });
    }

    renderPagination(container, data) {
        const totalPages = Math.ceil(data.total / data.page_size);
        if (totalPages <= 1) {
            container.innerHTML = '';
            return;
        }

        let html = '';
        if (data.page > 1) {
            html += `<button onclick="app.goToPage(${data.page - 1})">← Prev</button>`;
        }
        
        html += `<span>Page ${data.page} of ${totalPages}</span>`;
        
        if (data.page < totalPages) {
            html += `<button onclick="app.goToPage(${data.page + 1})">Next →</button>`;
        }
        
        container.innerHTML = html;
    }

    goToPage(page) {
        this.currentPage = page;
        if (this.currentView === 'photos') {
            this.loadAlbumPhotos();
        } else if (this.currentView === 'search') {
            this.loadSearchResults();
        } else if (this.currentView === 'dates') {
            this.loadDatePhotos(this.currentDateYear, this.currentDateMonth, this.currentDateDay);
        }
    }

    async openPhoto(photoId) {
        try {
            const res = await fetch(`/api/photos/${photoId}`);
            const photo = await res.json();
            this.showPhotoModal(photo);
        } catch (err) {
            console.error('Failed to load photo:', err);
        }
    }

    showPhotoModal(photo) {
        const tags = photo.tags_json ? JSON.parse(photo.tags_json) : [];
        const objects = photo.objects_json ? JSON.parse(photo.objects_json) : [];
        const isVideo = photo.mime_type && ['.mov', '.mp4', '.avi', '.mkv', '.webm'].includes(photo.mime_type.toLowerCase());
        
        const modalImg = document.getElementById('modal-img');
        const modalVideo = document.getElementById('modal-video');
        
        if (isVideo) {
            modalImg.style.display = 'none';
            modalVideo.style.display = 'block';
            modalVideo.src = `/api/photos/${photo.id}/video`;
            modalVideo.poster = `/api/photos/${photo.id}/file`;  // preview as poster
        } else {
            modalImg.style.display = 'block';
            modalVideo.style.display = 'none';
            modalImg.src = `/api/photos/${photo.id}/file`;
        }
        modalImg.alt = photo.filename;
        this.modalTitle.textContent = photo.filename;
        
        this.modalMeta.innerHTML = `
            <div><strong>Album</strong>${this.escapeHtml(this.getAlbumFromPath(photo.local_path))}</div>
            <div><strong>Date</strong>${photo.photo_taken_time ? new Date(parseInt(photo.photo_taken_time) * 1000).toLocaleString() : 'Unknown'}</div>
            <div><strong>Dimensions</strong>${photo.width} × ${photo.height}</div>
            <div><strong>Size</strong>${this.formatBytes(photo.file_size)}</div>
            ${photo.latitude && photo.longitude ? `<div><strong>GPS</strong>${photo.latitude.toFixed(6)}, ${photo.longitude.toFixed(6)}</div>` : ''}
            ${photo.device_info ? `<div><strong>Device</strong>${this.escapeHtml(JSON.parse(photo.device_info).model || 'Unknown')}</div>` : ''}
            ${photo.model_used ? `<div><strong>Indexed by</strong>${photo.model_used}</div>` : ''}
        `;
        
        this.modalTags.innerHTML = tags.map(tag => `<span class="tag">${this.escapeHtml(tag)}</span>`).join('') || '<span class="tag">No tags</span>';
        this.modalDescription.textContent = photo.description || 'No description available';
        
        this.modal.classList.add('active');
        document.body.style.overflow = 'hidden';
    }

    closeModal() {
        this.modal.classList.remove('active');
        this.modalImg.src = '';
        document.body.style.overflow = '';
    }

    getAlbumFromPath(path) {
        if (!path) return 'Unknown';
        const rel = path.replace('/mnt/d/photos/', '');
        const idx = rel.indexOf('/');
        return idx > 0 ? rel.substring(0, idx) : 'Unknown';
    }

    formatBytes(bytes) {
        if (!bytes) return 'Unknown';
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
        if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
        return (bytes / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
    }

    escapeHtml(text) {
        if (!text) return '';
        return text.toString()
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/\"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // Map functionality
    initMap() {
        if (this.map) return;
        this.showLoading(true);
        
        this.map = L.map('map', { attributionControl: false }).setView([30, -70], 3);
        
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors',
            subdomains: 'abc',
            maxZoom: 19
        }).addTo(this.map);
        
        // Marker cluster group
        this.markerCluster = L.markerClusterGroup({
            chunkedLoading: true,
            maxClusterRadius: 50,
            spiderfyOnMaxZoom: true,
            showCoverageOnHover: false,
            zoomToBoundsOnClick: true,
            spiderLegPolylineOptions: { weight: 1.5, color: '#e94560', opacity: 0.5 }
        });
        this.map.addLayer(this.markerCluster);
        
        this.loadMapPhotos();
    }

    async loadMapPhotos() {
        this.showLoading(true);
        try {
            // Filter out (0,0) coords and get more photos
            const photos = await fetch('/api/map/photos?limit=10000').then(r => r.json());
            this.mapCount.textContent = `${photos.length} photos with GPS`;
            
            this.markers.forEach(m => this.map.removeLayer(m));
            this.markers = [];
            this.markerCluster.clearLayers();
            
            const validPhotos = photos.filter(p => p.lat !== 0 || p.lon !== 0);
            
            validPhotos.forEach(photo => {
                const marker = L.marker([photo.lat, photo.lon], {
                    icon: L.divIcon({
                        className: 'custom-marker',
                        html: '<div style="width:8px;height:8px;border-radius:50%;background:#e94560;border:2px solid #fff;box-shadow:0 0 4px rgba(0,0,0,0.3)"></div>',
                        iconSize: [12, 12],
                        iconAnchor: [6, 6]
                    })
                });
                
                marker.bindPopup(`
                    <img src="/api/photos/${photo.id}/file" style="width:200px;height:auto;border-radius:4px;">
                    <div style="margin-top:8px;"><strong>${this.escapeHtml(photo.filename)}</strong></div>
                    <div style="font-size:0.8rem;color:#888;">${photo.date ? new Date(parseInt(photo.date) * 1000).toLocaleDateString() : ''}</div>
                `);
                
                marker.on('click', () => this.openPhoto(photo.id));
                this.markerCluster.addLayer(marker);
                this.markers.push(marker);
            });
            
            // Don't auto-fit bounds - let user explore
        } catch (err) {
            console.error('Failed to load map photos:', err);
        } finally {
            this.showLoading(false);
        }
    }

    // Date Navigator Methods
    showDatesView(level) {
        this.showView('dates');
        this.showDatesLevel(level);
    }

    showDatesLevel(level) {
        this.datesYearsLevel.style.display = 'none';
        this.datesMonthsLevel.style.display = 'none';
        this.datesDaysLevel.style.display = 'none';
        
        if (level === 'years') {
            this.datesYearsLevel.style.display = 'block';
            this.loadYears();
        } else if (level === 'months') {
            this.datesMonthsLevel.style.display = 'block';
        } else if (level === 'days') {
            this.datesDaysLevel.style.display = 'block';
        }
    }

    async loadYears() {
        this.showLoading(true);
        try {
            const res = await fetch('/api/dates/years');
            const years = await res.json();
            this.renderDateCards(this.yearsGrid, years, 'year');
        } catch (err) {
            console.error('Failed to load years:', err);
            this.yearsGrid.innerHTML = '<div class="error">Failed to load years</div>';
        } finally {
            this.showLoading(false);
        }
    }

    async loadMonths(year) {
        this.showLoading(true);
        try {
            this.currentDateYear = year;
            this.monthsYearEl.textContent = year;
            this.showDatesLevel('months');
            
            const res = await fetch(`/api/dates/${year}/months`);
            const months = await res.json();
            this.renderDateCards(this.monthsGrid, months, 'month');
        } catch (err) {
            console.error('Failed to load months:', err);
            this.monthsGrid.innerHTML = '<div class="error">Failed to load months</div>';
        } finally {
            this.showLoading(false);
        }
    }

    async loadDays(year, month) {
        this.showLoading(true);
        try {
            this.currentDateYear = year;
            this.currentDateMonth = month;
            this.daysYearMonthEl.textContent = `${year}-${month.toString().padStart(2, '0')}`;
            this.showDatesLevel('days');
            
            const res = await fetch(`/api/dates/${year}/${month}/days`);
            const days = await res.json();
            this.renderDateCards(this.daysGrid, days, 'day');
        } catch (err) {
            console.error('Failed to load days:', err);
            this.daysGrid.innerHTML = '<div class="error">Failed to load days</div>';
        } finally {
            this.showLoading(false);
        }
    }

    renderDateCards(grid, items, level) {
        grid.innerHTML = items.map(item => `
            <div class="date-card" data-period="${this.escapeHtml(item.period)}" data-level="${level}">
                ${item.cover_photo_id 
                    ? `<img class="date-card-cover" src="/api/photos/${item.cover_photo_id}/file" alt="${this.escapeHtml(item.period)}" loading="lazy">`
                    : `<div class="date-card-cover" style="display:flex;align-items:center;justify-content:center;color:var(--fg-muted);">📅</div>`
                }
                <div class="date-card-info">
                    <div class="date-card-period">${this.escapeHtml(item.period)}</div>
                    <div class="date-card-count">${item.photo_count.toLocaleString()} photos</div>
                </div>
            </div>
        `).join('');

        grid.querySelectorAll('.date-card').forEach(card => {
            card.onclick = () => {
                const period = card.dataset.period;
                const level = card.dataset.level;
                if (level === 'year') {
                    this.loadMonths(parseInt(period));
                } else if (level === 'month') {
                    const [year, month] = period.split('-').map(Number);
                    this.loadDays(year, month);
                } else if (level === 'day') {
                    const [year, month, day] = period.split('-').map(Number);
                    this.openDatePhotos(year, month, day);
                }
            };
        });
    }

    async openDatePhotos(year, month = null, day = null) {
        if (day) {
            this.currentDateYear = year;
            this.currentDateMonth = month;
            this.currentDateDay = day;
            this.currentPage = 1;
            await this.loadDatePhotos(year, month, day);
        } else if (month) {
            this.currentDateYear = year;
            this.currentDateMonth = month;
            this.currentPage = 1;
            await this.loadDatePhotos(year, month);
        } else {
            this.currentDateYear = year;
            this.currentPage = 1;
            await this.loadDatePhotos(year);
        }
    }

    async loadDatePhotos(year, month = null, day = null) {
        this.showLoading(true);
        try {
            let url, period;
            if (day) {
                url = `/api/dates/${year}/${month}/${day}/photos?page=${this.currentPage}&page_size=${this.pageSize}`;
                period = `${year}-${month.toString().padStart(2, '0')}-${day.toString().padStart(2, '0')}`;
            } else if (month) {
                url = `/api/dates/${year}/${month}/photos?page=${this.currentPage}&page_size=${this.pageSize}`;
                period = `${year}-${month.toString().padStart(2, '0')}`;
            } else {
                url = `/api/dates/${year}/photos?page=${this.currentPage}&page_size=${this.pageSize}`;
                period = String(year);
            }
            
            const res = await fetch(url);
            const data = await res.json();
            
            this.renderPhotos(this.photosGrid, data.photos);
            this.albumTitle.textContent = `Photos from ${period}`;
            this.albumCount.textContent = `${data.total.toLocaleString()} photos`;
            this.currentDatePeriod = period;
            this.showView('photos');
            this.renderPagination(this.photosPagination, data);
        } catch (err) {
            console.error('Failed to load date photos:', err);
            this.photosGrid.innerHTML = '<div class="error">Failed to load photos</div>';
        } finally {
            this.showLoading(false);
        }
    }
}

// Initialize app
const app = new PhotoApp();

// Make globally accessible for pagination onclick
window.app = app;