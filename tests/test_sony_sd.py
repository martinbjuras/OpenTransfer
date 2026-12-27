"""Tests for Sony camera SD/CFexpress card detection, scanning, XML/proxy pairing, and backup."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from opentransfer.models import TransferOptions
from opentransfer.sony_sd import SonySdMediaSource, is_sony_sd_card
from opentransfer.transfer import TransferManager


def _build_mock_sony_card(root: Path) -> None:
    """Create a realistic Sony Alpha / FX SD card layout."""
    msdcf = root / "DCIM" / "100MSDCF"
    clip = root / "PRIVATE" / "M4ROOT" / "CLIP"
    sub = root / "PRIVATE" / "M4ROOT" / "SUB"
    msdcf.mkdir(parents=True)
    clip.mkdir(parents=True)
    sub.mkdir(parents=True)

    # RAW + JPG pair
    (msdcf / "DSC00001.ARW").write_bytes(b"sony-raw-bytes-1")
    (msdcf / "DSC00001.JPG").write_bytes(b"sony-jpg-bytes-1")
    # Standalone RAW
    (msdcf / "DSC00002.ARW").write_bytes(b"sony-raw-only")
    # Standalone JPG
    (msdcf / "DSC00003.JPG").write_bytes(b"sony-jpg-only")

    # XAVC S video + paired M01.XML sidecar + S01 proxy
    (clip / "C0001.MP4").write_bytes(b"sony-4k-video-stream")
    (clip / "C0001M01.XML").write_bytes(b"<NonRealTimeMeta>gyro+slog</NonRealTimeMeta>")
    (sub / "C0001S01.MP4").write_bytes(b"sony-proxy-720p")

    mtime = 1766000000.0
    for f in root.rglob("*"):
        if f.is_file():
            os.utime(f, (mtime, mtime))


def test_detect_and_scan_sony_sd_card(tmp_path: Path):
    card = tmp_path / "SONY_SD"
    card.mkdir()
    assert not is_sony_sd_card(card)

    _build_mock_sony_card(card)
    assert is_sony_sd_card(card)

    src = SonySdMediaSource(card)

    # Default: M01.XML sidecars included, proxies excluded
    summary = src.scan_dcim(include_sidecars=True, include_proxies=False)
    assert summary.source_type == "sony_sd"
    assert summary.raw_photos_count == 2  # DSC00001 (ARW+JPG) and DSC00002 (ARW)
    assert summary.photos_count == 1  # DSC00003 (JPG)
    assert summary.videos_count == 1  # C0001 (MP4 + M01.XML)
    assert summary.sidecars_count == 1
    assert summary.proxies_count == 1

    by_id = {it.id: it for it in summary.items}
    assert {f.filename for f in by_id["100MSDCF/DSC00001"].files} == {
        "DSC00001.ARW",
        "DSC00001.JPG",
    }
    assert {f.filename for f in by_id["CLIP/C0001"].files} == {
        "C0001.MP4",
        "C0001M01.XML",
    }

    # With proxies enabled
    summary_proxies = src.scan_dcim(include_sidecars=True, include_proxies=True)
    clip_item = {it.id: it for it in summary_proxies.items}["CLIP/C0001"]
    assert {f.filename for f in clip_item.files} == {
        "C0001.MP4",
        "C0001M01.XML",
        "C0001S01.MP4",
    }


def test_sony_sd_backup_keeps_xml_alongside_video_and_blocks_self_copy(tmp_path: Path):
    card = tmp_path / "SONY_SD"
    dest = tmp_path / "EXTERNAL_SSD"
    _build_mock_sony_card(card)

    manager = TransferManager()

    # Guard: cannot back up SD card into itself
    with pytest.raises(ValueError, match="cannot be inside the source SD card"):
        manager.start(
            TransferOptions(
                device_udid=f"sd:{card}",
                destination=str(card / "Backup"),
            )
        )

    # Full backup in date layout: C0001.MP4 and C0001M01.XML must land in the exact same folder
    manager.start(
        TransferOptions(
            device_udid=f"sd:{card}",
            destination=str(dest),
            folder_structure="date",
            include_sidecars=True,
            include_proxies=False,
        )
    )
    res = manager.wait_for_completion(timeout=10)
    assert res.status == "completed"
    assert res.completed_items == 4
    assert res.failed_items_count == 0

    mp4_matches = list(dest.rglob("C0001.MP4"))
    xml_matches = list(dest.rglob("C0001M01.XML"))
    assert len(mp4_matches) == 1
    assert len(xml_matches) == 1
    assert mp4_matches[0].parent == xml_matches[0].parent
    assert list(dest.rglob("C0001S01.MP4")) == []  # proxy excluded by default
    assert len(list(dest.rglob("DSC00001.ARW"))) == 1
    assert len(list(dest.rglob("DSC00001.JPG"))) == 1


def test_sony_sd_video_thumbnail_generation(tmp_path: Path):
    import subprocess
    from opentransfer.thumbnails import ThumbnailService, _find_ffmpeg

    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        pytest.skip("ffmpeg not available")

    card = tmp_path / "SONY_SD"
    clip_dir = card / "PRIVATE" / "M4ROOT" / "CLIP"
    clip_dir.mkdir(parents=True)
    vid_path = clip_dir / "C0001.MP4"

    # Generate a tiny 0.5s synthetic MP4 clip
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:d=0.5",
            "-c:v",
            "mpeg4",
            str(vid_path),
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip("ffmpeg could not synthesize test video")

    svc = ThumbnailService(cache_dir=tmp_path / "cache")
    st = vid_path.stat()
    jpeg = svc.get_thumbnail(
        udid=f"sd:{card}",
        remote_path="/PRIVATE/M4ROOT/CLIP/C0001.MP4",
        size=st.st_size,
        mtime=st.st_mtime,
    )
    assert jpeg is not None
    assert jpeg.startswith(b"\xff\xd8")
