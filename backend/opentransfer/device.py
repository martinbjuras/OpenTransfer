"""iPhone discovery, AFC /DCIM scanning, and Live Photo grouping via pymobiledevice3."""

from __future__ import annotations

import asyncio
import logging
import posixpath
from collections import defaultdict
from datetime import datetime
from typing import Callable, Protocol

from .models import DeviceInfo, MediaFile, MediaItem, MonthSummary, ScanSummary

logger = logging.getLogger(__name__)

PHOTO_EXTENSIONS = {
    ".heic",
    ".heif",
    ".jpg",
    ".jpeg",
    ".png",
    ".dng",
    ".raw",
    ".tif",
    ".tiff",
    ".gif",
    ".webp",
}

VIDEO_EXTENSIONS = {
    ".mov",
    ".mp4",
    ".m4v",
    ".3gp",
}

SIDECAR_EXTENSIONS = {".aae"}

IGNORED_NAMES = {".DS_Store", "Thumbs.db", ".MISC", ".THM"}


def normalize_afc_mtime(raw_mtime: object) -> float:
    """Convert AFC stat st_mtime (datetime, ns int, or seconds float) to UNIX seconds."""
    if isinstance(raw_mtime, datetime):
        return raw_mtime.timestamp()
    if isinstance(raw_mtime, (int, float)):
        val = float(raw_mtime)
        # AFC often returns nanoseconds (1e18) or microseconds (1e15)
        if val > 1e16:
            return val / 1e9
        if val > 1e13:
            return val / 1e6
        return val
    return 0.0


def group_dcim_files(
    raw_files: list[dict],
    include_sidecars: bool = False,
) -> tuple[list[MediaItem], int]:
    """Group raw DCIM file entries into logical MediaItems (photos, Live Photos, videos).

    Each raw_file dict must have: remote_path, filename, folder, size, mtime.
    Returns (items, sidecars_count).
    """
    buckets: dict[tuple[str, str], list[MediaFile]] = defaultdict(list)
    sidecars_total = 0

    for entry in raw_files:
        filename: str = entry["filename"]
        if not filename or filename.startswith(".") or filename in IGNORED_NAMES:
            continue

        stem, ext = posixpath.splitext(filename)
        ext_lower = ext.lower()

        if ext_lower in PHOTO_EXTENSIONS:
            role = "photo"
        elif ext_lower in VIDEO_EXTENSIONS:
            role = "video"
        elif ext_lower in SIDECAR_EXTENSIONS:
            role = "sidecar"
            sidecars_total += 1
        else:
            continue

        mf = MediaFile(
            remote_path=entry["remote_path"],
            filename=filename,
            folder=entry["folder"],
            size=int(entry["size"]),
            mtime=float(entry["mtime"]),
            extension=ext_lower,
            role=role,  # type: ignore[arg-type]
        )
        buckets[(entry["folder"], stem.upper())].append(mf)

    items: list[MediaItem] = []

    for (folder, _stem_upper), group in sorted(buckets.items()):
        photos = [f for f in group if f.role == "photo"]
        videos = [f for f in group if f.role == "video"]
        sidecars = [f for f in group if f.role == "sidecar"]

        if photos and videos:
            paired_files: list[MediaFile] = []
            for p in photos:
                paired_files.append(p)
            for v in videos:
                paired_files.append(v.model_copy(update={"role": "live_video"}))
            if include_sidecars:
                paired_files.extend(sidecars)

            canonical_stem = posixpath.splitext(photos[0].filename)[0]
            items.append(
                MediaItem(
                    id=f"{folder}/{canonical_stem}",
                    kind="live_photo",
                    folder=folder,
                    stem=canonical_stem,
                    files=paired_files,
                    total_size=sum(f.size for f in paired_files),
                    mtime=photos[0].mtime or paired_files[0].mtime,
                )
            )
        elif photos:
            files = list(photos)
            if include_sidecars:
                files.extend(sidecars)
            canonical_stem = posixpath.splitext(photos[0].filename)[0]
            items.append(
                MediaItem(
                    id=f"{folder}/{canonical_stem}",
                    kind="photo",
                    folder=folder,
                    stem=canonical_stem,
                    files=files,
                    total_size=sum(f.size for f in files),
                    mtime=photos[0].mtime,
                )
            )
        elif videos:
            files = list(videos)
            if include_sidecars:
                files.extend(sidecars)
            canonical_stem = posixpath.splitext(videos[0].filename)[0]
            items.append(
                MediaItem(
                    id=f"{folder}/{canonical_stem}",
                    kind="video",
                    folder=folder,
                    stem=canonical_stem,
                    files=files,
                    total_size=sum(f.size for f in files),
                    mtime=videos[0].mtime,
                )
            )

    return items, sidecars_total


