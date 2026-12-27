"""FastAPI endpoint tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from opentransfer import __version__
from opentransfer.server import create_app


def test_health_and_storage_endpoints(tmp_path: Path):
    app = create_app()
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__

    drives = client.get("/api/storage/drives")
    assert drives.status_code == 200
    assert isinstance(drives.json(), list)

    listing = client.get("/api/storage/list", params={"path": str(tmp_path)})
    assert listing.status_code == 200
    assert listing.json()["current_path"] == str(tmp_path.resolve())

    mk = client.post(
        "/api/storage/mkdir",
        json={"parent_path": str(tmp_path), "name": "iPhone-Backup"},
    )
    assert mk.status_code == 200
    assert (tmp_path / "iPhone-Backup").is_dir()

    status = client.get("/api/transfer/status")
    assert status.status_code == 200
    assert status.json()["status"] == "idle"


def test_paginated_items_and_media_type_filter_preview():
    from opentransfer.device import group_dcim_files, summarize_months
    from opentransfer.models import ScanSummary

    app = create_app()
    raw = [
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.HEIC",
            "filename": "IMG_0001.HEIC",
            "folder": "100APPLE",
            "size": 1000,
            "mtime": 1700000100.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0001.MOV",
            "filename": "IMG_0001.MOV",
            "folder": "100APPLE",
            "size": 2000,
            "mtime": 1700000100.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0002.JPG",
            "filename": "IMG_0002.JPG",
            "folder": "100APPLE",
            "size": 500,
            "mtime": 1700000200.0,
        },
        {
            "remote_path": "/DCIM/100APPLE/IMG_0003.MP4",
            "filename": "IMG_0003.MP4",
            "folder": "100APPLE",
            "size": 4000,
            "mtime": 1700000300.0,
        },
    ]
    items, _ = group_dcim_files(raw)
    app.state.scan_cache[("UDID-1", False, False)] = ScanSummary(
        device_udid="UDID-1",
        device_name="Test iPhone",
        total_items=len(items),
        photos_count=1,
        live_photos_count=1,
        videos_count=1,
        sidecars_count=0,
        total_bytes=7500,
        folders=["100APPLE"],
        months=summarize_months(items),
        items=items,
    )

    client = TestClient(app)

    # Preview only photos + live photos
    prev = client.post(
        "/api/devices/UDID-1/filter-preview",
        json={"media_types": ["photo", "live_photo"], "include_sidecars": False},
    )
    assert prev.status_code == 200
    assert prev.json() == {
        "total_items": 2,
        "photos_count": 1,
        "live_photos_count": 1,
        "raw_photos_count": 0,
        "videos_count": 0,
        "total_bytes": 3500,
    }

    # Paginated viewer items (2 per page, newest first)
    p1 = client.post(
        "/api/devices/UDID-1/items",
        json={"page": 1, "page_size": 2, "include_sidecars": False},
    )
    assert p1.status_code == 200
    body1 = p1.json()
    assert body1["total_items"] == 3
    assert body1["total_pages"] == 2
    assert [it["id"] for it in body1["items"]] == ["100APPLE/IMG_0003", "100APPLE/IMG_0002"]

    # Search filter inside viewer
    search_res = client.post(
        "/api/devices/UDID-1/items",
        json={"page": 1, "page_size": 48, "search": "IMG_0001", "include_sidecars": False},
    )
    assert search_res.status_code == 200
    assert [it["id"] for it in search_res.json()["items"]] == ["100APPLE/IMG_0001"]
