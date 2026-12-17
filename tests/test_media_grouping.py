"""Tests for DCIM media grouping, Live Photo pairing, and timestamp normalization."""

from datetime import datetime, timezone

from opentransfer.device import (
    filter_media_items,
    group_dcim_files,
    normalize_afc_mtime,
    summarize_months,
)


def test_group_live_photo_and_standalone_media():
    raw = [
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.HEIC",
            "filename": "IMG_0001.HEIC",
            "folder": "100APPLE",
            "size": 2_400_000,
            "mtime": 1700000000.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.MOV",
            "filename": "IMG_0001.MOV",
            "folder": "100APPLE",
            "size": 3_100_000,
            "mtime": 1700000000.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.AAE",
            "filename": "IMG_0001.AAE",
            "folder": "100APPLE",
            "size": 1200,
            "mtime": 1700000000.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0002.JPG",
            "filename": "IMG_0002.JPG",
            "folder": "100APPLE",
            "size": 1_500_000,
            "mtime": 1700000100.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0003.MOV",
            "filename": "IMG_0003.MOV",
            "folder": "100APPLE",
            "size": 45_000_000,
            "mtime": 1700000200.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/.DS_Store",
            "filename": ".DS_Store",
            "folder": "100APPLE",
            "size": 6148,
            "mtime": 1700000300.0,
        },
    ]

    items, sidecars_count = group_dcim_files(raw, include_sidecars=False)
    assert sidecars_count == 1
    assert len(items) == 3

    by_id = {it.id: it for it in items}
    live = by_id["100APPLE/IMG_0001"]
    assert live.kind == "live_photo"
    assert len(live.files) == 2
    assert {f.role for f in live.files} == {"photo", "live_video"}
    assert live.total_size == 2_400_000 + 3_100_000

    photo = by_id["100APPLE/IMG_0002"]
    assert photo.kind == "photo"
    assert len(photo.files) == 1

    video = by_id["100APPLE/IMG_0003"]
    assert video.kind == "video"
    assert len(video.files) == 1

    # Now with include_sidecars=True
    items_with_aae, _ = group_dcim_files(raw, include_sidecars=True)
    live_with_aae = {it.id: it for it in items_with_aae}["100APPLE/IMG_0001"]
    assert len(live_with_aae.files) == 3
    assert any(f.role == "sidecar" for f in live_with_aae.files)


def test_same_stem_different_folders_stay_separate():
    raw = [
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.HEIC",
            "filename": "IMG_0001.HEIC",
            "folder": "100APPLE",
            "size": 100,
            "mtime": 1700000000.0,
        },
        {
            "remote_path": "/DCIM/101APPLE/IMG_0001.HEIC",
            "filename": "IMG_0001.HEIC",
            "folder": "101APPLE",
            "size": 200,
            "mtime": 1700000005.0,
        },
    ]
    items, _ = group_dcim_files(raw)
    assert len(items) == 2
    assert {it.id for it in items} == {"100APPLE/IMG_0001", "101APPLE/IMG_0001"}


def test_normalize_afc_mtime():
    dt = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
    assert normalize_afc_mtime(dt) == dt.timestamp()
    # Nanoseconds
    assert abs(normalize_afc_mtime(1700000000_000_000_000) - 1700000000.0) < 1e-3
    # Microseconds
    assert abs(normalize_afc_mtime(1700000000_000_000) - 1700000000.0) < 1e-3
    # Seconds
    assert normalize_afc_mtime(1700000000.0) == 1700000000.0


def test_summarize_months_and_filter_by_month_and_date_range():
    ts_aug_10 = datetime(2026, 8, 10, 12, 0, 0).timestamp()
    ts_aug_20 = datetime(2026, 8, 20, 15, 0, 0).timestamp()
    ts_dec_05 = datetime(2026, 12, 5, 9, 0, 0).timestamp()

    raw = [
        # Aug 10 Live Photo
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.HEIC",
            "filename": "IMG_0001.HEIC",
            "folder": "100APPLE",
            "size": 1000,
            "mtime": ts_aug_10,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.MOV",
            "filename": "IMG_0001.MOV",
            "folder": "100APPLE",
            "size": 2000,
            "mtime": ts_aug_10,
        },
        # Aug 20 Photo
        {
            "remote_path": "/DCIM/100APPLE/IMG_0002.JPG",
            "filename": "IMG_0002.JPG",
            "folder": "100APPLE",
            "size": 500,
            "mtime": ts_aug_20,
        },
        # Dec 5 Video
        {
            "remote_path": "/DCIM/101APPLE/IMG_0003.MOV",
            "filename": "IMG_0003.MOV",
            "folder": "101APPLE",
            "size": 5000,
            "mtime": ts_dec_05,
        },
    ]

    items, _ = group_dcim_files(raw)
    months = summarize_months(items)

    # Sorted newest-first
    assert [m.month_key for m in months] == ["2026-12", "2026-08"]
    assert months[0].videos_count == 1
    assert months[0].total_bytes == 5000
    assert months[1].live_photos_count == 1
    assert months[1].photos_count == 1
    assert months[1].total_bytes == 3500
    assert months[1].earliest_date == "2026-08-10"
    assert months[1].latest_date == "2026-08-20"

    # Filter by selected months
    only_aug = filter_media_items(items, selected_months=["2026-08"])
    assert {it.id for it in only_aug} == {"100APPLE/IMG_0001", "100APPLE/IMG_0002"}

    # Filter by inclusive date range (keeps Live Photo intact as a single item)
    mid_aug = filter_media_items(items, date_from="2026-08-01", date_to="2026-08-15")
    assert [it.id for it in mid_aug] == ["100APPLE/IMG_0001"]
    assert len(mid_aug[0].files) == 2