def item_month_key(item: MediaItem) -> str:
    """Return 'YYYY-MM' in local time for an item, or 'unknown' if mtime is missing."""
    if item.mtime and item.mtime > 0:
        dt = datetime.fromtimestamp(item.mtime)
        return f"{dt.year:04d}-{dt.month:02d}"
    return "unknown"


def item_date_str(item: MediaItem) -> str | None:
    """Return 'YYYY-MM-DD' in local time for an item, or None if mtime is missing."""
    if item.mtime and item.mtime > 0:
        dt = datetime.fromtimestamp(item.mtime)
        return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
    return None


def summarize_months(items: list[MediaItem]) -> list[MonthSummary]:
    """Aggregate MediaItems by year/month (sorted newest-first, 'unknown' last)."""
    buckets: dict[str, list[MediaItem]] = defaultdict(list)
    for it in items:
        buckets[item_month_key(it)].append(it)

    summaries: list[MonthSummary] = []
    for key, group in buckets.items():
        if key == "unknown":
            year, month, label = 0, 0, "Unknown Date"
        else:
            dt = datetime.fromtimestamp(group[0].mtime)
            year, month = dt.year, dt.month
            label = dt.strftime("%B %Y")

        dates = [d for d in (item_date_str(it) for it in group) if d is not None]
        summaries.append(
            MonthSummary(
                month_key=key,
                label=label,
                year=year,
                month=month,
                total_items=len(group),
                photos_count=sum(1 for it in group if it.kind == "photo"),
                live_photos_count=sum(1 for it in group if it.kind == "live_photo"),
                raw_photos_count=sum(1 for it in group if it.kind == "raw_photo"),
                videos_count=sum(1 for it in group if it.kind == "video"),
                total_bytes=sum(it.total_size for it in group),
                earliest_date=min(dates) if dates else None,
                latest_date=max(dates) if dates else None,
            )
        )

    # Newest months first, with unknown (year=0) at the end
    summaries.sort(key=lambda m: (m.year, m.month), reverse=True)
    return summaries


def filter_media_items(
    items: list[MediaItem],
    selected_months: list[str] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    only_item_ids: list[str] | None = None,
    media_types: list[str] | None = None,
) -> list[MediaItem]:
    """Filter MediaItems by explicit item IDs, media types, selected months, and/or inclusive YYYY-MM-DD date range.

    Filtering runs at the MediaItem level so Live Photo pairs are never split.
    """
    filtered = list(items)

    if only_item_ids is not None:
        wanted = set(only_item_ids)
        return [it for it in filtered if it.id in wanted]

    if media_types is not None:
        allowed_kinds = set(media_types)
        filtered = [it for it in filtered if it.kind in allowed_kinds]

    if selected_months is not None:
        allowed_months = set(selected_months)
        filtered = [it for it in filtered if item_month_key(it) in allowed_months]

    if date_from or date_to:
        result: list[MediaItem] = []
        for it in filtered:
            d = item_date_str(it)
            if d is None:
                continue
            if date_from and d < date_from:
                continue
            if date_to and d > date_to:
                continue
            result.append(it)
        filtered = result

    return filtered


