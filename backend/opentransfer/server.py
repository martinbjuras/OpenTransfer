"""FastAPI backend for OpenTransfer local web app."""

from __future__ import annotations

import asyncio
import json
import platform
import sys
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .device import create_media_source, filter_media_items, list_connected_devices
from .models import (
    DeviceInfo,
    DirectoryEntry,
    DirectoryListing,
    DriveInfo,
    MediaItem,
    MediaKind,
    ScanSummary,
    TransferOptions,
    TransferProgress,
)
from .storage import create_directory, list_directory, list_drives
from .thumbnails import ThumbnailService
from .transfer import TransferManager


class MkdirRequest(BaseModel):
    parent_path: str
    name: str


class FilterPreviewRequest(BaseModel):
    selected_months: list[str] | None = None
    date_from: str | None = None
    date_to: str | None = None
    media_types: list[MediaKind] | None = None
    include_sidecars: bool = False
    include_proxies: bool = False


class FilterPreviewResponse(BaseModel):
    total_items: int
    photos_count: int
    live_photos_count: int
    raw_photos_count: int = 0
    videos_count: int
    total_bytes: int


class MediaItemsPageRequest(BaseModel):
    selected_months: list[str] | None = None
    date_from: str | None = None
    date_to: str | None = None
    media_types: list[MediaKind] | None = None
    include_sidecars: bool = False
    include_proxies: bool = False
    search: str | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=48, ge=1, le=120)


