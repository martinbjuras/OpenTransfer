# OpenTransfer

A simple, open-source local web app for reliably backing up **original photos, videos, Live Photos, and RAW/video bundles** from an **iPhone over USB** or a **Sony camera SD / CFexpress card** to your Mac, Windows PC, or external drive — without Image Capture crashes, Photos app bloat, or broken sidecar pairs.

## Why OpenTransfer?

macOS **Image Capture** uses PTP (`ptpcamerad`), which frequently stalls, throws cryptic errors mid-batch, aborts the entire transfer, or deletes files inconsistently. And manually copying camera SD cards makes it easy to miss `.XML` metadata sidecars, split RAW+JPEG pairs, or lose track of what's already backed up.

OpenTransfer gives you one clean, fault-tolerant workflow for both **Apple devices** and **camera SD cards**:

### Supported Sources

- **Apple iPhone / iPad (USB via AFC)**: Connects directly to `/DCIM` using **Apple File Conduit (AFC)** over USB (`pymobiledevice3`) — bypassing Image Capture / PTP.
  - Copies original `.HEIC`, `.JPG`, `.PNG`, `.DNG` (ProRAW), `.MOV`, and `.MP4` files untouched with original timestamps and EXIF metadata preserved.
  - **Live Photos stay paired**: Automatically groups each Live Photo's still image (`.HEIC`/`.JPG`) and motion clip (`.MOV`) together as a single unit.
- **Sony Camera SD / CFexpress Cards (Alpha / FX / ZV)**: Automatically discovers mounted Sony SD/CFexpress volumes (`DCIM/*MSDCF`, `PRIVATE/M4ROOT`, `PRIVATE/SONY`).
  - **RAW + JPEG/HEIF pairs stay paired**: Groups `.ARW` RAW files with matching `.JPG`/`.HIF`/`.HEIF` stills.
  - **Video + metadata sidecars**: Keeps `.MP4`, `.MXF`, `.MOV`, and `.MTS` clips paired with their `M01.XML` sidecars, with optional support for proxy clips (`PRIVATE/M4ROOT/SUB`).

### Core Features

- **Selective Media Viewer**: Browse your device or SD card with cached photo and video thumbnails, filter by media type, and select items with click, Shift+click, or drag-select.
- **Never stops on a single bad file**: Retries transient USB/I/O errors with automatic AFC reconnect; if a file still fails, it logs the exact error, continues backing up everything else, and gives you a 1-click **Retry failed items** button.
- **Atomic & resumable**: Streams files into temporary `.part` files, verifies exact byte size, preserves timestamps, and atomically renames. Re-running skips already-backed-up files.
- **Safe optional delete (including post-backup verify & delete)**: Off by default. An item is only deleted from your iPhone or SD card after **every** file in that item (including both halves of a Live Photo, RAW+JPEG pair, or video+XML bundle) is verified on disk with exact byte-size match.
- **Cross-platform**: Verified on macOS first; designed to work on Windows (with Apple Devices / iTunes USB driver for iPhone) and Linux.

## Quick Start

### Requirements

- **Python 3.10+**
- **Node.js 18+** (only needed to build the web UI from source)
- **macOS**: Works out of the box (built-in `usbmuxd`).
- **Windows**: Install [Apple Devices](https://apps.microsoft.com/detail/9np83lwlpz9k) (or iTunes) so Windows has the Apple Mobile Device USB service.

### Run on macOS / Linux

```bash
chmod +x scripts/start.sh
./scripts/start.sh
```

### Run on Windows

```bat
scripts\start.bat
```

This installs dependencies (first run only), builds the local web UI, starts the server on `http://127.0.0.1:8765`, and opens it in your browser.

### Manual Setup (Development)

```bash
# 1. Backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 2. Frontend
npm --prefix frontend install
npm --prefix frontend run build

# 3. Start OpenTransfer
opentransfer
```

For frontend hot-reload during development, run the backend with `opentransfer --no-browser` in one terminal and `npm --prefix frontend run dev` in another (opens at `http://localhost:5173`).

## Running Tests

```bash
.venv/bin/pytest -v
```

## Publishing Website (GitHub Pages) & Standalone Releases

OpenTransfer includes a static download website in `docs/` and GitHub Actions workflows in `.github/workflows/`:

1. **Enable GitHub Pages**: In your GitHub repo go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**. Every push to `main` automatically deploys `docs/`.
2. **Publish Mac & Windows Downloads**: Tag a release and push it:
   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```
   GitHub Actions builds `OpenTransfer-macOS-arm64.dmg` (plus `.zip`) and `OpenTransfer-Windows-x64.exe` and publishes them to GitHub Releases. The GitHub Pages site automatically detects your repo and links directly to the latest downloads.

### Building a Standalone App Locally

```bash
# macOS (.app, .zip, .dmg)
.venv/bin/pip install -e ".[packaging]"
./scripts/build_app.sh
```

## Troubleshooting

- **iPhone not detected**: Unlock your iPhone, unplug/replug the USB cable, and tap **Trust This Computer**. Close Image Capture or Photos if they are actively locking the device.
- **SD card not detected**: Make sure the card is mounted by your OS (e.g., visible under `/Volumes` on macOS or as a drive letter on Windows) and contains standard Sony folders (`DCIM/*MSDCF` or `PRIVATE/M4ROOT`). Click refresh in the source selector after inserting the card.
- **Slow transfers on Lightning iPhones**: Lightning is USB 2.0 (~30–35 MB/s max). USB-C iPhone Pro models with a USB 3 cable transfer much faster.
- **iCloud Photos ("Optimize iPhone Storage")**: AFC only sees original files stored locally on the iPhone. If your library is mostly in iCloud, set iPhone Photos to *Download and Keep Originals* before backing up.

## License

MIT — see [LICENSE](LICENSE).
