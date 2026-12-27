"""Tests for the resilient, resumable transfer engine."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from opentransfer.device import group_dcim_files
from opentransfer.models import ScanSummary, TransferOptions
from opentransfer.transfer import TransferManager


class FakeMediaSource:
    """In-memory mock iPhone AFC source for deterministic reliability tests."""

    def __init__(
        self,
        files: dict[str, tuple[bytes, float]],
        fail_times: dict[str, int] | None = None,
    ) -> None:
        self.udid = "FAKE-UDID-001"
        self.device_name = "Test iPhone"
        self.files = dict(files)
        # remote_path -> number of times stream_file should raise before succeeding (-1 = always fail)
        self.fail_times = dict(fail_times or {})
        self.attempts: dict[str, int] = {}
        self.deleted: list[str] = []
        self.reconnects = 0

    def scan_dcim(
        self,
        include_sidecars: bool = False,
        include_proxies: bool = False,
    ) -> ScanSummary:
        raw = []
        folders = set()
        for remote_path, (data, mtime) in self.files.items():
            # /DCIM/100APPLE/IMG_0001.HEIC
            parts = remote_path.strip("/").split("/")
            folder, filename = parts[1], parts[2]
            folders.add(folder)
            raw.append(
                {
                    "remote_path": remote_path,
                    "filename": filename,
                    "folder": folder,
                    "size": len(data),
                    "mtime": mtime,
                }
            )
        items, sidecars = group_dcim_files(raw, include_sidecars=include_sidecars)
        return ScanSummary(
            device_udid=self.udid,
            device_name=self.device_name,
            total_items=len(items),
            photos_count=sum(1 for i in items if i.kind == "photo"),
            live_photos_count=sum(1 for i in items if i.kind == "live_photo"),
            videos_count=sum(1 for i in items if i.kind == "video"),
            sidecars_count=sidecars,
            total_bytes=sum(i.total_size for i in items),
            folders=sorted(folders),
            items=items,
        )

    def stream_file(
        self,
        remote_path: str,
        write_chunk: Callable[[bytes], None],
        chunk_size: int = 1024 * 1024,
    ) -> int:
        self.attempts[remote_path] = self.attempts.get(remote_path, 0) + 1
        fail_limit = self.fail_times.get(remote_path, 0)
        if fail_limit < 0 or self.attempts[remote_path] <= fail_limit:
            raise ConnectionError(f"Simulated USB drop on {remote_path}")

        data, _ = self.files[remote_path]
        written = 0
        for i in range(0, len(data), chunk_size):
            chunk = data[i : i + chunk_size]
            write_chunk(chunk)
            written += len(chunk)
        return written

    def delete_file(self, remote_path: str) -> None:
        self.deleted.append(remote_path)
        self.files.pop(remote_path, None)

    def reconnect(self) -> None:
        self.reconnects += 1

    def close(self) -> None:
        pass


def test_backup_preserves_live_photos_timestamps_and_skips_existing(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        {
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"heic-image-bytes", mtime),
            "/DCIM/100APPLE/IMG_0001.MOV": (b"live-photo-video-bytes", mtime),
            "/DCIM/100APPLE/IMG_0002.MP4": (b"4k-video-bytes" * 100, mtime + 60),
        }
    )
    manager = TransferManager(source_factory=lambda _: source)

    opts = TransferOptions(
        device_udid=source.udid,
        destination=str(tmp_path),
        folder_structure="dcim",
        skip_existing=True,
    )
    manager.start(opts)
    result = manager.wait_for_completion(timeout=10)

    assert result.status == "completed"
    assert result.completed_items == 2
    assert result.skipped_items == 0
    assert result.failed_items_count == 0

    heic_out = tmp_path / "100APPLE" / "IMG_0001.HEIC"
    mov_out = tmp_path / "100APPLE" / "IMG_0001.MOV"
    mp4_out = tmp_path / "100APPLE" / "IMG_0002.MP4"
    assert heic_out.read_bytes() == b"heic-image-bytes"
    assert mov_out.read_bytes() == b"live-photo-video-bytes"
    assert mp4_out.read_bytes() == b"4k-video-bytes" * 100
    assert int(heic_out.stat().st_mtime) == int(mtime)

    # Re-run: everything should be skipped without re-downloading
    source.attempts.clear()
    manager.start(opts)
    res2 = manager.wait_for_completion(timeout=10)
    assert res2.status == "completed"
    assert res2.completed_items == 0
    assert res2.skipped_items == 2
    assert source.attempts == {}


def test_fault_tolerance_continues_past_bad_file_and_recovers_transient(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        files={
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"good-1", mtime),
            "/DCIM/100APPLE/IMG_0002.MOV": (b"always-broken", mtime),
            "/DCIM/100APPLE/IMG_0003.JPG": (b"flaky-once-then-ok", mtime),
        },
        fail_times={
            "/DCIM/100APPLE/IMG_0002.MOV": -1,  # always fails
            "/DCIM/100APPLE/IMG_0003.JPG": 1,  # fails once, succeeds on retry
        },
    )
    manager = TransferManager(source_factory=lambda _: source)
    opts = TransferOptions(
        device_udid=source.udid,
        destination=str(tmp_path),
        max_retries=1,
    )
    manager.start(opts)
    result = manager.wait_for_completion(timeout=15)

    assert result.status == "completed_with_errors"
    assert result.completed_items == 2
    assert result.failed_items_count == 1
    assert len(result.failed_items) == 1
    assert result.failed_items[0].item_id == "100APPLE/IMG_0002"
    assert source.reconnects >= 2

    # Good and recovered files exist; no leftover .part files
    assert (tmp_path / "100APPLE" / "IMG_0001.HEIC").read_bytes() == b"good-1"
    assert (tmp_path / "100APPLE" / "IMG_0003.JPG").read_bytes() == b"flaky-once-then-ok"
    assert not (tmp_path / "100APPLE" / "IMG_0002.MOV").exists()
    assert list(tmp_path.rglob("*.part")) == []

    # Fix the broken file and retry only the failed item
    source.fail_times["/DCIM/100APPLE/IMG_0002.MOV"] = 0
    retry_opts = opts.model_copy(update={"only_item_ids": ["100APPLE/IMG_0002"]})
    manager.start(retry_opts)
    retry_res = manager.wait_for_completion(timeout=10)
    assert retry_res.status == "completed"
    assert retry_res.completed_items == 1
    assert (tmp_path / "100APPLE" / "IMG_0002.MOV").read_bytes() == b"always-broken"


def test_verified_delete_never_deletes_partial_live_photo(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        files={
            # Live photo where MOV fails: neither HEIC nor MOV may be deleted
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"live-heic", mtime),
            "/DCIM/100APPLE/IMG_0001.MOV": (b"live-mov-broken", mtime),
            # Standalone photo that succeeds: should be deleted after verification
            "/DCIM/100APPLE/IMG_0002.JPG": (b"standalone-ok", mtime),
        },
        fail_times={"/DCIM/100APPLE/IMG_0001.MOV": -1},
    )
    manager = TransferManager(source_factory=lambda _: source)
    opts = TransferOptions(
        device_udid=source.udid,
        destination=str(tmp_path),
        delete_after_verify=True,
        max_retries=0,
    )
    manager.start(opts)
    result = manager.wait_for_completion(timeout=10)

    assert result.status == "completed_with_errors"
    assert result.deleted_items == 1
    assert source.deleted == ["/DCIM/100APPLE/IMG_0002.JPG"]
    # Neither half of the incomplete Live Photo was deleted
    assert "/DCIM/100APPLE/IMG_0001.HEIC" in source.files
    assert "/DCIM/100APPLE/IMG_0001.MOV" in source.files


def test_date_and_flat_folder_structures_disambiguate_collisions(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        files={
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"aaa", mtime),
            "/DCIM/101APPLE/IMG_0001.HEIC": (b"bbbbbb", mtime),
        }
    )
    manager = TransferManager(source_factory=lambda _: source)
    opts = TransferOptions(
        device_udid=source.udid,
        destination=str(tmp_path),
        folder_structure="flat",
    )
    manager.start(opts)
    result = manager.wait_for_completion(timeout=10)
    assert result.status == "completed"
    assert (tmp_path / "IMG_0001.HEIC").read_bytes() == b"aaa"
    assert (tmp_path / "IMG_0001_101APPLE.HEIC").read_bytes() == b"bbbbbb"


def test_transfer_selected_months_and_date_range(tmp_path: Path):
    from datetime import datetime

    ts_aug = datetime(2026, 8, 12, 10, 0, 0).timestamp()
    ts_nov = datetime(2026, 11, 20, 10, 0, 0).timestamp()
    ts_dec = datetime(2026, 12, 15, 10, 0, 0).timestamp()

    source = FakeMediaSource(
        files={
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"aug-photo", ts_aug),
            "/DCIM/100APPLE/IMG_0001.MOV": (b"aug-live-mov", ts_aug),
            "/DCIM/100APPLE/IMG_0002.JPG": (b"nov-photo", ts_nov),
            "/DCIM/100APPLE/IMG_0003.MP4": (b"dec-video", ts_dec),
        }
    )
    manager = TransferManager(source_factory=lambda _: source)

    # Back up only August 2026 (Live Photo pair)
    dest_aug = tmp_path / "aug"
    manager.start(
        TransferOptions(
            device_udid=source.udid,
            destination=str(dest_aug),
            selected_months=["2026-08"],
        )
    )
    res_aug = manager.wait_for_completion(timeout=10)
    assert res_aug.status == "completed"
    assert res_aug.completed_items == 1
    assert (dest_aug / "100APPLE" / "IMG_0001.HEIC").read_bytes() == b"aug-photo"
    assert (dest_aug / "100APPLE" / "IMG_0001.MOV").read_bytes() == b"aug-live-mov"
    assert not (dest_aug / "100APPLE" / "IMG_0002.JPG").exists()
    assert not (dest_aug / "100APPLE" / "IMG_0003.MP4").exists()

    # Back up custom date range covering Nov 1 to Nov 30
    dest_nov = tmp_path / "nov"
    manager.start(
        TransferOptions(
            device_udid=source.udid,
            destination=str(dest_nov),
            date_from="2026-11-01",
            date_to="2026-11-30",
        )
    )
    res_nov = manager.wait_for_completion(timeout=10)
    assert res_nov.status == "completed"
    assert res_nov.completed_items == 1
    assert (dest_nov / "100APPLE" / "IMG_0002.JPG").read_bytes() == b"nov-photo"
    assert not (dest_nov / "100APPLE" / "IMG_0001.HEIC").exists()
    assert not (dest_nov / "100APPLE" / "IMG_0003.MP4").exists()


def test_transfer_filtered_by_media_types(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        files={
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"live-heic", mtime),
            "/DCIM/100APPLE/IMG_0001.MOV": (b"live-mov", mtime),
            "/DCIM/100APPLE/IMG_0002.JPG": (b"still-photo", mtime),
            "/DCIM/100APPLE/IMG_0003.MP4": (b"standalone-video", mtime),
        }
    )
    manager = TransferManager(source_factory=lambda _: source)

    # Videos only
    dest_vid = tmp_path / "videos"
    manager.start(
        TransferOptions(
            device_udid=source.udid,
            destination=str(dest_vid),
            media_types=["video"],
        )
    )
    res_vid = manager.wait_for_completion(timeout=10)
    assert res_vid.status == "completed"
    assert res_vid.completed_items == 1
    assert (dest_vid / "100APPLE" / "IMG_0003.MP4").read_bytes() == b"standalone-video"
    assert not (dest_vid / "100APPLE" / "IMG_0001.HEIC").exists()
    assert not (dest_vid / "100APPLE" / "IMG_0002.JPG").exists()

    # Live Photos only (both HEIC + MOV must transfer together)
    dest_live = tmp_path / "live"
    manager.start(
        TransferOptions(
            device_udid=source.udid,
            destination=str(dest_live),
            media_types=["live_photo"],
        )
    )
    res_live = manager.wait_for_completion(timeout=10)
    assert res_live.status == "completed"
    assert res_live.completed_items == 1
    assert (dest_live / "100APPLE" / "IMG_0001.HEIC").read_bytes() == b"live-heic"
    assert (dest_live / "100APPLE" / "IMG_0001.MOV").read_bytes() == b"live-mov"
    assert not (dest_live / "100APPLE" / "IMG_0002.JPG").exists()


def test_post_backup_verify_and_delete_protects_missing_destination(tmp_path: Path):
    mtime = 1700000000.0
    source = FakeMediaSource(
        files={
            "/DCIM/100APPLE/IMG_0001.HEIC": (b"live-heic", mtime),
            "/DCIM/100APPLE/IMG_0001.MOV": (b"live-mov", mtime),
            "/DCIM/100APPLE/IMG_0002.JPG": (b"still-photo", mtime),
        }
    )
    manager = TransferManager(source_factory=lambda _: source)

    # First back up WITHOUT auto-delete
    manager.start(
        TransferOptions(
            device_udid=source.udid,
            destination=str(tmp_path),
            delete_after_verify=False,
        )
    )
    res = manager.wait_for_completion(timeout=10)
    assert res.status == "completed"
    assert res.deleted_items == 0
    assert res.verified_undeleted_count == 2

    # Simulate user accidentally deleting one half of the Live Photo on destination before clicking delete
    (tmp_path / "100APPLE" / "IMG_0001.MOV").unlink()

    # Now invoke post-backup verify & delete:
    # IMG_0002.JPG is intact -> deleted from source
    # IMG_0001 (Live Photo) is missing its MOV on disk -> NEITHER half deleted from source!
    after = manager.delete_verified_from_last_job()
    assert after.deleted_items == 1
    assert after.verified_undeleted_count == 1
    assert source.deleted == ["/DCIM/100APPLE/IMG_0002.JPG"]
    assert "/DCIM/100APPLE/IMG_0001.HEIC" in source.files
    assert "/DCIM/100APPLE/IMG_0001.MOV" in source.files
