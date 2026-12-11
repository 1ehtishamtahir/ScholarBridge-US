from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from backend.api.app import create_app
from backend.config import DATA_DIR, FRONTEND_DIST_DIR


def _open_browser_when_ready(url: str) -> None:
    time.sleep(1.2)
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Launch ScholarBridge US — CS Faculty Discovery & Scholarship Outreach Tool"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not (FRONTEND_DIST_DIR / "index.html").is_file():
        print(
            "Warning: frontend/dist/index.html not found. "
            "Run `npm --prefix frontend run build` first so the web UI is served."
        )

    url = f"http://{args.host}:{args.port}"
    print(f"Starting ScholarBridge US at {url}")
    if not args.no_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()

    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
