"""
ml_classifier/serve.py — Standalone Server for ML DeBERTa Classification UI

Run directly:
    python ml_classifier/serve.py

Open in browser:
    http://localhost:8001
"""

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ml_classifier.serve")

app = FastAPI(
    title="LPU RMS ML Classifier (Standalone)",
    description="Dedicated Fine-Tuned DeBERTa-v3 RMS Ticket Category Classifier & Auto-Routing UI"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Classifier Singleton
# ─────────────────────────────────────────────────────────────────────────────
_classifier_instance = None

def get_classifier():
    global _classifier_instance
    if _classifier_instance is None:
        try:
            from ml_classifier.inference.predictor import RMSClassifier
            _classifier_instance = RMSClassifier()
            logger.info("[ML] RMSClassifier loaded successfully into memory.")
        except Exception as e:
            logger.error("[ML] Failed to load RMSClassifier: %s", e)
            raise HTTPException(status_code=500, detail=f"ML Model failed to load: {str(e)}")
    return _classifier_instance

# ─────────────────────────────────────────────────────────────────────────────
# Request / Response Models
# ─────────────────────────────────────────────────────────────────────────────
class MLClassifyRequest(BaseModel):
    subject: str = Field(..., min_length=2, max_length=250)
    description: str = Field(..., min_length=5, max_length=3000)
    top_k: int = Field(default=5, ge=1, le=10)

class TopKItem(BaseModel):
    subcategory: str
    master_category: str
    confidence: float

class MLClassifyResponse(BaseModel):
    success: bool
    subject: str
    description: str
    master_category: str
    subcategory: str
    confidence: float
    confidence_level: str
    top_k: List[TopKItem]
    inference_time_ms: float

# ─────────────────────────────────────────────────────────────────────────────
# API Endpoints
# ─────────────────────────────────────────────────────────────────────────────
@app.post("/api/classify", response_model=MLClassifyResponse)
async def classify_ticket(req: MLClassifyRequest):
    """Classify student complaint into Master Category & Subcategory using DeBERTa-v3."""
    start_time = time.perf_counter()
    clf = get_classifier()

    try:
        pred = clf.predict(subject=req.subject, description=req.description, top_k=req.top_k)
    except Exception as e:
        logger.error("[ML] Prediction failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Inference error: {str(e)}")

    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
    conf = float(pred["confidence"])

    if conf >= 0.70:
        conf_level = "high"
    elif conf >= 0.35:
        conf_level = "medium"
    else:
        conf_level = "low"

    top_k_items = [
        TopKItem(
            subcategory=item["subcategory"],
            master_category=item.get("master_category", clf.label2master.get(item["subcategory"], "General")),
            confidence=float(item["confidence"])
        )
        for item in pred.get("top_k", [])
    ]

    return MLClassifyResponse(
        success=True,
        subject=req.subject,
        description=req.description,
        master_category=pred["master_category"],
        subcategory=pred["subcategory"],
        confidence=conf,
        confidence_level=conf_level,
        top_k=top_k_items,
        inference_time_ms=elapsed_ms
    )

@app.get("/api/taxonomy")
async def get_taxonomy():
    """Return all 53 categories grouped by master category."""
    clf = get_classifier()
    mapping_file = os.path.join(clf.model_dir, "label_mapping.json")
    if os.path.exists(mapping_file):
        with open(mapping_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {
            "id2label": clf.id2label,
            "label2master": clf.label2master,
            "num_classes": clf.num_classes
        }

    grouped: Dict[str, List[str]] = {}
    for subcat, master in data.get("label2master", {}).items():
        grouped.setdefault(master, []).append(subcat)

    master_categories = sorted(grouped.keys())
    master_to_subs = {m: sorted(grouped[m]) for m in master_categories}

    return {
        "num_classes": data.get("num_classes", len(clf.id2label)),
        "master_categories": master_categories,
        "master_to_subs": master_to_subs
    }

@app.get("/api/health")
async def ml_health():
    clf = get_classifier()
    return {
        "status": "ready",
        "model_name": "microsoft/deberta-v3-small (fine-tuned)",
        "num_classes": clf.num_classes,
        "device": str(clf.device),
        "model_dir": clf.model_dir
    }

# ─────────────────────────────────────────────────────────────────────────────
# Serve Frontend Static Files
# ─────────────────────────────────────────────────────────────────────────────
FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    async def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8001))
    print(f"\n==================================================================")
    print(f"🚀 RMS DeBERTa-v3 Dedicated Classifier Server Running:")
    print(f"👉 http://localhost:{port}")
    print(f"==================================================================\n")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
