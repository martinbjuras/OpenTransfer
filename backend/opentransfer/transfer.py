"""Fault-tolerant, resumable iPhone photo & video transfer engine."""

from __future__ import annotations

import logging
import os
import posixpath
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from .device import MediaSource, create_media_source, filter_media_items
from .models import FailedItem, MediaFile, MediaItem, TransferOptions, TransferProgress
from .storage import check_destination_writable

logger = logging.getLogger(__name__)


def resolve_item_destinations(
    item: MediaItem,
    destination: Path,
    folder_structure: str,
) -> list[tuple[MediaFile, Path]]:
    """Compute final destination paths for all files in a MediaItem, keeping Live Photo pairs together."""
    if folder_structure == "dcim":
        target_dir = destination / item.folder
    elif folder_structure == "date":
        if item.mtime and item.mtime > 0:
            dt = datetime.fromtimestamp(item.mtime)
            target_dir = destination / f"{dt.year:04d}" / f"{dt.year:04d}-{dt.month:02d}"
        else:
            target_dir = destination / "Unknown-Date"
    else:
        target_dir = destination

    # Check if any file in this item would collide with a DIFFERENT-size file already there
    # (e.g. IMG_0001.HEIC from 100APPLE vs 101APPLE in flat or date mode).
    # If so, disambiguate the entire item consistently using its DCIM folder name so Live Photo pairs stay paired.
    needs_prefix = False
    if folder_structure != "dcim":
        for mf in item.files:
            candidate = target_dir / mf.filename
            if candidate.exists():
                try:
                    if candidate.stat().st_size != mf.size:
                        needs_prefix = True
                        break
                except OSError:
                    pass

    pairs: list[tuple[MediaFile, Path]] = []
    for mf in item.files:
        if needs_prefix:
            stem, ext = posixpath.splitext(mf.filename)
            out_name = f"{stem}_{item.folder}{ext}"
        else:
            out_name = mf.filename
        pairs.append((mf, target_dir / out_name))

    return pairs


