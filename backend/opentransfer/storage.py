"""Cross-platform drive discovery and destination folder browsing."""

from __future__ import annotations

import os
import platform
import shutil
import string
from pathlib import Path

from .models import DirectoryEntry, DirectoryListing, DriveInfo


def _safe_disk_usage(path: str | Path) -> tuple[int, int] | None:
    try:
        usage = shutil.disk_usage(path)
        return usage.total, usage.free
    except OSError:
        return None


def list_drives() -> list[DriveInfo]:
    """List available local and external drives on macOS, Windows, and Linux."""
    system = platform.system()
    drives: list[DriveInfo] = []

    if system == "Darwin":
        # Home folder / primary Mac drive
        home = Path.home()
        usage = _safe_disk_usage(home)
        if usage:
            drives.append(
                DriveInfo(
                    name=f"Home ({home.name})",
                    path=str(home),
                    total_bytes=usage[0],
                    free_bytes=usage[1],
                    is_external=False,
                )
            )

        volumes = Path("/Volumes")
        if volumes.exists():
            for entry in sorted(volumes.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith("."):
                    continue
                # Skip the root boot volume symlink (usually Macintosh HD -> /)
                try:
                    if entry.is_symlink() and entry.resolve() == Path("/"):
                        continue
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                usage = _safe_disk_usage(entry)
                if usage:
                    drives.append(
                        DriveInfo(
                            name=entry.name,
                            path=str(entry),
                            total_bytes=usage[0],
                            free_bytes=usage[1],
                            is_external=True,
                        )
                    )

    elif system == "Windows":
        home = Path.home()
        usage = _safe_disk_usage(home)
        if usage:
            drives.append(
                DriveInfo(
                    name=f"Home ({home.name})",
                    path=str(home),
                    total_bytes=usage[0],
                    free_bytes=usage[1],
                    is_external=False,
                )
            )
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:\\")
            if root.exists():
                usage = _safe_disk_usage(root)
                if usage:
                    drives.append(
                        DriveInfo(
                            name=f"Drive ({letter}:)",
                            path=str(root),
                            total_bytes=usage[0],
                            free_bytes=usage[1],
                            is_external=letter != "C",
                        )
                    )
    else:
        # Linux
        home = Path.home()
        usage = _safe_disk_usage(home)
        if usage:
            drives.append(
                DriveInfo(
                    name=f"Home ({home.name})",
                    path=str(home),
                    total_bytes=usage[0],
                    free_bytes=usage[1],
                    is_external=False,
                )
            )
        for base in (Path("/media"), Path("/mnt"), Path("/run/media")):
            if not base.exists():
                continue
            for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                if entry.is_dir():
                    usage = _safe_disk_usage(entry)
                    if usage:
                        drives.append(
                            DriveInfo(
                                name=entry.name,
                                path=str(entry),
                                total_bytes=usage[0],
                                free_bytes=usage[1],
                                is_external=True,
                            )
                        )

    return drives


def list_directory(path_str: str | None = None) -> DirectoryListing:
    """List subdirectories of a given path for the folder picker."""
    target = Path(path_str).expanduser() if path_str else Path.home()
    try:
        target = target.resolve()
    except OSError:
        pass

    if not target.exists() or not target.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {target}")

    parent = str(target.parent) if target.parent != target else None
    usage = _safe_disk_usage(target)

    entries: list[DirectoryEntry] = []
    try:
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith("."):
                continue
            try:
                if child.is_dir():
                    entries.append(
                        DirectoryEntry(
                            name=child.name,
                            path=str(child),
                            is_dir=True,
                        )
                    )
            except OSError:
                continue
    except PermissionError as exc:
        raise PermissionError(f"Permission denied accessing {target}") from exc

    return DirectoryListing(
        current_path=str(target),
        parent_path=parent,
        total_bytes=usage[0] if usage else None,
        free_bytes=usage[1] if usage else None,
        entries=entries,
    )


def create_directory(parent_path: str, name: str) -> DirectoryEntry:
    """Create a new subfolder inside parent_path."""
    clean_name = name.strip()
    if not clean_name or "/" in clean_name or "\\" in clean_name or clean_name in (".", ".."):
        raise ValueError("Invalid folder name")

    parent = Path(parent_path).expanduser().resolve()
    if not parent.exists() or not parent.is_dir():
        raise FileNotFoundError(f"Parent directory does not exist: {parent}")

    new_dir = parent / clean_name
    new_dir.mkdir(parents=False, exist_ok=True)
    return DirectoryEntry(name=new_dir.name, path=str(new_dir), is_dir=True)


def check_destination_writable(path_str: str) -> tuple[bool, str | None, int | None]:
    """Verify destination directory exists (or can be created) and is writable."""
    target = Path(path_str).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=True)
        test_file = target / ".opentransfer_write_test"
        test_file.write_bytes(b"ok")
        test_file.unlink(missing_ok=True)
        usage = _safe_disk_usage(target)
        return True, None, usage[1] if usage else None
    except OSError as exc:
        return False, str(exc), None
