"""FastAPI endpoint tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from opentransfer.server import create_app


def test_health_and_storage_endpoints(tmp_path: Path):
    app = create_app()
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"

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
