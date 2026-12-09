"""Menu Scout: find restaurants worth building a relationship with, from their menus.

    python menu_scout.py            # opens http://127.0.0.1:8765 in your browser
    python menu_scout.py --port 9000 --no-browser
"""
import argparse

from scout.server import run

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    run(a.port, not a.no_browser)