class MediaSource(Protocol):
    """Abstract interface for reading and deleting media files from a device."""

    udid: str
    device_name: str

    def scan_dcim(
        self,
        include_sidecars: bool = False,
        include_proxies: bool = False,
    ) -> ScanSummary: ...

    def stream_file(
        self,
        remote_path: str,
        write_chunk: Callable[[bytes], None],
        chunk_size: int = 1024 * 1024,
    ) -> int: ...

    def delete_file(self, remote_path: str) -> None: ...

    def reconnect(self) -> None: ...

    def close(self) -> None: ...


async def _list_connected_devices_async() -> list[DeviceInfo]:
    from pymobiledevice3 import usbmux
    from pymobiledevice3.lockdown import create_using_usbmux

    devices: list[DeviceInfo] = []
    try:
        mux_devices = await usbmux.list_devices()
    except Exception as exc:
        logger.warning("usbmux.list_devices failed: %s", exc)
        return []

    seen_udids: set[str] = set()
    for mux_dev in mux_devices:
        udid = getattr(mux_dev, "serial", "") or ""
        if not udid or udid in seen_udids:
            continue
        seen_udids.add(udid)

        conn_type = getattr(mux_dev, "connection_type", "USB") or "USB"
        if str(conn_type).upper() != "USB":
            continue

        try:
            lockdown = await create_using_usbmux(serial=udid, autopair=True)
            info = lockdown.all_values or {}
            devices.append(
                DeviceInfo(
                    udid=udid,
                    name=str(info.get("DeviceName", "iPhone")),
                    model=str(info.get("DeviceClass", "iPhone")),
                    product_type=str(info.get("ProductType", "")),
                    ios_version=str(info.get("ProductVersion", "")),
                    connection_type="USB",
                    paired=True,
                )
            )
            try:
                await lockdown.close()
            except Exception:
                pass
        except Exception as exc:
            err_text = str(exc)
            friendly = (
                "Unlock your iPhone and tap 'Trust This Computer', then refresh."
                if "pair" in err_text.lower()
                or "trust" in err_text.lower()
                or "passcode" in err_text.lower()
                else f"Could not pair with device: {err_text}"
            )
            devices.append(
                DeviceInfo(
                    udid=udid,
                    name="Locked iPhone",
                    model="iPhone",
                    connection_type="USB",
                    paired=False,
                    error=friendly,
                )
            )

    return devices


def list_connected_devices() -> list[DeviceInfo]:
    """Discover USB-connected iOS devices and mounted Sony camera SD cards."""
    from .sony_sd import list_sony_sd_cards

    iphones = asyncio.run(_list_connected_devices_async())
    sony_cards = list_sony_sd_cards()
    return iphones + sony_cards


def create_media_source(udid: str) -> MediaSource:
    """Instantiate the appropriate MediaSource for an iPhone UDID or Sony SD card ('sd:<path>')."""
    if udid.startswith("sd:"):
        from .sony_sd import SonySdMediaSource

        return SonySdMediaSource(udid[3:])
    return AfcMediaSource(udid)


