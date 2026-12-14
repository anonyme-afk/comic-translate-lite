"""One-click launcher: start the translation proxy, then Comic Translate.

Double-clicking this file (or its ``.bat`` wrapper) is enough:

1. the injector is applied if the installation is not patched yet (and
   re-applied after an update, since an update restores the original files);
2. the local translation proxy starts in the background;
3. Comic Translate itself is launched;
4. the proxy stops when the application exits.

Options::

    python ct_launcher.py --port 8765
    python ct_launcher.py --no-inject     # only start the proxy and the app
    python ct_launcher.py --proxy-only    # keep the proxy in the foreground
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ct_injector  # noqa: E402
import translate_proxy  # noqa: E402

logger = logging.getLogger("ct_launcher")


def app_executable(install_dir: Path) -> Path:
    return install_dir / "Comic Translate.exe"


def ensure_injected(install_dir: Path, port: int) -> bool:
    """Patch the UI when needed; return True when it is ready."""
    info = ct_injector.status(install_dir)
    if not info["exists"]:
        logger.error("Comic Translate not found in %s", install_dir)
        return False
    result = ct_injector.apply_patch(install_dir, port)
    for path in result.changed:
        logger.info("Patched %s", path)
    if not result.changed and not result.already:
        logger.warning("Nothing to patch: %s", "; ".join(result.skipped))
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch Comic Translate with the local proxy.")
    parser.add_argument("--install-dir", type=Path, default=ct_injector.default_install_dir())
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-inject", action="store_true", help="do not patch the UI")
    parser.add_argument("--proxy-only", action="store_true", help="run the proxy in the foreground")
    parser.add_argument("--configure", action="store_true", help="open the AI provider settings window")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.configure:
        import provider_settings_ui

        return provider_settings_ui.main()

    port = translate_proxy.find_free_port(args.port)
    if port != args.port:
        logger.warning("Port %d busy, using %d.", args.port, port)

    if not args.no_inject and not ensure_injected(args.install_dir, port):
        logger.warning("The UI was not patched; translation will use the original service.")

    if args.proxy_only:
        translate_proxy.serve(port)
        return 0

    server = translate_proxy.create_server(port)
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Proxy ready on http://127.0.0.1:%d", port)

    exe = app_executable(args.install_dir)
    if not exe.is_file():
        logger.error("Executable not found: %s", exe)
        server.shutdown()
        return 2

    started = time.time()
    process = subprocess.Popen([str(exe)])
    try:
        process.wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        logger.info("Comic Translate closed after %.0fs; proxy stopped.", time.time() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
