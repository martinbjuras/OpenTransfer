import { useEffect, useRef, useState } from 'react'
import type { MouseEvent as ReactMouseEvent } from 'react'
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

interface MarqueeBox {
  left: number
  top: number
  width: number
  height: number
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
  onClick,
  registerRef,
}: {
  udid: string
  item: MediaItem
  selected: boolean
  loadThumbnails: boolean
  onClick: (e: ReactMouseEvent<HTMLButtonElement>) => void
  registerRef: (el: HTMLButtonElement | null) => void
}) {
  const [thumbFailed, setThumbFailed] = useState(false)

  // Prefer fast photo file (JPEG/HEIC), then RAW (.ARW), then video frame thumbnail (.MP4/.MOV/.MXF)
  const thumbFile =
    item.files.find((f) => f.role === 'photo') ||
    item.files.find((f) => f.role === 'raw') ||
    item.files.find((f) => f.role === 'video')
  const showThumb = loadThumbnails && thumbFile != null && !thumbFailed

  return (
    <button
      ref={registerRef}
      type="button"
      draggable={false}
      className={`viewer-tile ${selected ? 'selected' : ''}`}
      onClick={onClick}
      onDragStart={(e) => e.preventDefault()}
      title={`${item.folder}/${item.files.map((f) => f.filename).join(' + ')}`}
    >
      <div className="viewer-thumb">
        {showThumb ? (
          <img
            src={api.thumbnailUrl(udid, thumbFile.remote_path, thumbFile.size, thumbFile.mtime)}
            alt={item.stem}
            loading="lazy"
            decoding="async"
            draggable={false}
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

  // Shift+click anchor tracking (index within current page)
  const lastClickedIndexRef = useRef<number | null>(null)
  const lastClickedSelectedRef = useRef<boolean>(true)

  // Marquee click-and-drag box selection state
  const bodyRef = useRef<HTMLDivElement | null>(null)
  const tileRefs = useRef<Map<string, HTMLButtonElement>>(new Map())
  const dragStateRef = useRef<{
    active: boolean
    dragging: boolean
    startX: number
    startY: number
    basePicked: Record<string, MediaItem>
  }>({
    active: false,
    dragging: false,
    startX: 0,
    startY: 0,
    basePicked: {},
  })
  const suppressNextClickRef = useRef(false)
  const [marquee, setMarquee] = useState<MarqueeBox | null>(null)

  // Reset Shift+click anchor when page or search changes
  useEffect(() => {
    lastClickedIndexRef.current = null
  }, [page, searchQuery])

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

  // Global mousemove / mouseup listeners for smooth marquee drag selection
  useEffect(() => {
    const handleMouseMove = (e: MouseEvent) => {
      const ds = dragStateRef.current
      const container = bodyRef.current
      if (!ds.active || !container || !data) return

      const rect = container.getBoundingClientRect()
      const curX = e.clientX - rect.left + container.scrollLeft
      const curY = e.clientY - rect.top + container.scrollTop

      const dx = Math.abs(curX - ds.startX)
      const dy = Math.abs(curY - ds.startY)
      if (!ds.dragging && dx < 6 && dy < 6) return

      ds.dragging = true
      const left = Math.min(ds.startX, curX)
      const top = Math.min(ds.startY, curY)
      const width = Math.abs(curX - ds.startX)
      const height = Math.abs(curY - ds.startY)
      setMarquee({ left, top, width, height })

      const boxRight = left + width
      const boxBottom = top + height

      // Select all tiles intersecting the marquee box (preserving basePicked)
      const next: Record<string, MediaItem> = { ...ds.basePicked }
      for (const item of data.items) {
        const el = tileRefs.current.get(item.id)
        if (!el) continue
        const tileRect = el.getBoundingClientRect()
        const tLeft = tileRect.left - rect.left + container.scrollLeft
        const tTop = tileRect.top - rect.top + container.scrollTop
        const tRight = tLeft + tileRect.width
        const tBottom = tTop + tileRect.height

        const intersects = !(
          tRight < left ||
          tLeft > boxRight ||
          tBottom < top ||
          tTop > boxBottom
        )
        if (intersects) {
          next[item.id] = item
        }
      }
      setPicked(next)
    }

    const handleMouseUp = () => {
      const ds = dragStateRef.current
      if (!ds.active) return
      if (ds.dragging) {
        suppressNextClickRef.current = true
        window.setTimeout(() => {
          suppressNextClickRef.current = false
        }, 0)
      }
      ds.active = false
      ds.dragging = false
      setMarquee(null)
    }

    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseup', handleMouseUp)
    return () => {
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseup', handleMouseUp)
    }
  }, [data])

  const handleBodyMouseDown = (e: ReactMouseEvent<HTMLDivElement>) => {
    if (e.button !== 0 || loading || !data || data.items.length === 0) return
    const container = bodyRef.current
    if (!container) return
    const rect = container.getBoundingClientRect()
    // Ignore clicks on the vertical scrollbar track
    if (e.clientX > rect.left + container.clientWidth) return

    dragStateRef.current = {
      active: true,
      dragging: false,
      startX: e.clientX - rect.left + container.scrollLeft,
      startY: e.clientY - rect.top + container.scrollTop,
      basePicked: { ...picked },
    }
  }

  const pickedList = Object.values(picked)
  const pickedCount = pickedList.length
  const pickedBytes = pickedList.reduce((acc, it) => acc + it.total_size, 0)

  const handleTileClick = (
    item: MediaItem,
    index: number,
    e: ReactMouseEvent<HTMLButtonElement>,
  ) => {
    if (suppressNextClickRef.current) return

    if (e.shiftKey && lastClickedIndexRef.current !== null && data) {
      const start = Math.min(lastClickedIndexRef.current, index)
      const end = Math.max(lastClickedIndexRef.current, index)
      const shouldSelect = lastClickedSelectedRef.current
      setPicked((prev) => {
        const next = { ...prev }
        for (let i = start; i <= end; i += 1) {
          const rangeItem = data.items[i]
          if (!rangeItem) continue
          if (shouldSelect) {
            next[rangeItem.id] = rangeItem
          } else {
            delete next[rangeItem.id]
          }
        }
        return next
      })
      return
    }

    const willSelect = !picked[item.id]
    lastClickedIndexRef.current = index
    lastClickedSelectedRef.current = willSelect
    setPicked((prev) => {
      const next = { ...prev }
      if (willSelect) {
        next[item.id] = item
      } else {
        delete next[item.id]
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
              Showing {PAGE_SIZE} items per page. Click &amp; drag to box-select, or{' '}
              <strong>Shift + click</strong> to select a range.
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
              placeholder="Search filename or folder (e.g. IMG_1234, C0001)..."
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

        <div className="viewer-body" ref={bodyRef} onMouseDown={handleBodyMouseDown}>
          {marquee && (
            <div
              className="viewer-marquee"
              style={{
                left: marquee.left,
                top: marquee.top,
                width: marquee.width,
                height: marquee.height,
              }}
            />
          )}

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
              {data.items.map((item, idx) => (
                <MediaTile
                  key={item.id}
                  udid={udid}
                  item={item}
                  selected={Boolean(picked[item.id])}
                  loadThumbnails={loadThumbnails}
                  onClick={(e) => handleTileClick(item, idx, e)}
                  registerRef={(el) => {
                    if (el) {
                      tileRefs.current.set(item.id, el)
                    } else {
                      tileRefs.current.delete(item.id)
                    }
                  }}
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
                : 'Click, drag, or Shift+click to pick media'}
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
