"""Pydantic data models for OpenTransfer."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class DeviceInfo(BaseModel):
    udid: str
    name: str
    model: str = "iPhone"
    product_type: str = ""
    ios_version: str = ""
    connection_type: str = "USB"
    source_type: Literal["iphone", "sony_sd"] = "iphone"
    mount_path: str | None = None
    paired: bool = True
    error: str | None = None


class MediaFile(BaseModel):
    remote_path: str
    filename: str
    folder: str
    size: int
    mtime: float
    extension: str
    role: Literal["photo", "raw", "video", "live_video", "sidecar", "proxy"]


MediaKind = Literal["photo", "live_photo", "raw_photo", "video"]


class MediaItem(BaseModel):
    id: str
    kind: MediaKind
    folder: str
    stem: str
    files: list[MediaFile]
    total_size: int
    mtime: float


class MonthSummary(BaseModel):
    month_key: str  # "YYYY-MM" or "unknown"
    label: str  # e.g. "December 2026" or "Unknown Date"
    year: int = 0
    month: int = 0
    total_items: int = 0
    photos_count: int = 0
    live_photos_count: int = 0
    raw_photos_count: int = 0
    videos_count: int = 0
    total_bytes: int = 0
    earliest_date: str | None = None  # "YYYY-MM-DD"
    latest_date: str | None = None  # "YYYY-MM-DD"


class ScanSummary(BaseModel):
    device_udid: str
    device_name: str
    source_type: Literal["iphone", "sony_sd"] = "iphone"
    total_items: int
    photos_count: int
    live_photos_count: int
    raw_photos_count: int = 0
    videos_count: int
    sidecars_count: int
    proxies_count: int = 0
    total_bytes: int
    folders: list[str]
    months: list[MonthSummary] = Field(default_factory=list)
    items: list[MediaItem] = Field(default_factory=list)


class DriveInfo(BaseModel):
    name: str
    path: str
    total_bytes: int
    free_bytes: int
    is_external: bool = False


class DirectoryEntry(BaseModel):
    name: str
    path: str
    is_dir: bool = True


class DirectoryListing(BaseModel):
    current_path: str
    parent_path: str | None
    free_bytes: int | None = None
    total_bytes: int | None = None
    entries: list[DirectoryEntry] = Field(default_factory=list)


class TransferOptions(BaseModel):
    device_udid: str
    destination: str
    folder_structure: Literal["dcim", "date", "flat"] = "dcim"
    include_sidecars: bool = False
    include_proxies: bool = False
    skip_existing: bool = True
    delete_after_verify: bool = False
    max_retries: int = Field(default=3, ge=0, le=10)
    only_item_ids: list[str] | None = None
    selected_months: list[str] | None = None
    date_from: str | None = None  # inclusive YYYY-MM-DD
    date_to: str | None = None  # inclusive YYYY-MM-DD
    media_types: list[MediaKind] | None = None


class FailedItem(BaseModel):
    item_id: str
    remote_path: str
    filename: str
    error: str
    attempts: int


class TransferProgress(BaseModel):
    job_id: str
    status: Literal[
        "idle",
        "scanning",
        "running",
        "paused",
        "completed",
        "completed_with_errors",
        "cancelled",
        "error",
    ] = "idle"
    device_udid: str = ""
    destination: str = ""
    total_items: int = 0
    completed_items: int = 0
    skipped_items: int = 0
    failed_items_count: int = 0
    deleted_items: int = 0
    verified_undeleted_count: int = 0
    total_bytes: int = 0
    transferred_bytes: int = 0
    speed_bps: float = 0.0
    eta_seconds: float | None = None
    current_item: str = ""
    current_file: str = ""
    failed_items: list[FailedItem] = Field(default_factory=list)
    started_at: float | None = None
    finished_at: float | None = None
    message: str = ""
