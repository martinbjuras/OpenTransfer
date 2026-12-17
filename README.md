# OpenTransfer

A simple, open-source local web app for backing up **original photos, videos, and Live Photos** from an iPhone over USB to your Mac, Windows PC, or external drive — without Image Capture crashes or Photos app bloat.

## Why OpenTransfer?

macOS **Image Capture** uses PTP (`ptpcamerad`), which frequently stalls, throws cryptic errors mid-batch, aborts the entire transfer, or deletes files inconsistently.

OpenTransfer connects directly to your iPhone's `/DCIM` filesystem using **Apple File Conduit (AFC)** over USB (`pymobiledevice3`):

- **Originals untouched**: Copies exact `.HEIC`, `.JPG`, `.PNG`, `.DNG` (ProRAW), `.MOV`, and `.MP4` files with original timestamps and EXIF metadata preserved.
- **Live Photos stay paired**: Automatically groups each Live Photo's still image (`.HEIC`/`.JPG`) and motion clip (`.MOV`) together as a single unit.
- **Never stops on a single bad file**: Retries transient USB errors with automatic AFC reconnect; if a file still fails, it logs the exact error, continues backing up everything else, and gives you a 1-click **Retry failed items** button.
- **Atomic & resumable**: Streams files into temporary `.part` files, verifies exact byte size, preserves timestamps, and atomically renames. Re-running skips already-backed-up files.
- **Safe optional delete**: Off by default. When enabled, an item is only deleted from your iPhone after **every** file in that item (including both halves of a Live Photo) is verified on disk.
- **Cross-platform**: Verified on macOS first; designed to work on Windows (with Apple Devices / iTunes USB driver installed) and Linux.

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
- **Slow transfers on Lightning iPhones**: Lightning is USB 2.0 (~30–35 MB/s max). USB-C iPhone Pro models with a USB 3 cable transfer much faster.
- **iCloud Photos ("Optimize iPhone Storage")**: AFC only sees original files stored locally on the iPhone. If your library is mostly in iCloud, set iPhone Photos to *Download and Keep Originals* before backing up.

## License

MIT — see [LICENSE](LICENSE).
