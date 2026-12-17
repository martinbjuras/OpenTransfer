import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  Film,
  Folder,
  FolderPlus,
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
  Usb,
} from 'lucide-react'
import { api } from './api'
import type {
  DeviceInfo,
  DirectoryListing,
  DriveInfo,
  FolderStructure,
  ScanSummary,
  TransferProgress,
} from './types'
import { formatBytes, formatEta, formatNumber, formatSpeed } from './utils'

export default function App() {
  const [devices, setDevices] = useState<DeviceInfo[]>([])
  const [loadingDevices, setLoadingDevices] = useState(false)
  const [selectedUdid, setSelectedUdid] = useState<string>('')

  const [scan, setScan] = useState<ScanSummary | null>(null)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)

  const [drives, setDrives] = useState<DriveInfo[]>([])
  const [listing, setListing] = useState<DirectoryListing | null>(null)
  const [destination, setDestination] = useState<string>('')
  const [newFolderName, setNewFolderName] = useState('')
  const [storageError, setStorageError] = useState<string | null>(null)

  const [folderStructure, setFolderStructure] = useState<FolderStructure>('dcim')
  const [skipExisting, setSkipExisting] = useState(true)
  const [includeSidecars, setIncludeSidecars] = useState(false)
  const [deleteAfterVerify, setDeleteAfterVerify] = useState(false)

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
      // Default to first external drive if available, else home folder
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
        // ignore malformed keep-alives
      }
    }
    return () => es.close()
  }, [])

  // Auto-scan selected paired iPhone
  const selectedDevice = useMemo(
    () => devices.find((d) => d.udid === selectedUdid) || null,
    [devices, selectedUdid],
  )

  const runScan = useCallback(async () => {
    if (!selectedDevice || !selectedDevice.paired) {
      setScan(null)
      return
    }
    setScanning(true)
    setScanError(null)
    try {
      const result = await api.scanDevice(selectedDevice.udid, includeSidecars)
      setScan(result)
    } catch (err) {
      setScan(null)
      setScanError(err instanceof Error ? err.message : 'Failed to scan iPhone')
    } finally {
      setScanning(false)
    }
  }, [selectedDevice, includeSidecars])

  useEffect(() => {
    runScan()
  }, [runScan])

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

  const startBackup = async (onlyItemIds?: string[]) => {
    if (!selectedDevice || !destination.trim()) return
    setActionError(null)

    if (deleteAfterVerify && !onlyItemIds) {
      const confirmed = window.confirm(
        'You enabled "Delete from iPhone after verified backup".\n\n' +
          'Each photo, video, and Live Photo pair will only be deleted from your iPhone AFTER it is verified on the destination drive.\n\n' +
          'Continue?',
      )
      if (!confirmed) return
    }

    try {
      const started = await api.startTransfer({
        device_udid: selectedDevice.udid,
        destination: destination.trim(),
        folder_structure: folderStructure,
        include_sidecars: includeSidecars,
        skip_existing: skipExisting,
        delete_after_verify: deleteAfterVerify,
        max_retries: 3,
        only_item_ids: onlyItemIds ?? null,
      })
      setProgress(started)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to start backup')
    }
  }

  const handleRetryFailed = () => {
    if (!progress || progress.failed_items.length === 0) return
    const uniqueIds = Array.from(new Set(progress.failed_items.map((f) => f.item_id)))
    startBackup(uniqueIds)
  }

  const insufficientSpace =
    scan != null &&
    listing?.free_bytes != null &&
    scan.total_bytes > 0 &&
    scan.total_bytes > listing.free_bytes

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
            <div className="brand-mark" aria-hidden="true">
              <Usb size={17} />
            </div>
            <div>
              <h1 className="brand-title">OpenTransfer</h1>
              <p className="brand-sub">Original iPhone photo &amp; Live Photo backup over USB</p>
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
                ? `${devices.filter((d) => d.paired).length} iPhone connected`
                : 'Waiting for iPhone'}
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

        {/* Step 1: Source iPhone */}
        <section className="card">
          <div className="card-header">
            <div className="card-title-row">
              <span className="step-badge">1</span>
              <h2 className="card-title">Source iPhone</h2>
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
                  <strong>No iPhone detected over USB.</strong> Plug in your iPhone with a USB
                  cable, unlock the screen, tap <em>Trust This Computer</em>, and click Refresh.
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
                      <Smartphone size={18} />
                    </div>
                    <div>
                      <div className="device-name">{dev.name}</div>
                      <div className="device-meta">
                        {dev.paired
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

            {scan && !scanning && (
              <div className="summary-strip">
                <div className="stat-box">
                  <div className="stat-label">
                    <ImageIcon size={13} /> Photos
                  </div>
                  <div className="stat-value tabular">{formatNumber(scan.photos_count)}</div>
                  <div className="stat-hint">HEIC, JPG, PNG, RAW</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">
                    <Layers size={13} /> Live Photos
                  </div>
                  <div className="stat-value tabular">{formatNumber(scan.live_photos_count)}</div>
                  <div className="stat-hint">Paired photo + MOV</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">
                    <Film size={13} /> Videos
                  </div>
                  <div className="stat-value tabular">{formatNumber(scan.videos_count)}</div>
                  <div className="stat-hint">Original MOV &amp; MP4</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">
                    <HardDrive size={13} /> Total Size
                  </div>
                  <div className="stat-value tabular">{formatBytes(scan.total_bytes)}</div>
                  <div className="stat-hint">{scan.folders.length} DCIM folder(s)</div>
                </div>
              </div>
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
            <button
              className="btn btn-sm"
              onClick={loadDrives}
              disabled={isTransferActive}
            >
              <RefreshCw size={13} /> Refresh drives
            </button>
          </div>

          <div className="card-body">
            <div className="drive-list">
              {drives.map((drive) => (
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
                  <div className="folder-empty">No subfolders here — ready to back up into this folder.</div>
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

            {insufficientSpace && (
              <div className="alert alert-warn">
                <AlertTriangle size={15} />
                <span>
                  Low disk space: this iPhone has{' '}
                  <strong>{formatBytes(scan!.total_bytes)}</strong>, while the selected drive has{' '}
                  <strong>{formatBytes(listing!.free_bytes!)}</strong> free.
                </span>
              </div>
            )}
          </div>
        </section>

        {/* Step 3: Options & Start */}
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
                      <strong>Include .AAE edit sidecars</strong>
                      <span className="option-desc">
                        Optional Apple Photos non-destructive edit metadata files
                      </span>
                    </span>
                  </label>

                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={deleteAfterVerify}
                      onChange={(e) => setDeleteAfterVerify(e.target.checked)}
                      disabled={isTransferActive}
                    />
                    <span>
                      <strong style={{ color: deleteAfterVerify ? '#b91c1c' : undefined }}>
                        Delete from iPhone after verified backup
                      </strong>
                      <span className="option-desc">
                        Off by default. Only removes an item after all its files (including Live
                        Photo pairs) pass exact byte-size verification on disk.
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
              <div className="device-meta">
                {selectedDevice && selectedDevice.paired && destination
                  ? `Ready to back up ${selectedDevice.name} → ${destination}`
                  : 'Connect an iPhone and choose a destination folder to begin.'}
              </div>

              <button
                className="btn btn-primary btn-lg"
                onClick={() => startBackup()}
                disabled={
                  isTransferActive ||
                  !selectedDevice ||
                  !selectedDevice.paired ||
                  !destination.trim()
                }
              >
                <Play size={15} />
                {isTransferActive ? 'Backup Running...' : 'Start Backup'}
              </button>
            </div>
          </div>
        </section>
      </main>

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
