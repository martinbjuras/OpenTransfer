import { useEffect, useState } from 'react'
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Film,
  Image as ImageIcon,
  Layers,
  RefreshCw,
  Search,
  X,
} from 'lucide-react'
import { api } from './api'
import type { MediaItem, MediaItemsPageResponse, MediaKind } from './types'
import { formatBytes, formatNumber } from './utils'

interface MediaViewerModalProps {
  udid: string
  deviceName: string
  selectedMonths: string[] | null
  dateFrom: string | null
  dateTo: string | null
  mediaTypes: MediaKind[]
  includeSidecars: boolean
  includeProxies?: boolean
  initialPickedItems: Record<string, MediaItem>
  onClose: () => void
  onApply: (pickedItems: Record<string, MediaItem>) => void
}

const PAGE_SIZE = 48

function formatItemDate(mtime: number): string {
  if (!mtime || mtime <= 0) return 'Unknown date'
  const d = new Date(mtime * 1000)
  return d.toISOString().slice(0, 10)
}

function MediaTile({
  udid,
  item,
  selected,
  loadThumbnails,
  onToggle,
}: {
  udid: string
  item: MediaItem
  selected: boolean
  loadThumbnails: boolean
  onToggle: () => void
}) {
  const [thumbFailed, setThumbFailed] = useState(false)

  // Photos, Live Photos, and RAW+JPEG pairs prefer their photo file (fast JPEG) or fall back to RAW (.ARW)
  const thumbFile =
    item.files.find((f) => f.role === 'photo') || item.files.find((f) => f.role === 'raw')
  const showThumb = loadThumbnails && thumbFile != null && !thumbFailed

  return (
    <button
      type="button"
      className={`viewer-tile ${selected ? 'selected' : ''}`}
      onClick={onToggle}
      title={`${item.folder}/${item.files.map((f) => f.filename).join(' + ')}`}
    >
      <div className="viewer-thumb">
        {showThumb ? (
          <img
            src={api.thumbnailUrl(udid, thumbFile.remote_path, thumbFile.size, thumbFile.mtime)}
            alt={item.stem}
            loading="lazy"
            decoding="async"
            onError={() => setThumbFailed(true)}
          />
        ) : (
          <div className="viewer-placeholder">
            {item.kind === 'video' ? (
              <Film size={26} />
            ) : item.kind === 'live_photo' ? (
              <Layers size={26} />
            ) : (
              <ImageIcon size={26} />
            )}
          </div>
        )}

        <span className={`viewer-check ${selected ? 'checked' : ''}`} aria-hidden="true">
          {selected && <Check size={12} strokeWidth={3} />}
        </span>

        <span className={`viewer-kind-badge kind-${item.kind}`}>
          {item.kind === 'live_photo'
            ? 'LIVE'
            : item.kind === 'raw_photo'
              ? 'RAW'
              : item.kind === 'video'
                ? 'VIDEO'
                : 'PHOTO'}
        </span>
      </div>

      <div className="viewer-meta">
        <div className="viewer-filename">{item.files[0]?.filename || item.stem}</div>
        <div className="viewer-sub tabular">
          <span>{formatItemDate(item.mtime)}</span>
          <span>{formatBytes(item.total_size)}</span>
        </div>
      </div>
    </button>
  )
}

