# Contributing to OpenTransfer

Thank you for helping make iPhone photo backups reliable and open source!

## Development Setup

1. Clone the repository and create a Python virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev]"
   ```
2. Install frontend dependencies:
   ```bash
   npm --prefix frontend install
   ```
3. Run tests before submitting a PR:
   ```bash
   pytest -v
   npm --prefix frontend run build
   ```

## Guidelines

- **Data safety first**: Never write directly to final filenames (always use `.part` + exact byte-size verification + atomic rename). Never delete a file from an iPhone unless every file in its `MediaItem` (including both files of a Live Photo) is verified on disk.
- **Cross-platform compatibility**: Keep path handling using `pathlib.Path` (and `posixpath` for remote iPhone AFC paths). Avoid macOS-only shell commands in the backend.
- **Fault tolerance**: Single-file read/stat/transfer failures must never abort a backup job.
