"""Sony Alpha / FX / ZV SD & CFexpress card discovery, scanning, and MediaSource."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Callable

from .device import summarize_months
from .models import DeviceInfo, MediaFile, MediaItem, ScanSummary
from .storage import list_drives

logger = logging.getLogger(__name__)

SONY_RAW_EXTENSIONS = {".arw"}
SONY_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".hif", ".heif", ".heic"}
SONY_VIDEO_EXTENSIONS = {".mp4", ".mxf", ".mov", ".mts", ".m2ts"}

# Sony XML sidecars are named <CLIP_STEM>M01.XML (e.g. C0001M01.XML for C0001.MP4)
SONY_XML_RE = re.compile(r"^(.+?)M\d{2}$", re.IGNORECASE)
# Sony proxy clips in PRIVATE/M4ROOT/SUB are named <CLIP_STEM>S01.MP4 / S03.MP4
SONY_PROXY_RE = re.compile(r"^(.+?)S\d{2}$", re.IGNORECASE)


def _find_child_ci(parent: Path, name: str) -> Path | None:
    """Case-insensitive directory/file lookup (handles FAT32/exFAT casing variations)."""
    direct = parent / name
    if direct.exists():
        return direct
    target_lower = name.lower()
    try:
        for child in parent.iterdir():
            if child.name.lower() == target_lower:
                return child
    except OSError:
        return None
    return None


def is_sony_sd_card(root: Path) -> bool:
    """Return True if the mounted volume looks like a Sony camera SD/CFexpress card."""
    if not root.exists() or not root.is_dir():
        return False

    # Check PRIVATE/M4ROOT (Sony XAVC S / HS / S-I video cards)
    private_dir = _find_child_ci(root, "PRIVATE")
    if private_dir and private_dir.is_dir():
        if _find_child_ci(private_dir, "M4ROOT") or _find_child_ci(private_dir, "SONY"):
            return True

    # Check DCIM/*MSDCF (Sony Alpha / Cybershot still & RAW photo folders)
    dcim_dir = _find_child_ci(root, "DCIM")
    if dcim_dir and dcim_dir.is_dir():
        try:
            for entry in dcim_dir.iterdir():
                if entry.is_dir() and "msdcf" in entry.name.lower():
                    return True
        except OSError:
            pass

    return False


def list_sony_sd_cards() -> list[DeviceInfo]:
    """Discover mounted external volumes that match Sony camera SD card layout."""
    cards: list[DeviceInfo] = []
    for drive in list_drives():
        if not drive.is_external:
            continue
        root = Path(drive.path)
        if is_sony_sd_card(root):
            cards.append(
                DeviceInfo(
                    udid=f"sd:{root}",
                    name=drive.name,
                    model="Sony Camera SD Card",
                    product_type="Sony SD",
                    ios_version="",
                    connection_type="SD Card",
                    source_type="sony_sd",
                    mount_path=str(root),
                    paired=True,
                )
            )
    return cards


def _make_media_file(root: Path, file_path: Path, folder: str, role: str) -> MediaFile | None:
    try:
        st = file_path.stat()
    except OSError:
        return None
    rel_posix = "/" + file_path.relative_to(root).as_posix()
    return MediaFile(
        remote_path=rel_posix,
        filename=file_path.name,
        folder=folder,
        size=int(st.st_size),
        mtime=float(st.st_mtime),
        extension=file_path.suffix.lower(),
        role=role,  # type: ignore[arg-type]
    )


class SonySdMediaSource:
    """MediaSource backed by a mounted Sony camera SD / CFexpress card."""

    def __init__(self, root_path: str | Path) -> None:
        self.root = Path(root_path).expanduser().resolve()
        if not self.root.exists() or not self.root.is_dir():
            raise FileNotFoundError(f"Sony SD card path not found: {self.root}")
        self.udid = f"sd:{self.root}"
        self.device_name = self.root.name or "Sony SD Card"

    def reconnect(self) -> None:
        if not self.root.exists():
            raise FileNotFoundError(f"Sony SD card was disconnected: {self.root}")

    def close(self) -> None:
        pass

    def scan_dcim(
        self,
        include_sidecars: bool = True,
        include_proxies: bool = False,
    ) -> ScanSummary:
        items: list[MediaItem] = []
        folders: list[str] = []
        sidecars_total = 0
        proxies_total = 0

        # 1. Scan DCIM/* (Photos + Sony .ARW RAW, pairing same-stem RAW+JPEG together)
        dcim_dir = _find_child_ci(self.root, "DCIM")
        if dcim_dir and dcim_dir.is_dir():
            for subdir in sorted(dcim_dir.iterdir(), key=lambda p: p.name.lower()):
                if subdir.name.startswith(".") or not subdir.is_dir():
                    continue
                folder_name = subdir.name
                buckets: dict[str, list[MediaFile]] = defaultdict(list)

                try:
                    children = sorted(subdir.iterdir(), key=lambda p: p.name.lower())
                except OSError:
                    continue

                for child in children:
                    if child.name.startswith(".") or not child.is_file():
                        continue
                    ext = child.suffix.lower()
                    if ext in SONY_RAW_EXTENSIONS:
                        role = "raw"
                    elif ext in SONY_PHOTO_EXTENSIONS:
                        role = "photo"
                    else:
                        continue
                    mf = _make_media_file(self.root, child, folder_name, role)
                    if mf is not None:
                        buckets[child.stem.upper()].append(mf)

                if buckets:
                    folders.append(folder_name)

                for _stem_upper, group in sorted(buckets.items()):
                    raws = [f for f in group if f.role == "raw"]
                    photos = [f for f in group if f.role == "photo"]

                    if raws:
                        # Standalone .ARW or RAW+JPEG pair -> grouped as raw_photo
                        paired = raws + photos
                        canonical_stem = Path(raws[0].filename).stem
                        items.append(
                            MediaItem(
                                id=f"{folder_name}/{canonical_stem}",
                                kind="raw_photo",
                                folder=folder_name,
                                stem=canonical_stem,
                                files=paired,
                                total_size=sum(f.size for f in paired),
                                mtime=raws[0].mtime or paired[0].mtime,
                            )
                        )
                    elif photos:
                        canonical_stem = Path(photos[0].filename).stem
                        items.append(
                            MediaItem(
                                id=f"{folder_name}/{canonical_stem}",
                                kind="photo",
                                folder=folder_name,
                                stem=canonical_stem,
                                files=photos,
                                total_size=sum(f.size for f in photos),
                                mtime=photos[0].mtime,
                            )
                        )

        # 2. Scan PRIVATE/M4ROOT/CLIP (XAVC S / HS / S-I videos + paired *M01.XML metadata)
        #    and optionally PRIVATE/M4ROOT/SUB (*S01.MP4 proxies)
        private_dir = _find_child_ci(self.root, "PRIVATE")
        m4root = _find_child_ci(private_dir, "M4ROOT") if private_dir else None
        clip_dir = _find_child_ci(m4root, "CLIP") if m4root else None
        sub_dir = _find_child_ci(m4root, "SUB") if m4root else None

        # Index proxies by parent clip stem (e.g. C0001S01.MP4 -> C0001)
        proxies_by_stem: dict[str, list[MediaFile]] = defaultdict(list)
        if sub_dir and sub_dir.is_dir():
            try:
                for child in sorted(sub_dir.iterdir(), key=lambda p: p.name.lower()):
                    if child.name.startswith(".") or not child.is_file():
                        continue
                    if child.suffix.lower() not in SONY_VIDEO_EXTENSIONS:
                        continue
                    proxies_total += 1
                    if include_proxies:
                        mf = _make_media_file(self.root, child, "CLIP", "proxy")
                        if mf is not None:
                            m = SONY_PROXY_RE.match(child.stem)
                            parent_stem = (m.group(1) if m else child.stem).upper()
                            proxies_by_stem[parent_stem].append(mf)
            except OSError:
                pass

        if clip_dir and clip_dir.is_dir():
            videos_by_stem: dict[str, list[MediaFile]] = defaultdict(list)
            xmls_by_stem: dict[str, list[MediaFile]] = defaultdict(list)

            try:
                children = sorted(clip_dir.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                children = []

            for child in children:
                if child.name.startswith(".") or not child.is_file():
                    continue
                ext = child.suffix.lower()
                if ext in SONY_VIDEO_EXTENSIONS:
                    mf = _make_media_file(self.root, child, "CLIP", "video")
                    if mf is not None:
                        videos_by_stem[child.stem.upper()].append(mf)
                elif ext == ".xml":
                    sidecars_total += 1
                    mf = _make_media_file(self.root, child, "CLIP", "sidecar")
                    if mf is not None:
                        m = SONY_XML_RE.match(child.stem)
                        parent_stem = (m.group(1) if m else child.stem).upper()
                        xmls_by_stem[parent_stem].append(mf)

            if videos_by_stem:
                folders.append("CLIP")

            for stem_upper, vids in sorted(videos_by_stem.items()):
                files = list(vids)
                if include_sidecars:
                    files.extend(xmls_by_stem.get(stem_upper, []))
                if include_proxies:
                    files.extend(proxies_by_stem.pop(stem_upper, []))
                canonical_stem = Path(vids[0].filename).stem
                items.append(
                    MediaItem(
                        id=f"CLIP/{canonical_stem}",
                        kind="video",
                        folder="CLIP",
                        stem=canonical_stem,
                        files=files,
                        total_size=sum(f.size for f in files),
                        mtime=vids[0].mtime,
                    )
                )

        # 3. Scan legacy PRIVATE/AVCHD/BDMV/STREAM (*.MTS / *.M2TS) if present
        avchd_dir = _find_child_ci(private_dir, "AVCHD") if private_dir else None
        bdmv_dir = _find_child_ci(avchd_dir, "BDMV") if avchd_dir else None
        stream_dir = _find_child_ci(bdmv_dir, "STREAM") if bdmv_dir else None
        if stream_dir and stream_dir.is_dir():
            avchd_found = False
            try:
                for child in sorted(stream_dir.iterdir(), key=lambda p: p.name.lower()):
                    if child.name.startswith(".") or not child.is_file():
                        continue
                    if child.suffix.lower() not in SONY_VIDEO_EXTENSIONS:
                        continue
                    mf = _make_media_file(self.root, child, "AVCHD", "video")
                    if mf is not None:
                        avchd_found = True
                        items.append(
                            MediaItem(
                                id=f"AVCHD/{child.stem}",
                                kind="video",
                                folder="AVCHD",
                                stem=child.stem,
                                files=[mf],
                                total_size=mf.size,
                                mtime=mf.mtime,
                            )
                        )
            except OSError:
                pass
            if avchd_found:
                folders.append("AVCHD")

        return ScanSummary(
            device_udid=self.udid,
            device_name=self.device_name,
            source_type="sony_sd",
            total_items=len(items),
            photos_count=sum(1 for it in items if it.kind == "photo"),
            live_photos_count=0,
            raw_photos_count=sum(1 for it in items if it.kind == "raw_photo"),
            videos_count=sum(1 for it in items if it.kind == "video"),
            sidecars_count=sidecars_total,
            proxies_count=proxies_total,
            total_bytes=sum(it.total_size for it in items),
            folders=folders,
            months=summarize_months(items),
            items=items,
        )

    def _resolve_remote_path(self, remote_path: str) -> Path:
        rel = remote_path.lstrip("/")
        candidate = (self.root / rel).resolve()
        # Ensure path stays inside the SD card mount
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError(f"Path escapes SD card root: {remote_path}")
        return candidate

    def stream_file(
        self,
        remote_path: str,
        write_chunk: Callable[[bytes], None],
        chunk_size: int = 4 * 1024 * 1024,
    ) -> int:
        src_path = self._resolve_remote_path(remote_path)
        written = 0
        with open(src_path, "rb") as fp:
            while True:
                chunk = fp.read(chunk_size)
                if not chunk:
                    break
                write_chunk(chunk)
                written += len(chunk)
        return written

    def delete_file(self, remote_path: str) -> None:
        src_path = self._resolve_remote_path(remote_path)
        src_path.unlink(missing_ok=True)
