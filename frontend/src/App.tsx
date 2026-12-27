import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowUp,
  Calendar,
  Camera,
  CheckCircle2,
  Film,
  Folder,
  FolderPlus,
  Grid,
  HardDrive,
  Image as ImageIcon,
  Layers,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Smartphone,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { api } from './api'
import { MediaViewerModal } from './MediaViewerModal'
import type {
  DeviceInfo,
  DirectoryListing,
  DriveInfo,
  FilterPreviewResponse,
  FolderStructure,
  MediaItem,
  MediaKind,
  ScanSummary,
  TransferProgress,
} from './types'
import { formatBytes, formatEta, formatNumber, formatSpeed } from './utils'

type FilterMode = 'all' | 'months' | 'range'
const ALL_MEDIA_TYPES: MediaKind[] = ['photo', 'live_photo', 'raw_photo', 'video']

export default function App() {
  const [devices, setDevices] = useState<DeviceInfo[]>([])
  const [loadingDevices, setLoadingDevices] = useState(false)
  const [selectedUdid, setSelectedUdid] = useState<string>('')

  const [scan, setScan] = useState<ScanSummary | null>(null)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)

  // Month / Date range / Media type / Manual viewer selection
  const [filterMode, setFilterMode] = useState<FilterMode>('all')
  const [selectedMonths, setSelectedMonths] = useState<string[]>([])
  const [dateFrom, setDateFrom] = useState<string>('')
  const [dateTo, setDateTo] = useState<string>('')
  const [selectedMediaTypes, setSelectedMediaTypes] = useState<MediaKind[]>(ALL_MEDIA_TYPES)
  const [pickedItems, setPickedItems] = useState<Record<string, MediaItem>>({})
  const [showViewer, setShowViewer] = useState(false)
  const [filterPreview, setFilterPreview] = useState<FilterPreviewResponse | null>(null)
  const [loadingPreview, setLoadingPreview] = useState(false)

  // Destination & options
  const [drives, setDrives] = useState<DriveInfo[]>([])
  const [listing, setListing] = useState<DirectoryListing | null>(null)
  const [destination, setDestination] = useState<string>('')
  const [newFolderName, setNewFolderName] = useState('')
  const [storageError, setStorageError] = useState<string | null>(null)

  const [folderStructure, setFolderStructure] = useState<FolderStructure>('dcim')
  const [skipExisting, setSkipExisting] = useState(true)
  const [includeSidecars, setIncludeSidecars] = useState(false)
  const [includeProxies, setIncludeProxies] = useState(false)
  const [deleteAfterVerify, setDeleteAfterVerify] = useState(false)

  // Confirmation modal & transfer state
  const [showConfirmModal, setShowConfirmModal] = useState(false)
  const [deletingVerified, setDeletingVerified] = useState(false)
  const [progress, setProgress] = useState<TransferProgress | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [platformName, setPlatformName] = useState<string>('')

  const isTransferActive =
    progress?.status === 'scanning' ||
    progress?.status === 'running' ||
    progress?.status === 'paused'

  const loadDevices = useCallback(async () => {
    setLoadingDevices(true)
    try {
      const list = await api.getDevices()
      setDevices(list)
      if (list.length > 0) {
        const stillPresent = list.some((d) => d.udid === selectedUdid)
        if (!stillPresent) {
          const firstPaired = list.find((d) => d.paired) || list[0]
          setSelectedUdid(firstPaired.udid)
        }
      } else {
        setSelectedUdid('')
        setScan(null)
      }
    } catch (err) {
      setScanError(err instanceof Error ? err.message : 'Failed to detect USB devices')
    } finally {
      setLoadingDevices(false)
    }
  }, [selectedUdid])

  const loadDirectory = useCallback(async (path?: string) => {
    setStorageError(null)
    try {
      const data = await api.listDirectory(path)
      setListing(data)
      setDestination(data.current_path)
    } catch (err) {
      setStorageError(err instanceof Error ? err.message : 'Failed to browse folder')
    }
  }, [])

  const loadDrives = useCallback(async () => {
    try {
      const list = await api.getDrives()
      setDrives(list)
      const preferred = list.find((d) => d.is_external) || list[0]
      if (preferred && !destination) {
        await loadDirectory(preferred.path)
      }
    } catch (err) {
      setStorageError(err instanceof Error ? err.message : 'Failed to load drives')
    }
  }, [destination, loadDirectory])

  // Initial load
  useEffect(() => {
    api.health().then((h) => setPlatformName(h.platform)).catch(() => {})
    loadDevices()
    loadDrives()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Subscribe to SSE transfer progress stream
  useEffect(() => {
    const es = new EventSource('/api/transfer/events')
    es.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as TransferProgress
        setProgress(data)
      } catch {
        // ignore keep-alives
      }
    }
    return () => es.close()
  }, [])

  const selectedDevice = useMemo(
    () => devices.find((d) => d.udid === selectedUdid) || null,
    [devices, selectedUdid],
  )
  const isSonySd = selectedDevice?.source_type === 'sony_sd'

  // Set smart defaults when switching between iPhone (.AAE off) and Sony SD (M01.XML on)
  useEffect(() => {
    if (!selectedDevice) return
    setIncludeSidecars(selectedDevice.source_type === 'sony_sd')
    setIncludeProxies(false)
    setSelectedMediaTypes(ALL_MEDIA_TYPES)
    setPickedItems({})
  }, [selectedDevice?.udid]) // eslint-disable-line react-hooks/exhaustive-deps

  const runScan = useCallback(async () => {
    if (!selectedDevice || !selectedDevice.paired) {
      setScan(null)
      setSelectedMonths([])
      setPickedItems({})
      setFilterPreview(null)
      return
    }
    setScanning(true)
    setScanError(null)
    try {
      const result = await api.scanDevice(selectedDevice.udid, includeSidecars, includeProxies)
      setScan(result)
      setSelectedMonths(result.months.map((m) => m.month_key))
      setPickedItems({})
      setFilterPreview(null)
    } catch (err) {
      setScan(null)
      setScanError(err instanceof Error ? err.message : 'Failed to scan device')
    } finally {
      setScanning(false)
    }
  }, [selectedDevice, includeSidecars, includeProxies])

  useEffect(() => {
    runScan()
  }, [runScan])

  const pickedCount = Object.keys(pickedItems).length
  const needsServerPreview =
    pickedCount === 0 &&
    (filterMode === 'range' ||
      selectedMediaTypes.length < ALL_MEDIA_TYPES.length)

  // Fetch exact preview counts when date range or media-type filter is active
  useEffect(() => {
    if (!needsServerPreview || !selectedDevice || !selectedDevice.paired || !scan) {
      setFilterPreview(null)
      return
    }
    if (selectedMediaTypes.length === 0) {
      setFilterPreview({
        total_items: 0,
        photos_count: 0,
        live_photos_count: 0,
        raw_photos_count: 0,
        videos_count: 0,
        total_bytes: 0,
      })
      return
    }
    let cancelled = false
    setLoadingPreview(true)
    api
      .previewFilter(selectedDevice.udid, {
        selected_months: filterMode === 'months' ? selectedMonths : null,
        date_from: filterMode === 'range' && dateFrom ? dateFrom : null,
        date_to: filterMode === 'range' && dateTo ? dateTo : null,
        media_types: selectedMediaTypes,
        include_sidecars: includeSidecars,
        include_proxies: includeProxies,
      })
      .then((res) => {
        if (!cancelled) setFilterPreview(res)
      })
      .catch(() => {
        if (!cancelled) setFilterPreview(null)
      })
      .finally(() => {
        if (!cancelled) setLoadingPreview(false)
      })

    return () => {
      cancelled = true
    }
  }, [
    needsServerPreview,
    filterMode,
    selectedMonths,
    dateFrom,
    dateTo,
    selectedMediaTypes,
    selectedDevice,
    includeSidecars,
    includeProxies,
    scan,
  ])

  const toggleMediaType = (kind: MediaKind) => {
    setPickedItems({})
    setSelectedMediaTypes((prev) =>
      prev.includes(kind) ? prev.filter((k) => k !== kind) : [...prev, kind],
    )
  }

  // Available years for quick year toggles
  const availableYears = useMemo(() => {
    if (!scan) return []
    const years = Array.from(new Set(scan.months.filter((m) => m.year > 0).map((m) => m.year)))
    return years.sort((a, b) => b - a)
  }, [scan])

  // Overall min/max dates on the iPhone for date input bounds
  const dateBounds = useMemo(() => {
    if (!scan) return { min: undefined, max: undefined }
    const earliest = scan.months
      .map((m) => m.earliest_date)
      .filter((d): d is string => Boolean(d))
      .sort()[0]
    const latest = scan.months
      .map((m) => m.latest_date)
      .filter((d): d is string => Boolean(d))
      .sort()
      .pop()
    return { min: earliest, max: latest }
  }, [scan])

  const toggleMonth = (key: string) => {
    setSelectedMonths((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    )
  }

  const toggleYear = (year: number) => {
    if (!scan) return
    const yearKeys = scan.months.filter((m) => m.year === year).map((m) => m.month_key)
    const allSelected = yearKeys.every((k) => selectedMonths.includes(k))
    if (allSelected) {
      setSelectedMonths((prev) => prev.filter((k) => !yearKeys.includes(k)))
    } else {
      setSelectedMonths((prev) => Array.from(new Set([...prev, ...yearKeys])))
    }
  }

  // Exact counts & bytes for whatever the user currently has selected
  const selectedSummary = useMemo(() => {
    if (!scan) return null
    const manualList = Object.values(pickedItems)
    if (manualList.length > 0) {
      return {
        total_items: manualList.length,
        photos_count: manualList.filter((i) => i.kind === 'photo').length,
        live_photos_count: manualList.filter((i) => i.kind === 'live_photo').length,
        raw_photos_count: manualList.filter((i) => i.kind === 'raw_photo').length,
        videos_count: manualList.filter((i) => i.kind === 'video').length,
        total_bytes: manualList.reduce((acc, i) => acc + i.total_size, 0),
      }
    }
    if (needsServerPreview && filterPreview) {
      return filterPreview
    }
    if (filterMode === 'all') {
      return {
        total_items: scan.total_items,
        photos_count: scan.photos_count,
        live_photos_count: scan.live_photos_count,
        raw_photos_count: scan.raw_photos_count,
        videos_count: scan.videos_count,
        total_bytes: scan.total_bytes,
      }
    }
    if (filterMode === 'months') {
      const wanted = new Set(selectedMonths)
      const chosen = scan.months.filter((m) => wanted.has(m.month_key))
      return {
        total_items: chosen.reduce((acc, m) => acc + m.total_items, 0),
        photos_count: chosen.reduce((acc, m) => acc + m.photos_count, 0),
        live_photos_count: chosen.reduce((acc, m) => acc + m.live_photos_count, 0),
        raw_photos_count: chosen.reduce((acc, m) => acc + m.raw_photos_count, 0),
        videos_count: chosen.reduce((acc, m) => acc + m.videos_count, 0),
        total_bytes: chosen.reduce((acc, m) => acc + m.total_bytes, 0),
      }
    }
    return {
      total_items: scan.total_items,
      photos_count: scan.photos_count,
      live_photos_count: scan.live_photos_count,
      raw_photos_count: scan.raw_photos_count,
      videos_count: scan.videos_count,
      total_bytes: scan.total_bytes,
    }
  }, [scan, pickedItems, needsServerPreview, filterPreview, filterMode, selectedMonths])

  const mediaTypesLabel = useMemo(() => {
    if (pickedCount > 0) return `Manually picked (${formatNumber(pickedCount)} items)`
    if (selectedMediaTypes.length === ALL_MEDIA_TYPES.length) {
      return isSonySd ? 'Photos, RAW (.ARW) & Videos' : 'Photos, Live Photos & Videos'
    }
    if (selectedMediaTypes.length === 0) return 'None selected'
    const names: Record<MediaKind, string> = {
      photo: 'Photos',
      live_photo: 'Live Photos',
      raw_photo: 'RAW (.ARW)',
      video: 'Videos',
    }
    return selectedMediaTypes.map((k) => names[k]).join(', ')
  }, [pickedCount, selectedMediaTypes, isSonySd])

  // Human-readable scope description for confirmation modal
  const selectionScopeLabel = useMemo(() => {
    if (!scan) return 'All media'
    if (pickedCount > 0) return `${formatNumber(pickedCount)} manually selected item(s)`
    if (filterMode === 'all') return `All dates (${scan.months.length} month(s))`
    if (filterMode === 'months') {
      const wanted = new Set(selectedMonths)
      const labels = scan.months.filter((m) => wanted.has(m.month_key)).map((m) => m.label)
      if (labels.length === 0) return 'No months selected'
      if (labels.length <= 4) return labels.join(', ')
      return `${labels.slice(0, 3).join(', ')} + ${labels.length - 3} more`
    }
    if (!dateFrom && !dateTo) return 'All dates'
    return `${dateFrom || 'Beginning'} → ${dateTo || 'Latest'}`
  }, [scan, pickedCount, filterMode, selectedMonths, dateFrom, dateTo])

  const handleCreateFolder = async () => {
    if (!listing || !newFolderName.trim()) return
    setStorageError(null)
    try {
      const created = await api.createDirectory(listing.current_path, newFolderName.trim())
      setNewFolderName('')
      await loadDirectory(created.path)
    } catch (err) {
      setStorageError(err instanceof Error ? err.message : 'Could not create folder')
    }
  }

  const executeBackup = async (onlyItemIds?: string[]) => {
    if (!selectedDevice || !destination.trim()) return
    setActionError(null)
    setShowConfirmModal(false)

    const effectiveOnlyIds =
      onlyItemIds ?? (pickedCount > 0 ? Object.keys(pickedItems) : null)

    try {
      const started = await api.startTransfer({
        device_udid: selectedDevice.udid,
        destination: destination.trim(),
        folder_structure: folderStructure,
        include_sidecars: includeSidecars,
        include_proxies: includeProxies,
        skip_existing: skipExisting,
        delete_after_verify: deleteAfterVerify,
        max_retries: 3,
        only_item_ids: effectiveOnlyIds,
        selected_months:
          !effectiveOnlyIds && filterMode === 'months' ? selectedMonths : null,
        date_from: !effectiveOnlyIds && filterMode === 'range' && dateFrom ? dateFrom : null,
        date_to: !effectiveOnlyIds && filterMode === 'range' && dateTo ? dateTo : null,
        media_types:
          !effectiveOnlyIds && selectedMediaTypes.length < ALL_MEDIA_TYPES.length
            ? selectedMediaTypes
            : null,
      })
      setProgress(started)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to start backup')
    }
  }

  const handleRetryFailed = () => {
    if (!progress || progress.failed_items.length === 0) return
    const uniqueIds = Array.from(new Set(progress.failed_items.map((f) => f.item_id)))
    executeBackup(uniqueIds)
  }

  const handleDeleteVerified = async () => {
    if (!progress || progress.verified_undeleted_count <= 0) return
    const ok = window.confirm(
      `Re-verify on disk and permanently delete ${progress.verified_undeleted_count} backed-up item(s) from the source?\n\n` +
        'Every file in each item (including Live Photo pairs, RAW+JPG pairs, and Video+XML pairs) will be re-checked for exact byte-size match on your destination drive before deletion.',
    )
    if (!ok) return
    setDeletingVerified(true)
    setActionError(null)
    try {
      const updated = await api.deleteVerified()
      setProgress(updated)
      runScan()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to delete verified items')
    } finally {
      setDeletingVerified(false)
    }
  }

  const insufficientSpace =
    selectedSummary != null &&
    listing?.free_bytes != null &&
    selectedSummary.total_bytes > 0 &&
    selectedSummary.total_bytes > listing.free_bytes

  const nothingSelected = selectedSummary != null && selectedSummary.total_items === 0

  const percentComplete = useMemo(() => {
    if (!progress) return 0
    if (progress.total_bytes > 0) {
      return Math.min(100, Math.round((progress.transferred_bytes / progress.total_bytes) * 100))
    }
    if (progress.total_items > 0) {
      const processed =
        progress.completed_items + progress.skipped_items + progress.failed_items_count
      return Math.min(100, Math.round((processed / progress.total_items) * 100))
    }
    return 0
  }, [progress])

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <img src="/favicon.svg" alt="" width={32} height={32} style={{ display: 'block' }} />
            <div>
              <h1 className="brand-title">OpenTransfer</h1>
              <p className="brand-sub">
                Original iPhone &amp; Sony SD card photo, RAW &amp; video backup
              </p>
            </div>
          </div>

          <div className="status-pill">
            <span
              className={`status-dot ${
                isTransferActive ? 'busy' : devices.some((d) => d.paired) ? 'online' : ''
              }`}
            />
            {isTransferActive
              ? 'Transfer in progress'
              : devices.some((d) => d.paired)
                ? `${devices.filter((d) => d.paired).length} source(s) connected`
                : 'Waiting for iPhone or Sony SD card'}
          </div>
        </div>
      </header>

      <main className="main">
        {/* Live Transfer Progress Panel */}
        {progress && progress.status !== 'idle' && (
          <section className="card" aria-live="polite">
            <div className="card-header">
              <div className="card-title-row">
                {progress.status === 'completed' ? (
                  <CheckCircle2 size={18} color="#15803d" />
                ) : progress.status === 'completed_with_errors' || progress.status === 'error' ? (
                  <AlertTriangle size={18} color="#b45309" />
                ) : (
                  <RefreshCw size={16} className={isTransferActive ? 'spin' : ''} color="#1d4ed8" />
                )}
                <h2 className="card-title">
                  {progress.status === 'scanning' && 'Scanning iPhone...'}
                  {progress.status === 'running' && 'Backing up originals...'}
                  {progress.status === 'paused' && 'Backup paused'}
                  {progress.status === 'completed' && 'Backup complete'}
                  {progress.status === 'completed_with_errors' && 'Backup finished with some errors'}
                  {progress.status === 'cancelled' && 'Backup cancelled'}
                  {progress.status === 'error' && 'Backup error'}
                </h2>
              </div>

              <div style={{ display: 'flex', gap: 8 }}>
                {progress.status === 'running' && (
                  <button className="btn btn-sm" onClick={() => api.pauseTransfer()}>
                    <Pause size={14} /> Pause
                  </button>
                )}
                {progress.status === 'paused' && (
                  <button className="btn btn-sm btn-primary" onClick={() => api.resumeTransfer()}>
                    <Play size={14} /> Resume
                  </button>
                )}
                {isTransferActive && (
                  <button className="btn btn-sm btn-danger" onClick={() => api.cancelTransfer()}>
                    <Square size={13} /> Cancel
                  </button>
                )}
              </div>
            </div>

            <div className="card-body">
              <div className="progress-meta tabular">
                <span>
                  {progress.current_file
                    ? `Copying ${progress.current_file}`
                    : progress.message || 'Working...'}
                </span>
                <strong>{percentComplete}%</strong>
              </div>

              <div className="progress-bar-track">
                <div
                  className={`progress-bar-fill ${
                    progress.status === 'completed'
                      ? 'done'
                      : progress.status === 'completed_with_errors'
                        ? 'warn'
                        : ''
                  }`}
                  style={{ width: `${percentComplete}%` }}
                />
              </div>

              <div className="progress-meta tabular">
                <span>
                  {formatBytes(progress.transferred_bytes)} / {formatBytes(progress.total_bytes)}
                </span>
                <span>
                  Speed: <strong>{formatSpeed(progress.speed_bps)}</strong> · ETA:{' '}
                  <strong>{formatEta(progress.eta_seconds)}</strong>
                </span>
              </div>

              <div className="summary-strip" style={{ marginTop: 14 }}>
                <div className="stat-box">
                  <div className="stat-label">Backed up</div>
                  <div className="stat-value tabular" style={{ color: '#15803d' }}>
                    {formatNumber(progress.completed_items)}
                  </div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">Skipped (already saved)</div>
                  <div className="stat-value tabular">{formatNumber(progress.skipped_items)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">Failed</div>
                  <div
                    className="stat-value tabular"
                    style={{ color: progress.failed_items_count > 0 ? '#b91c1c' : undefined }}
                  >
                    {formatNumber(progress.failed_items_count)}
                  </div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">Verified &amp; deleted</div>
                  <div className="stat-value tabular">{formatNumber(progress.deleted_items)}</div>
                </div>
              </div>

              {!isTransferActive && progress.verified_undeleted_count > 0 && (
                <div
                  className="alert alert-warn"
                  style={{
                    marginTop: 14,
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
                    <ShieldAlert size={16} />
                    <span>
                      <strong>{formatNumber(progress.verified_undeleted_count)}</strong> item(s)
                      backed up and verified on disk are still on your source.
                    </span>
                  </div>
                  <button
                    className="btn btn-sm btn-danger"
                    onClick={handleDeleteVerified}
                    disabled={deletingVerified}
                  >
                    <Trash2 size={13} />
                    {deletingVerified
                      ? 'Verifying & deleting...'
                      : `Verify & Delete ${formatNumber(progress.verified_undeleted_count)} from Source`}
                  </button>
                </div>
              )}

              {progress.failed_items.length > 0 && (
                <div className="failed-list">
                  <div className="failed-header">
                    <span>
                      {progress.failed_items.length} file(s) failed — transfer continued without
                      stopping
                    </span>
                    {!isTransferActive && (
                      <button className="btn btn-sm btn-primary" onClick={handleRetryFailed}>
                        <RotateCcw size={13} /> Retry failed items
                      </button>
                    )}
                  </div>
                  <div className="failed-rows">
                    {progress.failed_items.map((item, idx) => (
                      <div className="failed-row" key={`${item.remote_path}-${idx}`}>
                        <div className="failed-file">
                          {item.remote_path} ({item.attempts} attempts)
                        </div>
                        <div className="failed-err">{item.error}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Step 1: Source Device & Date/Month Selection */}
        <section className="card">
          <div className="card-header">
            <div className="card-title-row">
              <span className="step-badge">1</span>
              <h2 className="card-title">Source Device &amp; Dates</h2>
            </div>
            <button
              className="btn btn-sm"
              onClick={loadDevices}
              disabled={loadingDevices || isTransferActive}
            >
              <RefreshCw size={13} className={loadingDevices ? 'spin' : ''} /> Refresh
            </button>
          </div>

          <div className="card-body">
            {devices.length === 0 ? (
              <div className="empty-state">
                <Smartphone size={22} />
                <div>
                  <strong>No iPhone or Sony SD card detected.</strong> Plug in your iPhone via USB
                  (unlock &amp; tap <em>Trust This Computer</em>) or insert a Sony camera SD card,
                  then click Refresh.
                </div>
              </div>
            ) : (
              <div className="device-grid">
                {devices.map((dev) => (
                  <button
                    key={dev.udid}
                    className={`device-card ${selectedUdid === dev.udid ? 'selected' : ''}`}
                    onClick={() => setSelectedUdid(dev.udid)}
                    disabled={isTransferActive}
                  >
                    <div className="device-icon">
                      {dev.source_type === 'sony_sd' ? (
                        <Camera size={18} />
                      ) : (
                        <Smartphone size={18} />
                      )}
                    </div>
                    <div>
                      <div className="device-name">{dev.name}</div>
                      <div className="device-meta">
                        {dev.source_type === 'sony_sd'
                          ? 'Sony Camera SD Card'
                          : dev.paired
                            ? `iOS ${dev.ios_version || '—'} · ${dev.connection_type}`
                            : 'Needs pairing'}
                      </div>
                      {dev.error && (
                        <div className="device-meta" style={{ color: '#b45309', marginTop: 4 }}>
                          {dev.error}
                        </div>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            )}

            {scanning && (
              <div className="alert alert-warn" style={{ marginTop: 14 }}>
                <RefreshCw size={15} className="spin" />
                <span>Scanning /DCIM folders on {selectedDevice?.name}...</span>
              </div>
            )}

            {scanError && (
              <div className="alert alert-danger" style={{ marginTop: 14 }}>
                <AlertTriangle size={15} />
                <span>{scanError}</span>
              </div>
            )}

            {scan && !scanning && selectedSummary && (
              <>
                <div className="summary-strip">
                  <div className="stat-box">
                    <div className="stat-label">
                      <ImageIcon size={13} /> Photos
                    </div>
                    <div className="stat-value tabular">
                      {formatNumber(selectedSummary.photos_count)}
                    </div>
                    <div className="stat-hint">
                      {isSonySd ? 'JPG & HIF stills' : 'HEIC, JPG, PNG, RAW'}
                    </div>
                  </div>
                  {isSonySd ? (
                    <div className="stat-box">
                      <div className="stat-label">
                        <Camera size={13} /> RAW (.ARW)
                      </div>
                      <div className="stat-value tabular">
                        {formatNumber(selectedSummary.raw_photos_count)}
                      </div>
                      <div className="stat-hint">ARW (+ paired JPG)</div>
                    </div>
                  ) : (
                    <div className="stat-box">
                      <div className="stat-label">
                        <Layers size={13} /> Live Photos
                      </div>
                      <div className="stat-value tabular">
                        {formatNumber(selectedSummary.live_photos_count)}
                      </div>
                      <div className="stat-hint">Paired photo + MOV</div>
                    </div>
                  )}
                  <div className="stat-box">
                    <div className="stat-label">
                      <Film size={13} /> Videos
                    </div>
                    <div className="stat-value tabular">
                      {formatNumber(selectedSummary.videos_count)}
                    </div>
                    <div className="stat-hint">
                      {isSonySd ? 'MP4, MXF (+ M01.XML)' : 'Original MOV & MP4'}
                    </div>
                  </div>
                  <div className="stat-box">
                    <div className="stat-label">
                      <HardDrive size={13} /> Selected Size
                    </div>
                    <div className="stat-value tabular">
                      {formatBytes(selectedSummary.total_bytes)}
                    </div>
                    <div className="stat-hint">
                      {formatNumber(selectedSummary.total_items)} of{' '}
                      {formatNumber(scan.total_items)} items
                    </div>
                  </div>
                </div>

                {/* Media Type Filter & Paginated Media Viewer Trigger */}
                <div className="type-filter-bar">
                  <div className="type-pills">
                    <span style={{ fontSize: 12.5, fontWeight: 600, color: '#525866' }}>
                      Media types:
                    </span>
                    <button
                      type="button"
                      className={`type-pill ${selectedMediaTypes.includes('photo') ? 'active' : ''}`}
                      onClick={() => toggleMediaType('photo')}
                      disabled={isTransferActive}
                    >
                      <ImageIcon size={13} /> Photos
                    </button>
                    {isSonySd ? (
                      <button
                        type="button"
                        className={`type-pill ${
                          selectedMediaTypes.includes('raw_photo') ? 'active' : ''
                        }`}
                        onClick={() => toggleMediaType('raw_photo')}
                        disabled={isTransferActive}
                      >
                        <Camera size={13} /> RAW (.ARW)
                      </button>
                    ) : (
                      <button
                        type="button"
                        className={`type-pill ${
                          selectedMediaTypes.includes('live_photo') ? 'active' : ''
                        }`}
                        onClick={() => toggleMediaType('live_photo')}
                        disabled={isTransferActive}
                      >
                        <Layers size={13} /> Live Photos
                      </button>
                    )}
                    <button
                      type="button"
                      className={`type-pill ${selectedMediaTypes.includes('video') ? 'active' : ''}`}
                      onClick={() => toggleMediaType('video')}
                      disabled={isTransferActive}
                    >
                      <Film size={13} /> Videos
                    </button>
                  </div>

                  <div className="toolbar-group">
                    {pickedCount > 0 && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setPickedItems({})}
                        disabled={isTransferActive}
                      >
                        Reset manual picks ({pickedCount})
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setShowViewer(true)}
                      disabled={isTransferActive || scan.total_items === 0}
                    >
                      <Grid size={13} /> Browse &amp; Select Media
                    </button>
                  </div>
                </div>

                {pickedCount > 0 && (
                  <div className="selection-banner tabular">
                    <span>
                      <strong>Manual selection active:</strong> {formatNumber(pickedCount)} specific
                      item(s) chosen in Media Viewer
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setShowViewer(true)}
                      disabled={isTransferActive}
                    >
                      Edit selection
                    </button>
                  </div>
                )}

                {/* Month & Date Range Selector */}
                {scan.months.length > 0 && (
                  <div className="filter-panel">
                    <div className="filter-header">
                      <div className="card-title-row">
                        <Calendar size={15} color="#525866" />
                        <span style={{ fontSize: 13, fontWeight: 600 }}>
                          Which months or dates to back up
                        </span>
                      </div>

                      <div className="segmented" role="tablist" aria-label="Date filter mode">
                        <button
                          className={`segmented-btn ${filterMode === 'all' ? 'active' : ''}`}
                          onClick={() => setFilterMode('all')}
                          disabled={isTransferActive}
                        >
                          All Media
                        </button>
                        <button
                          className={`segmented-btn ${filterMode === 'months' ? 'active' : ''}`}
                          onClick={() => setFilterMode('months')}
                          disabled={isTransferActive}
                        >
                          Select Months
                        </button>
                        <button
                          className={`segmented-btn ${filterMode === 'range' ? 'active' : ''}`}
                          onClick={() => setFilterMode('range')}
                          disabled={isTransferActive}
                        >
                          Date Range
                        </button>
                      </div>
                    </div>

                    {filterMode === 'months' && (
                      <>
                        <div className="month-toolbar">
                          <div className="toolbar-group">
                            <button
                              className="btn btn-sm"
                              onClick={() => setSelectedMonths(scan.months.map((m) => m.month_key))}
                              disabled={isTransferActive}
                            >
                              Select all
                            </button>
                            <button
                              className="btn btn-sm"
                              onClick={() => setSelectedMonths([])}
                              disabled={isTransferActive}
                            >
                              Clear
                            </button>
                          </div>

                          {availableYears.length > 1 && (
                            <div className="toolbar-group">
                              <span style={{ fontSize: 11.5, color: '#525866' }}>Toggle year:</span>
                              {availableYears.map((yr) => {
                                const yearKeys = scan.months
                                  .filter((m) => m.year === yr)
                                  .map((m) => m.month_key)
                                const allOn = yearKeys.every((k) => selectedMonths.includes(k))
                                return (
                                  <button
                                    key={yr}
                                    className={`btn btn-sm ${allOn ? 'btn-primary' : ''}`}
                                    onClick={() => toggleYear(yr)}
                                    disabled={isTransferActive}
                                  >
                                    {yr}
                                  </button>
                                )
                              })}
                            </div>
                          )}
                        </div>

                        <div className="month-grid">
                          {scan.months.map((m) => {
                            const checked = selectedMonths.includes(m.month_key)
                            return (
                              <label
                                key={m.month_key}
                                className={`month-card ${checked ? 'selected' : ''}`}
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleMonth(m.month_key)}
                                  disabled={isTransferActive}
                                />
                                <div style={{ minWidth: 0 }}>
                                  <div className="month-label">{m.label}</div>
                                  <div className="month-meta tabular">
                                    {formatNumber(m.total_items)} items ·{' '}
                                    {formatBytes(m.total_bytes)}
                                  </div>
                                  <div className="month-meta tabular">
                                    {m.photos_count > 0 ? `${m.photos_count} photo` : ''}
                                    {m.photos_count > 0 &&
                                    (m.live_photos_count > 0 || m.videos_count > 0)
                                      ? ' · '
                                      : ''}
                                    {m.live_photos_count > 0
                                      ? `${m.live_photos_count} Live`
                                      : ''}
                                    {m.live_photos_count > 0 && m.videos_count > 0 ? ' · ' : ''}
                                    {m.videos_count > 0 ? `${m.videos_count} video` : ''}
                                  </div>
                                </div>
                              </label>
                            )
                          })}
                        </div>
                      </>
                    )}

                    {filterMode === 'range' && (
                      <div className="date-range-row">
                        <div className="date-field">
                          <label htmlFor="date-from">From date (inclusive)</label>
                          <input
                            id="date-from"
                            type="date"
                            className="date-input"
                            value={dateFrom}
                            min={dateBounds.min}
                            max={dateTo || dateBounds.max}
                            onChange={(e) => setDateFrom(e.target.value)}
                            disabled={isTransferActive}
                          />
                        </div>
                        <div className="date-field">
                          <label htmlFor="date-to">To date (inclusive)</label>
                          <input
                            id="date-to"
                            type="date"
                            className="date-input"
                            value={dateTo}
                            min={dateFrom || dateBounds.min}
                            max={dateBounds.max}
                            onChange={(e) => setDateTo(e.target.value)}
                            disabled={isTransferActive}
                          />
                        </div>
                        {(dateFrom || dateTo) && (
                          <button
                            className="btn btn-sm"
                            onClick={() => {
                              setDateFrom('')
                              setDateTo('')
                            }}
                            disabled={isTransferActive}
                          >
                            Clear dates
                          </button>
                        )}
                      </div>
                    )}

                    {filterMode !== 'all' && (
                      <div className="selection-banner tabular">
                        <span>
                          <strong>Selection:</strong> {selectionScopeLabel}
                        </span>
                        <span>
                          {loadingPreview ? (
                            'Calculating...'
                          ) : (
                            <>
                              <strong>{formatNumber(selectedSummary.total_items)}</strong> items (
                              <strong>{formatBytes(selectedSummary.total_bytes)}</strong>)
                            </>
                          )}
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </section>

        {/* Step 2: Destination Drive / Folder */}
        <section className="card">
          <div className="card-header">
            <div className="card-title-row">
              <span className="step-badge">2</span>
              <h2 className="card-title">Destination Drive or Folder</h2>
            </div>
            <button className="btn btn-sm" onClick={loadDrives} disabled={isTransferActive}>
              <RefreshCw size={13} /> Refresh drives
            </button>
          </div>

          <div className="card-body">
            <div className="drive-list">
              {drives
                .filter((drive) => !selectedDevice?.mount_path || drive.path !== selectedDevice.mount_path)
                .map((drive) => (
                  <button
                    key={drive.path}
                    className={`drive-pill ${drive.is_external ? 'external' : ''} ${
                      destination.startsWith(drive.path) ? 'active' : ''
                    }`}
                    onClick={() => loadDirectory(drive.path)}
                    disabled={isTransferActive}
                  >
                    <HardDrive size={14} />
                    <span>{drive.name}</span>
                    <span className="drive-free tabular">{formatBytes(drive.free_bytes)} free</span>
                  </button>
                ))}
            </div>

            <div className="path-bar">
              <input
                className="input"
                type="text"
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                placeholder="/Volumes/MySSD/iPhone-Backup"
                disabled={isTransferActive}
              />
              <button
                className="btn btn-sm"
                onClick={() => loadDirectory(destination)}
                disabled={isTransferActive}
              >
                Open
              </button>
              {listing?.parent_path && (
                <button
                  className="btn btn-sm"
                  onClick={() => loadDirectory(listing.parent_path!)}
                  disabled={isTransferActive}
                  title="Up one folder"
                >
                  <ArrowUp size={14} /> Up
                </button>
              )}
            </div>

            {listing && (
              <div className="folder-browser">
                {listing.entries.length === 0 ? (
                  <div className="folder-empty">
                    No subfolders here — ready to back up into this folder.
                  </div>
                ) : (
                  listing.entries.map((entry) => (
                    <button
                      key={entry.path}
                      className="folder-row"
                      onClick={() => loadDirectory(entry.path)}
                      disabled={isTransferActive}
                    >
                      <Folder size={15} color="#525866" />
                      <span>{entry.name}</span>
                    </button>
                  ))
                )}
              </div>
            )}

            <div className="new-folder-row">
              <input
                className="input"
                type="text"
                value={newFolderName}
                onChange={(e) => setNewFolderName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleCreateFolder()
                }}
                placeholder="New folder name (e.g. iPhone-Backup-2026)"
                disabled={isTransferActive}
              />
              <button
                className="btn btn-sm"
                onClick={handleCreateFolder}
                disabled={isTransferActive || !newFolderName.trim()}
              >
                <FolderPlus size={14} /> Create folder
              </button>
            </div>

            {storageError && (
              <div className="alert alert-danger">
                <AlertTriangle size={15} />
                <span>{storageError}</span>
              </div>
            )}

            {insufficientSpace && selectedSummary && (
              <div className="alert alert-warn">
                <AlertTriangle size={15} />
                <span>
                  Low disk space: your selection is{' '}
                  <strong>{formatBytes(selectedSummary.total_bytes)}</strong>, while the selected
                  drive has <strong>{formatBytes(listing!.free_bytes!)}</strong> free.
                </span>
              </div>
            )}
          </div>
        </section>

        {/* Step 3: Options & Review/Start */}
        <section className="card">
          <div className="card-header">
            <div className="card-title-row">
              <span className="step-badge">3</span>
              <h2 className="card-title">Backup Options</h2>
            </div>
          </div>

          <div className="card-body">
            <div className="options-grid">
              <div>
                <div className="option-group-label">Folder organization</div>
                <div className="radio-stack">
                  <label
                    className={`radio-option ${folderStructure === 'dcim' ? 'selected' : ''}`}
                  >
                    <input
                      type="radio"
                      name="structure"
                      checked={folderStructure === 'dcim'}
                      onChange={() => setFolderStructure('dcim')}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong>Preserve DCIM folders</strong>
                      <span className="option-desc">
                        Mirrors 100APPLE/, 101APPLE/ with exact original filenames &amp; Live Photo
                        pairs
                      </span>
                    </span>
                  </label>

                  <label
                    className={`radio-option ${folderStructure === 'date' ? 'selected' : ''}`}
                  >
                    <input
                      type="radio"
                      name="structure"
                      checked={folderStructure === 'date'}
                      onChange={() => setFolderStructure('date')}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong>Organize by Year / Month</strong>
                      <span className="option-desc">
                        Places files into 2026/2026-12/ while keeping Live Photo pairs together
                      </span>
                    </span>
                  </label>

                  <label
                    className={`radio-option ${folderStructure === 'flat' ? 'selected' : ''}`}
                  >
                    <input
                      type="radio"
                      name="structure"
                      checked={folderStructure === 'flat'}
                      onChange={() => setFolderStructure('flat')}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong>Single flat folder</strong>
                      <span className="option-desc">
                        All originals in one folder (auto-disambiguates duplicate names safely)
                      </span>
                    </span>
                  </label>
                </div>
              </div>

              <div>
                <div className="option-group-label">Transfer safety</div>
                <div className="checkbox-stack">
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={skipExisting}
                      onChange={(e) => setSkipExisting(e.target.checked)}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong>Skip already backed-up files</strong>
                      <span className="option-desc">
                        Resumable sync — skips files already on disk with matching exact byte size
                      </span>
                    </span>
                  </label>

                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={includeSidecars}
                      onChange={(e) => setIncludeSidecars(e.target.checked)}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong>
                        {isSonySd
                          ? 'Include Sony M01.XML metadata sidecars'
                          : 'Include .AAE edit sidecars'}
                      </strong>
                      <span className="option-desc">
                        {isSonySd
                          ? 'Recommended. Stored beside each video for Catalyst Browse gyro stabilization, timecode & S-Log metadata.'
                          : 'Optional Apple Photos non-destructive edit metadata files'}
                      </span>
                    </span>
                  </label>

                  {isSonySd && (
                    <label className="checkbox-row">
                      <input
                        type="checkbox"
                        checked={includeProxies}
                        onChange={(e) => setIncludeProxies(e.target.checked)}
                        disabled={isTransferActive}
                      />
                      <span>
                        <strong>Include Sony proxy clips (/PRIVATE/M4ROOT/SUB)</strong>
                        <span className="option-desc">
                          Off by default. Lightweight 720p/1080p editing copies (skipping saves ~10–15% space for archiving).
                        </span>
                      </span>
                    </label>
                  )}

                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={deleteAfterVerify}
                      onChange={(e) => setDeleteAfterVerify(e.target.checked)}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong style={{ color: deleteAfterVerify ? '#b91c1c' : undefined }}>
                        Delete from source after verified backup
                      </strong>
                      <span className="option-desc">
                        Off by default. Only removes an item after all its files (including Live
                        Photo, RAW+JPG, or Video+XML pairs) pass exact byte-size verification on
                        disk. You can also verify &amp; delete after the backup finishes.
                      </span>
                    </span>
                  </label>
                </div>

                {deleteAfterVerify && (
                  <div className="alert alert-danger">
                    <ShieldAlert size={15} />
                    <span>
                      Verified delete is enabled. Files will be removed from your iPhone only after
                      they are confirmed written to your destination drive.
                    </span>
                  </div>
                )}
              </div>
            </div>

            {actionError && (
              <div className="alert alert-danger">
                <AlertTriangle size={15} />
                <span>{actionError}</span>
              </div>
            )}

            <div className="action-footer">
              <div className="device-meta tabular">
                {selectedDevice && selectedDevice.paired && destination && selectedSummary
                  ? nothingSelected
                    ? 'Select at least one month or date with media to back up.'
                    : `Ready: ${formatNumber(selectedSummary.total_items)} items (${formatBytes(selectedSummary.total_bytes)}) → ${destination}`
                  : 'Connect an iPhone and choose a destination folder to begin.'}
              </div>

              <button
                className="btn btn-primary btn-lg"
                onClick={() => setShowConfirmModal(true)}
                disabled={
                  isTransferActive ||
                  !selectedDevice ||
                  !selectedDevice.paired ||
                  !destination.trim() ||
                  nothingSelected ||
                  loadingPreview
                }
              >
                <Play size={15} />
                {isTransferActive ? 'Backup Running...' : 'Review & Start Backup'}
              </button>
            </div>
          </div>
        </section>
      </main>

      {/* Pre-Backup Confirmation Modal */}
      {showConfirmModal && selectedDevice && selectedSummary && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-modal-title"
        >
          <div className="modal-card">
            <div className="modal-header">
              <h3 id="confirm-modal-title" className="modal-title">
                Confirm Backup
              </h3>
              <button
                className="btn btn-sm"
                onClick={() => setShowConfirmModal(false)}
                aria-label="Close"
              >
                <X size={14} />
              </button>
            </div>

            <div className="modal-body">
              <div className="confirm-table tabular">
                <div className="confirm-row">
                  <span className="confirm-key">Source</span>
                  <span className="confirm-val">
                    {selectedDevice.name}
                    {isSonySd ? ' (Sony SD Card)' : ''}
                  </span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Dates / Months</span>
                  <span className="confirm-val">{selectionScopeLabel}</span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Media types</span>
                  <span className="confirm-val">{mediaTypesLabel}</span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Items to back up</span>
                  <span className="confirm-val">
                    {formatNumber(selectedSummary.total_items)} total (
                    {formatNumber(selectedSummary.photos_count)} photos,{' '}
                    {isSonySd
                      ? `${formatNumber(selectedSummary.raw_photos_count)} RAW`
                      : `${formatNumber(selectedSummary.live_photos_count)} Live Photos`}
                    , {formatNumber(selectedSummary.videos_count)} videos)
                  </span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Total size</span>
                  <span className="confirm-val">{formatBytes(selectedSummary.total_bytes)}</span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Destination</span>
                  <span className="confirm-val">{destination}</span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Folder layout</span>
                  <span className="confirm-val">
                    {folderStructure === 'dcim'
                      ? 'Preserve DCIM folders (100APPLE/...)'
                      : folderStructure === 'date'
                        ? 'Year / Month folders (YYYY/YYYY-MM/)'
                        : 'Single flat folder'}
                  </span>
                </div>
                <div className="confirm-row">
                  <span className="confirm-key">Skip existing files</span>
                  <span className="confirm-val">{skipExisting ? 'Yes (resumable)' : 'No'}</span>
                </div>
              </div>

              {insufficientSpace && (
                <div className="alert alert-warn" style={{ marginTop: 4 }}>
                  <AlertTriangle size={15} />
                  <span>
                    Destination has only <strong>{formatBytes(listing!.free_bytes!)}</strong> free,
                    which is less than the selected{' '}
                    <strong>{formatBytes(selectedSummary.total_bytes)}</strong>.
                  </span>
                </div>
              )}

              {deleteAfterVerify && (
                <div className="alert alert-danger" style={{ marginTop: 4 }}>
                  <ShieldAlert size={15} />
                  <span>
                    <strong>Delete after verified backup is ON.</strong> Each item (including both
                    halves of a Live Photo) will be removed from your iPhone only after exact
                    byte-size verification on disk.
                  </span>
                </div>
              )}
            </div>

            <div className="modal-footer">
              <button className="btn" onClick={() => setShowConfirmModal(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={() => executeBackup()}>
                <Play size={14} /> Confirm &amp; Start Backup
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Paginated Media Viewer Modal */}
      {showViewer && selectedDevice && (
        <MediaViewerModal
          udid={selectedDevice.udid}
          deviceName={selectedDevice.name}
          selectedMonths={filterMode === 'months' ? selectedMonths : null}
          dateFrom={filterMode === 'range' && dateFrom ? dateFrom : null}
          dateTo={filterMode === 'range' && dateTo ? dateTo : null}
          mediaTypes={selectedMediaTypes}
          includeSidecars={includeSidecars}
          includeProxies={includeProxies}
          initialPickedItems={pickedItems}
          onClose={() => setShowViewer(false)}
          onApply={(picked) => {
            setPickedItems(picked)
            setShowViewer(false)
          }}
        />
      )}

      <footer className="footer-note">
        <span>
          OpenTransfer · MIT Open Source · Uses Apple File Conduit (AFC) over USB — never converts
          or compresses originals
        </span>
        <span>Running locally{platformName ? ` on ${platformName}` : ''}</span>
      </footer>
    </div>
  )
}
