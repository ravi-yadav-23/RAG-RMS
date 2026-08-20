"""
run.py — Convenience script to start the API server.

Usage:
    python run.py           # production mode
    DEBUG=1 python run.py   # development mode (auto-reload on file changes)
"""

import os
import sys

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import uvicorn
import config

if __name__ == "__main__":
    debug_mode = os.getenv("DEBUG", "").lower() in ("1", "true", "yes")

    print("=" * 55)
    print("  University AI Student Support — Stage 1")
    print("=" * 55)

    try:
        config.validate_config()
        print("  [OK] Gemini API key: configured")
    except ValueError as e:
        print(f"  [WARN] {e}")

    print(f"  🌐 Server:   http://{config.API_HOST}:{config.API_PORT}")
    print(f"  📚 API docs: http://{config.API_HOST}:{config.API_PORT}/docs")
    print(f"  🔁 Reload:   {'enabled (DEBUG mode)' if debug_mode else 'disabled (production mode)'}")
    print("  Press Ctrl+C to stop\n")

    uvicorn.run(
        "api.main:app",
        host=config.API_HOST,
        port=config.API_PORT,
        reload=debug_mode,     # ← NEVER True in production: breaks lifespan background tasks
        log_level="info",
    )

