"""Patch Comic Translate 3.0.5 so its translation calls go through a local proxy.

The desktop application is a Wails shell whose web UI lives in
``resources/views/desktop``. The UI talks to ``https://api.comic-translate.com``;
this tool rewrites that base URL to ``http://127.0.0.1:<port>`` so a local proxy
can answer the ``/api/v1/translate`` calls while everything else (login, OCR,
catalog) is forwarded unchanged.

Design rules:

* never touch the executable;
* back up every modified file before the first patch;
* be idempotent (patching twice is harmless);
* ``--restore`` puts the original files back (needed after an update);
* report exactly what changed, and change nothing when the UI is not found.

Usage::

    python ct_injector.py --status
    python ct_injector.py --apply --port 8765
    python ct_injector.py --restore
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Allow "python injector/ct_injector.py": the provider settings live in the
# project's modules/ package, one level above this file.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

ORIGINAL_API_BASE = "https://api.comic-translate.com"
LOCAL_BASE_RE = re.compile(r"http://127\.0\.0\.1:\d+")
BACKUP_DIR_NAME = ".ct-injector-backup"
MANIFEST_NAME = "manifest.json"
PANEL_SOURCE = Path(__file__).resolve().parent / "provider_panel.js"
PANEL_NAME = "ct-provider-panel.js"
PANEL_PLACEHOLDER = "__CT_PROXY_BASE__"
PANEL_TAG = '<script src="/desktop/assets/ct-provider-panel.js"></script>'
PANEL_ANCHOR = "</body>"
RESET_SOURCE = Path(__file__).resolve().parent / "catalog_reset.js"
RESET_NAME = "ct-catalog-reset.js"
RESET_TAG = '<script src="/desktop/assets/ct-catalog-reset.js"></script>'
# The reset must run before the application bundle, so it is inserted just
# before the first module script of index.html.
RESET_ANCHOR_RE = re.compile(r"(<script\s+type=\"module\")", re.I)
CONTRACT_NAME = "host-contract.json"
CUSTOM_TRANSLATOR_ID = "AI-Provider"


def default_install_dir() -> Path:
    """Return the default Windows installation directory."""
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "com.comiclabs.comictranslate" / "stable" / "app"


def desktop_dir(install_dir: Path) -> Path:
    return install_dir / "resources" / "views" / "desktop"


@dataclass
class PatchResult:
    """Outcome of an apply/restore operation."""

    changed: list[Path] = field(default_factory=list)
    already: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    backup_dir: Path | None = None


def _js_files(install_dir: Path) -> list[Path]:
    assets = desktop_dir(install_dir) / "assets"
    if not assets.is_dir():
        return []
    # The panel itself lives in assets/ once installed; it is not an app
    # bundle and must never be backed up or port-rewritten as one.
    return sorted(
        p for p in assets.glob("*.js")
        if p.is_file() and p.name != PANEL_NAME
    )


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="surrogateescape")


def _write(path: Path, text: str) -> None:
    # Keep the original bytes for everything that is not patched.
    path.write_text(text, encoding="utf-8", errors="surrogateescape")


def patched_base(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def find_api_base(files: list[Path]) -> dict[Path, str]:
    """Return, per file, the apiBaseUrl literal it contains."""
    found: dict[Path, str] = {}
    for path in files:
        text = _read(path)
        if ORIGINAL_API_BASE in text:
            found[path] = ORIGINAL_API_BASE
        elif LOCAL_BASE_RE.search(text) and "apiBaseUrl" in text:
            found[path] = "patched"
    return found


def status(install_dir: Path) -> dict:
    """Describe the installation and its patch state."""
    files = _js_files(install_dir)
    version_file = install_dir / "resources" / "version.json"
    version = ""
    if version_file.is_file():
        try:
            version = json.loads(version_file.read_text(encoding="utf-8")).get("version", "")
        except ValueError:
            version = ""
    states = find_api_base(files)
    patched = [p for p, v in states.items() if v == "patched"]
    return {
        "install_dir": str(install_dir),
        "exists": desktop_dir(install_dir).is_dir(),
        "version": version,
        "js_files": len(files),
        "api_files": [str(p) for p in states],
        "patched": bool(patched) and not any(v == ORIGINAL_API_BASE for v in states.values()),
        "backup_dir": str(backup_dir(install_dir)) if backup_dir(install_dir).is_dir() else "",
    }


def backup_dir(install_dir: Path) -> Path:
    return desktop_dir(install_dir) / BACKUP_DIR_NAME


def _load_manifest(bdir: Path) -> dict:
    manifest = bdir / MANIFEST_NAME
    if manifest.is_file():
        try:
            return json.loads(manifest.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"files": {}}


def _save_manifest(bdir: Path, data: dict) -> None:
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / MANIFEST_NAME).write_text(json.dumps(data, indent=2), encoding="utf-8")


def apply_patch(install_dir: Path, port: int) -> PatchResult:
    """Rewrite the API base URL to the local proxy."""
    result = PatchResult()
    files = _js_files(install_dir)
    if not files:
        result.skipped.append(f"No web UI found under {desktop_dir(install_dir)}")
        return result

    bdir = backup_dir(install_dir)
    manifest = _load_manifest(bdir)
    result.backup_dir = bdir
    target = patched_base(port)

    for path in files:
        text = _read(path)
        rel = str(path.relative_to(desktop_dir(install_dir)))

        # Already pointing at a proxy: update the port in place.
        if LOCAL_BASE_RE.search(text):
            new_text = LOCAL_BASE_RE.sub(target, text)
            if new_text != text:
                _write(path, new_text)
                result.changed.append(path)
            else:
                result.already.append(path)
            continue

        if ORIGINAL_API_BASE not in text:
            continue

        # First patch of this file: keep an untouched copy.
        backup_file = bdir / rel
        if not backup_file.exists():
            backup_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup_file)
        manifest["files"][rel] = {
            "original": ORIGINAL_API_BASE,
            "patched_to": target,
        }
        _write(path, text.replace(ORIGINAL_API_BASE, target))
        result.changed.append(path)

    _patch_host_contract(install_dir, bdir, manifest, result)
    _install_reset(install_dir, bdir, manifest, result)
    _install_panel(install_dir, target, bdir, manifest, result)
    _save_manifest(bdir, manifest)
    return result


def _install_panel(install_dir: Path, target: str, bdir: Path, manifest: dict, result: PatchResult) -> None:
    """Copy the provider panel and reference it from index.html.

    The panel is a separate script: the minified application bundles are
    never edited for it, so a broken panel can be removed without touching
    the rest of the UI.
    """
    if not PANEL_SOURCE.is_file():
        result.skipped.append(f"Provider panel source missing: {PANEL_SOURCE}")
        return

    desktop = desktop_dir(install_dir)
    assets = desktop / "assets"
    panel_target = assets / PANEL_NAME
    index = desktop / "index.html"

    # index.html must be backed up before its first modification.
    if index.is_file() and "index.html" not in manifest["files"]:
        backup = bdir / "index.html"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(index, backup)
        manifest["files"]["index.html"] = {"kind": "panel-tag"}

    content = PANEL_SOURCE.read_text(encoding="utf-8").replace(PANEL_PLACEHOLDER, target)
    if not panel_target.is_file() or panel_target.read_text(encoding="utf-8", errors="surrogateescape") != content:
        assets.mkdir(parents=True, exist_ok=True)
        panel_target.write_text(content, encoding="utf-8")
        result.changed.append(panel_target)
    else:
        result.already.append(panel_target)

    if not index.is_file():
        result.skipped.append("index.html not found; the AI panel is not linked.")
        return

    html = index.read_text(encoding="utf-8", errors="surrogateescape")
    if PANEL_NAME in html:
        return
    if PANEL_ANCHOR not in html:
        result.skipped.append("index.html has no </body>; the AI panel is not linked.")
        return
    index.write_text(html.replace(PANEL_ANCHOR, f"  {PANEL_TAG}\n  {PANEL_ANCHOR}", 1),
                     encoding="utf-8", errors="surrogateescape")
    result.changed.append(index)


def _patch_host_contract(install_dir: Path, bdir: Path, manifest: dict, result: PatchResult) -> None:
    """Make the custom model the only translator of the app's own catalog.

    The desktop backend reads ``resources/host-contract.json`` at startup and
    hands its ``clientCatalog`` to the UI, which is why editing the API URL
    alone never changed the Translator list.
    """
    contract = install_dir / "resources" / CONTRACT_NAME
    if not contract.is_file():
        result.skipped.append(f"{CONTRACT_NAME} not found; the model list is unchanged.")
        return

    try:
        data = json.loads(contract.read_text(encoding="utf-8"))
    except ValueError as exc:
        result.skipped.append(f"{CONTRACT_NAME} is not valid JSON ({exc}); left untouched.")
        return

    catalog = data.get("clientCatalog")
    if not isinstance(catalog, dict):
        result.skipped.append(f"{CONTRACT_NAME} has no clientCatalog; left untouched.")
        return

    # The model name comes from the provider configuration.
    model = ""
    try:
        from modules.translation.providers.settings import ProviderSettingsStore

        store = ProviderSettingsStore()
        model = store.load(store.get_active_provider_id()).get("model", "")
    except Exception:  # pragma: no cover - Qt or keyring unavailable
        model = ""

    label = f"{model} (local)" if model else "AI Provider (local)"
    catalog["default_translator"] = CUSTOM_TRANSLATOR_ID
    catalog["translators"] = [
        {"id": CUSTOM_TRANSLATOR_ID, "label": label, "credits": 0},
    ]
    # OCR keeps working through the app's own engines; the relay does not
    # replace recognition.
    if isinstance(catalog.get("ocr_models"), list) and catalog["ocr_models"]:
        catalog["ocr_models"] = [item for item in catalog["ocr_models"] if item.get("id") == "Default"] or catalog["ocr_models"][:1]
    catalog["translator_aliases"] = dict(catalog.get("translator_aliases") or {})
    catalog["expires_at"] = "2000-01-01T00:00:00+00:00"

    new_text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    current = contract.read_text(encoding="utf-8")
    if current == new_text:
        result.already.append(contract)
        return

    backup = bdir / "resources" / CONTRACT_NAME
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(contract, backup)
    manifest["files"][f"resources/{CONTRACT_NAME}"] = {"kind": "host-contract"}

    contract.write_text(new_text, encoding="utf-8")
    result.changed.append(contract)


def _install_reset(install_dir: Path, bdir: Path, manifest: dict, result: PatchResult) -> None:
    """Install the catalog-cache reset and load it before the app bundle.

    The application caches the translator catalog and shows it before
    refreshing, so the custom model never appeared on the first screen.
    """
    if not RESET_SOURCE.is_file():
        result.skipped.append(f"Catalog reset source missing: {RESET_SOURCE}")
        return

    desktop = desktop_dir(install_dir)
    assets = desktop / "assets"
    target = assets / RESET_NAME
    index = desktop / "index.html"

    if index.is_file() and "index.html" not in manifest["files"]:
        backup = bdir / "index.html"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(index, backup)
        manifest["files"]["index.html"] = {"kind": "panel-tag"}

    content = RESET_SOURCE.read_text(encoding="utf-8")
    installed = target.read_text(encoding="utf-8", errors="surrogateescape") if target.is_file() else None
    if installed != content:
        assets.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        result.changed.append(target)
    else:
        result.already.append(target)

    if not index.is_file():
        result.skipped.append("index.html not found; the catalog reset is not linked.")
        return
    html = index.read_text(encoding="utf-8", errors="surrogateescape")
    if RESET_NAME in html:
        return
    match = RESET_ANCHOR_RE.search(html)
    if not match:
        result.skipped.append("index.html has no module script; the catalog reset is not linked.")
        return
    html = html[: match.start()] + RESET_TAG + "\n  " + html[match.start() :]
    index.write_text(html, encoding="utf-8", errors="surrogateescape")
    result.changed.append(index)


def restore(install_dir: Path) -> PatchResult:
    """Put the original UI files back."""
    result = PatchResult()
    bdir = backup_dir(install_dir)
    result.backup_dir = bdir
    if not bdir.is_dir():
        result.skipped.append("No backup found: nothing to restore.")
        return result

    base = desktop_dir(install_dir)
    for backup_file in sorted(p for p in bdir.rglob("*") if p.is_file() and p.name != MANIFEST_NAME):
        rel = backup_file.relative_to(bdir)
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_file, target)
        result.changed.append(target)

    # The panel script is not part of the backup (it did not exist before).
    assets = desktop_dir(install_dir) / "assets"
    for name in (PANEL_NAME, RESET_NAME):
        extra = assets / name
        if extra.is_file():
            extra.unlink()
            result.changed.append(extra)

    contract_backup = bdir / "resources" / CONTRACT_NAME
    if contract_backup.is_file():
        contract = install_dir / "resources" / CONTRACT_NAME
        shutil.copy2(contract_backup, contract)
        result.changed.append(contract)

    shutil.rmtree(bdir, ignore_errors=True)
    return result


def _print_result(action: str, result: PatchResult) -> None:
    print(f"{action}:")
    for path in result.changed:
        print(f"  changed  {path}")
    for path in result.already:
        print(f"  already  {path}")
    for note in result.skipped:
        print(f"  skipped  {note}")
    if not (result.changed or result.already or result.skipped):
        print("  nothing to do")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Route Comic Translate 3.0.5 translation calls through a local proxy."
    )
    parser.add_argument("--install-dir", type=Path, default=default_install_dir())
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true", help="patch the UI")
    group.add_argument("--restore", action="store_true", help="restore the original UI files")
    group.add_argument("--status", action="store_true", help="show the current state")
    parser.add_argument("--port", type=int, default=8765, help="local proxy port")
    args = parser.parse_args(argv)

    install_dir: Path = args.install_dir
    if not args.apply and not args.restore:
        info = status(install_dir)
        print(json.dumps(info, indent=2))
        if not info["exists"]:
            print("Installation not found. Use --install-dir to point at it.", file=sys.stderr)
            return 2
        return 0

    if args.apply:
        result = apply_patch(install_dir, args.port)
        _print_result("apply", result)
        return 0 if (result.changed or result.already) else 2

    result = restore(install_dir)
    _print_result("restore", result)
    return 0 if (result.changed or result.skipped) else 2


if __name__ == "__main__":
    raise SystemExit(main())
