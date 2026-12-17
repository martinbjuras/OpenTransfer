# AGENTS.md — OpenTransfer

Instructions and architectural invariants for AI coding agents working on this repository.

## Project Overview

**OpenTransfer** is an open-source local web application for reliably backing up original iPhone photos, videos, and Live Photos over USB to a computer or external drive (macOS verified first, Windows compatible).

- **Backend**: Python 3.10+, FastAPI, Uvicorn, Pydantic v2, `pymobiledevice3` (>=11.0.0, async AFC API).
- **Frontend**: React 19, TypeScript, Vite, Lucide icons. Built output is written to `backend/opentransfer/static/` and served by FastAPI.
- **Transport**: Direct `/DCIM` access over Apple File Conduit (AFC) via `usbmuxd` — NOT macOS Image Capture / PTP.

## Repository Layout

- `backend/opentransfer/device.py` — USB device discovery (`list_connected_devices`), `AfcMediaSource` (wraps `pymobiledevice3` v11 async `AfcService` on a dedicated event loop), and `group_dcim_files` (Live Photo pairing).
- `backend/opentransfer/transfer.py` — `TransferManager`: fault-tolerant background transfer worker with retries, AFC reconnects, atomic `.part` writes, timestamp preservation, resumable skip, verified delete, pause/resume/cancel, and progress pub/sub.
- `backend/opentransfer/storage.py` — Cross-platform drive listing (`/Volumes` on macOS, drive letters on Windows, `/media`/`/mnt` on Linux), folder browsing, and writability checks.
- `backend/opentransfer/server.py` — FastAPI REST API + SSE progress stream (`/api/transfer/events`) + SPA static serving.
- `backend/opentransfer/cli.py` — `opentransfer` CLI entrypoint (starts Uvicorn on `127.0.0.1:8765` and opens the browser).
- `frontend/src/` — React + TypeScript local web UI.
- `tests/` — Pytest suite (`test_media_grouping.py`, `test_transfer_engine.py`, `test_api.py`).

## Critical Invariants (Do Not Break)

1. **`pymobiledevice3` v11 is async**: `usbmux.list_devices()`, `create_using_usbmux()`, and `AfcService` methods (`exists`, `listdir`, `isdir`, `stat`, `fopen`, `fread`, `fclose`, `rm_single`) are coroutines, and `AfcService` must be entered via `await afc.__aenter__()` so its internal `_afc_reader_loop()` task runs.
2. **Never abort a backup on a single file error**: Per-file errors must clean up any `.part` temp file, retry up to `max_retries` with backoff + `source.reconnect()`, log to `failed_items`, and continue with remaining items.
3. **Live Photo integrity**: A photo (`.HEIC`/`.JPG`) and its same-stem `.MOV` in the same DCIM folder are grouped into a single `MediaItem(kind="live_photo")`. They must be placed in the same destination folder with matching stems. If `delete_after_verify=True`, **neither** file may be deleted unless **both** files are verified on disk with exact byte-size match.
4. **Atomic writes**: Always stream to `.<filename>.opentransfer.part`, verify exact byte size, apply `os.utime` for original timestamps, and atomically rename with `Path.replace()`.
5. **Cross-platform paths**: Use `posixpath` for iPhone AFC paths (`/DCIM/...`) and `pathlib.Path` for local/external drive paths.

## Common Commands

```bash
# Run backend tests
.venv/bin/pytest -v

# Type-check & build frontend into backend/opentransfer/static/
npm --prefix frontend run build

# Run local server (no browser auto-open)
.venv/bin/opentransfer --no-browser
```
