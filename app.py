"""
app.py — entry point for a Hugging Face **Gradio** Space (free "CPU basic" hardware).

Hugging Face runs `python app.py` and expects a web server on port 7860. This starts the
normal FastAPI app (student page at /, admin portal at /admin/). It does not use Gradio's
UI; Gradio is only the Space type, which is free on CPU (Docker Spaces need PRO).

Locally, keep using `python run.py`. Setup steps: docs/DEPLOY_HF_SPACE.md
"""

import os
import sys
import threading

# A Gradio Space has no Docker build step, so the two models are downloaded from
# Hugging Face on the first start. Must be set before anything imports config.py,
# which otherwise defaults to offline mode.
os.environ["HF_HUB_OFFLINE"] = "0"
os.environ["TRANSFORMERS_OFFLINE"] = "0"
os.environ.setdefault("API_HOST", "0.0.0.0")
os.environ.setdefault("PORT", "7860")

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import uvicorn  # noqa: E402
import config   # noqa: E402


def _warm_up_models() -> None:
    """Download + load both models in the background so the first student doesn't wait."""
    try:
        from ingestion.embedder import get_embed_model
        from rag.reranker import _get_cross_encoder
        get_embed_model()
        ce = _get_cross_encoder()
        status = "FAILED" if ce == "FAILED" else "ready"
        print(f"  [warm-up] embedding model ready, cross-encoder {status}", flush=True)
    except Exception as exc:  # the app still starts; models then load on the first query
        print(f"  [warm-up] model warm-up failed: {type(exc).__name__}: {exc}", flush=True)


if __name__ == "__main__":
    try:
        config.validate_config()
        print("  [OK] Gemini API key: configured")
    except ValueError as e:
        print(f"  [WARN] {e}  → add it in the Space: Settings → Variables and secrets")

    threading.Thread(target=_warm_up_models, daemon=True).start()
    print(f"  Starting UniAssist AI on {config.API_HOST}:{config.API_PORT}", flush=True)
    uvicorn.run("api.main:app", host=config.API_HOST, port=config.API_PORT, log_level="info")
