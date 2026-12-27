import type {
  DeviceInfo,
  DirectoryEntry,
  DirectoryListing,
  DriveInfo,
  FilterPreviewResponse,
  MediaItemsPageResponse,
  MediaKind,
  ScanSummary,
  TransferOptions,
  TransferProgress,
} from './types'

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<{ status: string; version: string; platform: string }>('/api/health'),
  getDevices: () => request<DeviceInfo[]>('/api/devices'),
  scanDevice: (udid: string, includeSidecars: boolean, includeProxies = false) =>
    request<ScanSummary>(
      `/api/devices/${encodeURIComponent(
        udid,
      )}/scan?include_sidecars=${includeSidecars}&include_proxies=${includeProxies}&include_items=false`,
    ),
  previewFilter: (
    udid: string,
    payload: {
      selected_months?: string[] | null
      date_from?: string | null
      date_to?: string | null
      media_types?: MediaKind[] | null
      include_sidecars: boolean
      include_proxies?: boolean
    },
  ) =>
    request<FilterPreviewResponse>(`/api/devices/${encodeURIComponent(udid)}/filter-preview`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listItemsPage: (
    udid: string,
    payload: {
      selected_months?: string[] | null
      date_from?: string | null
      date_to?: string | null
      media_types?: MediaKind[] | null
      include_sidecars: boolean
      include_proxies?: boolean
      search?: string | null
      page: number
      page_size: number
    },
  ) =>
    request<MediaItemsPageResponse>(`/api/devices/${encodeURIComponent(udid)}/items`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  thumbnailUrl: (udid: string, remotePath: string, size: number, mtime: number) =>
    `/api/devices/${encodeURIComponent(udid)}/thumbnail?path=${encodeURIComponent(
      remotePath,
    )}&size=${size}&mtime=${Math.floor(mtime)}`,
  getDrives: () => request<DriveInfo[]>('/api/storage/drives'),
  listDirectory: (path?: string) =>
    request<DirectoryListing>(
      path ? `/api/storage/list?path=${encodeURIComponent(path)}` : '/api/storage/list',
    ),
  createDirectory: (parentPath: string, name: string) =>
    request<DirectoryEntry>('/api/storage/mkdir', {
      method: 'POST',
      body: JSON.stringify({ parent_path: parentPath, name }),
    }),
  startTransfer: (options: TransferOptions) =>
    request<TransferProgress>('/api/transfer/start', {
      method: 'POST',
      body: JSON.stringify(options),
    }),
  getTransferStatus: () => request<TransferProgress>('/api/transfer/status'),
  pauseTransfer: () => request<TransferProgress>('/api/transfer/pause', { method: 'POST' }),
  resumeTransfer: () => request<TransferProgress>('/api/transfer/resume', { method: 'POST' }),
  cancelTransfer: () => request<TransferProgress>('/api/transfer/cancel', { method: 'POST' }),
  deleteVerified: () =>
    request<TransferProgress>('/api/transfer/delete-verified', { method: 'POST' }),
}