class MediaItemsPageResponse(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int
    items: list[MediaItem]


def create_app(transfer_manager: TransferManager | None = None) -> FastAPI:
    app = FastAPI(
        title="OpenTransfer",
        version=__version__,
        description="Reliable local web app for backing up original iPhone photos & videos over USB.",
    )

    # Allow local dev server (Vite on 5173) to talk to FastAPI on 8765
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    manager = transfer_manager or TransferManager()
    app.state.transfer_manager = manager
    scan_cache: dict[tuple[str, bool, bool], ScanSummary] = {}
    app.state.scan_cache = scan_cache
    thumb_service = ThumbnailService()

    def _get_or_scan(udid: str, include_sidecars: bool, include_proxies: bool = False) -> ScanSummary:
        cached = scan_cache.get((udid, include_sidecars, include_proxies))
        if cached is not None:
            return cached
        source = None
        try:
            source = create_media_source(udid)
            summary = source.scan_dcim(
                include_sidecars=include_sidecars,
                include_proxies=include_proxies,
            )
            scan_cache[(udid, include_sidecars, include_proxies)] = summary
            return summary
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to scan device: {exc}") from exc
        finally:
            if source is not None:
                source.close()

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "version": __version__,
            "platform": platform.system(),
        }

    @app.get("/api/devices", response_model=list[DeviceInfo])
    def get_devices() -> list[DeviceInfo]:
        return list_connected_devices()

    @app.get("/api/devices/{udid:path}/scan", response_model=ScanSummary)
    def scan_device(
        udid: str,
        include_sidecars: bool = Query(default=False),
        include_proxies: bool = Query(default=False),
        include_items: bool = Query(default=False),
    ) -> ScanSummary:
        source = None
        try:
            source = create_media_source(udid)
            summary = source.scan_dcim(
                include_sidecars=include_sidecars,
                include_proxies=include_proxies,
            )
            scan_cache[(udid, include_sidecars, include_proxies)] = summary
            if not include_items:
                # Keep payload lightweight when scanning large libraries (e.g. 20k+ photos)
                summary = summary.model_copy(update={"items": summary.items[:50]})
            return summary
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to scan device: {exc}") from exc
        finally:
            if source is not None:
                source.close()

    @app.post("/api/devices/{udid:path}/filter-preview", response_model=FilterPreviewResponse)
    def preview_filter(udid: str, req: FilterPreviewRequest) -> FilterPreviewResponse:
        summary = _get_or_scan(udid, req.include_sidecars, req.include_proxies)
        matched = filter_media_items(
            summary.items,
            selected_months=req.selected_months,
            date_from=req.date_from,
            date_to=req.date_to,
            media_types=req.media_types,
        )
        return FilterPreviewResponse(
            total_items=len(matched),
            photos_count=sum(1 for it in matched if it.kind == "photo"),
            live_photos_count=sum(1 for it in matched if it.kind == "live_photo"),
            raw_photos_count=sum(1 for it in matched if it.kind == "raw_photo"),
            videos_count=sum(1 for it in matched if it.kind == "video"),
            total_bytes=sum(it.total_size for it in matched),
        )

    @app.post("/api/devices/{udid:path}/items", response_model=MediaItemsPageResponse)
    def list_device_items(udid: str, req: MediaItemsPageRequest) -> MediaItemsPageResponse:
        summary = _get_or_scan(udid, req.include_sidecars, req.include_proxies)
        matched = filter_media_items(
            summary.items,
            selected_months=req.selected_months,
            date_from=req.date_from,
            date_to=req.date_to,
            media_types=req.media_types,
        )
        if req.search:
            needle = req.search.strip().lower()
            if needle:
                matched = [
                    it
                    for it in matched
                    if needle in it.stem.lower()
                    or needle in it.folder.lower()
                    or any(needle in f.filename.lower() for f in it.files)
                ]

        # Newest items first for pleasant browsing
        matched.sort(key=lambda it: (it.mtime, it.id), reverse=True)
        total = len(matched)
        total_pages = max(1, (total + req.page_size - 1) // req.page_size)
        page = min(req.page, total_pages)
        start = (page - 1) * req.page_size
        end = start + req.page_size

        return MediaItemsPageResponse(
            page=page,
            page_size=req.page_size,
            total_items=total,
            total_pages=total_pages,
            items=matched[start:end],
        )

    @app.get("/api/devices/{udid:path}/thumbnail")
    def get_device_thumbnail(
        udid: str,
        path: str = Query(...),
        size: int = Query(default=0),
        mtime: float = Query(default=0.0),
    ) -> Response:
        if not (path.startswith("/DCIM/") or path.startswith("/PRIVATE/")):
            raise HTTPException(status_code=400, detail="Invalid remote media path")
        if manager.is_active():
            # Don't compete with an active backup transfer
            return Response(status_code=204)
        jpeg = thumb_service.get_thumbnail(udid=udid, remote_path=path, size=size, mtime=mtime)
        if not jpeg:
            return Response(status_code=204)
        return Response(
            content=jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/api/storage/drives", response_model=list[DriveInfo])
    def get_drives() -> list[DriveInfo]:
        return list_drives()

    @app.get("/api/storage/list", response_model=DirectoryListing)
    def get_directory(path: str | None = Query(default=None)) -> DirectoryListing:
        try:
            return list_directory(path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/storage/mkdir", response_model=DirectoryEntry)
    def make_directory(req: MkdirRequest) -> DirectoryEntry:
        try:
            return create_directory(req.parent_path, req.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/transfer/start", response_model=TransferProgress)
    def start_transfer(options: TransferOptions) -> TransferProgress:
        # Release any idle thumbnail AFC session so transfer gets dedicated USB access
        thumb_service.close_device(options.device_udid)
        try:
            return manager.start(options)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/transfer/status", response_model=TransferProgress)
    def transfer_status() -> TransferProgress:
        return manager.get_progress()

    @app.post("/api/transfer/pause", response_model=TransferProgress)
    def pause_transfer() -> TransferProgress:
        return manager.pause()

    @app.post("/api/transfer/resume", response_model=TransferProgress)
    def resume_transfer() -> TransferProgress:
        return manager.resume()

    @app.post("/api/transfer/cancel", response_model=TransferProgress)
    def cancel_transfer() -> TransferProgress:
        return manager.cancel()

    @app.post("/api/transfer/delete-verified", response_model=TransferProgress)
    def delete_verified() -> TransferProgress:
        udid = manager.get_progress().device_udid
        if udid:
            thumb_service.close_device(udid)
        try:
            res = manager.delete_verified_from_last_job()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to delete verified items: {exc}") from exc
        # Clear scan cache for this device so next scan reflects deleted files
        for key in [k for k in scan_cache if k[0] == udid]:
            scan_cache.pop(key, None)
        return res

    @app.get("/api/transfer/events")
    async def transfer_events() -> StreamingResponse:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[TransferProgress] = asyncio.Queue(maxsize=32)

        def on_update(progress: TransferProgress) -> None:
            def _enqueue() -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait(progress)

            loop.call_soon_threadsafe(_enqueue)

        unsubscribe = manager.subscribe(on_update)

        async def event_stream() -> AsyncIterator[str]:
            try:
                # Immediately push current state
                initial = manager.get_progress()
                yield f"data: {json.dumps(initial.model_dump())}\n\n"
                while True:
                    try:
                        progress = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield f"data: {json.dumps(progress.model_dump())}\n\n"
                    except asyncio.TimeoutError:
                        # Keep-alive comment for browsers
                        yield ": keep-alive\n\n"
            finally:
                unsubscribe()

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )

    # Serve built React frontend if present (supports both source checkout and PyInstaller bundles)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        static_dir = Path(sys._MEIPASS) / "opentransfer" / "static"  # type: ignore[attr-defined]
    else:
        static_dir = Path(__file__).parent / "static"

    if static_dir.exists() and (static_dir / "index.html").exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
