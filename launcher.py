from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(filename: str) -> Path:
    bundle_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_dir / filename


def open_browser_later(url: str) -> None:
    time.sleep(3)
    webbrowser.open(url)


def main() -> None:
    port = os.environ.get("GEOAPP_PORT", "8501")
    url = f"http://localhost:{port}"
    app_path = resource_path("app.py")

    os.environ["GEOAPP_BASE_DIR"] = str(base_dir())
    os.environ.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")

    if os.environ.get("GEOAPP_OPEN_BROWSER", "1") != "0":
        threading.Thread(target=open_browser_later, args=(url,), daemon=True).start()

    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--server.headless=true",
        f"--server.port={port}",
        "--browser.gatherUsageStats=false",
        "--global.developmentMode=false",
    ]

    from streamlit.web.cli import main as streamlit_main

    streamlit_main()


if __name__ == "__main__":
    main()