class AfcMediaSource:
    """pymobiledevice3 v11 async AFC-backed media source wrapped for clean synchronous streaming."""

    def __init__(self, udid: str) -> None:
        self.udid = udid
        self.device_name = "iPhone"
        self._loop = asyncio.new_event_loop()
        self._lockdown = None
        self._afc = None
        self._loop.run_until_complete(self._connect_async())

    async def _connect_async(self) -> None:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.afc import AfcService

        self._lockdown = await create_using_usbmux(serial=self.udid, autopair=True)
        info = self._lockdown.all_values or {}
        self.device_name = str(info.get("DeviceName", "iPhone"))
        self._afc = AfcService(lockdown=self._lockdown)
        await self._afc.__aenter__()

    async def _close_connection_async(self) -> None:
        if self._afc is not None:
            try:
                await self._afc.__aexit__(None, None, None)
            except Exception:
                pass
            self._afc = None
        if self._lockdown is not None:
            try:
                await self._lockdown.close()
            except Exception:
                pass
            self._lockdown = None

    def reconnect(self) -> None:
        self._loop.run_until_complete(self._close_connection_async())
        self._loop.run_until_complete(self._connect_async())

    def close(self) -> None:
        try:
            self._loop.run_until_complete(self._close_connection_async())
        finally:
            if not self._loop.is_closed():
                self._loop.close()

    def scan_dcim(
        self,
        include_sidecars: bool = False,
        include_proxies: bool = False,
    ) -> ScanSummary:
        return self._loop.run_until_complete(self._scan_dcim_async(include_sidecars))

    async def _scan_dcim_async(self, include_sidecars: bool) -> ScanSummary:
        assert self._afc is not None, "AFC service is not connected"
        afc = self._afc

        raw_files: list[dict] = []
        folders: list[str] = []

        if not await afc.exists("/DCIM"):
            return ScanSummary(
                device_udid=self.udid,
                device_name=self.device_name,
                total_items=0,
                photos_count=0,
                live_photos_count=0,
                videos_count=0,
                sidecars_count=0,
                total_bytes=0,
                folders=[],
                items=[],
            )

        for entry_name in sorted(await afc.listdir("/DCIM")):
            if entry_name in (".", "..") or entry_name.startswith("."):
                continue
            folder_path = f"/DCIM/{entry_name}"
            try:
                if not await afc.isdir(folder_path):
                    continue
            except Exception:
                continue

            folders.append(entry_name)
            try:
                children = await afc.listdir(folder_path)
            except Exception as exc:
                logger.warning("Failed to list %s: %s", folder_path, exc)
                continue

            for filename in children:
                if filename in (".", "..") or filename.startswith("."):
                    continue
                remote_path = f"{folder_path}/{filename}"
                try:
                    st = await afc.stat(remote_path)
                    if st.get("st_ifmt") == "S_IFDIR":
                        continue
                    size = int(st.get("st_size", 0))
                    mtime = normalize_afc_mtime(st.get("st_mtime", 0))
                    raw_files.append(
                        {
                            "remote_path": remote_path,
                            "filename": filename,
                            "folder": entry_name,
                            "size": size,
                            "mtime": mtime,
                        }
                    )
                except Exception as exc:
                    logger.warning("Failed to stat %s: %s", remote_path, exc)
                    continue

        items, sidecars_count = group_dcim_files(raw_files, include_sidecars=include_sidecars)
        photos_count = sum(1 for it in items if it.kind == "photo")
        live_photos_count = sum(1 for it in items if it.kind == "live_photo")
        videos_count = sum(1 for it in items if it.kind == "video")
        total_bytes = sum(it.total_size for it in items)

        return ScanSummary(
            device_udid=self.udid,
            device_name=self.device_name,
            total_items=len(items),
            photos_count=photos_count,
            live_photos_count=live_photos_count,
            videos_count=videos_count,
            sidecars_count=sidecars_count,
            total_bytes=total_bytes,
            folders=folders,
            months=summarize_months(items),
            items=items,
        )

    def stream_file(
        self,
        remote_path: str,
        write_chunk: Callable[[bytes], None],
        chunk_size: int = 1024 * 1024,
    ) -> int:
        return self._loop.run_until_complete(
            self._stream_file_async(remote_path, write_chunk, chunk_size)
        )

    async def _stream_file_async(
        self,
        remote_path: str,
        write_chunk: Callable[[bytes], None],
        chunk_size: int,
    ) -> int:
        assert self._afc is not None, "AFC service is not connected"
        afc = self._afc

        st = await afc.stat(remote_path)
        expected_size = int(st.get("st_size", 0))

        handle = await afc.fopen(remote_path, mode="r")
        written = 0
        try:
            if expected_size == 0:
                return 0
            remaining = expected_size
            while remaining > 0:
                to_read = min(chunk_size, remaining)
                chunk = await afc.fread(handle, to_read)
                if not chunk:
                    break
                write_chunk(chunk)
                written += len(chunk)
                remaining -= len(chunk)
        finally:
            try:
                await afc.fclose(handle)
            except Exception:
                pass

        return written

    def delete_file(self, remote_path: str) -> None:
        self._loop.run_until_complete(self._delete_file_async(remote_path))

    async def _delete_file_async(self, remote_path: str) -> None:
        assert self._afc is not None, "AFC service is not connected"
        await self._afc.rm_single(remote_path)
