"""Point the installed Comic Translate executable at the local relay.

The Comic Translate API address is stored as a plain string in the executable
(``https://api.comic-translate.com``, 31 bytes). This tool replaces it with an
address of the *same length* pointing at the local relay, which answers the
account/balance routes itself. No machine instruction is modified: only string
data, so the Go program structure stays intact.

Safety rules:

* the executable is copied (never edited in place) and the original is kept;
* the replacement is padded with spaces to the exact original length (HTTP
  clients ignore trailing spaces in a URL);
* the file is checked before and after (expected string count, same size);
* ``--restore`` puts the untouched original back;
* the app must be closed.

Usage::

    python injector/exe_patch.py --show
    python injector/exe_patch.py --apply --port 8765
    python injector/exe_patch.py --restore
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ORIGINAL_URL = b"https://api.comic-translate.com"
DEFAULT_PORT = 8765


def install_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "com.comiclabs.comictranslate" / "stable" / "app"


def exe_path() -> Path:
    return install_dir() / "Comic Translate.exe"


def backup_path(path: Path | None = None) -> Path:
    """Backup location, always next to the executable being patched."""
    target = path or exe_path()
    return target.with_name(target.name + ".ct-original")


def is_app_running() -> bool:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Comic Translate.exe"],
            capture_output=True, text=True, timeout=15,
        ).stdout
        return "Comic Translate.exe" in out
    except Exception:  # pragma: no cover - non Windows
        return False


def replacement(port: int = DEFAULT_PORT) -> bytes:
    """Return the relay URL padded to the exact length of the original."""
    url = f"http://127.0.0.1:{port}".encode()
    if len(url) > len(ORIGINAL_URL):
        raise ValueError(f"Replacement URL too long ({len(url)} > {len(ORIGINAL_URL)})")
    return url + b" " * (len(ORIGINAL_URL) - len(url))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _padded(port: int) -> bytes:
    return replacement(port)


def inspect(path: Path | None = None, port: int = DEFAULT_PORT) -> dict:
    """Describe the current state without modifying anything."""
    path = path or exe_path()
    if not path.is_file():
        return {"exists": False, "patched": False, "original_count": 0, "padded_count": 0}
    data = path.read_bytes()
    # Count the exact padded bytes we write: a bare "http://127.0.0.1:" also
    # exists elsewhere in the binary (window-state.json), so it is no proof.
    padded = _padded(port)
    return {
        "exists": True,
        "path": str(path),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "original_count": data.count(ORIGINAL_URL),
        "padded_count": data.count(padded),
        "patched": data.count(ORIGINAL_URL) == 0 and data.count(padded) == 1,
        "backup": backup_path(path).is_file(),
    }


def apply_patch(port: int = DEFAULT_PORT, path: Path | None = None) -> int:
    """Patch the executable, keeping the original aside."""
    path = path or exe_path()
    if not path.is_file():
        print(f"Executable not found: {path}", file=sys.stderr)
        return 1
    if is_app_running():
        print("Close Comic Translate first.", file=sys.stderr)
        return 2

    data = path.read_bytes()
    count = data.count(ORIGINAL_URL)
    if count == 0:
        if data.count(_padded(port)):
            print("Already patched.")
            return 0
        print("The expected API address was not found: nothing was changed.", file=sys.stderr)
        return 1

    backup = backup_path(path)
    if not backup.is_file():
        shutil.copy2(path, backup)
        print(f"Original kept at: {backup}")

    new_data = data.replace(ORIGINAL_URL, replacement(port))
    if len(new_data) != len(data):  # pragma: no cover - defensive
        print("Refusing to write: the size changed.", file=sys.stderr)
        return 1

    tmp = path.with_suffix(".exe.tmp")
    tmp.write_bytes(new_data)
    tmp.replace(path)

    check = inspect(path, port)
    if not check["patched"]:  # pragma: no cover
        print("Verification failed: restoring the original.", file=sys.stderr)
        restore(path)
        return 1
    print(f"Patched: API address now points to http://127.0.0.1:{port}")
    return 0


def restore(path: Path | None = None) -> int:
    """Put the untouched original executable back."""
    path = path or exe_path()
    backup = backup_path(path)
    if not backup.is_file():
        print("No backup found.", file=sys.stderr)
        return 1
    if is_app_running():
        print("Close Comic Translate first.", file=sys.stderr)
        return 2
    shutil.copy2(backup, path)
    print(f"Restored {path}")
    backup.unlink(missing_ok=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Point Comic Translate at the local relay.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--show", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--restore", action="store_true")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    if args.apply:
        return apply_patch(args.port)
    if args.restore:
        return restore()

    info = inspect()
    for key, value in info.items():
        print(f"{key:15}: {value}")
    return 0 if info["exists"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