export function MediaViewerModal({
  udid,
  deviceName,
  selectedMonths,
  dateFrom,
  dateTo,
  mediaTypes,
  includeSidecars,
  includeProxies = false,
  initialPickedItems,
  onClose,
  onApply,
}: MediaViewerModalProps) {
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [loadThumbnails, setLoadThumbnails] = useState(true)
  const [data, setData] = useState<MediaItemsPageResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [picked, setPicked] = useState<Record<string, MediaItem>>(() => ({
    ...initialPickedItems,
  }))

  // Debounce search input slightly
  useEffect(() => {
    const id = window.setTimeout(() => {
      setPage(1)
      setSearchQuery(searchInput)
    }, 220)
    return () => window.clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    api
      .listItemsPage(udid, {
        selected_months: selectedMonths,
        date_from: dateFrom,
        date_to: dateTo,
        media_types: mediaTypes,
        include_sidecars: includeSidecars,
        include_proxies: includeProxies,
        search: searchQuery || null,
        page,
        page_size: PAGE_SIZE,
      })
      .then((res) => {
        if (!cancelled) setData(res)
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load media')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [
    udid,
    selectedMonths,
    dateFrom,
    dateTo,
    mediaTypes,
    includeSidecars,
    includeProxies,
    searchQuery,
    page,
  ])

  const pickedList = Object.values(picked)
  const pickedCount = pickedList.length
  const pickedBytes = pickedList.reduce((acc, it) => acc + it.total_size, 0)

  const toggleItem = (item: MediaItem) => {
    setPicked((prev) => {
      const next = { ...prev }
      if (next[item.id]) {
        delete next[item.id]
      } else {
        next[item.id] = item
      }
      return next
    })
  }

  const selectPage = () => {
    if (!data) return
    setPicked((prev) => {
      const next = { ...prev }
      for (const it of data.items) {
        next[it.id] = it
      }
      return next
    })
  }

  const deselectPage = () => {
    if (!data) return
    setPicked((prev) => {
      const next = { ...prev }
      for (const it of data.items) {
        delete next[it.id]
      }
      return next
    })
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Media viewer">
      <div className="viewer-modal">
        <div className="modal-header">
          <div>
            <h3 className="modal-title">Browse &amp; Select Media — {deviceName}</h3>
            <div className="device-meta">
              Showing {PAGE_SIZE} items per page so large libraries stay fast. Live Photo pairs stay
              grouped together.
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={14} />
          </button>
        </div>

        <div className="viewer-toolbar">
          <div className="viewer-search-wrap">
            <Search size={14} color="#7b8494" />
            <input
              type="text"
              className="viewer-search-input"
              placeholder="Search filename or folder (e.g. IMG_1234, 100APPLE)..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>

          <div className="toolbar-group">
            <label className="checkbox-row" style={{ fontSize: 12 }}>
              <input
                type="checkbox"
                checked={loadThumbnails}
                onChange={(e) => setLoadThumbnails(e.target.checked)}
              />
              <span>Load thumbnails</span>
            </label>
            <button className="btn btn-sm" onClick={selectPage} disabled={!data || loading}>
              Select page
            </button>
            <button className="btn btn-sm" onClick={deselectPage} disabled={!data || loading}>
              Deselect page
            </button>
            <button
              className="btn btn-sm"
              onClick={() => setPicked({})}
              disabled={pickedCount === 0}
            >
              Clear ({pickedCount})
            </button>
          </div>
        </div>

        <div className="viewer-body">
          {loading ? (
            <div className="viewer-state">
              <RefreshCw size={18} className="spin" />
              <span>Loading page {page}...</span>
            </div>
          ) : error ? (
            <div className="viewer-state" style={{ color: '#b91c1c' }}>
              {error}
            </div>
          ) : !data || data.items.length === 0 ? (
            <div className="viewer-state">No media items match the current filters.</div>
          ) : (
            <div className="viewer-grid">
              {data.items.map((item) => (
                <MediaTile
                  key={item.id}
                  udid={udid}
                  item={item}
                  selected={Boolean(picked[item.id])}
                  loadThumbnails={loadThumbnails}
                  onToggle={() => toggleItem(item)}
                />
              ))}
            </div>
          )}
        </div>

        <div className="viewer-footer">
          <div className="toolbar-group tabular" style={{ fontSize: 12.5, color: '#525866' }}>
            <button
              className="btn btn-sm"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1 || loading}
            >
              <ChevronLeft size={14} /> Prev
            </button>
            <span>
              Page <strong>{data?.page ?? page}</strong> of{' '}
              <strong>{data?.total_pages ?? 1}</strong> ({formatNumber(data?.total_items ?? 0)}{' '}
              matching)
            </span>
            <button
              className="btn btn-sm"
              onClick={() => setPage((p) => (data ? Math.min(data.total_pages, p + 1) : p + 1))}
              disabled={!data || page >= data.total_pages || loading}
            >
              Next <ChevronRight size={14} />
            </button>
          </div>

          <div className="toolbar-group">
            <span className="device-meta tabular">
              {pickedCount > 0
                ? `${formatNumber(pickedCount)} picked (${formatBytes(pickedBytes)})`
                : 'Click items to pick specific media'}
            </span>
            <button className="btn" onClick={onClose}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={() => onApply(picked)}>
              {pickedCount > 0
                ? `Use ${formatNumber(pickedCount)} Selected`
                : 'Use Filter (All Matching)'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