class TransferManager:
    """Coordinates a single active backup job with live progress, pause/resume, cancel, and retry."""

    def __init__(
        self,
        source_factory: Callable[[str], MediaSource] | None = None,
    ) -> None:
        self._source_factory = source_factory or create_media_source
        self._lock = threading.Lock()
        self._progress = TransferProgress(job_id="", status="idle")
        self._thread: threading.Thread | None = None
        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = not paused
        self._subscribers: list[Callable[[TransferProgress], None]] = []
        # Items verified on disk during the last job that have not yet been deleted from source:
        # list of (item_id, [(remote_path, local_final_path, expected_size), ...])
        self._verified_undeleted: list[tuple[str, list[tuple[str, Path, int]]]] = []

    def get_progress(self) -> TransferProgress:
        with self._lock:
            return self._progress.model_copy(deep=True)

    def is_active(self) -> bool:
        with self._lock:
            return self._progress.status in ("scanning", "running", "paused")

    def subscribe(self, callback: Callable[[TransferProgress], None]) -> Callable[[], None]:
        with self._lock:
            self._subscribers.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)

        return unsubscribe

    def _emit(self) -> None:
        with self._lock:
            snapshot = self._progress.model_copy(deep=True)
            subs = list(self._subscribers)
        for cb in subs:
            try:
                cb(snapshot)
            except Exception:
                pass

    def _update(self, **kwargs: object) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self._progress, k, v)
        self._emit()

    def pause(self) -> TransferProgress:
        if self.is_active():
            self._pause_event.clear()
            self._update(status="paused", message="Transfer paused")
        return self.get_progress()

    def resume(self) -> TransferProgress:
        with self._lock:
            is_paused = self._progress.status == "paused"
        if is_paused:
            self._pause_event.set()
            self._update(status="running", message="Resuming transfer...")
        return self.get_progress()

    def cancel(self) -> TransferProgress:
        if self.is_active():
            self._cancel_event.set()
            self._pause_event.set()
            self._update(message="Cancelling after current chunk...")
        return self.get_progress()

    def start(self, options: TransferOptions) -> TransferProgress:
        if self.is_active():
            raise RuntimeError("A transfer is already in progress.")

        writable, err, _ = check_destination_writable(options.destination)
        if not writable:
            raise ValueError(f"Destination is not writable: {err}")

        # Prevent backing up a Sony SD card directly onto itself
        if options.device_udid.startswith("sd:"):
            src_root = Path(options.device_udid[3:]).expanduser().resolve()
            dst_root = Path(options.destination).expanduser().resolve()
            if dst_root == src_root or src_root in dst_root.parents:
                raise ValueError("Destination cannot be inside the source SD card.")

        job_id = uuid.uuid4().hex[:12]
        self._cancel_event.clear()
        self._pause_event.set()

        with self._lock:
            self._verified_undeleted = []
            self._progress = TransferProgress(
                job_id=job_id,
                status="scanning",
                device_udid=options.device_udid,
                destination=str(Path(options.destination).expanduser().resolve()),
                started_at=time.time(),
                message="Connecting to device and scanning media...",
            )
        self._emit()

        self._thread = threading.Thread(
            target=self._run_job,
            args=(options,),
            name=f"opentransfer-job-{job_id}",
            daemon=True,
        )
        self._thread.start()
        return self.get_progress()

    def wait_for_completion(self, timeout: float | None = None) -> TransferProgress:
        """Block until the background transfer thread finishes (useful for tests/CLI)."""
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        return self.get_progress()

    def delete_verified_from_last_job(self) -> TransferProgress:
        """Re-verify every backed-up item on disk and safely delete verified items from the source."""
        if self.is_active():
            raise RuntimeError("Cannot delete while a transfer is in progress.")

        with self._lock:
            udid = self._progress.device_udid
            pending = list(self._verified_undeleted)

        if not udid or not pending:
            return self.get_progress()

        source: MediaSource | None = None
        deleted_now = 0
        remaining: list[tuple[str, list[tuple[str, Path, int]]]] = []

        try:
            source = self._source_factory(udid)
            for item_id, files_info in pending:
                # Re-verify EVERY file in the item on disk before deleting anything from source
                all_verified = all(
                    local_path.is_file() and local_path.stat().st_size == expected_size
                    for _rpath, local_path, expected_size in files_info
                )
                if not all_verified:
                    logger.warning(
                        "Skipping delete for %s: destination verification failed.", item_id
                    )
                    remaining.append((item_id, files_info))
                    continue

                item_ok = True
                for rpath, _local_path, _expected_size in files_info:
                    try:
                        source.delete_file(rpath)
                    except Exception as exc:
                        item_ok = False
                        logger.warning("Failed to delete %s from source: %s", rpath, exc)

                if item_ok:
                    deleted_now += 1
                else:
                    remaining.append((item_id, files_info))
        finally:
            if source is not None:
                try:
                    source.close()
                except Exception:
                    pass

        with self._lock:
            self._verified_undeleted = remaining
            self._progress.deleted_items += deleted_now
            self._progress.verified_undeleted_count = len(remaining)
            self._progress.message = (
                f"Verified on disk and deleted {deleted_now} item(s) from source."
                if len(remaining) == 0
                else f"Deleted {deleted_now} item(s); {len(remaining)} item(s) could not be verified or deleted."
            )
        self._emit()
        return self.get_progress()

    def _run_job(self, options: TransferOptions) -> None:
        source: MediaSource | None = None
        dest_root = Path(options.destination).expanduser().resolve()
        start_wall = time.time()
        session_downloaded_bytes = 0
        last_speed_emit = 0.0

        try:
            source = self._source_factory(options.device_udid)
            summary = source.scan_dcim(
                include_sidecars=options.include_sidecars,
                include_proxies=options.include_proxies,
            )
            items = filter_media_items(
                summary.items,
                selected_months=options.selected_months,
                date_from=options.date_from,
                date_to=options.date_to,
                only_item_ids=options.only_item_ids,
                media_types=options.media_types,
            )

            total_bytes = sum(it.total_size for it in items)
            self._update(
                status="running",
                total_items=len(items),
                total_bytes=total_bytes,
                message=f"Backing up {len(items)} items from {summary.device_name}...",
            )

            for item in items:
                if self._cancel_event.is_set():
                    self._update(
                        status="cancelled",
                        finished_at=time.time(),
                        current_item="",
                        current_file="",
                        message="Transfer cancelled by user.",
                    )
                    return

                # Block here if paused
                while not self._pause_event.is_set():
                    if self._cancel_event.is_set():
                        self._update(
                            status="cancelled",
                            finished_at=time.time(),
                            current_item="",
                            current_file="",
                            message="Transfer cancelled by user.",
                        )
                        return
                    time.sleep(0.15)

                file_pairs = resolve_item_destinations(item, dest_root, options.folder_structure)
                self._update(current_item=item.id)

                item_all_skipped = True
                item_failed = False
                verified_remote_paths: list[str] = []

                for mf, final_path in file_pairs:
                    if self._cancel_event.is_set():
                        self._update(
                            status="cancelled",
                            finished_at=time.time(),
                            current_item="",
                            current_file="",
                            message="Transfer cancelled by user.",
                        )
                        return

                    # Check if already present with exact matching size
                    if options.skip_existing and final_path.exists():
                        try:
                            if final_path.stat().st_size == mf.size:
                                with self._lock:
                                    self._progress.transferred_bytes += mf.size
                                verified_remote_paths.append(mf.remote_path)
                                continue
                        except OSError:
                            pass

                    item_all_skipped = False
                    self._update(current_file=mf.filename)

                    def on_chunk_bytes(nbytes: int) -> None:
                        nonlocal session_downloaded_bytes, last_speed_emit
                        session_downloaded_bytes += nbytes
                        now = time.time()
                        elapsed = max(now - start_wall, 0.001)
                        speed = session_downloaded_bytes / elapsed
                        with self._lock:
                            self._progress.transferred_bytes += nbytes
                            self._progress.speed_bps = speed
                            remaining = max(
                                self._progress.total_bytes - self._progress.transferred_bytes,
                                0,
                            )
                            self._progress.eta_seconds = (
                                remaining / speed if speed > 1.0 else None
                            )
                        if now - last_speed_emit >= 0.2:
                            last_speed_emit = now
                            self._emit()

                    success, error_msg, attempts = self._transfer_single_file(
                        source=source,
                        media_file=mf,
                        final_path=final_path,
                        max_retries=options.max_retries,
                        on_progress=on_chunk_bytes,
                    )

                    if success:
                        verified_remote_paths.append(mf.remote_path)
                    else:
                        item_failed = True
                        with self._lock:
                            self._progress.failed_items.append(
                                FailedItem(
                                    item_id=item.id,
                                    remote_path=mf.remote_path,
                                    filename=mf.filename,
                                    error=error_msg or "Unknown transfer error",
                                    attempts=attempts,
                                )
                            )
                        self._emit()

                if item_failed:
                    with self._lock:
                        self._progress.failed_items_count += 1
                    self._emit()
                else:
                    if item_all_skipped:
                        with self._lock:
                            self._progress.skipped_items += 1
                    else:
                        with self._lock:
                            self._progress.completed_items += 1

                    # Optional verified delete: ONLY if every file in the item (including Live Photo / RAW+JPG / Video+XML pair)
                    # is verified on disk with exact size match.
                    item_deleted = False
                    if options.delete_after_verify and len(verified_remote_paths) == len(file_pairs):
                        all_verified_on_disk = all(
                            fp.exists() and fp.stat().st_size == mf.size
                            for mf, fp in file_pairs
                        )
                        if all_verified_on_disk:
                            deleted_ok = True
                            for rpath in verified_remote_paths:
                                try:
                                    source.delete_file(rpath)
                                except Exception as del_exc:
                                    deleted_ok = False
                                    logger.warning("Failed to delete %s from source: %s", rpath, del_exc)
                            if deleted_ok:
                                item_deleted = True
                                with self._lock:
                                    self._progress.deleted_items += 1

                    # Track verified items that remain on source so the user can delete them after reviewing
                    if not item_deleted and len(verified_remote_paths) == len(file_pairs):
                        with self._lock:
                            self._verified_undeleted.append(
                                (
                                    item.id,
                                    [(mf.remote_path, fp, mf.size) for mf, fp in file_pairs],
                                )
                            )
                            self._progress.verified_undeleted_count = len(self._verified_undeleted)
                    self._emit()

            with self._lock:
                has_failures = self._progress.failed_items_count > 0
                final_status = "completed_with_errors" if has_failures else "completed"
                msg = (
                    f"Backup finished with {self._progress.failed_items_count} failed item(s). "
                    "You can retry only the failed items."
                    if has_failures
                    else "Backup completed successfully!"
                )
            self._update(
                status=final_status,
                finished_at=time.time(),
                current_item="",
                current_file="",
                eta_seconds=0.0,
                message=msg,
            )

        except Exception as exc:
            logger.exception("Transfer job failed unexpectedly")
            self._update(
                status="error",
                finished_at=time.time(),
                current_item="",
                current_file="",
                message=f"Transfer error: {exc}",
            )
        finally:
            if source is not None:
                try:
                    source.close()
                except Exception:
                    pass

    def _transfer_single_file(
        self,
        source: MediaSource,
        media_file: MediaFile,
        final_path: Path,
        max_retries: int,
        on_progress: Callable[[int], None],
    ) -> tuple[bool, str | None, int]:
        """Transfer one file atomically via a .part temp file with retries and size verification."""
        final_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = final_path.with_name(f".{final_path.name}.opentransfer.part")
        last_error: str | None = None
        total_attempts = max_retries + 1

        for attempt in range(1, total_attempts + 1):
            if self._cancel_event.is_set():
                part_path.unlink(missing_ok=True)
                return False, "Cancelled", attempt

            attempt_written = 0
            try:
                part_path.unlink(missing_ok=True)
                with open(part_path, "wb") as out_fp:
                    def write_chunk(chunk: bytes) -> None:
                        nonlocal attempt_written
                        if self._cancel_event.is_set():
                            raise InterruptedError("Cancelled")
                        out_fp.write(chunk)
                        n = len(chunk)
                        attempt_written += n
                        on_progress(n)

                    streamed = source.stream_file(media_file.remote_path, write_chunk)
                    out_fp.flush()

                actual_size = part_path.stat().st_size
                if actual_size != media_file.size or streamed != media_file.size:
                    raise IOError(
                        f"Size mismatch for {media_file.filename}: "
                        f"expected {media_file.size} bytes, got {actual_size} bytes"
                    )

                # Preserve original capture/modification timestamp
                if media_file.mtime and media_file.mtime > 0:
                    try:
                        os.utime(part_path, (media_file.mtime, media_file.mtime))
                    except OSError:
                        pass

                # Atomic move to final destination
                part_path.replace(final_path)
                return True, None, attempt

            except InterruptedError:
                part_path.unlink(missing_ok=True)
                # Roll back partial bytes from progress counter
                with self._lock:
                    self._progress.transferred_bytes = max(
                        0, self._progress.transferred_bytes - attempt_written
                    )
                return False, "Cancelled", attempt

            except Exception as exc:
                last_error = str(exc)
                part_path.unlink(missing_ok=True)
                with self._lock:
                    self._progress.transferred_bytes = max(
                        0, self._progress.transferred_bytes - attempt_written
                    )
                logger.warning(
                    "Attempt %d/%d failed for %s: %s",
                    attempt,
                    total_attempts,
                    media_file.remote_path,
                    exc,
                )
                if attempt < total_attempts:
                    backoff = min(0.5 * (2 ** (attempt - 1)), 4.0)
                    time.sleep(backoff)
                    try:
                        source.reconnect()
                    except Exception as reconn_exc:
                        logger.warning("AFC reconnect failed: %s", reconn_exc)

        return False, last_error, total_attempts
