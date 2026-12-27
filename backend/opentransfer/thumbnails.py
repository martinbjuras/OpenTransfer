"""Disk-cached, AFC-serialized thumbnail generator for the paginated Media Viewer."""

from __future__ import annotations

import hashlib
import io
import logging
import platform
import posixpath
import subprocess
import tempfile
import threading
from pathlib import Path

from .device import AfcMediaSource, PHOTO_EXTENSIONS

logger = logging.getLogger(__name__)

# Never pull giant files over USB just to render a 320px thumbnail
MAX_THUMB_SOURCE_BYTES = 35 * 1024 * 1024
MAX_SD_THUMB_SOURCE_BYTES = 120 * 1024 * 1024
THUMB_MAX_DIM = 320

SIPS_EXTENSIONS = {".heic", ".heif", ".hif", ".dng", ".raw", ".arw"}
THUMB_PHOTO_EXTENSIONS = PHOTO_EXTENSIONS | {".arw", ".hif"}


def _render_jpeg_thumbnail(raw_bytes: bytes, ext: str) -> bytes | None:
    """Convert raw image bytes to a small 320px JPEG thumbnail."""
    ext_lower = ext.lower()

    # Fast path on macOS for HEIC/HEIF/DNG using built-in `sips`
    if ext_lower in SIPS_EXTENSIONS and platform.system() == "Darwin":
        try:
            with tempfile.TemporaryDirectory(prefix="ot-sips-") as tmpdir:
                src = Path(tmpdir) / f"src{ext_lower}"
                dst = Path(tmpdir) / "thumb.jpg"
                src.write_bytes(raw_bytes)
                proc = subprocess.run(
                    [
                        "/usr/bin/sips",
                        "-s",
                        "format",
                        "jpeg",
                        "-s",
                        "formatOptions",
                        "72",
                        "-Z",
                        str(THUMB_MAX_DIM),
                        str(src),
                        "--out",
                        str(dst),
                    ],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                if proc.returncode == 0 and dst.is_file():
                    return dst.read_bytes()
        except Exception as exc:
            logger.debug("sips thumbnail failed for %s: %s", ext_lower, exc)
            return None

    # Cross-platform Pillow path (JPG, PNG, WEBP, GIF, TIFF, or HEIC if pillow-heif is installed)
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.thumbnail((THUMB_MAX_DIM, THUMB_MAX_DIM))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=75, optimize=True)
            return buf.getvalue()
    except Exception as exc:
        logger.debug("Pillow thumbnail failed for %s: %s", ext_lower, exc)
        return None


class ThumbnailService:
    """Generates and caches small JPEG thumbnails without saturating USB/AFC."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._cache_dir = cache_dir or (Path(tempfile.gettempdir()) / "opentransfer-thumb-cache")
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._sources: dict[str, AfcMediaSource] = {}

    def _cache_path(self, udid: str, remote_path: str, size: int, mtime: float) -> Path:
        key = f"{udid}|{remote_path}|{size}|{int(mtime)}".encode("utf-8")
        digest = hashlib.sha256(key).hexdigest()[:24]
        return self._cache_dir / f"{digest}.jpg"

    def _get_source(self, udid: str) -> AfcMediaSource:
        src = self._sources.get(udid)
        if src is None:
            src = AfcMediaSource(udid)
            self._sources[udid] = src
        return src

    def close_device(self, udid: str) -> None:
        with self._lock:
            src = self._sources.pop(udid, None)
            if src is not None:
                try:
                    src.close()
                except Exception:
                    pass

    def get_thumbnail(
        self,
        udid: str,
        remote_path: str,
        size: int = 0,
        mtime: float = 0.0,
    ) -> bytes | None:
        _, ext = posixpath.splitext(remote_path)
        if ext.lower() not in THUMB_PHOTO_EXTENSIONS:
            return None

        is_sd = udid.startswith("sd:")
        max_bytes = MAX_SD_THUMB_SOURCE_BYTES if is_sd else MAX_THUMB_SOURCE_BYTES
        if size > max_bytes:
            return None

        cache_file = self._cache_path(udid, remote_path, size, mtime)
        if cache_file.is_file():
            try:
                return cache_file.read_bytes()
            except OSError:
                pass

        if is_sd:
            from .sony_sd import SonySdMediaSource

            try:
                sd_src = SonySdMediaSource(udid[3:])
                local_file = sd_src._resolve_remote_path(remote_path)
                raw = local_file.read_bytes()
            except Exception as exc:
                logger.warning("Thumbnail SD read failed for %s: %s", remote_path, exc)
                return None
        else:
            # Serialize AFC reads so concurrent browser image requests don't fight over usbmuxd
            with self._lock:
                if cache_file.is_file():
                    try:
                        return cache_file.read_bytes()
                    except OSError:
                        pass

                chunks: list[bytes] = []
                try:
                    src = self._get_source(udid)
                    src.stream_file(remote_path, chunks.append)
                except Exception:
                    # Reconnect once in case the idle AFC session timed out
                    try:
                        src = self._get_source(udid)
                        src.reconnect()
                        chunks.clear()
                        src.stream_file(remote_path, chunks.append)
                    except Exception as exc:
                        logger.warning("Thumbnail AFC read failed for %s: %s", remote_path, exc)
                        self.close_device(udid)
                        return None
            raw = b"".join(chunks)

        if not raw:
            return None

        jpeg = _render_jpeg_thumbnail(raw, ext)
        if jpeg:
            try:
                cache_file.write_bytes(jpeg)
            except OSError:
                pass
        return jpeg
