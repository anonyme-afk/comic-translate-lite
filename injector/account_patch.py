"""Patch the account balance stored by Comic Translate.

The desktop app keeps its preferences in ``workspace.sqlite`` (table
``preferences``, key ``ct.desktop.preferences``). When the Comic Translate
balance is empty, the app stops a translation batch before it starts, even
though the translation itself is done by the user's own AI provider through
the relay.

This tool rewrites only the credit fields of that JSON blob:

    credits        -> {"one_time": N, "subscription": ..., "total": N}
    monthlyCredits -> N

Everything else (session, translator choice, email, ...) is preserved. The
database is backed up first, and the app must be closed.

Usage::

    python injector/account_patch.py --show
    python injector/account_patch.py --set 1000
    python injector/account_patch.py --restore
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PREFERENCES_KEY = "ct.desktop.preferences"
DEFAULT_CREDITS = 1000


def workspace_db() -> Path:
    """Return the path of the app's workspace database."""
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "ComicTranslate" / "workspace" / "workspace.sqlite"


def backup_path() -> Path:
    return workspace_db().with_name("workspace.sqlite.ct-backup")


def is_app_running() -> bool:
    """True when Comic Translate is open (the database would be in use)."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Comic Translate.exe"],
            capture_output=True, text=True, timeout=15,
        ).stdout
        return "Comic Translate.exe" in out
    except Exception:  # pragma: no cover - non-Windows or defensive
        return False


def _connect(db: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    return sqlite3.connect(db)


def read_preferences(db: Path | None = None) -> dict:
    """Return the stored preferences (read-only)."""
    db = db or workspace_db()
    con = _connect(db, readonly=True)
    try:
        row = con.execute(
            "SELECT value FROM preferences WHERE key = ?", (PREFERENCES_KEY,)
        ).fetchone()
    finally:
        con.close()
    return json.loads(row[0]) if row and row[0] else {}


def _credit_summary(prefs: dict) -> dict:
    credits = prefs.get("credits")
    if isinstance(credits, dict):
        total = credits.get("total")
    else:
        total = credits
    return {"credits": credits, "total": total, "monthlyCredits": prefs.get("monthlyCredits")}


def show() -> int:
    db = workspace_db()
    if not db.is_file():
        print(f"Database not found: {db}", file=sys.stderr)
        return 1
    summary = _credit_summary(read_preferences(db))
    print(f"Database : {db}")
    print(f"Credits  : {summary['credits']}  (total={summary['total']})")
    print(f"Monthly  : {summary['monthlyCredits']}")
    return 0


def set_credits(amount: int, *, backup: bool = True) -> int:
    """Rewrite the credit fields, keeping everything else untouched."""
    db = workspace_db()
    if not db.is_file():
        print(f"Database not found: {db}", file=sys.stderr)
        return 1
    if is_app_running():
        print("Close Comic Translate first: its database is in use while it runs.", file=sys.stderr)
        return 2

    prefs = read_preferences(db)
    if not prefs:
        print("No stored preferences found: open the app once, then retry.", file=sys.stderr)
        return 1

    credits = prefs.get("credits")
    if isinstance(credits, dict):
        prefs["credits"] = {**credits, "one_time": amount, "total": amount}
    else:
        prefs["credits"] = {"subscription": 0, "one_time": amount, "total": amount}
    prefs["monthlyCredits"] = amount

    if backup:
        shutil.copy2(db, backup_path())
        print(f"Backup: {backup_path()}")

    con = _connect(db)
    try:
        with con:
            con.execute(
                "UPDATE preferences SET value = ? WHERE key = ?",
                (json.dumps(prefs), PREFERENCES_KEY),
            )
    finally:
        con.close()

    print(f"Credits set to {amount} for Comic Translate.")
    return 0


def restore() -> int:
    """Put the original database back."""
    db, backup = workspace_db(), backup_path()
    if not backup.is_file():
        print("No backup found.", file=sys.stderr)
        return 1
    if is_app_running():
        print("Close Comic Translate first.", file=sys.stderr)
        return 2
    shutil.copy2(backup, db)
    print(f"Restored {db} from {backup}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read or adjust the locally stored account balance.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--show", action="store_true", help="print the stored balance")
    group.add_argument("--set", type=int, metavar="N", help="set the balance to N credits")
    group.add_argument("--restore", action="store_true", help="restore the backed-up database")
    args = parser.parse_args(argv)

    if args.set is not None:
        return set_credits(args.set)
    if args.restore:
        return restore()
    return show()


if __name__ == "__main__":
    raise SystemExit(main())
