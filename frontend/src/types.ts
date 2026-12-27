export type SourceType = 'iphone' | 'sony_sd'

export interface DeviceInfo {
  udid: string
  name: string
  model: string
  product_type: string
  ios_version: string
  connection_type: string
  source_type: SourceType
  mount_path?: string | null
  paired: boolean
  error?: string | null
}

export type MediaKind = 'photo' | 'live_photo' | 'raw_photo' | 'video'

export interface MediaFile {
  remote_path: string
  filename: string
  folder: string
  size: number
  mtime: number
  extension: string
  role: 'photo' | 'raw' | 'video' | 'live_video' | 'sidecar' | 'proxy'
}

export interface MediaItem {
  id: string
  kind: MediaKind
  folder: string
  stem: string
  files: MediaFile[]
  total_size: number
  mtime: number
}

export interface MediaItemsPageResponse {
  page: number
  page_size: number
  total_items: number
  total_pages: number
  items: MediaItem[]
}

export interface MonthSummary {
  month_key: string
  label: string
  year: number
  month: number
  total_items: number
  photos_count: number
  live_photos_count: number
  raw_photos_count: number
  videos_count: number
  total_bytes: number
  earliest_date: string | null
  latest_date: string | null
}

export interface ScanSummary {
  device_udid: string
  device_name: string
  source_type: SourceType
  total_items: number
  photos_count: number
  live_photos_count: number
  raw_photos_count: number
  videos_count: number
  sidecars_count: number
  proxies_count: number
  total_bytes: number
  folders: string[]
  months: MonthSummary[]
}

export interface FilterPreviewResponse {
  total_items: number
  photos_count: number
  live_photos_count: number
  raw_photos_count: number
  videos_count: number
  total_bytes: number
}

export interface DriveInfo {
  name: string
  path: string
  total_bytes: number
  free_bytes: number
  is_external: boolean
}

export interface DirectoryEntry {
  name: string
  path: string
  is_dir: boolean
}

export interface DirectoryListing {
  current_path: string
  parent_path: string | null
  free_bytes: number | null
  total_bytes: number | null
  entries: DirectoryEntry[]
}

export type FolderStructure = 'dcim' | 'date' | 'flat'

export interface TransferOptions {
  device_udid: string
  destination: string
  folder_structure: FolderStructure
  include_sidecars: boolean
  include_proxies?: boolean
  skip_existing: boolean
  delete_after_verify: boolean
  max_retries: number
  only_item_ids?: string[] | null
  selected_months?: string[] | null
  date_from?: string | null
  date_to?: string | null
  media_types?: MediaKind[] | null
}

export interface FailedItem {
  item_id: string
  remote_path: string
  filename: string
  error: string
  attempts: number
}

export type TransferStatus =
  | 'idle'
  | 'scanning'
  | 'running'
  | 'paused'
  | 'completed'
  | 'completed_with_errors'
  | 'cancelled'
  | 'error'

export interface TransferProgress {
  job_id: string
  status: TransferStatus
  device_udid: string
  destination: string
  total_items: number
  completed_items: number
  skipped_items: number
  failed_items_count: number
  deleted_items: number
  verified_undeleted_count: number
  total_bytes: number
  transferred_bytes: number
  speed_bps: number
  eta_seconds: number | null
  current_item: string
  current_file: string
  failed_items: FailedItem[]
  started_at: number | null
  finished_at: number | null
  message: string
}
